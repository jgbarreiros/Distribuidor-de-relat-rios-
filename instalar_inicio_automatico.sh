#!/usr/bin/env bash
# Faz o Notifica + Distribuidor subirem sozinhos toda vez que o servidor ligar ou reiniciar.
#   1) liga o Docker na inicialização do sistema
#   2) cria o serviço "csirt-notifica" (systemd), que roda "docker compose up -d" nesta pasta no boot
#
# Uso (uma vez só):   sudo bash instalar_inicio_automatico.sh
# Desfazer:           sudo systemctl disable --now csirt-notifica && sudo rm /etc/systemd/system/csirt-notifica.service
set -euo pipefail

if [ "$(id -u)" != "0" ]; then echo "Rode com sudo:  sudo bash $0"; exit 1; fi

PASTA="$(cd "$(dirname "$0")" && pwd)"
DOCKER="$(command -v docker || echo /usr/bin/docker)"
[ -f "$PASTA/docker-compose.yml" ] || { echo "docker-compose.yml não encontrado em $PASTA"; exit 1; }

echo "== Docker na inicialização"
systemctl enable docker.service containerd.service >/dev/null 2>&1 || systemctl enable docker.service
systemctl start docker.service
echo "  [OK] docker habilitado: $(systemctl is-enabled docker.service)"

echo "== Serviço csirt-notifica"
cat > /etc/systemd/system/csirt-notifica.service <<UNIT
[Unit]
Description=CSIRT - Notifica + Distribuidor (docker compose)
Requires=docker.service
After=docker.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
RemainAfterExit=yes
WorkingDirectory=$PASTA
# Sobe os 3 containers com as imagens já construídas (não refaz o build no boot)
ExecStart=$DOCKER compose up -d --remove-orphans
ExecStop=$DOCKER compose stop
TimeoutStartSec=300

[Install]
WantedBy=multi-user.target
UNIT

systemctl daemon-reload
systemctl enable csirt-notifica.service >/dev/null
systemctl start csirt-notifica.service
echo "  [OK] serviço habilitado: $(systemctl is-enabled csirt-notifica.service) / $(systemctl is-active csirt-notifica.service)"

echo
"$DOCKER" compose --project-directory "$PASTA" ps
echo
echo "Pronto. Para testar:  sudo reboot   e depois   sudo docker compose ps   (os 3 devem estar Up)."
