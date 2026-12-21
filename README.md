# Sistema Escolar de Acesso e Chamada Automatizada — CES (Cooperativa Educacional Sarom)

Sistema completo em nuvem de **Controle de Portaria + Chamada Passiva nas 14 Salas de Aula + Sincronização SIGA Activesoft**, utilizando um único cartão **RFID 125 kHz (EM4100 / TK4100)** por aluno, dimensionado para **200 a 300 alunos**, **100% adequado à LGPD** (zero biometria), **agnóstico de hardware** e **resiliente a quedas de internet**.

Documentação detalhada das decisões de engenharia, máquina de estados da portaria, resolução automática de grade horária nas 14 salas, gateway Hikvision e fila SIGA: **[ARCHITECTURE.md](./ARCHITECTURE.md)**.

---

## 1. Stack e Módulos do Monorepo
- **`backend/`:** Python 3.12, FastAPI, SQLAlchemy 2.0 (async), Alembic (`0001`–`0003`), Pydantic v2, HTTPX, ReportLab (PDF vetorial), OpenPyXL (Excel/BI).
- **Banco & Filas:** PostgreSQL 16, Redis 7, Celery (Worker + Beat, incluindo worker dedicado `siga_sync.py` com `httpx` e backoff exponencial para o portal **SIGA Activesoft** `vps12.activesoft.com.br/1435`).
- **`portaria-gateway/`:** Microserviço FastAPI/HTTPX desacoplado para o terminal **Hikvision DS-K1T804BEF** (suporta Push HTTP Listening `multipart/JSON/XML`, frames `ISUP/EHome 5.0` e Pull paginado `ISAPI DigestAuth` para buffer offline de até 100.000 eventos).
- **`kiosk-sala/`:** Agente resiliente em segundo plano para os **14 leitores USB HID 125 kHz** das salas de aula (`sala-01` a `sala-14`), com fila offline atômica em disco (`.offline_buffer_<sala_id>.json`) e reconexão automática sem exigir login de professor.
- **`frontend/`:** React 18, TypeScript, Vite, Tailwind CSS, Nginx (proxy reverso unificado para `/api/` e `/hikvision/`), abas de **Portaria**, **14 Salas & SIGA**, **Alunos & Cartões**, **Dashboards & BI**, **Auditoria & Excel** e **Ajustes**.
- **`simulator/`:** CLI em Python (`simulator/rfid_simulator.py`) para simulação da portaria e recuperação offline fora de ordem.

---

## 2. Como Rodar Localmente (Docker Compose)

```bash
# Subir PostgreSQL, Redis, FastAPI (com migrations automáticas), Celery Worker, Celery Beat e Frontend
docker compose up -d --build

# Verificar saúde dos containers
docker compose ps
```

### Acessos Locais
- **Painel Web da Portaria:** `http://localhost:3000`
  - **E-mail padrão:** `portaria@cooperativaeducacionalsarom.com`
  - **Senha padrão:** `Sarom@2026!`
- **Documentação Interativa da API (Swagger/OpenAPI):** `http://localhost:8000/docs`
- **Healthcheck Backend:** `http://localhost:8000/api/v1/health`

---

## 3. Como Usar o Simulador RFID 125 kHz (EM4100)

Com os containers rodando, você pode simular leituras em tempo real e quedas de rede:

```bash
# 1. Demonstração completa: queda de internet pela manhã + leitura ao vivo na saída antes do sync +
#    recuperação fora de ordem com recálculo cronológico + teste de idempotência + cartão novo desconhecido
python3 simulator/rfid_simulator.py outage-demo

# 2. Passar um cartão individual ao vivo (aceita decimal EM4100 ou hexadecimal)
python3 simulator/rfid_simulator.py tap --card 0005432103

# 3. Simular leitura durante queda de internet (grava em simulator/.offline_buffer.json)
python3 simulator/rfid_simulator.py tap --card 0005432104 --offline

# 4. Descarregar o buffer offline acumulado quando a rede voltar
python3 simulator/rfid_simulator.py flush

# 5. Fluxo contínuo de alunos passando pela portaria
python3 simulator/rfid_simulator.py stream --count 6 --interval 2

# 6. Simular leituras passivas dos leitores USB 125 kHz nas 14 salas de aula
python3 kiosk-sala/kiosk_agent.py tap --sala sala-08 --card 0005432101
python3 kiosk-sala/kiosk_agent.py simulate-14 --count 8
```

---

## 4. Como Rodar os Testes Automatizados (`pytest`)

```bash
# Via container do backend:
docker compose exec backend pytest -v
```

---

## 5. Checklist Para Quando o Equipamento Físico Chegar e a VPS For Provisionada

> **Guia Completo de Deploy Automatizado na Hetzner Cloud + Escolha de Domínio:** veja **[deploy/HETZNER_DEPLOY.md](./deploy/HETZNER_DEPLOY.md)** (inclui `docker-compose.prod.yml`, `deploy/Caddyfile`, `deploy/setup_hetzner.sh` e backup diário `deploy/backup_db.sh`).

1. **Provisionamento na Nuvem (VPS Hetzner Ubuntu 24.04 + Domínio HTTPS):**
   - Copiar `.env.example` para `.env`, gerar `SECRET_KEY` forte (`openssl rand -hex 32`), trocar senhas do PostgreSQL e do usuário administrador.
   - Colocar Caddy ou Traefik/Nginx com Let's Encrypt na frente da porta `80/443` encaminhando para o serviço `frontend` (que já faz proxy reverso de `/api/` para o `backend`).
2. **Integração do Leitor Físico RFID 125 kHz:**
   - No menu **Leitores & Avisos** do painel web, gere um token exclusivo (`X-Device-Token`) para o equipamento da portaria.
   - Se o leitor tiver modo **Webhook / Push HTTP nativo** (ex.: Control iD, Intelbras, ZKTeco, leitor IP): aponte a URL do equipamento para `https://portaria.seudominio.com.br/api/v1/ingest/adapter/<nome_do_adaptador>` (ou `/api/v1/ingest/events`). Caso o payload JSON do modelo adquirido tenha campos específicos novos, basta adicionar um arquivo tradutor de ~40 linhas em `backend/app/adapters/` herdando de `BaseDeviceAdapter`.
   - Se o leitor for **USB 125 kHz (emulador de teclado HID)** plugado no computador da portaria ou em um Raspberry Pi: um pequeno script local de ~30 linhas (baseado no próprio `simulator/rfid_simulator.py`) lê o `stdin` do leitor USB, grava em `.offline_buffer.json` se a internet cair e envia via `POST /api/v1/ingest/events`.
