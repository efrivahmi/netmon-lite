#!/bin/bash
# Pasang NetMon di Ubuntu 22.04/24.04 tanpa Docker. Jalankan sebagai root dari folder proyek:
#   sudo bash deploy/install.sh
set -euo pipefail
cd "$(dirname "$0")/.."
PY=$(command -v python3); "$PY" -c 'import sys; assert sys.version_info >= (3,10), "butuh Python >= 3.10"'
apt-get install -y python3-venv sqlite3 >/dev/null
id netmon >/dev/null 2>&1 || useradd --system --home /var/lib/netmon --shell /usr/sbin/nologin netmon
install -d -o root -g root -m 755 /opt/netmon /opt/netmon/app
install -d -o netmon -g netmon -m 750 /var/lib/netmon
install -d -o root -g netmon -m 750 /etc/netmon
rm -rf /opt/netmon/app/netmon && cp -r netmon /opt/netmon/app/ && chmod -R a+rX /opt/netmon/app
[ -d /opt/netmon/venv ] || "$PY" -m venv /opt/netmon/venv     # venv sendiri, tidak menyentuh Python sistem/panel lain
if [ ! -f /etc/netmon/netmon.conf ]; then
  install -o root -g netmon -m 640 deploy/netmon.conf.example /etc/netmon/netmon.conf
  echo ">> Edit /etc/netmon/netmon.conf (password user netmon router, allowed_exporters, allowed_networks) lalu jalankan ulang script ini."
fi
# buffer UDP lebih besar agar NetFlow/syslog tidak hilang saat disk sibuk
echo 'net.core.rmem_max = 2097152' > /etc/sysctl.d/70-netmon-udp.conf && sysctl -q -p /etc/sysctl.d/70-netmon-udp.conf || true
install -m 644 deploy/netmon-collector.service deploy/netmon-web.service deploy/netmon-portal.service /etc/systemd/system/
if [ -d /etc/rsyslog.d ]; then install -m 644 deploy/rsyslog-netmon.conf /etc/rsyslog.d/30-netmon.conf; systemctl restart rsyslog || true; fi
systemctl daemon-reload
systemctl enable netmon-collector netmon-web netmon-portal
systemctl restart netmon-collector netmon-web netmon-portal   # restart agar konfigurasi/kode baru terpakai
sleep 2; systemctl --no-pager --lines=3 status netmon-collector netmon-web netmon-portal || true
if ! sudo -u netmon /opt/netmon/venv/bin/python -c 'import sys;sys.path.insert(0,"/opt/netmon/app");from netmon import db;from netmon.config import Config;c=db.connect(Config().get("general","db_path"));sys.exit(0 if c.execute("select count(*) from admins").fetchone()[0] else 1)'; then
  echo ">> Buat akun admin dashboard:"; echo "   sudo -u netmon /opt/netmon/venv/bin/python -m netmon.admin add <username>   (jalankan dari /opt/netmon/app)"
fi
echo ">> Firewall: UDP 2055/5514 hanya dari router; TCP 8088 hanya admin/Tailscale; TCP 8090 (portal) dari router + subnet klien."
echo ">> Selesai. Dashboard: http://<ip-server>:8088"
