"""Pembuat skrip RouterOS 6 untuk tahap 2 NetMon (opsional): sanksi dari NetMon ke router.

Tahap 1 (wajib, hanya mengirim data) ada di router/apply-netmon.rsc.template.
Tahap 2 ini menambah: halaman peringatan, putus internet / kecepatan diturunkan untuk pelanggar, izin VPN,
blokir domain VPN baru, pencatatan DNS & login router. Semua daftar diisi skrip NETMON-FEED tiap menit dari NetMon.
Mode UJI di NetMon = daftar kosong (tidak ada yang dikenai sanksi).

Pakai:
  python3 router/build_router.py --token TOKEN_FEED --server 10.10.99.10 \
      --net hs:10.10.40.0/22:HOTSPOT-DOWNLOAD:HOTSPOT-UPLOAD --net staf:10.10.30.0/24:STAF-DOWNLOAD:STAF-UPLOAD > tahap2.rsc
  python3 router/build_router.py rollback > rollback-tahap2.rsc
  --net  kode:subnet[:induk-queue-unduh:induk-queue-unggah]  (tanpa induk queue = sanksi "lambat" tidak dipasang untuk subnet itu)
  --blockpage-list NAMA   address-list IP halaman blokir (mis. TrustPositif) agar HTTP ke sana dialihkan ke halaman "Hayo" NetMon
Token feed ada di NetMon menu Pengaturan; JANGAN simpan file .rsc hasil (berisi token) di repo.
Uji dulu di CHR (RouterOS 6.49) sebelum dipasang di router sungguhan."""
import argparse, ipaddress, sys

TAG = 'AGENT-NETMON-T2'


def ros_str(s):
    """Jadikan teks script RouterOS satu string berkutip (untuk source=...)."""
    out = s.strip('\n').replace('\\', '\\\\').replace('"', '\\"').replace('$', '\\$').replace('?', '\\?').replace('\n', '\\n')
    return f'"{out}"'


FEED = r'''
:global nmFail
:if ([:typeof $nmFail] = "nothing") do={:set nmFail 0}
:local d ""
:do {:set d ([/tool fetch url="http://__VM__:8090/feed?k=__TOKEN__" output=user as-value]->"data")} on-error={:set d ""}
:if ([:pick $d 0 8] != "NETMON1\n" || [:typeof [:find $d "\nEND\n" -1]] = "nil") do={
  :set nmFail ($nmFail + 1)
  :if ($nmFail = 3) do={/ip firewall nat disable [find comment~"^__TAG__"]; :log warning "AGENT-NETMON feed gagal 3x: pengalihan HTTP ke VM dimatikan sementara"}
} else={
  :if ($nmFail >= 3) do={/ip firewall nat enable [find comment~"^__TAG__" and !(comment~"cadangan")]; :log info "AGENT-NETMON feed pulih"}
  :set nmFail 0
  :local lists {"P"="AGENT-PERINGATAN";"B"="AGENT-SANKSI-BLOK";"L1"="AGENT-SANKSI-1M";"L2"="AGENT-SANKSI-2M";"L5"="AGENT-SANKSI-5M";"V"="AGENT-BLOK-EXEMPT";"X"="AGENT-BLOK-VPN"}
  :local pos 8
  :local len [:len $d]
  :local n 0
  :while ($pos < $len && $n < 300) do={
    :local e [:find $d "\n" ($pos - 1)]
    :if ([:typeof $e] = "nil") do={:set e $len}
    :local line [:pick $d $pos $e]
    :set pos ($e + 1)
    :set n ($n + 1)
    :if ($line = "END") do={:set pos $len} else={
      :local s1 [:find $line " " -1]
      :local code [:pick $line 0 $s1]
      :local rest [:pick $line ($s1 + 1) [:len $line]]
      :local s2 [:find $rest " " -1]
      :local a [:pick $rest 0 $s2]
      :local b [:pick $rest ($s2 + 1) [:len $rest]]
      :local del false
      :if ($code = "D") do={:set del true; :set code $a; :set a $b; :set b "60"}
      :local l ($lists->$code)
      :local ip [:toip $a]
      :if ([:typeof $l] = "str" && [:typeof $ip] = "ip") do={
        :local ok false
        :if ($code = "X") do={
          :set ok true
          :if (($ip & 255.0.0.0) = 10.0.0.0 || ($ip & 255.240.0.0) = 172.16.0.0 || ($ip & 255.255.0.0) = 192.168.0.0) do={:set ok false}
          :if (($ip & 255.192.0.0) = 100.64.0.0 || ($ip & 255.0.0.0) = 127.0.0.0 || ($ip & 255.0.0.0) = 0.0.0.0) do={:set ok false}
          :if (($ip & 224.0.0.0) = 224.0.0.0) do={:set ok false}
        } else={
          __CLIENT_CHECK__
          :if ($ok && $code != "V") do={
            :if ([:len [/ip firewall address-list find where list="AGENT-BLOK-EXEMPT" and address=$a and !(comment="AGENT-NETMON-FEED")]] > 0) do={:set ok false}
          }
        }
        :if ($ok) do={
          :local tl ({$l})
          :if ([:pick $code 0 1] = "L") do={:set tl ({$l;"AGENT-SANKSI-LAMBAT"})}
          :foreach x in=$tl do={
            :local f [/ip firewall address-list find where list=$x and address=$a]
            :if ($del) do={
              :foreach i in=$f do={:if ([/ip firewall address-list get $i comment] = "AGENT-NETMON-FEED") do={/ip firewall address-list remove $i}}
            } else={
              :local t [:tonum $b]
              :if ($t < 60) do={:set t 60}
              :if ($t > 3600) do={:set t 3600}
              :if ([:len $f] = 0) do={
                /ip firewall address-list add list=$x address=$a timeout=[:totime $t] comment="AGENT-NETMON-FEED"
              } else={
                :foreach i in=$f do={:if ([/ip firewall address-list get $i comment] = "AGENT-NETMON-FEED") do={/ip firewall address-list set $i timeout=[:totime $t]}}
              }
            }
          }
        }
      }
    }
  }
}
'''

GUARD = r'''
:global nmHi
:global nmLo
:if ([:typeof $nmHi] = "nothing") do={:set nmHi 0}
:if ([:typeof $nmLo] = "nothing") do={:set nmLo 0}
:local c [/system resource cpu get [find cpu="cpu0"] load]
:if ($c >= 97) do={:set nmHi ($nmHi + 1); :set nmLo 0} else={:set nmHi 0; :if ($c < 88) do={:set nmLo ($nmLo + 1)} else={:set nmLo 0}}
:if ($nmHi >= 3 && [/ip traffic-flow get enabled]) do={/ip traffic-flow set enabled=no; :log warning "AGENT-NETMON CPU guard: traffic-flow dimatikan (cpu0 >= 97% 3 menit)"; :set nmHi 0}
:if ($nmLo >= 10 && ![/ip traffic-flow get enabled]) do={/ip traffic-flow set enabled=yes; :log info "AGENT-NETMON CPU guard: traffic-flow dinyalakan (cpu0 < 88% 10 menit)"; :set nmLo 0}
'''


def build(a):
    nets = []
    for spec in a.net:
        p = spec.split(':'); code, net = p[0], ipaddress.ip_network(p[1], strict=False)
        nets.append((code, str(net), p[2] if len(p) > 2 else '', p[3] if len(p) > 3 else ''))
    if not nets:
        sys.exit('minimal satu --net kode:subnet')
    check = ' || '.join(f'($ip in {n})' for _, n, _, _ in nets)
    feed = FEED.replace('__VM__', a.server).replace('__TOKEN__', a.token).replace('__TAG__', TAG).replace('__CLIENT_CHECK__', f':if ({check}) do={{:set ok true}}')
    L = [f'# {TAG}: tahap 2 NetMon (sanksi). Dibuat oleh router/build_router.py. Uji di CHR dulu.',
         f':if ([:len [/system script find name=NETMON-FEED]] > 0) do={{:error "{TAG} sudah terpasang - rollback dulu"}}',
         '# 1. pencatatan DNS per perangkat + login router (audit) ke NetMon',
         ':if ([:len [/system logging find where action=netmon and topics~"dns"]] = 0) do={/system logging add topics=dns,!packet action=netmon}',
         '/system logging add topics=account action=netmon',
         '# 2. pengaman CPU: NetFlow dimatikan bila cpu0 >= 97% 3 menit, dinyalakan lagi < 88% 10 menit',
         f':if ([:len [/system script find name=AGENT-NETMON-CPU-GUARD]] = 0) do={{/system script add name=AGENT-NETMON-CPU-GUARD policy=read,write,test}}',
         f'/system script set [find name=AGENT-NETMON-CPU-GUARD] source={ros_str(GUARD)}']
    for n in (1, 2, 5):
        L += [f'/queue type add name=AGENT-SANKSI-{n}M-DOWN kind=pcq pcq-rate={n}M pcq-classifier=dst-address',
              f'/queue type add name=AGENT-SANKSI-{n}M-UP kind=pcq pcq-rate={n}M pcq-classifier=src-address']
        for code, net, pd, pu in nets:
            if pd and pu:
                L += [f'/queue tree add name=AGENT-SANKSI-{code.upper()}-{n}M-DOWN parent={pd} packet-mark=sanksi-{code}-{n}m-down queue=AGENT-SANKSI-{n}M-DOWN priority=8 comment="{TAG}"',
                      f'/queue tree add name=AGENT-SANKSI-{code.upper()}-{n}M-UP parent={pu} packet-mark=sanksi-{code}-{n}m-up queue=AGENT-SANKSI-{n}M-UP priority=8 comment="{TAG}"']
    L += ['# 3. kecepatan diturunkan (mangle -> queue tree PCQ di bawah induk yang diberikan)',
          f'/ip firewall mangle add chain=forward action=jump jump-target=agent-sanksi src-address-list=AGENT-SANKSI-LAMBAT comment="{TAG} sanksi lambat unggah"',
          f'/ip firewall mangle add chain=forward action=jump jump-target=agent-sanksi dst-address-list=AGENT-SANKSI-LAMBAT comment="{TAG} sanksi lambat unduh"']
    for n in (1, 2, 5):
        for code, net, pd, pu in nets:
            if pd and pu:
                L += [f'/ip firewall mangle add chain=agent-sanksi action=mark-packet new-packet-mark=sanksi-{code}-{n}m-up passthrough=no src-address={net} src-address-list=AGENT-SANKSI-{n}M comment="{TAG}"',
                      f'/ip firewall mangle add chain=agent-sanksi action=mark-packet new-packet-mark=sanksi-{code}-{n}m-down passthrough=no dst-address={net} dst-address-list=AGENT-SANKSI-{n}M comment="{TAG}"']
    L += ['# 4. internet diputus: hanya halaman peringatan yang bisa dibuka (pindahkan kedua aturan ini ke ATAS aturan accept umum Anda)',
          f'/ip firewall filter add chain=forward action=accept protocol=tcp src-address-list=AGENT-SANKSI-BLOK dst-address={a.server} dst-port=8090 comment="{TAG} putus: izinkan halaman peringatan"',
          f'/ip firewall filter add chain=forward action=reject reject-with=icmp-admin-prohibited src-address-list=AGENT-SANKSI-BLOK comment="{TAG} putus internet pelanggar"',
          '# 5. HTTP pelanggar -> halaman peringatan NetMon',
          f'/ip firewall nat add chain=dstnat action=dst-nat to-addresses={a.server} to-ports=8090 protocol=tcp src-address-list=AGENT-PERINGATAN dst-port=80 comment="{TAG} peringatan"']
    if a.blockpage_list:
        L += [f'/ip firewall nat add chain=dstnat action=dst-nat to-addresses={a.server} to-ports=8090 protocol=tcp dst-address-list={a.blockpage_list} dst-port=80 comment="{TAG} halaman Hayo"']
    L += ['# 6. NetMon harus bisa dijangkau walau trafik klien diberi routing-mark (load balance PCC)',
          f'/ip route rule add dst-address={a.server}/32 action=lookup-only-in-table table=main comment="{TAG} ke server NetMon"',
          '# 7. pengambil daftar dari NetMon tiap menit',
          f'/system script add name=NETMON-FEED policy=read,write,test comment="{TAG}" source={ros_str(feed)}',
          f'/system scheduler add name=NETMON-FEED interval=1m on-event=NETMON-FEED policy=read,write,test comment="{TAG}"',
          '# 8. pelucut uji: 30 menit setelah dipasang semua aturan baru DINONAKTIFKAN, kecuali scheduler ini dihapus setelah verifikasi',
          f'/system scheduler add name=NETMON-DISARM-T2 interval=30m policy=read,write,test comment="{TAG} hapus untuk konfirmasi" on-event={ros_str(DISARM)}']
    return '\n'.join(L) + '\n'


DISARM = f'''
/ip firewall nat disable [find comment~"^{TAG}"]
/ip firewall filter disable [find comment~"^{TAG}"]
/ip firewall mangle disable [find comment~"^{TAG}"]
/system scheduler disable [find name=NETMON-FEED]
:log warning "NetMon tahap 2 dinonaktifkan pelucut (belum dikonfirmasi)"
/system scheduler remove [find name=NETMON-DISARM-T2]
'''

ROLLBACK = f'''# Rollback {TAG}
/system scheduler remove [find name=NETMON-FEED]
/system scheduler remove [find name=NETMON-DISARM-T2]
/system script remove [find name=NETMON-FEED]
/ip firewall nat remove [find comment~"^{TAG}"]
/ip firewall filter remove [find comment~"^{TAG}"]
/ip firewall mangle remove [find comment~"^{TAG}"]
/ip route rule remove [find comment~"^{TAG}"]
/queue tree remove [find comment~"^{TAG}"]
/queue type remove [find name~"^AGENT-SANKSI-"]
/ip firewall address-list remove [find comment="AGENT-NETMON-FEED"]
/system logging remove [find where action=netmon and topics~"account"]
/system logging remove [find where action=netmon and topics~"dns"]
'''

if __name__ == '__main__':
    if sys.argv[1:2] == ['rollback']:
        sys.stdout.write(ROLLBACK); sys.exit()
    ap = argparse.ArgumentParser(description='Skrip RouterOS tahap 2 NetMon')
    ap.add_argument('--token', required=True); ap.add_argument('--server', required=True, help='IP server NetMon')
    ap.add_argument('--net', action='append', default=[], help='kode:subnet[:induk-unduh:induk-unggah]')
    ap.add_argument('--blockpage-list', default='', help='address-list IP halaman blokir untuk dialihkan ke halaman Hayo')
    sys.stdout.write(build(ap.parse_args()))
