"""Uji unit: jalankan `python3 -m unittest discover tests` dari folder proyek."""
import os, sys, tempfile, threading, time, unittest
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from netmon.flowparse import FlowParser, read_pcap_udp
from netmon import collector as col, db
from netmon.config import Config

FX = os.path.join(os.path.dirname(__file__), 'fixtures')


class WebCacheTests(unittest.TestCase):
    def test_concurrent_cold_reports_share_one_computation(self):
        from netmon.web import App

        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, 'netmon.conf')
            with open(path, 'w') as config:
                config.write(f'[general]\ndb_path={directory}/netmon.db\n[web]\nsecret=test-only\n')
            app = App(Config(path))
            ready = threading.Barrier(3)
            calls = []

            def calculate(connection):
                calls.append(connection)
                time.sleep(0.2)
                return connection.execute('SELECT 1').fetchone()[0]

            def request():
                ready.wait(timeout=3)
                return app.cached(('apps', 'now', 288), 1, calculate)

            with ThreadPoolExecutor(max_workers=3) as pool:
                results = list(pool.map(lambda _: request(), range(3)))
            self.assertEqual(results, [1, 1, 1])
            self.assertEqual(len(calls), 1)


class FlowTests(unittest.TestCase):
    def parse(self, name):
        fp, out = FlowParser(), []
        for src, port, pl in read_pcap_udp(os.path.join(FX, name)):
            out += [(port, r) for r in fp.parse(pl, exporter=src)]
        return fp, out

    def test_templates_and_nat(self):
        fp, recs = self.parse('ros6-traffic-flow.pcap')
        self.assertEqual(fp.stats['no_template'], 0)
        icmp = [r for p, r in recs if p == 2055 and r.get('proto') == 1 and r['bytes'] == 5000]
        up = [r for r in icmp if r['src_ip'] == '10.10.40.100'][0]
        down = [r for r in icmp if r['src_ip'] == '198.51.100.10'][0]
        self.assertEqual(up['nat_src_ip'], '198.51.100.1')
        self.assertEqual(down['dst_ip'], '198.51.100.1')          # pasca-NAT (IP publik)
        self.assertEqual(down['nat_dst_ip'], '10.10.40.100')   # IP klien asli tersedia di field NAT
        self.assertAlmostEqual(up['start'], down['start'], delta=2)

    def test_lan_only_both_directions(self):
        _, recs = self.parse('ros6-traffic-flow-lan-only.pcap')
        icmp = [r for _, r in recs if r.get('proto') == 1 and r['bytes'] >= 2800]
        self.assertEqual({r['src_ip'] for r in icmp}, {'10.10.40.100', '198.51.100.10'})


class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); conf = os.path.join(self.d, 'c.conf')
        open(conf, 'w').write(f'[general]\ndb_path={self.d}/t.db\nclient_networks=10.10.40.0/22\n[router]\nhost=\n')
        self.c = col.Collector(Config(conf))

    def test_flow_is_buffered_while_database_writer_is_busy(self):
        writing = threading.Event()
        release = threading.Event()
        record = {'src_ip': '10.10.40.10', 'dst_ip': '198.51.100.1',
                  'dst_port': 443, 'proto': 6, 'bytes': 128}

        def hold_writer(connection):
            writing.set()
            release.wait(3)

        with ThreadPoolExecutor(max_workers=2) as pool:
            writer = pool.submit(self.c.write, hold_writer)
            try:
                self.assertTrue(writing.wait(1))
                receiver = pool.submit(self.c.handle_flow, record)
                receiver.result(timeout=1)
                self.assertEqual(sum(flow[0] for flow in self.c.agg.values()), 128)
            finally:
                release.set()
            writer.result(timeout=1)
        self.c.flush()
        self.assertEqual(self.c.con.execute('SELECT SUM(bytes_up) FROM flows').fetchone()[0], 128)

    def test_attribution(self):
        now = time.time()
        self.c.handle_flow({'src_ip': '10.10.40.100', 'dst_ip': '1.2.3.4', 'nat_src_ip': '203.0.113.5', 'nat_dst_ip': '1.2.3.4',
                            'proto': 6, 'src_port': 40000, 'dst_port': 443, 'bytes': 100, 'packets': 1, 'start': now})
        self.c.handle_flow({'src_ip': '1.2.3.4', 'dst_ip': '203.0.113.5', 'nat_src_ip': '1.2.3.4', 'nat_dst_ip': '10.10.40.100',
                            'proto': 6, 'src_port': 443, 'dst_port': 40000, 'bytes': 5000, 'packets': 4, 'start': now})
        self.c.flush()
        r = self.c.con.execute('SELECT * FROM flows').fetchall()
        self.assertEqual(len(r), 1)
        self.assertEqual((r[0]['client_ip'], r[0]['remote_ip'], r[0]['remote_port'], r[0]['bytes_up'], r[0]['bytes_down']),
                         ('10.10.40.100', '1.2.3.4', 443, 100, 5000))

    def test_syslog(self):
        h = self.c.handle_syslog
        h('<174>Nov 24 08:03:35 Router query from 10.10.42.10: #5 slotgacor.com. A')
        h('<174>Nov 24 08:03:35 Router done query: #5 slotgacor.com 202.169.44.80')
        h('<174>Nov 24 08:03:36 Router dhcp4 assigned 10.10.42.10 to 02:00:00:00:00:01')
        h('<174>Nov 24 08:03:36 Router ->: 99990001 (10.10.42.10): logged in')
        h('<174>Nov 24 08:03:36 Router AGENT-PELANGGAR prerouting: in:vlan40-hotspot out:(unknown 0), src-mac 02:00:00:00:00:01, proto TCP (SYN), 10.10.42.10:41000->202.169.44.80:443, len 60')
        h('<174>Nov 24 08:13:36 Router ->: 99990001 (10.10.42.10): logged out: keepalive timeout')
        s = self.c.con.execute('SELECT * FROM sessions').fetchone()
        self.assertEqual((s['user'], s['ip'], s['mac']), ('99990001', '10.10.42.10', '02:00:00:00:00:01'))
        self.assertIsNotNone(s['end'])
        v = self.c.con.execute('SELECT * FROM violations').fetchone()
        self.assertEqual((v['ip'], v['dst'], v['dport'], v['kind']), ('10.10.42.10', '202.169.44.80', 443, 'situs'))
        self.assertEqual((v['name'], v['category']), ('slotgacor.com', 'situs'))

    def test_retention(self):
        old = int(time.time()) - 11 * 86400
        self.c.con.execute('INSERT INTO flows VALUES(?,?,?,?,?,?,?,?,?)', (old, '10.10.40.5', '1.1.1.1', 443, 6, 1, 1, 1, 1))
        self.c.con.execute('INSERT INTO violations(ts,kind,ip) VALUES(?,?,?)', (old, 'situs', '10.10.40.5'))
        self.c.con.commit()
        db.retention(self.c.con, 10)
        self.assertEqual(self.c.con.execute('SELECT COUNT(*) FROM flows').fetchone()[0], 0)
        self.assertEqual(self.c.con.execute('SELECT COUNT(*) FROM violations').fetchone()[0], 0)



class EngineTests(unittest.TestCase):
    def setUp(self):
        from netmon import engine
        self.E = engine
        self.d = tempfile.mkdtemp(); conf = os.path.join(self.d, 'c.conf')
        open(conf, 'w').write(f'[general]\ndb_path={self.d}/t.db\nclient_networks=10.10.40.0/22,10.10.30.0/24\n[router]\nhost=\n')
        self.cfg = Config(conf); self.con = db.connect(f'{self.d}/t.db'); self.eng = engine.Engine(self.cfg)
        now = self.now = int(time.time())
        self.con.execute("INSERT INTO users VALUES('99990001','MAHASISWA CONTOH','mahasiswa',?)", (now,))
        self.con.execute("INSERT INTO users VALUES('dosen01','DOSEN CONTOH','Dosen',?)", (now,))
        for u, ip in (('99990001', '10.10.42.10'), ('dosen01', '10.10.42.11')):
            self.con.execute("INSERT INTO sessions(source,user,ip,mac,start,last_seen) VALUES('hotspot',?,?,?,?,?)", (u, ip, '02:00:00:00:00:0' + ip[-1], now - 86400, now))
        self.con.commit()

    def viol(self, ip, n, cat='situs'):
        for i in range(n):
            self.con.execute('INSERT INTO violations(ts,kind,ip,category,name,intent) VALUES(?,?,?,?,?,?)', (self.now - 600 * i, 'situs', ip, cat, 'judi.example', 'aksi'))
        self.con.commit()

    def test_tiers_and_feed_modes(self):
        self.viol('10.10.42.10', 5)
        self.eng.evaluate(self.con, self.now); self.con.commit()
        s = self.con.execute('SELECT * FROM sanctions').fetchall()
        self.assertEqual([(x['person'], x['action'], x['test']) for x in s], [('99990001', 'blokir', 1)])  # hanya tingkat tertinggi (5x)
        self.assertNotIn('10.10.42.10', self.eng.feed(self.con, self.now))  # mode uji: router tidak menerima apa pun
        self.eng.evaluate(self.con, self.now + 60); self.con.commit()
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM sanctions').fetchone()[0], 1)  # tidak dijatuhkan ulang
        db.set_setting(self.con, 'mode', 'aktif'); self.con.execute('UPDATE sanctions SET test=0'); self.con.commit()
        f = self.eng.feed(self.con, self.now)
        self.assertTrue(f.startswith('NETMON1\n') and f.endswith('END\n'))
        self.assertIn('B 10.10.42.10 300', f); self.assertIn('P 10.10.42.10 300', f)

    def test_exempt_profile_and_admin(self):
        self.con.execute("INSERT INTO exemptions(kind,value) VALUES('profile','Dosen')"); self.con.commit()
        self.viol('10.10.42.11', 12)
        self.eng.evaluate(self.con, self.now); self.con.commit()
        r = self.con.execute('SELECT action FROM sanctions').fetchone()
        self.assertEqual(r['action'], 'dikecualikan')
        self.assertFalse(self.eng.is_client('10.10.10.29'))

    def test_iklan_not_counted_and_vpn_allow(self):
        self.viol('10.10.42.10', 4, 'iklan/aplikasi')
        self.eng.evaluate(self.con, self.now); self.con.commit()
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM sanctions').fetchone()[0], 0)
        self.viol('10.10.42.10', 3, 'vpn')
        self.con.execute("INSERT INTO vpn_allow(kind,value,reason,expires) VALUES('user','99990001','uji',?)", (self.now + 3600,)); self.con.commit()
        self.eng.evaluate(self.con, self.now); self.con.commit()
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM sanctions').fetchone()[0], 0)
        self.assertIn('V 10.10.42.10', self.eng.feed(self.con, self.now))

    def test_feed_size_and_ack(self):
        db.set_setting(self.con, 'mode', 'aktif')
        for i in range(400):
            ip = f'10.10.{40 + i // 250}.{i % 250 + 1}'
            self.con.execute("INSERT INTO sessions(source,user,ip,start,last_seen) VALUES('hotspot',?,?,?,?)", (f'u{i}', ip, self.now - 60, self.now))
            self.con.execute("INSERT INTO sanctions(person,action,start,end,test) VALUES(?,?,?,?,0)", (f'u{i}', 'peringatan', self.now, self.now + 3600))
        self.con.commit()
        f = self.eng.feed(self.con, self.now)
        self.assertLessEqual(len(f.encode()), 3810); self.assertTrue(f.endswith('END\n'))
        self.con.execute("UPDATE sanctions SET ack_ts=? WHERE person='u0'", (self.now,)); self.con.commit()
        self.assertIn('D P 10.10.40.1\n', self.eng.feed(self.con, self.now))

    def test_apps_device(self):
        from netmon import apps
        self.assertEqual(apps.app_of('api.mobilelegends.com')[0], 'Mobile Legends')
        self.assertEqual(apps.app_of('v16m.tiktokcdn.com')[0], 'TikTok')
        self.assertIsNone(apps.app_of('kampus.example'))
        self.assertTrue(apps.looks_vpn('api.supervpn.net')); self.assertFalse(apps.looks_vpn('vpn.microsoft.com'))
        self.assertEqual(apps.device_of('Infinix-NOTE-40'), 'Android (Infinix)')
        self.assertEqual(apps.device_of(None, 'Mozilla/5.0 (Linux; Android 13; SM-A145F Build/TP1A) Chrome/120'), 'Android (SM-A145F)')


if __name__ == '__main__':
    unittest.main()


class ViolationTests(unittest.TestCase):
    """Pelanggaran dinilai dari tindakan pengguna; CDN tidak boleh salah dianggap porno/judi."""
    def test_false_positives(self):
        from netmon.violation import analyse
        for n in ('ipv4-c001-hlp001-biznet-isp.1.oca.nflxvideo.net', 'd1rr9ofe14xxx2.cloudfront.net', 'pagepoker.line-scdn.net', 'essex.ac.uk'):
            self.assertNotEqual(analyse('situs', n)[0], 'situs', n)

    def test_sites_counted(self):
        from netmon.violation import analyse
        for n in ('www.xnxx.com', 'qq288pmk.com', 'slot-gacor88.xyz', 'freestrip.chat'):
            self.assertEqual(analyse('situs', n)[::2], ('situs', 'aksi'), n)

    def test_vpn_action_vs_background(self):
        from netmon.violation import analyse
        self.assertEqual(analyse('situs', 'api.cloudflareclient.com'), ('vpn', 'Cloudflare WARP / 1.1.1.1', 'aksi'))
        self.assertEqual(analyse('situs', 'authentication.urban-vpn.com')[2], 'aksi')
        for n in ('tkda.mossturbo.com', 'adx.mossturbo.com', 'analytics-toolbar.urban-vpn.com'):
            self.assertEqual(analyse('situs', n)[::2], ('vpn_latar', 'latar'), n)
        self.assertEqual(analyse('vpn', None, '162.159.192.8', 2408, 'UDP'), ('vpn', 'Cloudflare WARP', 'aksi'))
        self.assertEqual(analyse('situs', 'ssdk-sg.pangle.io')[2], 'latar')
