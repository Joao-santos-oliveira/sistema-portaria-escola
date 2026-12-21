# Arquitetura do Sistema de Controle de Acesso Escolar (CES - Sarom)

## 1. Visão Geral e Premissas de Negócio

Este projeto implementa um **Sistema de Controle de Acesso Escolar em Nuvem** projetado sob medida para a **Cooperativa Educacional Sarom (CES)**, dimensionado para uma escola única de **200 a 300 alunos**, operando com cartões de proximidade **RFID 125 kHz (padrão EM4100)**.

### Diretrizes Arquiteturais Centrais
1. **Adequação Nativa à LGPD (Privacy by Design):**
   - Nenhuma biometria facial ou digital é coletada ou armazenada.
   - O vínculo na portaria ocorre estritamente por identificador de cartão RFID (`card_uid`) associado ao cadastro acadêmico mínimo (nome, matrícula, turma) e, opcionalmente, telefone/contato do responsável quando o envio de avisos estiver habilitado.
2. **Ponto de Passagem Único Sem Botão Físico de Entrada/Saída:**
   - O terminal RFID apenas reporta *"o cartão X foi lido no instante T pelo leitor D"*. Toda a inteligência de classificação (`ENTRY`, `EXIT`, `DUPLICATE_NOISE`, `UNKNOWN_CARD`, `INACTIVE_STUDENT`) reside no motor de domínio do backend.
3. **Agnóstico de Hardware (Hexagonal / Adapter Pattern):**
   - A regra de negócio desconhece marcas ou protocolos proprietários (Control iD, Intelbras, Henry, Hikvision, ZKTeco ou leitores USB/ESP32 customizados). Qualquer equipamento 125 kHz é traduzido para um contrato canônico (`CanonicalReadEvent`).
4. **Resiliência Offline & Consistência Eventual Determinística:**
   - Quedas de internet na portaria não interrompem a passagem dos alunos. Quando o leitor ou gateway local reconecta e descarrega o buffer offline (potencialmente fora de ordem em relação a leituras mais novas já recebidas), o motor preserva o timestamp real (`occurred_at`), garante **idempotência estrita** e executa **recálculo cronológico determinístico** da linha do tempo do aluno no dia.

---

## 2. Topologia dos Componentes (Portaria + 14 Salas + SIGA Activesoft)

```mermaid
flowchart LR
    subgraph Edge["Escola CES Sarom (Edge / LAN)"]
        HIK["Terminal Portaria\nHikvision DS-K1T804BEF\n(125 kHz • Buffer 100k)"]
        USB["14 Salas de Aula\nLeitores USB HID 125 kHz +\nkiosk-sala (.offline_buffer)"]
    end

    subgraph Cloud["Nuvem Ubuntu 24.04 (Docker Compose + Caddy HTTPS)"]
        GW["portaria-gateway\n(ISUP 5.0 / ISAPI Digest\nDesacoplado de SDK)"]
        FE["Frontend Admin\n(React + TS + Tailwind + Nginx)"]
        API["FastAPI Backend\n(Portaria + Motor 14 Salas)"]
        PG[("PostgreSQL 16\nAcesso, Salas, Grade & Logs")]
        RD[("Redis 7\nBroker & Locks")]
        CW["Celery Worker\n(SIGA Sync httpx & Webhooks)"]
        CB["Celery Beat\n(Reconciliação SIGA & Health)"]
    end

    subgraph Ext["Integrações Externas"]
        SIGA["SIGA Activesoft\nvps12.activesoft.com.br/1435\n(Credencial Coordenação)"]
        WH["Webhook Opcional\nResponsáveis"]
    end

    HIK -- "HTTP Listening / ISUP / ISAPI Pull" --> GW
    GW -- "POST /api/v1/ingest/events\n(X-Device-Token)" --> API
    USB -- "POST /api/v1/salas/leitura\n(X-Device-Token + Lote Offline)" --> API
    FE -- "REST JWT (/api/v1)" --> API
    API <--> PG
    API --> RD
    RD <--> CW
    CB --> RD
    CW <--> PG
    CW -- "httpx Sessão/CSRF + Backoff\n(Idempotency-Key)" --> SIGA
    CW -- "POST HMAC (se ativo)" --> WH
```

---

## 3. Estratégia Algorítmica de Inferência Entrada/Saída (Sem Botão Físico)

### 3.1 Por que Máquina de Estados Diária com Debounce + Recálculo Cronológico?

Em uma portaria escolar sem catraca bidirecional física nem teclado seletor, avaliamos três abordagens clássicas:
1. **Janelas fixas de horário (ex.: antes das 10h = Entrada, após 11h = Saída):** Frágil no mundo real. Falha com alunos que chegam atrasados, saem mais cedo por consulta médica, têm contraturno/atividades extras da cooperativa ou turnos mistos (manhã/tarde).
2. **Alternância global infinita (toggle perpétuo entre dias):** Perigosa. Se um aluno esquecer de passar o cartão na saída na terça-feira, na quarta-feira de manhã sua chegada seria registrada erroneamente como **Saída**, invertendo todo o resto da semana.
3. **Máquina de Estados Particionada por Dia Escolar + Janela Anti-Passback/Debounce + Replay Cronológico Determinístico (ESCOLHIDA):**
   - Cada dia letivo (no fuso `America/Sao_Paulo`, ex.: `00:00:00` a `23:59:59` local) inicia o estado de presença do aluno como `OUTSIDE` (fora da escola).
   - Assim, um esquecimento de leitura na saída do dia anterior **jamais contamina o dia seguinte** (e ainda pode ser sinalizado nos relatórios como *"Entrada sem saída registrada no dia anterior"*).
   - Permite múltiplos ciclos legítimos no mesmo dia (ex.: entrada manhã -> saída almoço -> entrada contraturno -> saída tarde).

### 3.2 Regras Formais da Função de Transição $f(E_{\text{dia}})$

Dado o conjunto ordenado cronologicamente de leituras brutas de um aluno em um determinado dia escolar $D$ (no fuso configurável `SCHOOL_TIMEZONE`):

$$E_D = \langle e_1, e_2, \dots, e_n \rangle \quad \text{ordenado por } (\text{occurred\_at ASC}, \text{ingested\_at ASC}, \text{id ASC})$$

Mantemos durante a avaliação da sequência:
- `current_state` $\in \{\text{OUTSIDE}, \text{INSIDE}\}$, inicializado em $\text{OUTSIDE}$;
- `last_effective_time`: timestamp da última leitura **válida** (`ENTRY` ou `EXIT`), inicializado em `None`.

Para cada evento $e_i$ na ordem cronológica:
1. **Validação Cadastral:**
   - Se o cartão não estiver vinculado a nenhum aluno $\rightarrow$ `UNKNOWN_CARD` (registrado na tabela de leituras desconhecidas para auditoria e captura rápida em 1 clique no painel).
   - Se o aluno estiver inativo (`is_active = False`) $\rightarrow$ `IGNORED_INACTIVE` (auditado, não altera presença).
2. **Filtro Anti-Ruído / Debounce (`ACCESS_DEBOUNCE_SECONDS`, padrão `45s`):**
   - Leitores RFID 125 kHz frequentemente disparam 2 a 5 leituras seguidas enquanto a criança segura ou encosta o crachá próximo à antena, ou quando encosta duas vezes para "ter certeza que apitou".
   - Se `last_effective_time` existe e $(e_i.\text{occurred\_at} - \text{last\_effective\_time}) \le \Delta_{\text{debounce}}$, então $e_i$ é classificado como **`DUPLICATE`** (ruído/repetição), mantendo `current_state` e `last_effective_time` inalterados.
3. **Alternância de Estado dentro do Dia Escolar com Bloqueio Anti-Engano (`ENTRY_EXIT_LOCK_MINUTES`, padrão `20 min`):**
   - Se `current_state == OUTSIDE` $\rightarrow$ $e_i$ é classificado como **`ENTRY`**, `current_state` passa a `INSIDE`, `last_entry_time = e_i.occurred_at` e `last_effective_time = e_i.occurred_at`.
   - Se `current_state == INSIDE`:
     - Se $(e_i.\text{occurred\_at} - \text{last\_entry\_time}) \le \Delta_{\text{early\_lock}}$ (ex.: o aluno entrou às 07:00 e encostou o cartão por engano às 07:05), o evento é bloqueado automaticamente como **`BLOCKED_EARLY_EXIT`**, preservando `current_state = INSIDE` (se for uma retirada real de emergência pelo responsável, o porteiro confirma em 1 clique no botão *"Confirmar Saída Real"*).
     - Caso contrário, $e_i$ é classificado como **`EXIT`**, `current_state` passa a `OUTSIDE` e `last_effective_time = e_i.occurred_at`.
4. **Sinalização de Permanência Curta (`rapid_turnaround`):**
   - Se uma `EXIT` ocorrer após a janela de bloqueio, mas antes de `MIN_DWELL_WARNING_MINUTES` (padrão `30 min`), o evento recebe `rapid_turnaround = true` para transparência visual.
5. **Desfazer Engano em 1 Clique (`IGNORED_BY_OPERATOR`) e Acesso Nominal Sem Cartão:**
   - Caso um aluno passe o cartão por brincadeira/engano fora da janela de 20 minutos (ex.: no recreio às 09:30), o porteiro clica em **"Ignorar engano"** na linha do Dashboard (`is_ignored = True`), o que marca o registro como `IGNORED_BY_OPERATOR` e **recalcula imediatamente todas as leituras seguintes daquele dia**.
   - Quando um aluno esquece o cartão RFID em casa (ou é um aluno recém-matriculado ainda sem crachá), a barra **"Acesso Nominal Rápido (Sem Cartão)"** permite localizá-lo pelo nome/matrícula (ou cadastrá-lo na hora) e registrar Entrada/Saída auditada com observação e contagem de esquecimentos nos últimos 30 dias.

---

## 4. Tratamento de Quedas de Rede, Eventos Offline e Fora de Ordem

Este é o caso de borda mais crítico em controle de acesso em nuvem:

### Cenário Real de Falha e Recuperação
1. **07:10** — Aluno Lucas passa o cartão na entrada, mas a internet da escola caiu às 07:05. O leitor guarda `{event_id: "evt-100", uid: "0005432198", occurred_at: "07:10:00-03:00"}` na memória flash local.
2. **11:45** — A internet já voltou às 08:00, porém o lote offline do leitor só é sincronizado a cada ciclo ou o leitor secundário envia primeiro a leitura ao vivo das **11:45**:
   - Às 11:45 chega ao vivo `{event_id: "evt-250", uid: "0005432198", occurred_at: "11:45:00-03:00"}`. Como é a única leitura conhecida até então no servidor, ela é provisoriamente classificada como `ENTRY`.
3. **11:47** — O worker de sincronização (ou o buffer offline do leitor) entrega o lote atrasado contendo `{event_id: "evt-100", occurred_at: "07:10:00-03:00"}`.

### Como o Motor Resolve com Precisão
1. **Normalização de UID EM4100:**
   - Leitores 125 kHz variam a entrega do UID (hexadecimal com `:` ou `-`, letras minúsculas, decimal Wiegand/ABA de 10 dígitos com zeros à esquerda omitidos, etc.).
   - O `normalize_card_uid()` converte de forma determinística qualquer representação válida de EM4100 para um formato canônico hexadecimal uppercase sem separadores (ex.: `10 dígitos decimais 0005432198` $\rightarrow$ `HEX 4 bytes / 8 chars` ou `HEX 10 chars` padronizado), garantindo que o cartão cadastrado bata com qualquer leitor.
2. **Idempotência Transacional:**
   - Cada evento possui chave única composta `UNIQUE (device_id, external_event_id)`. Se o leitor não fornecer um ID nativo, geramos um hash determinístico `sha256(device_id + normalized_uid + occurred_at_iso)`.
   - Reenvios do mesmo pacote offline (por timeout HTTP ou retry do dispositivo) retornam `status="already_processed"` sem duplicar linhas nem disparar novas notificações.
3. **Detecção de Evento Fora de Ordem & Recálculo Cronológico (`recalculate_student_day`):**
   - Sempre que um evento novo de um aluno é inserido com `occurred_at <= max(occurred_at)` já existente naquele dia escolar (ou quando vários eventos chegam em batch), o serviço adquire lock transacional por aluno (`SELECT ... FOR UPDATE` no registro do aluno), carrega todos os eventos do dia ordenados por `occurred_at ASC`, reexecuta a função pura `evaluate_daily_timeline()` e atualiza apenas os registros cujo `event_type` mudou!
   - No exemplo acima:
     - `07:10` passa a ser **`ENTRY`**;
     - `11:45` é automaticamente reclassificado de `ENTRY` para **`EXIT`** (`recalculated = True`);
     - O estado atual do aluno Lucas no dashboard reflete imediatamente **`OUTSIDE` (Saiu às 11:45)**!
4. **Política Segura de Notificações em Eventos Retroativos:**
   - Para evitar sustos nos pais (receber às 11:47 uma mensagem dizendo *"Seu filho acabou de entrar"* sem contexto, ou receber duas mensagens conflitantes), notificações de eventos offline atrasados além de um limiar (ex.: `> 10 min` de defasagem entre `ingested_at` e `occurred_at`) incluem explicitamente o horário original real (`occurred_at`) com flag `is_offline_sync = true`, e reclassificações internas silenciosas não reenviam spam duplicado.

---

## 5. Camada Agnóstica de Dispositivos (Adapter Pattern)

Para permitir que a escola compre qualquer leitor RFID 125 kHz (ou troque de marca no futuro sem tocar nas tabelas ou regras de acesso), estruturamos:

```text
backend/app/
├── adapters/
│   ├── base.py               # Protocolo BaseDeviceAdapter + CanonicalReadEvent
│   ├── generic_webhook.py    # JSON padrão REST ( Push / Batch / Simulador / ESP32 / Raspberry )
│   ├── controlid_adapter.py  # Tradutor compatível com payloads estilo Control iD / Push
│   ├── intelbras_adapter.py  # Tradutor compatível com eventos estilo Intelbras / ISAPI / CGI
│   └── registry.py           # Fábrica de adaptadores por device.adapter_type
└── services/
    └── device_client.py      # Cliente HTTPX assíncrono para Pull Sync, Healthcheck e Ping do leitor
```

### Contrato Canônico Interno (`CanonicalReadEvent`)
Independentemente do formato bruto enviado pelo equipamento, todo adaptador produz uma lista de:
- `external_event_id: str`
- `device_id: str`
- `raw_card_uid: str`
- `normalized_card_uid: str`
- `occurred_at: datetime` (sempre timezone-aware em UTC no banco, convertido para `America/Sao_Paulo` na regra de dia escolar e exibição)
- `raw_payload: dict` (preservado em `JSONB` para auditoria e debug de integração quando o hardware físico chegar)

### Fluxos Suportados
1. **Modo Push (Tempo Real + Lote Pós-Queda):** O dispositivo (ou middleware local) faz `POST /api/v1/ingest/events` ou `POST /api/v1/ingest/adapter/{adapter_name}` autenticado via cabeçalho `X-Device-Token`.
2. **Modo Pull (Recuperação Ativa via Celery / Botão Manual):** Quando o dispositivo possui endpoint local/VPN configurado (`device.endpoint_url`), o `DeviceClient` (`services/device_client.py`) busca os registros desde `last_synced_at` e os injeta no mesmo pipeline idempotente.

---

## 6. Modelo de Dados (PostgreSQL 16)

- **`users`**: Administradores e operadores da portaria (autenticação JWT + bcrypt).
- **`devices`**: Leitores cadastrados (`device_code`, `name`, `location`, `adapter_type`, `api_token_hash`, `endpoint_url`, `last_seen_at`, `last_synced_at`, `is_active`).
- **`students`**: Cadastro de alunos (`full_name`, `enrollment_code` único, `grade_class` turma, `card_uid` único normalizado e anulável, `is_active`, `notify_guardians`, `notes`).
- **`guardians`**: Responsáveis vinculados ao aluno (`student_id`, `full_name`, `relationship`, `phone`, `email`, `receive_notifications`).
- **`access_events`**: Registro imutável do fato ocorrido + classificação calculada (`id`, `device_id`, `external_event_id`, `student_id`, `card_uid`, `occurred_at`, `ingested_at`, `school_date`, `event_type` [`ENTRY`, `EXIT`, `DUPLICATE`, `UNKNOWN_CARD`, `IGNORED_INACTIVE`], `forced_direction`, `is_offline_sync`, `recalculated`, `rapid_turnaround`, `raw_payload`).
- **`unknown_card_reads`**: Últimas leituras de cartões não vinculados para auditoria e **captura rápida em 1 clique** na tela de cadastro do aluno (basta encostar o cartão novo no leitor da portaria e clicar em *"Usar último cartão lido"* no navegador).
- **`notification_logs`**: Fila auditável de envios ao webhook externo (`access_event_id`, `guardian_id`, `status`, `attempts`, `response_code`, `error_message`).
- **`system_settings`**: Configurações globais persistidas no banco (ativação global do webhook de notificações, URL, segredo HMAC, debounce customizável).
- **`salas`**: Catálogo das 14 salas físicas (`sala-01` .. `sala-14`), turma padrão, rótulo do leitor USB HID 125 kHz e timestamp da última leitura (`last_read_at`).
- **`grades_horarias`**: Grade horária semanal por sala (`sala_id`, `turma`, `disciplina`, `professor_nome`, `dia_semana`, `hora_inicio`, `hora_fim`, `tolerancia_antes_min`, `tolerancia_atraso_min`, `siga_diario_id`, `siga_turma_id`).
- **`presencas_aula`**: Presença passiva auditável por aula (`PRESENT`, `LATE`, `UNSCHEDULED_SLOT`, `CLASS_MISMATCH`, `UNKNOWN_CARD`, `IGNORED_INACTIVE`), usando o mesmo cartão EM4100 normalizado da portaria e dupla idempotência: `(device_id, external_event_id)` para retries de rede do `kiosk-sala` e `(student_id, grade_horaria_id, school_date)` para múltiplos toques na mesma aula. Inclui cruzamento em tempo real **Portaria × Salas** (alertando alunos com `ENTRY` ativa na portaria sem presença em sala).
- **`sync_siga_logs`**: Fila transacional e painel de auditoria de sincronização com o **SIGA Activesoft** (`vps12.activesoft.com.br/1435`) via `Celery + httpx` (`idempotency_key` única `siga:{data}:g{grade_id}:s{student_id}`, status `PENDING`, `RETRYING`, `SUCCESS`, `FAILED`, `DRY_RUN`, código HTTP, tentativas com backoff exponencial e resumo de payload/resposta).

---

## 7. Microserviço `portaria-gateway/` e Agente `kiosk-sala/`

1. **`portaria-gateway/` (Isolamento do Terminal Hikvision DS-K1T804BEF):**
   - Mantém o `backend/` FastAPI 100% livre de SDK C++ proprietário.
   - Recebe pushes HTTP Listening (`multipart/form-data` com `event_log`, JSON `AccessControllerEvent` ou XML `EventNotificationAlert`), suporta listener TCP opcional para quadros `ISUP/EHome 5.0` e poller `ISAPI` paginado (`DigestAuth` em `/ISAPI/AccessControl/AcsEvent?format=json`) para drenar o buffer interno de ~100.000 eventos offline do terminal.
   - Filtra eventos `major=5` de cartão válido (`subEventType` `{1, 38, 39, 75}`), gera ID idempotente `hik-{deviceSN}-{serialNo}`, mantém buffer local de contingência em disco e entrega via `POST /api/v1/ingest/events`.
2. **`kiosk-sala/` (Agente Resiliente para os 14 Leitores USB HID 125 kHz):**
   - Roda em segundo plano nos 14 PCs das salas de aula (`listen-evdev` exclusivo no Linux ou `listen-stdin` / Task Scheduler no Windows) sem exigir login de professor.
   - Persiste leituras em `.offline_buffer_<sala_id>.json` com escrita atômica quando a internet oscila e sincroniza em lote em background para `POST /api/v1/salas/leitura`.

---

## 8. Segurança, Observabilidade e Operação Diária

- **Segurança:**
  - Painel administrativo protegido por `Bearer JWT` (OAuth2 Password Flow, senhas com hash `bcrypt`).
  - Endpoints de ingestão de hardware isolados com autenticação por token de dispositivo (`X-Device-Token` validado por hash SHA-256 em tempo constante `hmac.compare_digest`).
  - CORS restrito e validação rigorosa com Pydantic v2.
- **Identidade Visual & UX Diária (CES / Sarom):**
  - Inspirada na marca da **Cooperativa Educacional Sarom (CES)**: verde cooperativo (`#1B6B3A`), amarelo/âmbar solar (`#F5A623` / `#F59E0B`) e superfícies claras de alto contraste, projetadas para leitura rápida pelo porteiro e pela secretaria em monitores desktop ou tablets.
