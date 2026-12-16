# Guia de Hospedagem e Domínio — Hetzner Cloud (Produção CES Sarom)

Este documento guarda todas as decisões e o roteiro pronto para quando o servidor em nuvem for contratado e o leitor RFID físico chegar na escola.

---

## 1. Escolha do Domínio (2 Opções)

### Opção A — Subdomínio Oficial da Escola (Recomendado • Custo R$ 0)
Aproveita o domínio já existente **`cooperativaeducacionalsarom.com`** sem afetar o site institucional nem os e-mails atuais da escola:
- Sugestões:
  - **`portaria.cooperativaeducacionalsarom.com`** *(principal recomendado)*
  - `acesso.cooperativaeducacionalsarom.com`
- **O que fazer:** no painel DNS atual da escola, criar **1 registro tipo `A`** com nome `portaria` apontando para o **IPv4 da VPS Hetzner** (TTL `300`).

### Opção B — Domínio Próprio `.com.br` Independente (Registro.br • R$ 40/ano)
Ideal caso você queira autonomia 100% imediata para gerenciar o DNS sem depender de agência terceirizada:
- Sugestões para registrar direto em [registro.br](https://registro.br):
  - **`portariasarom.com.br`** ou **`portariaces.com.br`**
- **O que fazer:** no DNS do Registro.br, criar um registro `A` na raiz (`@`) apontando para o **IPv4 da VPS Hetzner**.

---

## 2. Especificação Recomendada na Hetzner Cloud

Ao clicar em **Add Server** no [Hetzner Cloud Console](https://console.hetzner.cloud/):
- **Location (Região):** **`Ashburn, VA (US-East)`** *(menor latência para Minas Gerais/Brasil: ~110–125ms via cabos submarinos da Costa Leste)*.
- **Image:** **`Ubuntu 24.04`**.
- **Type:** Shared vCPU (x86) → **`CPX21`** (3 vCPU, **4 GB RAM**, 80 GB NVMe — ~€ 7,50 a € 8,50/mês).
- **Networking:** `Public IPv4` + `Public IPv6`.
- **SSH Key:** adicionar sua chave pública SSH (`~/.ssh/id_ed25519.pub`).
- **Backups:** habilitar a opção **Backups** (+20%) para snapshots diários automáticos de disco.
- **Hetzner Cloud Firewall:** liberar entrada (**Inbound**) apenas para:
  - `TCP 22` (SSH)
  - `TCP 80` (HTTP Let's Encrypt)
  - `TCP 443` e `UDP 443` (HTTPS)
  *(Portas `5432`, `6379` e `8000` permanecem 100% fechadas para a internet; o `docker-compose.prod.yml` já faz bind somente em `127.0.0.1:3000`).*
- **LGPD / DPA:** no menu *Account → Data Privacy* da Hetzner, assinar digitalmente em 1 clique o *Data Processing Agreement (DPA)*.

---

## 3. Subida Automatizada em 1 Comando

Após criar a VPS na Hetzner e apontar o DNS do domínio escolhido para o IPv4 do servidor:

```bash
ssh root@IP_DA_VPS_HETZNER

git clone https://github.com/Joao-santos-oliveira/sistema-portaria-escola.git /opt/sistema-portaria-escola
cd /opt/sistema-portaria-escola

chmod +x deploy/setup_hetzner.sh
./deploy/setup_hetzner.sh portaria.cooperativaeducacionalsarom.com
```

O script `deploy/setup_hetzner.sh` executa sozinho:
1. Configuração do fuso horário `America/Sao_Paulo` e Firewall UFW;
2. Instalação do Docker Engine + Docker Compose + Caddy Server;
3. Geração automática do arquivo `.env` de produção (`APP_ENV=production`, sem alunos fictícios de demonstração) com senhas aleatórias criptograficamente fortes (`openssl rand`), imprimindo a senha inicial do administrador e o `X-Device-Token` na tela;
4. Build e subida de todos os serviços via `docker-compose.prod.yml`;
5. Emissão automática do certificado SSL/HTTPS Let's Encrypt no Caddy;
6. Agendamento de backup diário compactado do PostgreSQL às `02:00` da manhã (`/var/backups/portaria-sarom/`, retenção de 30 dias) via `deploy/backup_db.sh`.

---

## 4. Como Atualizar o Sistema em Produção no Futuro

```bash
cd /opt/sistema-portaria-escola
git pull
docker compose -f docker-compose.prod.yml up -d --build
```

---

## 5. Endereço de Integração para o Leitor RFID Físico (125 kHz EM4100)

Com o HTTPS ativo, configure o terminal RFID (ou script ponte USB na portaria) para enviar leituras via `POST` para:
- **Endpoint Universal:** `https://<SEU-DOMINIO>/api/v1/ingest/events`
- **Endpoint por Fabricante (`controlid_push`, `intelbras_push`):** `https://<SEU-DOMINIO>/api/v1/ingest/adapter/<adaptador>`
- **Cabeçalhos HTTP:**
  - `X-Device-Token: <TOKEN_GERADO_NO_PAINEL_OU_ENV>`
  - `X-Device-Code: portaria-principal-01`
