# Masalah umum

| Gejala | Penyebab & solusi |
|---|---|
| Grafik kosong, Status `router_api` galat | Cek `[router] host/user/password`, `/ip service` api di router `address=` IP server, user `netmon` grup `netmon-ro`. |
| Flow terakhir tidak bertambah | `/ip traffic-flow print` (enabled, interfaces), target ke IP:2055 server, `allowed_exporters` = IP sumber paket router, firewall server UDP 2055. Pengaman CPU bisa mematikan NetFlow saat CPU penuh — lihat log router `AGENT-NETMON CPU guard`. |
| Aturan RouterOS tidak berpengaruh / `find` kosong | RouterOS 6: nama interface bertanda hubung **wajib dikutip**: `find in-interface="vlan40-hotspot"`. |
| Setelah memindah IP ke port lain, muncul IP DHCP "dinamis" di interface lama | Fitur **Detect Internet** (`/interface detect-internet`) membuat DHCP client otomatis pada interface yang kehilangan IP. Matikan dulu: `detect-interface-list=none`. |
| Halaman peringatan/Hayo tidak muncul padahal NAT benar | Bila klien diberi routing-mark (load balance PCC), tambahkan route rule `dst-address=<IP server>/32 action=lookup-only-in-table table=main` (dibuat otomatis oleh `build_router.py`). Halaman hanya muncul untuk HTTP, bukan HTTPS. |
| Grafik ISP tidak menampilkan PPPoE | Nama interface PPPoE kadang berakhiran spasi; tulis apa adanya di `isp_interfaces`. NetMon mencocokkan nama tanpa spasi akhir. |
| Dashboard lambat saat pertama dibuka | Disk HDD + database besar. Hasil berat di-cache per 5 menit; pembukaan kedua cepat. Kurangi `retention_days` atau pakai SSD. |
| Collector kehilangan data saat disk sibuk | Pastikan `/etc/sysctl.d/70-netmon-udp.conf` (`net.core.rmem_max`) terpasang (`install.sh`). Jangan `VACUUM` database aktif. |
| Login dashboard ditolak 403 | IP Anda tidak ada di `[web] allowed_networks` (Tailscale: `100.64.0.0/10`). |
| Tampilan lama tetap muncul setelah update | Tekan Ctrl+F5; berkas statis memakai versi `?v=` otomatis. |
