#!/bin/bash
# run as root on the droplet from inside the trader folder
set -e
mkdir -p /opt/trader && cp -r . /opt/trader/ && cd /opt/trader
apt-get install -y python3-venv >/dev/null
python3 -m venv venv && venv/bin/pip install -q -r requirements.txt
[ -f .env ] || cp .env.example .env
cp deploy/trader.service /etc/systemd/system/trader.service
systemctl daemon-reload && systemctl enable trader && systemctl restart trader
command -v ufw >/dev/null && ufw allow 8090/tcp || true
echo "Edit /opt/trader/.env then: systemctl restart trader"
