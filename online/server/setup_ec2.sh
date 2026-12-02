#!/usr/bin/env bash
# PES - No Public (PRIVATE): Friend Match API + TURN/STUN tren VPS (Ubuntu 24.04).
# Tach rieng khoi moi dich vu PES khac tren may: user pesnp, /opt/pes-no-public, /etc/pes-no-public, unit pnp-*.
# Cong doi duoc: API_PORT=8443 TURN_PORT=3478 TURN_TLS_PORT=5349 RELAY_MIN=49160 RELAY_MAX=49259 sudo -E bash setup_ec2.sh <IP>
set -euo pipefail
HOST="${1:?usage: sudo bash setup_ec2.sh <YOUR_SERVER_IP>}"
API_PORT="${API_PORT:-8443}"; TURN_PORT="${TURN_PORT:-3478}"; TURN_TLS_PORT="${TURN_TLS_PORT:-5349}"
RELAY_MIN="${RELAY_MIN:-49160}"; RELAY_MAX="${RELAY_MAX:-49259}"
TURN_CLIENT_TLS_PORT="${TURN_CLIENT_TLS_PORT:-$TURN_PORT}"
[[ "$EUID" == 0 ]] || { echo 'Run with sudo.' >&2; exit 1; }
[[ "$HOST" =~ ^[a-zA-Z0-9.-]+$ ]] || { echo 'Invalid host.' >&2; exit 1; }
DIR=/opt/pes-no-public
CONF=/etc/pes-no-public
SRC="$(cd "$(dirname "$0")" && pwd)"
PRIV_IP="$(ip -4 route get 1.1.1.1 | awk '{for(i=1;i<=NF;i++)if($i=="src"){print $(i+1);exit}}')"
PUBLIC_IP="$(getent ahostsv4 "$HOST" | awk 'NR==1{print $1}')"
[[ -n "$PRIV_IP" && -n "$PUBLIC_IP" ]] || { echo 'Cannot resolve IP addresses.' >&2; exit 1; }
export NEEDRESTART_MODE=l
TURN_BIN=/usr/bin/turnserver
grep -q 'Ubuntu 24.04' /etc/os-release || { echo 'Script nay danh cho Server 3 (Ubuntu 24.04).' >&2; exit 1; }
if ! systemctl is-active --quiet pnp-online && ! systemctl is-active --quiet pnp-turn; then
  for spec in "t:$API_PORT" "t:$TURN_PORT" "u:$TURN_PORT" "t:$TURN_TLS_PORT"; do
    if ss -H -l${spec%%:*}n "sport = :${spec##*:}" | grep -q .; then
      echo "Cong ${spec##*:} dang bi dich vu khac dung. Chon cong khac, vd: sudo API_PORT=9443 TURN_PORT=3479 -E bash setup_ec2.sh $HOST (xem: sudo ss -tulpn)" >&2
      exit 1
    fi
  done
fi
command -v turnserver >/dev/null || {
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y python3-venv coturn openssl
  # Goi coturn tu bat ban mac dinh; PES - No Public dung unit va cau hinh rieng.
  systemctl disable --now coturn || true
}
dpkg -s python3-venv >/dev/null 2>&1 || DEBIAN_FRONTEND=noninteractive apt-get install -y python3-venv
id pesnp >/dev/null 2>&1 || useradd --system --home-dir "$DIR" --shell /usr/sbin/nologin pesnp
install -d -m 755 "$DIR"
install -d -m 750 -o pesnp -g pesnp "$DIR/logs"
install -d -m 750 -o root -g pesnp "$CONF"
install -m 644 "$SRC/pes_online_server.py" "$SRC/requirements.txt" "$DIR/"
python3 -m venv "$DIR/venv"
"$DIR/venv/bin/pip" install --quiet -r "$DIR/requirements.txt"
if [[ ! -f "$CONF/server.env" ]]; then
  umask 077
  printf 'PES2027_TURN_SECRET=%s\nPES2027_ACCESS_TOKEN=%s\nPES2027_ADMIN_TOKEN=%s\n' \
    "$(openssl rand -hex 32)" "$(openssl rand -hex 32)" "$(openssl rand -hex 32)" > "$CONF/server.env"
fi
chmod 600 "$CONF/server.env"
set -a
source "$CONF/server.env"
set +a
if [[ ! -f "$CONF/cert.pem" ]]; then
  SAN="DNS:$HOST"
  [[ "$HOST" =~ ^[0-9.]+$ ]] && SAN="IP:$HOST"
  openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj "/CN=$HOST" -addext "subjectAltName=$SAN" \
    -keyout "$CONF/key.pem" -out "$CONF/cert.pem" >/dev/null 2>&1
fi
chown root:pesnp "$CONF/key.pem" "$CONF/cert.pem"
chmod 640 "$CONF/key.pem"
chmod 644 "$CONF/cert.pem"
cat > "$CONF/turnserver.conf" <<CONF
listening-port=$TURN_PORT
tls-listening-port=$TURN_TLS_PORT
listening-ip=$PRIV_IP
relay-ip=$PRIV_IP
external-ip=$PUBLIC_IP/$PRIV_IP
min-port=$RELAY_MIN
max-port=$RELAY_MAX
fingerprint
use-auth-secret
static-auth-secret=$PES2027_TURN_SECRET
realm=pes-no-public
userdb=/run/pnp-turn/turndb
cert=$CONF/cert.pem
pkey=$CONF/key.pem
no-cli
no-multicast-peers
no-tcp-relay
denied-peer-ip=0.0.0.0-0.255.255.255
denied-peer-ip=10.0.0.0-10.255.255.255
denied-peer-ip=127.0.0.0-127.255.255.255
denied-peer-ip=169.254.0.0-169.254.255.255
denied-peer-ip=172.16.0.0-172.31.255.255
denied-peer-ip=192.168.0.0-192.168.255.255
denied-peer-ip=::1
denied-peer-ip=fc00::-fdff:ffff:ffff:ffff:ffff:ffff:ffff:ffff
user-quota=4
total-quota=32
max-bps=625000
bps-capacity=2500000
simple-log
log-file=stdout
CONF
chmod 640 "$CONF/turnserver.conf"
chown root:pesnp "$CONF/turnserver.conf"
cat > /etc/systemd/system/pnp-turn.service <<UNIT
[Unit]
Description=PES - No Public TURN/STUN
After=network-online.target
[Service]
User=pesnp
Group=pesnp
RuntimeDirectory=pnp-turn
ExecStart=$TURN_BIN -c $CONF/turnserver.conf --pidfile=/run/pnp-turn/turnserver.pid
Restart=on-failure
MemoryMax=160M
TasksMax=64
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths=/run/pnp-turn
[Install]
WantedBy=multi-user.target
UNIT
cat > /etc/systemd/system/pnp-online.service <<UNIT
[Unit]
Description=PES - No Public Friend Match API
After=network-online.target
[Service]
User=pesnp
Group=pesnp
WorkingDirectory=$DIR
EnvironmentFile=$CONF/server.env
# coturn accepts TLS/DTLS on its shared TURN port, already reachable over TCP and UDP.
ExecStart=$DIR/venv/bin/python $DIR/pes_online_server.py --port $API_PORT --turn-port $TURN_PORT --turn-tls-port $TURN_CLIENT_TLS_PORT --cert $CONF/cert.pem --key $CONF/key.pem --turn-host $HOST --log-dir $DIR/logs
Restart=on-failure
MemoryMax=192M
TasksMax=64
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths=$DIR/logs
[Install]
WantedBy=multi-user.target
UNIT
export PES2027_HOST="$HOST" PNP_API_PORT="$API_PORT" PNP_TURN_PORT="$TURN_PORT"
python3 - <<'PY'
import hashlib,json,os,pathlib,ssl
p=pathlib.Path('/etc/pes-no-public')
der=ssl.PEM_cert_to_DER_cert((p/'cert.pem').read_text())
cfg={'server':'https://'+os.environ['PES2027_HOST']+':'+os.environ['PNP_API_PORT'],'enabled':True,
     'token':os.environ['PES2027_ACCESS_TOKEN'],'cert_sha256':hashlib.sha256(der).hexdigest(),
     'stun_host':os.environ['PES2027_HOST'],'stun_port':int(os.environ['PNP_TURN_PORT'])}
(p/'client.json').write_text(json.dumps(cfg))
(p/'client.json').chmod(0o600)
PY
systemctl daemon-reload
systemctl enable pnp-online pnp-turn
systemctl restart pnp-online pnp-turn
sleep 2
systemctl is-active --quiet pnp-online
systemctl is-active --quiet pnp-turn
curl --fail --silent --insecure https://127.0.0.1:$API_PORT/health
printf '\nXONG. File cau hinh IPA (BI MAT, khong dua len git): /etc/pes-no-public/client.json\nMo Security Group: TCP %s, TCP+UDP %s, TCP %s, UDP %s-%s\n' $API_PORT $TURN_PORT $TURN_TLS_PORT $RELAY_MIN $RELAY_MAX
