# NetMon — pemantau jaringan kampus/kantor untuk MikroTik

NetMon adalah dashboard web ringan untuk jaringan yang memakai router **MikroTik (RouterOS 6.49+)**, misalnya HotSpot kampus,
sekolah, kantor, atau kos. NetMon mencatat **metadata** (siapa terhubung, IP, MAC, domain yang diminta, jumlah data, aplikasi)
— **tidak pernah membaca isi** pesan atau halaman HTTPS.

![Dashboard](docs/img/02-dashboard.png)

> Semua gambar di dokumentasi ini memakai **data contoh** (`tools/seed_demo.py`) dan kolom IP/nama/MAC/akun **diburamkan**.

## Fitur
- **Pantau**: Dashboard (CPU router, sesi HotSpot, trafik per ISP, pengguna & tujuan terbesar), Live (tiap 10 detik), Aplikasi.
- **Investigasi**: Cari/Lacak (nama, akun, IP, MAC, nama HP) → aktivitas per orang, laporan Excel/CSV, Perangkat Hilang.
- **Kebijakan**: deteksi situs terlarang & VPN, aturan sanksi bertingkat (peringatan → kecepatan diturunkan → putus),
  pengecualian, izin VPN. Ada **mode UJI** (hanya dicatat) sebelum sanksi benar-benar diterapkan.
- **Portal pengguna**: halaman peringatan & halaman "Hayo, cari apa?" (3D) saat membuka situs terblokir.
- **Sistem**: notifikasi Telegram, snapshot konfigurasi router (hanya baca), status, audit akses admin.
- Tanpa dependensi: **Python 3.10+ standard library + SQLite**. three.js disertakan lokal (CSP ketat, tanpa CDN).

## Arsitektur
```
 MikroTik ──NetFlow v9 (UDP 2055)──►┐
          ──syslog (UDP 5514)───────►│  netmon-collector ──► SQLite (/var/lib/netmon)
          ◄──API 8728 (user baca)────┘                          │
          ──fetch /feed tiap menit──► netmon-portal :8090 ◄─────┤  (halaman peringatan/Hayo + daftar sanksi)
                                      netmon-web    :8088 ◄─────┘  (dashboard admin, login)
 Admin (LAN / Tailscale) ──► :8088
```

## Mulai cepat
| Langkah | Dokumen |
|---|---|
| Coba di laptop dengan data contoh (5 menit) | [docs/INSTALL.md § Coba lokal](docs/INSTALL.md#0-coba-lokal-dengan-data-contoh) |
| Pasang di server + hubungkan router | [docs/INSTALL.md](docs/INSTALL.md) |
| Cara router, server, dan Tailscale saling terhubung (OS, port, SSH router, firewall) | [docs/ARSITEKTUR.md](docs/ARSITEKTUR.md) |
| Penjelasan tiap halaman | [docs/HALAMAN.md](docs/HALAMAN.md) |
| Akses dari mana saja (Tailscale) | [docs/INSTALL.md § 8](docs/INSTALL.md#8-akses-dari-mana-saja-tailscale-opsional) |
| Masalah umum | [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) |
| Privasi & etika | [docs/PRIVASI.md](docs/PRIVASI.md) |

## Struktur
```
netmon/            kode (collector.py, web.py, portal.py, engine.py, violation.py, apps.py, db.py, ...)
netmon/static/     tampilan web (app.js, style.css, login3d.js, hayo3d.js, three.module.min.js)
deploy/            install.sh, layanan systemd, contoh netmon.conf, rsyslog, contoh kebijakan Tailscale
router/            skrip RouterOS: tahap 1 (kirim data) & pembuat skrip tahap 2 (sanksi)
tools/             seed_demo.py (data contoh), simulate.py (paket contoh), demo.sh
tests/             tes otomatis (python3 -m unittest discover -s tests)
```

## Lisensi
MIT — lihat [LICENSE](LICENSE). three.js © three.js authors (MIT), lihat [THIRD_PARTY.md](THIRD_PARTY.md).
