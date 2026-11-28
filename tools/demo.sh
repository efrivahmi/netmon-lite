#!/bin/bash
# Demo lokal (paket NetFlow/syslog rekaan): jalankan collector + web + simulator, lalu buka http://127.0.0.1:18088
# Pertama kali buat admin: python3 -m netmon.admin -c var/demo.conf add <nama>
set -e; cd "$(dirname "$0")/.."; mkdir -p var
cat > var/demo.conf <<CONF
[general]
db_path = $PWD/var/demo.db
[collector]
flow_listen = 127.0.0.1:12055
syslog_listen = 127.0.0.1:15514
flush_seconds = 10
[router]
host =
[web]
listen = 127.0.0.1:18088
allowed_networks = 127.0.0.0/8
CONF
python3 -c "import sys;sys.path.insert(0,'.');from netmon import db;c=db.connect('var/demo.db');sys.exit(0 if c.execute('select count(*) from admins').fetchone()[0] else 1)" || \
  { echo "Buat admin dulu:"; python3 -m netmon.admin -c var/demo.conf add admin; }
python3 -m netmon.collector -c var/demo.conf > var/demo-collector.log 2>&1 & C=$!
python3 -m netmon.web -c var/demo.conf > var/demo-web.log 2>&1 & W=$!
trap 'kill $C $W 2>/dev/null' EXIT
sleep 1; echo "Dashboard: http://127.0.0.1:18088  (Ctrl+C untuk berhenti)"
python3 tools/simulate.py -c var/demo.conf --minutes ${MINUTES:-10}
echo "Simulasi selesai; dashboard tetap jalan. Ctrl+C untuk berhenti."; wait
