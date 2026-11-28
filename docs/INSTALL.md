# Panduan instalasi NetMon (langkah demi langkah)

Panduan ini untuk jaringan dengan router **MikroTik RouterOS 6.49 atau lebih baru** dan satu server Linux kecil
(VM atau mini-PC). Semua alamat di bawah hanya **contoh** — ganti dengan alamat jaringan Anda.

| Contoh di panduan | Arti |
|---|---|
| `10.10.99.1` | IP router yang menghadap server NetMon |
| `10.10.99.10` | IP server NetMon |
| `10.10.40.0/22` | subnet klien HotSpot |
| `10.10.30.0/24` | subnet klien lain (mis. staf/ruang rapat) |
| `10.10.10.0/24` | jaringan admin yang boleh membuka dashboard |

Gambaran keseluruhan (OS, alamat, port, arah data, SSH router, Tailscale) ada di [ARSITEKTUR.md](ARSITEKTUR.md) — baca dulu.

Urutan: **0** coba lokal → **1** siapkan server → **2** pasang NetMon → **3** buat admin → **4** isi konfigurasi →
**5** router tahap 1 (kirim data) → **6** periksa → **7** router tahap 2 (sanksi, opsional) → **8** Tailscale (opsional) → **9** Telegram (opsional).

---

## 0. Coba lokal dengan data contoh

Tidak perlu router. Cocok untuk melihat tampilan dulu.

```bash
git clone https://github.com/<akun>/netmon-lite.git && cd netmon-lite
mkdir -p var
cat > var/demo.conf <<'CONF'
[general]
db_path = var/demo.db
client_networks = 10.10.40.0/22,10.10.30.0/24
[router]
host =
isp_interfaces = ether1,pppoe-out1
hotspot_interface = vlan40-hotspot
[web]
listen = 127.0.0.1:18088
allowed_networks = 127.0.0.0/8
[portal]
listen = 127.0.0.1:18090
[branding]
org_name = Kampus Contoh
isp_labels = ISP Fiber,ISP Cadangan
CONF
python3 tools/seed_demo.py -c var/demo.conf             # isi 24 jam data rekaan (60 pengguna contoh)
python3 -m netmon.admin -c var/demo.conf add admin       # buat akun (password minimal 10 karakter)
python3 -m netmon.web -c var/demo.conf &                 # dashboard: http://127.0.0.1:18088
python3 -m netmon.portal -c var/demo.conf &              # halaman Hayo: http://127.0.0.1:18090
```
Tes otomatis: `python3 -m unittest discover -s tests`.

---

## 1. Siapkan server

- **Ubuntu 22.04 / 24.04** (Debian 12 juga bisa), Python ≥ 3.10.
- Spesifikasi untuk ±300–500 pengguna: **1 vCPU, 700 MB–1 GB RAM, 10 GB disk** (SSD disarankan; HDD bisa, tetapi laporan besar lebih lambat).
- Server harus bisa dijangkau router (contoh: server `10.10.99.10` di VLAN server, router `10.10.99.1`).
- Jam server tepat (NTP) — waktu dipakai untuk mencocokkan sesi dengan trafik.

```bash
sudo apt update && sudo apt install -y git python3 python3-venv sqlite3
sudo timedatectl set-timezone Asia/Jakarta
```

## 2. Pasang NetMon

```bash
git clone https://github.com/<akun>/netmon-lite.git && cd netmon-lite
sudo bash deploy/install.sh
```
Yang dilakukan `install.sh`: membuat user sistem `netmon`, menyalin kode ke `/opt/netmon/app`, membuat `/etc/netmon/netmon.conf`
dari contoh (sekali saja), memasang 3 layanan systemd (`netmon-collector`, `netmon-web`, `netmon-portal`), memperbesar buffer UDP,
dan memasang `rsyslog` untuk jejak SSH/Tailscale. **Pembaruan** kode berikutnya cukup `git pull && sudo bash deploy/install.sh`
(konfigurasi & database tidak disentuh).

## 3. Buat akun admin dashboard

```bash
cd /opt/netmon/app
sudo -u netmon /opt/netmon/venv/bin/python -m netmon.admin -c /etc/netmon/netmon.conf add admin
# ganti password: ... netmon.admin passwd admin   ·   hapus: ... netmon.admin del admin   ·   daftar: ... netmon.admin list
```

## 4. Isi konfigurasi `/etc/netmon/netmon.conf`

Buka dengan `sudo nano /etc/netmon/netmon.conf`. Semua kunci dijelaskan di file itu; yang **wajib** diubah:

| Bagian | Kunci | Isi |
|---|---|---|
| `[general]` | `client_networks` | subnet klien yang dicatat & boleh dikenai sanksi, mis. `10.10.40.0/22,10.10.30.0/24` |
| | `exempt_ips` | IP yang tidak pernah dikenai sanksi (mis. komputer admin) |
| | `retention_days` | lama data disimpan (default 7) |
| `[collector]` | `allowed_exporters` | IP sumber paket router ke server (`10.10.99.1`) |
| `[router]` | `host`, `user`, `password` | API router (user baca yang dibuat di langkah 5) |
| | `isp_interfaces` | interface ISP untuk grafik "Trafik ISP", mis. `ether1,pppoe-out1` |
| | `hotspot_interface` | interface HotSpot (kosongkan bila tidak ada) |
| `[web]` | `allowed_networks` | jaringan yang boleh membuka dashboard (LAN admin, `100.64.0.0/10` untuk Tailscale) |
| `[portal]` | `router_ips` | IP router yang boleh mengambil `/feed` |
| `[branding]` | `site_name`, `org_name`, `team_name`, `isp_labels`, `hayo_message` | nama yang tampil di layar |

Opsional: taruh **logo** di `/opt/netmon/app/netmon/static/logo.png` (persegi, latar transparan) dan **foto tim** untuk
halaman Hayo di `/opt/netmon/app/netmon/static/hayo.jpg` (16:9). Tanpa file itu tampil monogram "NM" dan kartu emoji.

Terapkan: `sudo systemctl restart netmon-collector netmon-web netmon-portal`.

**Firewall server** (contoh `ufw`):
```bash
sudo ufw allow from 10.10.99.1 to any port 2055,5514 proto udp     # NetFlow + syslog hanya dari router
sudo ufw allow from 10.10.10.0/24 to any port 8088 proto tcp       # dashboard hanya dari jaringan admin
sudo ufw allow from 10.10.99.1 to any port 8090 proto tcp          # feed router
sudo ufw allow from 10.10.40.0/22 to any port 8090 proto tcp       # halaman peringatan/Hayo untuk klien
sudo ufw allow from 10.10.30.0/24 to any port 8090 proto tcp
sudo ufw allow OpenSSH && sudo ufw enable
```

## 5. Router tahap 1 — kirim data ke NetMon (wajib)

Tahap ini **tidak mengubah** QoS, routing, NAT, HotSpot, DHCP, atau blokir. Isinya: user API **khusus baca** yang hanya
boleh dari IP server, syslog (HotSpot, DHCP, firewall) ke server, NetFlow v9 hanya pada interface klien, dan pengaman CPU
(NetFlow dimatikan otomatis bila CPU penuh).

1. **Backup router dulu** (Winbox → Files → Backup, atau `/system backup save name=sebelum-netmon`).
2. Isi template (jalankan di komputer Anda, jangan simpan hasilnya di git karena berisi password):
   ```bash
   sed -e 's/__SERVER_IP__/10.10.99.10/g' -e 's/__SRC_IP__/10.10.99.1/g' \
       -e 's/__NETMON_PASSWORD__/password-panjang-acak/g' \
       -e 's/__IFACES__/vlan40-hotspot,vlan30-staf/g' -e 's/__DISARM__/30m/g' \
       router/apply-netmon.rsc.template > tahap1.rsc
   ```
3. **Uji di CHR** (RouterOS virtual versi sama) bila ada. Lalu unggah `tahap1.rsc` ke router dan jalankan
   `/import file-name=tahap1.rsc`.
4. Setelah 30 menit tanpa konfirmasi, **pelucut** mematikan NetFlow sendiri (pengaman uji). Bila CPU router dan antrean
   normal, konfirmasi dengan menghapus pelucut: `/system scheduler remove [find name=AGENT-NETMON-DISARM]`.
5. Isi `[router] password` di `netmon.conf` dengan password yang sama, restart layanan.

Agar pelanggaran situs terlarang tercatat, router perlu address-list **`AGENT-BLOK-PAGE`** berisi IP halaman blokir
(alamat tujuan DNS yang diblokir; di Indonesia DNS ISP sering mengarah ke TrustPositif `202.169.44.80`) dan,
untuk VPN, **`AGENT-BLOK-VPN`**. Aturan log di template memakai kedua daftar itu.

Rollback tahap 1: `router/rollback-netmon.rsc`.

> **Catatan RouterOS 6:** nama interface dengan tanda hubung di `find` **wajib** diberi kutip:
> `find in-interface="vlan40-hotspot"`. Tanpa kutip hasilnya kosong tanpa pesan galat.

## 6. Periksa

- Menu **Status**: `router_api ok`, waktu flow terakhir < 5 menit, jumlah baris bertambah.
- Menu **Dashboard**: grafik CPU, sesi HotSpot, dan Trafik ISP terisi dalam 1–5 menit.
- `sudo journalctl -u netmon-collector -f` untuk melihat galat.
- Router: `/ip traffic-flow print`, `/system logging print where action=netmon`.

## 7. Router tahap 2 — sanksi (opsional)

Tahap 2 membuat router mengambil daftar dari NetMon tiap menit: peringatan HTTP, putus internet, kecepatan diturunkan
(PCQ 1/2/5 Mbps), izin VPN, blokir domain VPN baru, pencatatan DNS & login router. **Selama NetMon dalam mode UJI daftar selalu kosong.**

```bash
python3 router/build_router.py --token <token dari menu Pengaturan> --server 10.10.99.10 \
    --net hs:10.10.40.0/22:HOTSPOT-DOWNLOAD:HOTSPOT-UPLOAD \
    --net staf:10.10.30.0/24:STAF-DOWNLOAD:STAF-UPLOAD \
    --blockpage-list AGENT-BLOK-PAGE > tahap2.rsc
python3 router/build_router.py rollback > rollback-tahap2.rsc
```
- `--net kode:subnet:induk-unduh:induk-unggah` — induk = nama queue tree yang sudah ada. Tanpa induk, sanksi "lambat" tidak dipasang untuk subnet itu.
- Dua aturan filter "putus" harus berada **di atas** aturan `accept established` Anda — pindahkan di Winbox bila perlu.
- Ada **route rule** `lookup-only-in-table main` ke server NetMon: wajib bila klien diberi routing-mark (load balance PCC), agar halaman peringatan sampai.
- Pelucut 30 menit juga ada; konfirmasi dengan `/system scheduler remove [find name=NETMON-DISARM-T2]`.
- Uji ujung-ke-ujung dengan **satu perangkat Anda sendiri** (beri peringatan uji di NetMon), baru aktifkan mode sanksi di menu Aturan Sanksi.

## 8. Akses dari mana saja (Tailscale, opsional)

RouterOS 6 tidak bisa memasang Tailscale, jadi **server NetMon menjadi jembatan** ke router.

```bash
curl -fsSL https://tailscale.com/install.sh | sh
echo 'net.ipv4.ip_forward = 1' | sudo tee /etc/sysctl.d/99-tailscale.conf && sudo sysctl -p /etc/sysctl.d/99-tailscale.conf
sudo tailscale up --advertise-routes=10.10.99.1/32 --advertise-tags=tag:netmon
```
1. Di admin.tailscale.com → **Access controls**: tempel `deploy/tailscale-policy.hujson` (ganti email & IP).
2. **Machines** → server → setujui *subnet route* `10.10.99.1/32`. Perangkat bertag tidak kedaluwarsa kuncinya.
3. Tambahkan `100.64.0.0/10` ke `[web] allowed_networks`.
4. Dari HP/laptop yang login Tailscale: dashboard `http://<ip-tailscale-server>:8088`, Winbox/SSH ke `10.10.99.1`.
5. Aktifkan 2FA di akun yang dipakai login Tailscale. Uji sekali lewat data seluler.

Hanya IP router yang diiklankan; server lain di jaringan Anda tidak ikut terbuka.

## 9. Notifikasi Telegram (opsional)

Menu **Pengaturan**: buat bot di @BotFather → tempel token → kirim `/start` ke bot → **Cari chat** → **Pakai chat ini** → **Kirim uji**.
Pilih jenis notifikasi (sanksi, perangkat hilang terlihat, sistem, akses remote).

## Pemeliharaan

- Data lama dihapus otomatis sesuai `retention_days`. Jangan menjalankan `VACUUM`/`ANALYZE` pada database yang sedang
  dipakai di disk lambat — penulisan collector bisa tertahan.
- Backup: salin `/etc/netmon/netmon.conf` dan, bila perlu, `sqlite3 /var/lib/netmon/netmon.db ".backup /tmp/netmon.db"` saat sepi.
- Pembaruan: `git pull && sudo bash deploy/install.sh`.
