"""Simulator uji lokal: kirim NetFlow v9 (template sama dengan RouterOS 6 template 256) + syslog ke collector,
dan isi tabel users/dns_map contoh. JANGAN dipakai di server produksi."""
import argparse, random, socket, struct, sys, time, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from netmon import db
from netmon.config import Config

# urutan field template 256 RouterOS 6 (hasil tangkapan CHR, lihat tests/fixtures)
T256 = [(21, 4), (22, 4), (2, 4), (1, 4), (10, 4), (14, 4), (8, 4), (12, 4), (4, 1), (5, 1), (7, 2), (11, 2), (15, 4),
        (13, 1), (9, 1), (6, 1), (34, 4), (35, 1), (80, 6), (56, 6), (57, 6), (81, 6), (225, 4), (226, 4), (227, 2), (228, 2)]
PUB = '203.0.113.5'
SITES = {'157.240.15.40': 'instagram.com', '142.251.155.120': 'youtube.com', '172.217.118.4': 'google.com',
         '43.169.50.10': 'tiktokv.com', '104.16.132.229': 'cloudflare.com', '8.211.21.55': 'shopee.co.id', '10.10.99.6': 'kampus.example'}
USERS = [('99990001', 'MAHASISWA CONTOH 1', 'mahasiswa', '10.10.42.10', '02:00:00:00:00:01'),
         ('99990002', 'MAHASISWA CONTOH 2', 'mahasiswa', '10.10.42.10', '02:00:00:00:00:02'),
         ('99990003', 'MAHASISWA CONTOH 3', 'mahasiswa', '10.10.43.20', '02:00:00:00:00:03')]


def ip4(s): return socket.inet_aton(s)


def tmpl_packet(seq, uptime, now):
    body = struct.pack('!HH', 256, len(T256)) + b''.join(struct.pack('!HH', f, l) for f, l in T256)
    fs = struct.pack('!HH', 0, 4 + len(body)) + body
    return struct.pack('!HHIIII', 9, 1, uptime, now, seq, 0) + fs


def rec(uptime, src, dst, sport, dport, proto, nbytes, pk, nsrc, ndst, nsport, ndport):
    v = {21: uptime - 1000, 22: uptime - 20000, 2: pk, 1: nbytes, 10: 2, 14: 3, 8: ip4(src), 12: ip4(dst), 4: proto, 5: 0,
         7: sport, 11: dport, 15: ip4('0.0.0.0'), 13: 0, 9: 0, 6: 0, 34: 0, 35: 0, 80: b'\0' * 6, 56: b'\0' * 6, 57: b'\0' * 6, 81: b'\0' * 6,
         225: ip4(nsrc), 226: ip4(ndst), 227: nsport, 228: ndport}
    out = b''
    for f, l in T256:
        x = v[f]; out += x if isinstance(x, bytes) else x.to_bytes(l, 'big')
    return out


def data_packet(seq, uptime, now, recs):
    body = b''.join(recs); pad = (-len(body)) % 4
    fs = struct.pack('!HH', 256, 4 + len(body) + pad) + body + b'\0' * pad
    return struct.pack('!HHIIII', 9, len(recs), uptime, now, seq, 0) + fs


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('-c', '--config'); ap.add_argument('--minutes', type=int, default=3)
    a = ap.parse_args(); cfg = Config(a.config)
    con = db.connect(cfg.get('general', 'db_path')); now = int(time.time())
    con.executemany('INSERT OR REPLACE INTO users VALUES(?,?,?,?)', [(u, c, p, now) for u, c, p, _, _ in USERS])
    con.executemany('INSERT OR REPLACE INTO dns_map VALUES(?,?,?)', [(ip, n, now) for ip, n in SITES.items()])
    con.commit()
    fh, fp = cfg.hostport('collector', 'flow_listen'); sh, sp = cfg.hostport('collector', 'syslog_listen')
    fh = '127.0.0.1' if fh == '0.0.0.0' else fh; sh = '127.0.0.1' if sh == '0.0.0.0' else sh
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); seq = 0; uptime = 5_000_000
    syslog = lambda m: s.sendto(f'<174>{time.strftime("%b %d %H:%M:%S")} Router {m}'.encode(), (sh, sp))
    for u, c, p, ip, mac in USERS:
        syslog(f'dhcp4 assigned {ip} to {mac}'); syslog(f'{u} ({ip}): logged in')
    s.sendto(tmpl_packet(seq, uptime, int(time.time())), (fh, fp))
    end = time.time() + a.minutes * 60
    while time.time() < end:
        seq += 1; uptime += 2000; rs = []
        for u, c, p, ip, mac in USERS:
            for _ in range(3):
                rip = random.choice(list(SITES)); sp_ = random.randint(30000, 60000); n = random.randint(2000, 400000)
                rs.append(rec(uptime, ip, rip, sp_, 443, 6, n // 8, n // 1400 + 1, PUB, rip, sp_, 443))      # unggah
                rs.append(rec(uptime, rip, PUB, 443, sp_, 6, n, n // 1400 + 1, rip, ip, 443, sp_))            # unduh (pasca-NAT)
        s.sendto(data_packet(seq, uptime, int(time.time()), rs), (fh, fp))
        if random.random() < 0.15:
            syslog(f'AGENT-PELANGGAR prerouting: in:vlan40-hotspot out:(unknown 0), src-mac 02:00:00:00:00:01, proto TCP (SYN), 10.10.42.10:41000->202.169.44.80:443, len 60')
        if random.random() < 0.05:
            syslog(f'AGENT-PELANGGAR-VPN prerouting: in:vlan40-hotspot out:(unknown 0), src-mac 02:00:00:00:00:03, proto UDP, 10.10.43.20:5000->162.159.192.1:2408, len 80')
        if seq % 20 == 0:
            s.sendto(tmpl_packet(seq, uptime, int(time.time())), (fh, fp))
        time.sleep(2)
    syslog(f'99990003 (10.10.43.20): logged out: keepalive timeout')
    print('simulasi selesai, paket', seq)


if __name__ == '__main__':
    main()
