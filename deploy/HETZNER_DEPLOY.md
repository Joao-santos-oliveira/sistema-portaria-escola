# Guia de Hospedagem e Domínio — VPS Ubuntu 24.04 (Hostinger KVM 2 / Hetzner Cloud)

Este documento reúne o roteiro unificado de produção da **Cooperativa Educacional Sarom (CES Sarom)** para hospedagem em nuvem e integração dos hardwares adquiridos:
1. **Portaria Principal:** Terminal **Hikvision DS-K1T804BEF** (RFID 125 kHz EM card, buffer offline de ~100.000 eventos) via `portaria-gateway/`;
2. **14 Salas de Aula:** **14 leitores USB de mesa RFID 125 kHz (EM4001/EM4100/TK4100)** em modo teclado USB HID via agente `kiosk-sala/`;
3. **Diário Acadêmico:** Sincronização assíncrona `Celery + httpx` com o portal **SIGA Activesoft** (`https://vps12.activesoft.com.br/1435`).

---

## 1. Escolha do Domínio (2 Opções)

### Opção A — Subdomínio Oficial da Escola (Recomendado • Custo R$ 0)
Aproveita o domínio já existente **`cooperativaeducacionalsarom.com`** sem afetar o site institucional nem os e-mails atuais da escola:
- Sugestões:
  - **`portaria.cooperativaeducacionalsarom.com`** *(principal recomendado)*
  - `acesso.cooperativaeducacionalsarom.com`
- **O que fazer:** no painel DNS atual da escola, criar **1 registro tipo `A`** com nome `portaria` apontando para o **IPv4 da VPS** (TTL `300`).

### Opção B — Domínio Próprio `.com.br` Independente (Registro.br • R$ 40/ano)
Ideal para autonomia imediata no DNS via [registro.br](https://registro.br):
- Sugestões: **`portariasarom.com.br`** ou **`portariaces.com.br`**.
- **O que fazer:** no DNS do Registro.br, criar um registro `A` na raiz (`@`) apontando para o **IPv4 da VPS**.

---

## 2. Especificação Recomendada da VPS (Ubuntu 24.04 LTS)

O script `deploy/setup_hetzner.sh` e o `docker-compose.prod.yml` funcionam de maneira idêntica em qualquer VPS **Ubuntu 24.04 LTS**:

### Opção 1 — Hostinger VPS **KVM 2** (Datacenter São Paulo / Brasil)
- **Latência para Minas Gerais:** ~15–25 ms.
- **Recursos:** 2 vCPU, **8 GB RAM**, 100 GB NVMe, Ubuntu 24.04 LTS.
- **Firewall:** liberar entrada apenas para `TCP 22` (SSH), `TCP 80` (HTTP Let's Encrypt) e `TCP/UDP 443` (HTTPS) — mais `TCP <PORTA_ISUP>` se usar listener TCP direto para EHome/ISUP 5.0 além do HTTPS.

### Opção 2 — Hetzner Cloud **CPX21** (`Ashburn, VA - US-East`)
- **Latência para Minas Gerais:** ~110–125 ms.
- **Recursos:** 3 vCPU, **4 GB RAM**, 80 GB NVMe, Ubuntu 24.04 LTS (~€ 7,50–8,50/mês) + opção **Backups** (+20%) e assinatura em 1 clique do **DPA/LGPD** no painel *Account → Data Privacy*.

*(Em ambas as opções, as portas internas `5432`, `6379`, `8000` e `8090` permanecem 100% fechadas para a internet; apenas o Nginx do `frontend` escuta localmente em `127.0.0.1:3000` atrás do Caddy HTTPS).*

---

## 3. Subida Automatizada em 1 Comando

Após criar a VPS Ubuntu 24.04 e apontar o registro DNS `A` do domínio escolhido para o IPv4 do servidor:

```bash
ssh root@IP_DA_VPS

git clone https://github.com/Joao-santos-oliveira/sistema-portaria-escola.git /opt/sistema-portaria-escola
cd /opt/sistema-portaria-escola

chmod +x deploy/setup_hetzner.sh
./deploy/setup_hetzner.sh portaria.cooperativaeducacionalsarom.com
```

O script `deploy/setup_hetzner.sh` executa automaticamente:
1. Fuso horário `America/Sao_Paulo` e Firewall UFW (`22`, `80`, `443`);
2. Instalação do Docker Engine + Compose + Caddy Server;
3. Geração automática do `.env` de produção (`APP_ENV=production`) com segredos criptográficos fortes (`openssl rand`), imprimindo a senha inicial do administrador, o `X-Device-Token` da **Portaria** e o `X-Device-Token` das **14 Salas USB**;
4. Build e subida de todos os containers (`postgres`, `redis`, `backend`, `celery_worker`, `celery_beat`, `portaria_gateway` e `frontend`);
5. Emissão automática do certificado SSL/HTTPS Let's Encrypt no Caddy;
6. Agendamento de backup diário compactado do PostgreSQL às `02:00` (`/var/backups/portaria-sarom/`, retenção de 30 dias) via `deploy/backup_db.sh`.

---

## 4. Integração dos Equipamentos Físicos Adquiridos

### 4.1 Terminal da Portaria (`Hikvision DS-K1T804BEF`)
O microserviço isolado `portaria_gateway` fica publicado sob a rota `/hikvision/` do mesmo domínio HTTPS:
- **Modo Push (HTTP Listening / Alarm Host no menu web do DS-K1T804BEF):**
  - *Protocol:* `HTTP` / `HTTPS`
  - *URL:* `/hikvision/events` (destino completo `https://<SEU-DOMINIO>/hikvision/events`)
  - Aceita nativamente `multipart/form-data` (`event_log`), `application/json` (`AccessControllerEvent`) e `XML`/frames `ISUP 5.0`, filtrando heartbeats de porta e repassando apenas leituras de cartão RFID 125 kHz com `X-Device-Token` e ID determinístico `hik-<serial>-<serialNo>`.
- **Modo Pull LAN/VPN (Drenagem ativa do buffer offline de ~100.000 eventos via ISAPI):**
  - Caso o `portaria-gateway` rode em um mini-PC/servidor local na LAN da escola (ou a VPS tenha túnel WireGuard/Tailscale até a portaria), basta definir `HIKVISION_ISAPI_ENABLED=true`, `HIKVISION_ISAPI_HOST=http://192.168.1.64` e `HIKVISION_ISAPI_PASSWORD=...` no `.env`.

### 4.2 14 Salas de Aula (Leitores USB HID 125 kHz + `kiosk-sala/`)
Em cada um dos 14 PCs das salas de aula:
1. No painel web (**aba `14 Salas & SIGA`**), clique em **"Inicializar 14 Salas Padrão"** e cadastre a Grade Horária das turmas.
2. Copie a pasta `kiosk-sala/` para o PC da sala (Windows ou Linux), configure `SALA_ID=sala-01` (até `sala-14`), `API_BASE_URL=https://<SEU-DOMINIO>` e `DEVICE_TOKEN=<DEFAULT_CLASSROOM_DEVICE_TOKEN>`.
3. Instale em segundo plano com `kiosk-sala/install_windows_task.ps1` (Windows Task Scheduler) ou `kiosk-sala/kiosk-sala.service` (`systemd` no Linux com captura exclusiva `/dev/input/by-id/...` via `evdev`, sem interferir na digitação do professor).
4. Se a internet da escola cair, o `kiosk-sala` salva cada cartão lido em `.offline_buffer_sala-XX.json` com o timestamp original e descarrega automaticamente em segundo plano assim que a conexão retorna.

### 4.3 Sincronização SIGA Activesoft (`vps12.activesoft.com.br/1435`)
1. Enquanto estiver validando os horários e diários, mantenha `SIGA_DRY_RUN=true` no `.env` (todas as presenças geram payload auditável na sub-aba **Fila SIGA** sem alterar o diário externo).
2. Para ativar o lançamento real com a conta de coordenação, preencha no `.env`:
   ```env
   SIGA_ENABLED=true
   SIGA_DRY_RUN=false
   SIGA_BASE_URL=https://vps12.activesoft.com.br/1435
   SIGA_COORD_USERNAME=usuario_coordenacao
   SIGA_COORD_PASSWORD=senha_coordenacao
   SIGA_LOGIN_PATH=/login/
   SIGA_ATTENDANCE_PATH=/api/diario/frequencia/lancar/
   ```
   e reinicie o worker (`docker compose -f docker-compose.prod.yml up -d celery_worker celery_beat backend`).
