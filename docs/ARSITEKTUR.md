# Arsitektur: router, server NetMon, dan Tailscale

Dokumen ini menjelaskan **bagaimana semua bagian saling terhubung**: sistem operasi yang dipakai, alamat dan port,
arah data, cara admin masuk SSH/Winbox ke router dari mana saja, dan pengaturan keamanannya.
Semua alamat adalah **contoh**.

## 1. Komponen

| Komponen | Contoh | Peran |
|---|---|---|
| **Router MikroTik** | RouterOS 6.49 (RB3011/hEX/CCR…), IP `10.10.99.1` di VLAN server | Gateway, HotSpot, DHCP, DNS, firewall, QoS. Mengirim data ke NetMon dan mengambil daftar sanksi dari NetMon. |
| **Server NetMon** | VM/mini-PC **Ubuntu Server 22.04 LTS** (Debian 12 juga bisa), Python 3.10, IP `10.10.99.10` | Menjalankan 3 layanan NetMon + Tailscale (jembatan akses jarak jauh ke router). |
| **Hypervisor** (opsional) | Proxmox VE / VMware / VirtualBox | Tempat VM NetMon berjalan. |
| **Laptop/HP admin** | Linux/Windows/macOS/Android/iOS + aplikasi **Tailscale**, Winbox/aplikasi MikroTik, browser, SSH | Membuka dashboard dan mengelola router, di kampus maupun dari luar. |
| **Tailscale** | akun admin + tailnet | VPN WireGuard tanpa membuka port di router/ISP. |

Spesifikasi server yang cukup untuk ±300–500 pengguna HotSpot: **1 vCPU, 700 MB–1 GB RAM, 20 GB disk**
(database 7 hari ±1 GB). SSD lebih baik; HDD bisa, laporan besar saja yang lebih lambat.

## 2. Gambaran jaringan

```
                     Internet (ISP 1, ISP 2)
                              │
                ┌─────────────┴──────────────┐
                │   Router MikroTik           │  WAN: Winbox/SSH/API/DNS DITOLAK dari internet
                │   10.10.99.1 (VLAN server)  │
                └──┬────────┬────────┬────────┘
     VLAN HotSpot  │        │ VLAN staf        │ VLAN server 10.10.99.0/26
     10.10.40.0/22 │        │ 10.10.30.0/24    │
        (klien)    │        │  (klien)         │
                   │        │          ┌───────┴──────────────────────────┐
                   │        │          │ Server NetMon 10.10.99.10         │
                   │        │          │  Ubuntu 22.04 · ufw · Tailscale   │
                   │        │          │  netmon-collector  UDP 2055/5514  │
                   │        │          │  netmon-web        TCP 8088       │
                   │        │          │  netmon-portal     TCP 8090       │
                   │        │          │  tailscale0 100.x.y.z             │
                   │        │          └───────┬──────────────────────────┘
                   │        │                  │ terowongan WireGuard (keluar, tanpa port terbuka)
                   │        │                  ▼
                   │        │        Tailscale (koordinasi + relay DERP)
                   │        │                  ▲
                   │        │                  │
                   │        │        Laptop/HP admin di mana saja (Tailscale)
```

## 3. Arah data (siapa menghubungi siapa)

| # | Dari → ke | Protokol / port | Isi | Pengaman |
|---|---|---|---|---|
| 1 | Router → server | UDP **2055** (NetFlow v9) | ringkasan koneksi klien (IP, port, byte) hanya dari interface klien | `allowed_exporters`, ufw hanya dari IP router |
| 2 | Router → server | UDP **5514** (syslog) | login/logout HotSpot, DHCP, log firewall pelanggaran, (tahap 2) DNS & login router | sama seperti di atas |
| 3 | Server → router | TCP **8728** (API) | baca sesi HotSpot, lease DHCP, CPU, interface, konfigurasi | user `netmon` grup **baca saja** (`read,api`, tanpa write/ssh/winbox), `address=` hanya IP server; `/ip service api address=` IP server |
| 4 | Router → server | TCP **8090** `/feed?k=TOKEN` tiap menit | daftar sanksi/izin VPN (tahap 2) | token + `portal.router_ips`; mode UJI = daftar kosong |
| 5 | Klien → server (via NAT router) | TCP **8090** | halaman peringatan / "Hayo" | hanya HTTP klien yang dialihkan router; portal tidak bisa membaca data orang lain |
| 6 | Admin → server | TCP **8088** | dashboard | `web.allowed_networks`, ufw, login + audit |
| 7 | Admin → router lewat server | TCP **22 / 8291** | SSH & Winbox | lihat bagian 4 |

NetMon **tidak pernah** punya hak tulis ke router. Satu-satunya cara NetMon "mengubah" router adalah daftar alamat
(address-list) yang diambil **oleh router sendiri** lewat skrip `NETMON-FEED`, dengan batas waktu ≤ 1 jam per entri
(bila NetMon mati, semua sanksi habis sendiri).

## 4. Cara admin SSH/Winbox ke router dari mana saja

RouterOS 6 tidak bisa memasang Tailscale. Karena itu **server NetMon menjadi "subnet router"** yang hanya mengiklankan
**satu alamat: IP router** (`10.10.99.1/32`).

Jalur paket saat Anda membuka Winbox ke `10.10.99.1` dari rumah:
```
Laptop (Tailscale 100.a.b.c)
  └─ WireGuard ──► server NetMon (tailscale0)
                    └─ ufw: izinkan FORWARD tailscale0 → 10.10.99.1 port 22,8291 (dicatat)
                    └─ Tailscale SNAT: sumber diganti jadi 10.10.99.10
                       └─ eth0 ──► router 10.10.99.1:8291
Router melihat koneksi datang dari 10.10.99.10 (server), bukan dari internet.
```
Akibatnya:
- **Tidak ada port yang dibuka** di router atau ISP. Aturan firewall router tetap menolak Winbox/SSH dari WAN.
- Hanya akun di **ACL Tailscale** (`deploy/tailscale-policy.hujson`) yang bisa lewat, dan hanya ke port 22/8291 router
  serta 22/8088 server. Server lain di jaringan Anda tidak terjangkau.
- Setiap koneksi tercatat dua kali: log ufw (`[UFW ALLOW] IN=tailscale0` → rsyslog → NetMon menu **Audit**) dan log login router.

### Pengaturan di server
```bash
# Tailscale + forwarding
curl -fsSL https://tailscale.com/install.sh | sh
echo 'net.ipv4.ip_forward = 1' | sudo tee /etc/sysctl.d/99-tailscale.conf && sudo sysctl -p /etc/sysctl.d/99-tailscale.conf
sudo tailscale up --advertise-routes=10.10.99.1/32 --advertise-tags=tag:netmon
# ufw: masuk lewat Tailscale hanya ke SSH & dashboard; teruskan hanya ke SSH/Winbox router (dengan log)
sudo ufw allow log in on tailscale0 to any port 22,8088 proto tcp comment 'admin tailscale'
sudo ufw route allow log in on tailscale0 out on eth0 to 10.10.99.1 port 22,8291 proto tcp
sudo ufw reload
```
Lalu di admin.tailscale.com: setujui subnet route, pasang tag `tag:netmon` (kunci perangkat bertag tidak kedaluwarsa),
tempel ACL dari `deploy/tailscale-policy.hujson`, aktifkan 2FA akun admin. Opsional: *Device approval*.

### Pengaturan di router
```
# layanan: SSH & Winbox tetap aktif, API hanya dari server; matikan yang tidak dipakai (cek dulu sebelum mematikan www)
/ip service set [find name=api] address=10.10.99.10/32
/ip service disable [find name=telnet or name=ftp or name=api-ssl]
# tolak SSH/Winbox dari internet (ulangi untuk setiap interface WAN)
/ip firewall filter add chain=input in-interface=ether1 protocol=tcp dst-port=22,8291 action=drop comment="tolak mgmt dari WAN"
# Winbox via MAC hanya dari jaringan admin (bukan HotSpot/WAN)
/interface list add name=MGMT-LAN
/interface list member add list=MGMT-LAN interface=vlan10-admin
/tool mac-server set allowed-interface-list=MGMT-LAN
/tool mac-server mac-winbox set allowed-interface-list=MGMT-LAN
# SSH pakai kunci (lebih aman dari password)
/ip ssh set always-allow-password-login=no strong-crypto=yes
```
**Login SSH ke router dengan kunci** (RouterOS 6 mendukung RSA):
```bash
ssh-keygen -t rsa -b 4096 -f ~/.ssh/router_admin -C "laptop-admin"
scp ~/.ssh/router_admin.pub admin-anda@10.10.99.1:router_admin.pub
ssh admin-anda@10.10.99.1 '/user ssh-keys import public-key-file=router_admin.pub user=admin-anda'
ssh -i ~/.ssh/router_admin admin-anda@10.10.99.1        # tanpa password
```
Buat akun admin per orang (jangan pakai `admin` bawaan — nonaktifkan), dan beri grup `read` untuk yang hanya memantau.

## 5. Pengaturan server (ringkas)

| Bagian | Isi |
|---|---|
| OS | Ubuntu Server 22.04 LTS, zona waktu Asia/Jakarta, NTP aktif |
| User | layanan berjalan sebagai user sistem `netmon` (tanpa login shell) |
| Lokasi | kode `/opt/netmon/app`, venv `/opt/netmon/venv`, konfigurasi `/etc/netmon/netmon.conf` (640 root:netmon), data `/var/lib/netmon` (750) |
| Layanan systemd | `netmon-collector`, `netmon-web`, `netmon-portal` (restart otomatis, log `journalctl -u netmon-web -f`) |
| sysctl | `/etc/sysctl.d/70-netmon-udp.conf` (`net.core.rmem_max`), `99-tailscale.conf` (`ip_forward`) |
| rsyslog | `/etc/rsyslog.d/30-netmon.conf`: log SSH masuk & koneksi Tailscale ke collector (menu Audit) |
| Firewall (ufw) | default tolak masuk; lihat tabel di bawah |

Aturan ufw lengkap (contoh):

| Port | Dari | Untuk |
|---|---|---|
| UDP 2055, 5514 | IP router | NetFlow & syslog |
| TCP 8090 | IP router + subnet klien | feed & halaman peringatan/Hayo |
| TCP 8088 | IP komputer admin di LAN | dashboard |
| TCP 22 | IP komputer admin + subnet server | SSH server |
| TCP 22, 8088 di `tailscale0` (log) | perangkat Tailscale yang lolos ACL | SSH & dashboard dari luar |
| FORWARD `tailscale0` → IP router TCP 22, 8291 (log) | perangkat Tailscale | SSH & Winbox router dari luar |

## 6. Alat bantu admin (opsional)

Perubahan router sebaiknya selalu: **backup → skrip `.rsc` → uji di CHR → terapkan dengan pembatalan otomatis 10 menit
→ periksa → konfirmasi / rollback**. Contohnya pola yang dipakai skrip NetMon: setiap skrip punya penjaga
(menolak jalan bila kondisi tidak sesuai), scheduler pembatalan otomatis, dan skrip rollback terpisah.

Dari laptop admin, router bisa diperiksa tanpa Winbox:
```bash
ssh -i ~/.ssh/router_admin admin-anda@10.10.99.1 '/system resource cpu print'
ssh -i ~/.ssh/router_admin admin-anda@10.10.99.1 '/ip hotspot active print count-only'
```

## 7. Bila sesuatu mati

| Yang mati | Dampak |
|---|---|
| Server NetMon | Internet klien **tetap jalan**. Pencatatan berhenti; sanksi habis sendiri ≤ 1 jam; setelah 3x feed gagal, pengalihan HTTP ke portal dimatikan otomatis. Akses jarak jauh ke router lewat Tailscale ikut putus (jalur satu-satunya). |
| Tailscale | Hanya akses jarak jauh yang hilang. Dari LAN tetap bisa. |
| Router | Semua putus (seperti tanpa NetMon). |

Untuk jalur cadangan akses jarak jauh: pasang Tailscale di satu perangkat lain yang selalu menyala dan iklankan route
yang sama — Tailscale memilih yang hidup secara otomatis.
