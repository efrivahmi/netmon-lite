# Panduan halaman

Semua gambar memakai **data contoh** dari `tools/seed_demo.py`; IP, MAC, nama, akun, dan token **diburamkan**.

## Login
![Login](img/01-login.png)

Kiri: diorama jaringan 3D yang memutar **alur data** Internet → ONT → Router → Core switch → Switch → Access Point → HP,
lalu menampilkan seluruh jaringan 10 detik dan mengulang. Kanan: kartu login. Salah password = kartu bergetar.
Setiap login (berhasil/gagal) tercatat di **Audit**. Tampilan HP:

<img src="img/20-hp-login.png" width="300" alt="Login di HP">

## Dashboard
![Dashboard](img/02-dashboard.png)

Ringkasan rentang waktu (default 24 jam, diperbarui tiap menit selama "Sampai" = sekarang): CPU router (total, cpu0, cpu1),
sesi HotSpot, total trafik klien, jumlah pelanggaran, grafik **Trafik ISP** per interface (`router.isp_interfaces`, nama dari
`branding.isp_labels`), pengguna terbesar, dan tujuan terbanyak. Klik baris pengguna → halaman Aktivitas.
Mode terang tersedia lewat tombol matahari/bulan:

![Dashboard mode terang](img/02b-dashboard-terang.png)

<img src="img/21-hp-dashboard.png" width="300" alt="Dashboard di HP">

## Live
![Live](img/03-live.png)

Diperbarui tiap 10 detik: CPU, sesi aktif, unduhan ISP pertama, mode sanksi, pemakai terbesar interval terakhir,
domain/aplikasi 10 menit terakhir, pelanggaran 1 jam terakhir, notifikasi terbaru.

## Aplikasi
![Aplikasi](img/04-aplikasi.png)

Aplikasi yang dikenali dari permintaan DNS per perangkat (YouTube, Zoom, TikTok, ...): jumlah perangkat, menit-perangkat,
jumlah permintaan, dan jam ramai.

## Cari / Lacak
![Cari](img/05-cari.png)

Cari berdasarkan nama, akun HotSpot (mis. NIM), IP, MAC, atau nama HP pada rentang waktu. Hasil = sesi (HotSpot/DHCP)
dengan tombol **Aktivitas** dan **Laporan**. Setiap pencarian tercatat di Audit.

## Aktivitas
![Aktivitas](img/06-aktivitas.png)

Detail satu IP/sesi: unduh/unggah, grafik trafik, aplikasi, domain (dari DNS = pasti; dari cache DNS untuk IP CDN = kemungkinan),
login/DHCP, dan setiap tujuan IP. Bila satu IP dipakai lebih dari satu orang pada rentang itu, muncul peringatan.

## Pelanggaran
![Pelanggaran](img/07-pelanggaran.png)

Percobaan situs terlarang dan VPN. Yang **dihitung** sanksi hanya *tindakan pengguna* pada kategori yang dipakai aturan;
iklan/pelacak dan aplikasi VPN yang hanya terpasang tercatat sebagai *otomatis*. Ada unduhan Excel seluruh jaringan.

## Laporan
![Laporan](img/08-laporan.png)

Laporan per orang/perangkat: sesi, perangkat, aplikasi, pelanggaran, sanksi, domain. **Unduh Excel lengkap** berisi lembar
Ringkasan · Sesi · Pelanggaran · Sanksi · Aplikasi · Domain · Koneksi detail · DNS detail; ada juga CSV dan cetak/PDF.

## Perangkat Hilang
![Perangkat hilang](img/09-perangkat-hilang.png)

Pantau akun/MAC/nama HP yang dilaporkan hilang. Bila perangkat muncul lagi di jaringan → notifikasi (dan Telegram) berisi IP,
jaringan, dan waktu. Lokasi GPS tidak bisa diketahui dari jaringan.

## Aturan Sanksi
![Aturan sanksi](img/10-aturan-sanksi.png)

Tingkat sanksi: jumlah kejadian dalam jendela waktu → peringatan, kecepatan diturunkan, putus sementara, atau putus sampai ditinjau.
Di sini juga tombol **mode UJI / AKTIF**. Mode UJI = hanya dicatat, router tidak menerima apa pun.

## Pengecualian
![Pengecualian](img/11-pengecualian.png)

Profil HotSpot, akun, atau MAC yang tidak dikenai sanksi (tetap tercatat). Ditampilkan juga pengecualian tetap
(`general.exempt_ips`, jaringan di luar `client_networks`).

## Izin VPN
![Izin VPN](img/12-izin-vpn.png)

VPN dilarang kecuali yang diberi izin berbatas waktu. Juga daftar domain mirip VPN yang terdeteksi dan tombol **Blokir**.

## Pengaturan
![Pengaturan](img/13-pengaturan.png)

Token & chat Telegram, jenis notifikasi, status pengambilan feed oleh router, dan **token feed** untuk skrip router tahap 2.

## Konfigurasi
![Konfigurasi](img/14-konfigurasi.png)

Snapshot konfigurasi router (hanya baca, tiap 30 menit): profil HotSpot, queue tree, rute default, address list, aturan firewall & DNS bertanda AGENT, interface.

## Status
![Status](img/15-status.png)

Kesehatan NetMon: koneksi API router, flush terakhir, ukuran database, masa simpan, jumlah baris per tabel.

## Audit
![Audit](img/16-audit.png)

Akses remote (Tailscale, SSH ke server, login router) dan jejak admin dashboard (login, pencarian, perubahan). Disimpan 90 hari.

## Portal: halaman "Hayo, cari apa?"
![Hayo](img/30-portal-hayo.png)

Muncul ketika perangkat klien membuka situs terblokir lewat HTTP. Menampilkan domain yang dicoba, nama/akun bila dikenali,
dan jumlah percobaan hari ini. Foto opsional di `netmon/static/hayo.jpg`; tanpa foto tampil kartu emoji 3D seperti di atas.
Halaman **peringatan** (untuk yang dikenai sanksi) memakai portal yang sama dan memiliki tombol "Saya mengerti".
