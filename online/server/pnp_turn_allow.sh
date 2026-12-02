#!/bin/sh
# PES - No Public: cho coturn chuyen tiep giua 2 kenh TURN tren cung server (IP noi bo cua EC2) + log chi tiet tam thoi.
set -e
CONF=/etc/pes-no-public/turnserver.conf
PRIV=$(ip -4 route get 1.1.1.1 | awk '{for(i=1;i<=NF;i++) if($i=="src"){print $(i+1); exit}}')
[ -n "$PRIV" ] || { echo "khong tim thay IP noi bo"; exit 1; }
grep -q "^allowed-peer-ip=$PRIV\$" "$CONF" || echo "allowed-peer-ip=$PRIV" >> "$CONF"
grep -q '^verbose$' "$CONF" || echo verbose >> "$CONF"
systemctl restart pnp-turn
sleep 1
systemctl is-active pnp-turn
grep -E '^(allowed-peer-ip|verbose)' "$CONF"
