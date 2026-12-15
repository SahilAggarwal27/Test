#!/bin/bash
# Installs / updates the trader on the droplet. Run from the trader folder:  bash deploy/install.sh
set -e
SRC="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p /opt/trader
cp -r "$SRC"/app "$SRC"/main.py "$SRC"/requirements.txt "$SRC"/deploy /opt/trader/
[ -f /opt/trader/config.yaml ] || cp "$SRC"/config.yaml /opt/trader/      # keep your edited config on updates
cd /opt/trader
apt-get update -qq && apt-get install -y -qq python3-venv curl gnupg >/dev/null
if ! command -v caddy >/dev/null; then
  apt-get install -y -qq caddy >/dev/null 2>&1 || {
    curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/gpg.key | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
    curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt > /etc/apt/sources.list.d/caddy-stable.list
    apt-get update -qq && apt-get install -y -qq caddy >/dev/null; }
fi
[ -d venv ] || python3 -m venv venv
venv/bin/pip install -q -r requirements.txt

# ---- .env (asked once) ----
if [ ! -f .env ]; then
  read -p  "Kite API key [1uz5mc15kx7mnzy3]: " K; K=${K:-1uz5mc15kx7mnzy3}
  read -sp "Kite API secret (hidden): " S; echo
  read -sp "Choose dashboard password (hidden): " P; echo
  MT=$(python3 -c "import json;print(json.load(open('/root/kite/.maytapi.json')).get('token',''))" 2>/dev/null || true)
  [ -n "$MT" ] || { read -sp "Maytapi token (hidden): " MT; echo; }
  cat > .env <<ENV
KITE_API_KEY=$K
KITE_API_SECRET=$S
DASH_USER=drbrokers
DASH_PASS=$P
MAYTAPI_PRODUCT_ID=b9e20a6c-983b-4ef6-8093-265aa7f4f3de
MAYTAPI_PHONE_ID=53122
MAYTAPI_TOKEN=$MT
ENV
  chmod 600 .env
fi

# ---- HTTPS (Caddy auto certificate) ----
grep -q "168-144-122-216.sslip.io" /etc/caddy/Caddyfile 2>/dev/null || cat >> /etc/caddy/Caddyfile <<CAD

168-144-122-216.sslip.io {
    reverse_proxy 127.0.0.1:8090
}
CAD
systemctl reload caddy || systemctl restart caddy
command -v ufw >/dev/null && { ufw allow 80/tcp; ufw allow 443/tcp; } >/dev/null || true

cp deploy/trader.service /etc/systemd/system/trader.service
systemctl daemon-reload && systemctl enable -q trader && systemctl restart trader
sleep 3; systemctl is-active trader && echo "DONE -> open https://168-144-122-216.sslip.io  (user: drbrokers)"
