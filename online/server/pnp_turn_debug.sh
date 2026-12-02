#!/bin/sh
# PES - No Public: bat/tat che do soi TURN.
#   sudo sh pnp_turn_debug.sh on   -> coturn bat mobility + verbose, cong TLS cua coturn doi sang 5348,
#                                     server bao game dung TLS 5349 (cho pnp_turn_tls_log.py dung truoc coturn)
#   sudo sh pnp_turn_debug.sh off  -> tra cong ve nhu cu (giu mobility va allowed-peer-ip)
# Chi dung toi pnp-turn va pnp-online.
set -e
CONF=/etc/pes-no-public/turnserver.conf
UNIT=/etc/systemd/system/pnp-online.service
case "$1" in
on)
  grep -q '^mobility$' "$CONF" || echo mobility >> "$CONF"
  grep -q '^verbose$' "$CONF" || echo verbose >> "$CONF"
  sed -i 's/^tls-listening-port=5349$/tls-listening-port=5348/' "$CONF"
  sed -i -E 's/--turn-tls-port [0-9]+/--turn-tls-port 5349/' "$UNIT"
  ;;
off)
  grep -q '^mobility$' "$CONF" || echo mobility >> "$CONF"
  sed -i '/^verbose$/d' "$CONF"
  sed -i 's/^tls-listening-port=5348$/tls-listening-port=5349/' "$CONF"
  sed -i -E 's/--turn-tls-port [0-9]+/--turn-tls-port 3478/' "$UNIT"
  ;;
*)
  echo "dung: sudo sh pnp_turn_debug.sh on|off"; exit 1 ;;
esac
systemctl daemon-reload
systemctl restart pnp-turn pnp-online
sleep 2
systemctl is-active pnp-turn pnp-online
grep -E '^(tls-listening-port|mobility|verbose|allowed-peer-ip)' "$CONF"
grep -o -E -- '--turn-tls-port [0-9]+' "$UNIT"
