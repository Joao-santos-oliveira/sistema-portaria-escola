#!/usr/bin/env bash
# Instalador do agente RFID 125 kHz da sala de aula (Linux) — CES Sarom
# Uso: sudo bash install_linux.sh
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
DIR=/opt/ces-kiosk-sala
DEFAULT_API="__DEFAULT_API_URL__"

[ "$(id -u)" -eq 0 ] || { echo "Execute com sudo."; exit 1; }
command -v python3 >/dev/null || { echo "Instale python3 (sudo apt install python3)."; exit 1; }

echo "=== Instalação do leitor RFID da sala — CES Sarom ==="
while true; do
  read -rp "Número da sala (1 a 14): " NUM
  [[ "$NUM" =~ ^[0-9]{1,2}$ ]] && [ "$NUM" -ge 1 ] && [ "$NUM" -le 14 ] && break
done
SALA_ID=$(printf "sala-%02d" "$NUM")
read -rp "X-Device-Token das salas: " TOKEN
read -rp "Endereço do sistema [Enter = $DEFAULT_API]: " API
API=${API:-$DEFAULT_API}

echo "Leitores USB detectados (teclado HID):"
mapfile -t DEVS < <(ls /dev/input/by-id/*-event-kbd 2>/dev/null || true)
if [ "${#DEVS[@]}" -eq 0 ]; then echo "Nenhum leitor encontrado em /dev/input/by-id. Conecte o leitor e rode de novo."; exit 1; fi
for i in "${!DEVS[@]}"; do echo "  [$i] ${DEVS[$i]}"; done
read -rp "Escolha o leitor RFID [0]: " IDX
DEV=${DEVS[${IDX:-0}]}

mkdir -p "$DIR"
install -m 0755 "$HERE/kiosk_agent.py" "$DIR/kiosk_agent.py"
cat > "$DIR/.env" <<EOF
SALA_ID=$SALA_ID
PORTARIA_API_URL=$API
CLASSROOM_DEVICE_TOKEN=$TOKEN
CLASSROOM_DEVICE_CODE=salas-usb-hid-hub
USB_HID_EVDEV_PATH=$DEV
EOF
chmod 600 "$DIR/.env"
install -m 0644 "$HERE/kiosk-sala.service" /etc/systemd/system/ces-kiosk-sala.service
systemctl daemon-reload
systemctl enable --now ces-kiosk-sala.service

if python3 -c "import urllib.request,sys; urllib.request.urlopen(sys.argv[1]+'/api/v1/health', timeout=10)" "$API" 2>/dev/null; then
  echo "Conexão com $API OK."
else
  echo "Sem conexão agora — leituras ficarão no buffer offline até a rede voltar."
fi
echo "Instalado: $SALA_ID. TESTE: aproxime um cartão e veja 'journalctl -u ces-kiosk-sala -f'."
