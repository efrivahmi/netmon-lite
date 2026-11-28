"""Isi database NetMon dengan data CONTOH (bukan data asli) untuk mencoba tampilan dan membuat screenshot dokumentasi.

Pakai:  python3 tools/seed_demo.py -c var/demo.conf [--users 60] [--hours 24]
Semua nama, akun, IP, dan MAC di sini rekaan: akun demoNNN, "Mahasiswa Contoh NN", MAC 02:00:..., IP dari client_networks.
Jangan dijalankan pada database produksi.
"""
import argparse, ipaddress, json, math, os, random, sys, time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from netmon import db  # noqa: E402
from netmon.config import Config  # noqa: E402

SITES = [('youtube.com', '142.250.4.91', 'video'), ('googlevideo.com', '142.250.4.100', 'video'), ('tiktokv.com', '43.169.50.10', 'sosial'),
         ('instagram.com', '157.240.13.35', 'sosial'), ('whatsapp.net', '157.240.13.54', 'chat'), ('google.com', '142.250.4.138', 'umum'),
         ('zoom.us', '170.114.52.2', 'meeting'), ('meet.google.com', '142.250.4.113', 'meeting'), ('shopee.co.id', '8.211.21.55', 'belanja'),
         ('spotify.com', '35.186.224.25', 'musik'), ('github.com', '20.205.243.166', 'umum'), ('cloudflare.com', '104.16.132.229', 'umum')]
BAD = [('slotgacor.com', 'judi'), ('situs-dewasa.example', 'porno')]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('-c', '--config', required=True)
    ap.add_argument('--users', type=int, default=60); ap.add_argument('--hours', type=int, default=24)
    a = ap.parse_args(); cfg = Config(a.config); rnd = random.Random(7)
    c = db.connect(cfg.get('general', 'db_path'))
    now = int(time.time()); t0 = now - a.hours * 3600; B = cfg.int('general', 'bucket_seconds')
    nets = cfg.nets('general', 'client_networks') or [ipaddress.ip_network('10.10.40.0/22')]
    hosts = list(nets[0].hosts())[50:50 + a.users]
    users = []
    for i in range(a.users):
        u = f'demo{i + 1:03d}'; prof = 'Dosen' if i % 12 == 0 else 'mahasiswa'
        name = ('Dosen Contoh ' if prof == 'Dosen' else 'Mahasiswa Contoh ') + f'{i + 1:02d}'
        users.append((u, name, prof, str(hosts[i]), '02:00:00:00:%02x:%02x' % (i // 256, i % 256), f'HP-Contoh-{i + 1:02d}'))
    c.executemany('INSERT OR REPLACE INTO users(user,comment,profile,updated) VALUES(?,?,?,?)', [(u, n, p, now) for u, n, p, *_ in users])
    load = lambda t: max(0.05, math.sin(math.pi * (((t + 7 * 3600) % 86400) / 3600 - 7) / 10)) if 7 <= ((t + 7 * 3600) % 86400) / 3600 <= 17 else 0.05
    # metrik per menit
    isp = cfg.list('router', 'isp_interfaces') or ['ether1', 'pppoe-out1']; hs = cfg.get('router', 'hotspot_interface').strip()
    rows = []
    for t in range(t0 - t0 % 60, now, 60):
        L = load(t) + rnd.uniform(-0.04, 0.04); L = min(1, max(0.02, L))
        rows += [(t, 'cpu', round(20 + 60 * L)), (t, 'cpu0_load', round(min(100, 15 + 85 * L))), (t, 'cpu1_load', round(5 + 50 * L)),
                 (t, 'hotspot_active', round(a.users * 4 * L)), (t, 'mem_free_mb', 900 - 50 * L)]
        for j, n in enumerate(isp[:2]):
            k = 'if_' + n.strip().replace(' ', '_'); rows += [(t, k + '_rx_mbps', (120 if j == 0 else 55) * L), (t, k + '_tx_mbps', (14 if j == 0 else 7) * L)]
        if hs:
            k = 'if_' + hs.replace(' ', '_'); rows += [(t, k + '_rx_mbps', 15 * L), (t, k + '_tx_mbps', 150 * L)]
    c.executemany('INSERT OR REPLACE INTO metrics(ts,key,value) VALUES(?,?,?)', rows)
    # sesi, flow, DNS, pelanggaran
    c.executemany('INSERT OR REPLACE INTO dns_map(ip,name,last_seen) VALUES(?,?,?)', [(ip, d, now) for d, ip, _ in SITES])
    flows, dns, sess, ev, viol = [], [], [], [], []
    for i, (u, name, prof, ip, mac, host) in enumerate(users):
        start = t0 + rnd.randint(0, 3 * 3600) + 8 * 3600 % (a.hours * 3600 or 1)
        start = min(start, now - 3600); end = None if i % 3 else min(now - 600, start + rnd.randint(2, 6) * 3600)
        sess.append(('hotspot', u, name, ip, mac, None, start, end or now, end)); sess.append(('dhcp', None, None, ip, mac, host, start, end or now, end))
        ev.append((start, 'login', u, ip, mac, 'demo')); fav = rnd.sample(SITES, 5)
        for b in range(start - start % B, (end or now), B):
            if rnd.random() > 0.55 + 0.4 * load(b):
                continue
            for d, rip, cat in fav[:rnd.randint(1, 5)]:
                down = int(rnd.uniform(0.2, 25) * 1048576 * (3 if cat == 'video' else 1)); flows.append((b, ip, rip, 443, 6, down // 12, down, down // 900 + 1, rnd.randint(1, 12)))
                dns.append((b, ip, d, 'A', rnd.randint(1, 20), 0, b + 5, b + B - 5))
        if i % 9 == 4:
            for k in range(rnd.randint(1, 4)):
                ts = start + rnd.randint(60, 7200); d, cat = BAD[k % 2]
                viol.append((ts, 'situs', ip, mac, '202.169.44.80', 443, 'TCP', 'demo', d, cat, u, None, 'aksi', None))
                dns.append((ts - ts % B, ip, d, 'A', 2, 1, ts, ts))
        if i % 15 == 7:
            ts = start + 1800; viol.append((ts, 'vpn', ip, mac, '162.159.192.1', 2408, 'UDP', 'demo', 'engage.cloudflareclient.com', 'vpn', u, 'Cloudflare WARP', 'aksi', None))
    c.executemany('INSERT INTO sessions(source,user,name,ip,mac,host,start,last_seen,end) VALUES(?,?,?,?,?,?,?,?,?)', sess)
    c.executemany('INSERT OR IGNORE INTO flows VALUES(?,?,?,?,?,?,?,?,?)', flows)
    c.executemany('INSERT OR REPLACE INTO dns_queries VALUES(?,?,?,?,?,?,?,?)', dns)
    c.executemany('INSERT INTO events(ts,kind,user,ip,mac,detail) VALUES(?,?,?,?,?,?)', ev)
    c.executemany('INSERT INTO violations(ts,kind,ip,mac,dst,dport,proto,raw,name,category,person,app,intent,evidence) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)', viol)
    # snapshot konfigurasi router (contoh)
    snap = {'profiles': [{'name': 'mahasiswa', 'rate-limit': '', 'shared-users': '2', 'keepalive-timeout': '15m', 'address-list': ''},
                         {'name': 'Dosen', 'rate-limit': '', 'shared-users': '5', 'keepalive-timeout': '15m', 'address-list': ''}],
            'queue_tree': [{'name': 'HOTSPOT-DOWNLOAD', 'parent': 'global', 'packet-mark': '', 'limit-at': '0', 'max-limit': '300M', 'priority': '8', 'queue': 'default', 'disabled': 'false'},
                           {'name': 'HS-REALTIME-DOWN', 'parent': 'HOTSPOT-DOWNLOAD', 'packet-mark': 'hs-realtime-down', 'limit-at': '60M', 'max-limit': '200M', 'priority': '1', 'queue': 'pcq-download-default', 'disabled': 'false'}],
            'routes': [{'comment': 'ISP 1', 'gateway': '192.168.1.1', 'distance': '1', 'routing-mark': '', 'active': 'true', 'disabled': 'false'},
                       {'comment': 'ISP 2', 'gateway': 'pppoe-out1', 'distance': '2', 'routing-mark': '', 'active': 'false', 'disabled': 'false'}],
            'address_lists': {'AGENT-BLOK-EXEMPT': 3, 'AGENT-BLOK-VPN': 120, 'AGENT-PERINGATAN': 0},
            'filter_agent': [{'comment': 'AGENT contoh: blok DoH', 'chain': 'forward', 'action': 'reject', 'packets': '1234', 'disabled': 'false'}],
            'dns_static_agent': [{'comment': 'AGENT contoh: blok judi', 'regexp': '.*slot.*', 'name': '', 'address': '202.169.44.80', 'disabled': 'false'}],
            'interfaces': [{'name': n.strip(), 'type': 'ether', 'running': 'true', 'disabled': 'false', 'comment': 'ISP'} for n in isp] +
                          ([{'name': hs, 'type': 'vlan', 'running': 'true', 'disabled': 'false', 'comment': 'HotSpot'}] if hs else []), 'resource': [{}]}
    c.execute('INSERT OR REPLACE INTO snapshots(name,ts,data) VALUES(?,?,?)', ('router_config', now, json.dumps(snap)))
    c.executemany('INSERT OR REPLACE INTO status(key,value,ts) VALUES(?,?,?)', [('router_api', 'ok (data contoh)', now), ('router_uptime', '12d3h', now), ('last_flush', 'contoh', now)])
    c.execute("INSERT INTO watch(kind,value,note,admin,created,active,last_seen_ts,last_ip) VALUES('user','demo005','contoh: HP dilaporkan hilang','admin',?,1,?,?)", (now - 86400, now - 600, users[4][3]))
    c.execute("INSERT OR IGNORE INTO exemptions(kind,value,reason,admin,created) VALUES('profile','Dosen','contoh: dosen tidak dikenai sanksi','admin',?)", (now,))
    c.execute("INSERT INTO vpn_allow(kind,value,reason,expires,admin,created) VALUES('user','demo012','contoh: tugas riset',?,'admin',?)", (now + 7 * 86400, now))
    c.executemany('INSERT INTO audit(ts,admin,ip,action,detail) VALUES(?,?,?,?,?)', [(now - 900, 'admin', '127.0.0.1', 'login', 'contoh'), (now - 600, 'admin', '127.0.0.1', 'cari', 'demo005')])
    c.execute("INSERT INTO remote_access(ts,kind,src,dst,dport,detail) VALUES(?,?,?,?,?,?)", (now - 1200, 'tailscale', '100.64.0.5', 'router', 8291, 'contoh'))
    c.commit()
    print(f'data contoh: {len(users)} pengguna, {len(flows)} baris flow, {len(viol)} pelanggaran')


if __name__ == '__main__':
    main()
