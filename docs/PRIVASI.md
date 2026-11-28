# Privasi & etika

- NetMon hanya mencatat **metadata**: waktu, IP, MAC, akun HotSpot, nama perangkat dari DHCP, domain yang diminta (DNS),
  IP/port tujuan, dan jumlah data. **Isi pesan, password, dan isi halaman HTTPS tidak pernah dibaca.**
- Nama domain dari cache DNS untuk IP CDN hanyalah *kemungkinan*, bukan bukti. Tampilkan sebagai petunjuk.
- Data dihapus otomatis setelah `retention_days`. Audit akses admin disimpan 90 hari.
- Batasi akses dashboard (`allowed_networks`, Tailscale ACL) dan beri akun hanya kepada petugas yang berwenang.
  Setiap login dan pencarian tercatat di menu Audit.
- Umumkan kepada pengguna jaringan bahwa pemakaian internet dicatat sesuai kebijakan instansi Anda.
- Jangan unggah database, `netmon.conf`, token feed, token Telegram, atau screenshot data asli ke repo publik.
- Mulai dari **mode UJI**. Aktifkan sanksi hanya setelah aturan diuji dan disetujui pimpinan.
