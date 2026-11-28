"""netmon-collector: menerima Traffic Flow + syslog dari MikroTik, polling API read-only, simpan ke SQLite."""
import signal, argparse, ipaddress, json, logging, re, socket, threading, time
from collections import defaultdict

from . import db, engine as eng
from .config import Config
from .flowparse import FlowParser
from .routeros_api import RouterOS

log = logging.getLogger('netmon.collector')

RE_LOGIN = re.compile(r'(?:->:\s*)?(?P<user>[^\s()]+) \((?P<ip>\d+\.\d+\.\d+\.\d+)\): (?P<act>logged in|logged out|login failed)(?::\s*(?P<reason>.*))?')
RE_DHCP = re.compile(r'(?P<srv>\S+) (?P<act>assigned|deassigned) (?P<ip>\d+\.\d+\.\d+\.\d+) (?:to|from) (?P<mac>[0-9A-Fa-f:]{17})')
RE_DNSQ = re.compile(r'(?:dns )?query from (?P<ip>\d+\.\d+\.\d+\.\d+): #(?P<id>\d+) (?P<name>\S+?)\.? (?P<qt>\w+)(?: \(\d+\))?\s*$')
RE_DNSD = re.compile(r'(?:dns )?done query: #(?P<id>\d+) (?P<name>\S+) (?P<ans>\S+)')
BLOCK_IPS = {'202.169.44.80'}
from .violation import AD_HINTS, analyse, classify  # noqa: E402,F401 (classify dipakai modul lain)


RE_ROUTER_LOGIN = re.compile(r'user (?P<user>\S+) (?P<act>logged in|logged out|login failure)(?: for user \S+)? from (?P<ip>[\d.:a-fA-F]+) via (?P<via>\S+)')
RE_UFW = re.compile(r'\[UFW ALLOW\] IN=(?P<in>\S*) OUT=(?P<out>\S*).*? SRC=(?P<src>\S+) DST=(?P<dst>\S+).*? PROTO=(?P<proto>\S+)(?: SPT=\d+ DPT=(?P<dpt>\d+))?')
RE_SSHD = re.compile(r'sshd\[\d+\]: (?P<act>Accepted|Failed) (?P<how>\S+) for (?:invalid user )?(?P<user>\S+) from (?P<ip>\S+)')
RE_GUARD = re.compile(r'AGENT-NETMON.*(dimatikan|CPU guard)')
RE_VIOL = re.compile(r'(?P<kind>AGENT-PELANGGAR[\w-]*).*?src-mac (?P<mac>[0-9a-fA-F:]{17}).*?proto (?P<proto>\w+)[^,]*, (?P<src>\d+\.\d+\.\d+\.\d+)(?::\d+)?->(?P<dst>\d+\.\d+\.\d+\.\d+)(?::(?P<dport>\d+))?')


class Collector:
    def __init__(self, cfg):
        self.cfg = cfg
        self.dbpath = cfg.get('general', 'db_path')
        self.con = db.connect(self.dbpath)
        self.buffer_lock = threading.Lock()
        self.db_lock = threading.Lock()
        self.nets = cfg.nets('general', 'client_networks')
        self.bucket = cfg.int('general', 'bucket_seconds')
        allowed = cfg.get('collector', 'allowed_exporters')
        self.allowed = {x.strip() for x in allowed.split(',') if x.strip()}
        self.fp = FlowParser()
        self.agg = defaultdict(lambda: [0, 0, 0, 0])  # key -> [up, down, pkts, conns]
        self.dnsq = {}  # id -> (ip, name, qtype, ts)
        self.dagg = defaultdict(lambda: [0, 0, None, None])  # (ip,bucket,name,qt) -> [count, blocked, first, last]
        self.recent_block = {}  # ip -> (name, ts) query terakhir yang dijawab IP blokir
        self.stop = threading.Event()
        self.counters = defaultdict(int)
        self.engine = eng.Engine(cfg)
        self.api_fail_since = None
        self.login_alerted = {}

    # ---------- util ----------
    def is_client(self, ip):
        try:
            a = ipaddress.ip_address(ip)
        except ValueError:
            return False
        return any(a in n for n in self.nets)

    def write(self, fn):
        with self.db_lock:
            try:
                fn(self.con); self.con.commit()
            except Exception:
                self.con.rollback(); log.exception('db write gagal')

    # ---------- flows ----------
    def handle_flow(self, rec):
        src, dst = rec.get('src_ip'), rec.get('dst_ip')
        if not src or not dst:
            return
        nsrc, ndst = rec.get('nat_src_ip') or src, rec.get('nat_dst_ip') or dst
        if self.is_client(src):            # arah unggah: klien -> internet
            client, remote, rport, up = src, ndst, rec.get('dst_port', 0), True
        elif self.is_client(ndst):         # arah unduh: internet -> (NAT) -> klien
            client, remote, rport, up = ndst, src, rec.get('src_port', 0), False
        elif self.is_client(dst):
            client, remote, rport, up = dst, src, rec.get('src_port', 0), False
        else:
            self.counters['flow_unattributed'] += 1
            return
        if self.is_client(remote):
            return  # trafik antar-klien lokal tidak dicatat
        proto = rec.get('proto', 0)
        if proto not in (6, 17):
            rport = 0
        ts = int(rec.get('start') or time.time())
        b = ts - ts % self.bucket
        k = (client, b, remote, rport, proto)
        with self.buffer_lock:
            a = self.agg[k]
            a[0 if up else 1] += rec.get('bytes', 0)
            a[2] += rec.get('packets', 0)
            if up:
                a[3] += 1
        self.counters['flow_records'] += 1

    def flush(self):
        with self.db_lock:
            with self.buffer_lock:
                dns, self.dagg = self.dagg, defaultdict(lambda: [0, 0, None, None])
                flows, self.agg = self.agg, defaultdict(lambda: [0, 0, 0, 0])
            if dns:
                try:
                    self.con.executemany(
                        'INSERT INTO dns_queries(client_ip,bucket,name,qtype,count,blocked,first_ts,last_ts) VALUES(?,?,?,?,?,?,?,?) '
                        'ON CONFLICT(client_ip,bucket,name,qtype) DO UPDATE SET count=count+excluded.count, '
                        'blocked=MAX(blocked,excluded.blocked), last_ts=MAX(last_ts,excluded.last_ts)',
                        ((k[0], k[1], k[2], k[3], *v) for k, v in dns.items()))
                    self.con.commit()
                except Exception:
                    self.con.rollback(); log.exception('flush dns gagal')
            db.set_status(self.con, 'counters', json.dumps(dict(self.counters)))
            if getattr(self, 'samples', None):
                db.set_status(self.con, 'syslog_samples_lain', json.dumps(self.samples))
            self.con.commit()
            if not flows:
                return
            try:
                self.con.executemany(
                    'INSERT INTO flows(client_ip,bucket,remote_ip,remote_port,proto,bytes_up,bytes_down,pkts,conns) '
                    'VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(client_ip,bucket,remote_ip,remote_port,proto) DO UPDATE SET '
                    'bytes_up=bytes_up+excluded.bytes_up, bytes_down=bytes_down+excluded.bytes_down, '
                    'pkts=pkts+excluded.pkts, conns=conns+excluded.conns',
                    ((k[0], k[1], k[2], k[3], k[4], *v) for k, v in flows.items()))
                db.set_status(self.con, 'last_flush', f'{len(flows)} baris')
                db.set_status(self.con, 'counters', json.dumps(dict(self.counters)))
                self.con.commit()
            except Exception:
                self.con.rollback(); log.exception('flush gagal')

    def flow_server(self):
        h, p = self.cfg.hostport('collector', 'flow_listen')
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
        s.bind((h, p)); s.settimeout(1)
        log.info('flow listen %s:%s', h, p)
        while not self.stop.is_set():
            try:
                data, (ip, _) = s.recvfrom(65535)
            except socket.timeout:
                continue
            if self.allowed and ip not in self.allowed:
                self.counters['flow_rejected_exporter'] += 1
                continue
            self.counters['flow_packets'] += 1
            for r in self.fp.parse(data, exporter=ip):
                self.handle_flow(r)

    # ---------- syslog ----------
    def handle_syslog(self, msg, ts=None):
        ts = int(ts or time.time())
        if 'query' in msg and ('query from' in msg or 'done query' in msg):
            m = RE_DNSQ.search(msg)
            if m:
                with self.buffer_lock:
                    self.dnsq[m['id']] = (m['ip'], m['name'].rstrip('.').lower(), m['qt'], ts)
                    if len(self.dnsq) > 20000:
                        for k in list(self.dnsq)[:10000]:
                            self.dnsq.pop(k, None)
                self.counters['syslog_dns_query'] += 1
                return
            m = RE_DNSD.search(msg)
            if m:
                with self.buffer_lock:
                    q = self.dnsq.pop(m['id'], None)
                    if q and self.is_client(q[0]):
                        blocked = m['ans'] in BLOCK_IPS
                        k = (q[0], ts - ts % self.bucket, q[1], q[2])
                        a = self.dagg[k]; a[0] += 1; a[1] = a[1] or int(blocked)
                        a[2] = a[2] or ts; a[3] = ts
                        if blocked:
                            self.recent_block[q[0]] = (q[1], ts)
                self.counters['syslog_dns_done'] += 1
                return
        m = RE_VIOL.search(msg)
        if m:
            rb = self.recent_block.get(m['src'])
            name = rb[0] if rb and ts - rb[1] <= 120 else None
            kind = 'vpn' if 'VPN' in m['kind'] else 'situs'
            dport = int(m['dport']) if m['dport'] else None
            cat, app, intent = analyse(kind, name, m['dst'], dport, m['proto'])
            self.write(lambda c: c.execute('INSERT INTO violations(ts,kind,ip,mac,dst,dport,proto,raw,name,category,person,app,intent) '
                                           'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (ts, kind, m['src'], m['mac'].upper(), m['dst'], dport, m['proto'], msg[-400:], name, cat,
                        eng.person_of(c, m['src'], ts, m['mac']), app, intent)))
            self.counters['syslog_violation'] += 1
            return
        m = RE_ROUTER_LOGIN.search(msg)
        if m:
            key = (m['user'], m['ip'], m['via'], m['act'])
            notify = m['act'] != 'logged out' and ts - self.login_alerted.get(key, 0) > 1800  # maks 1 notifikasi / 30 menit per user+IP+cara
            if notify:
                self.login_alerted[key] = ts
            self.write(lambda c: (c.execute('INSERT INTO remote_access(ts,kind,src,dst,dport,detail) VALUES(?,?,?,?,?,?)',
                                            (ts, 'router_' + m['act'].replace(' ', '_'), m['ip'], 'router', None, f"{m['user']} via {m['via']}")),
                                  notify and eng.alert(c, 'akses_remote', f"Router: {m['user']} {m['act']} dari {m['ip']} via {m['via']}")))
            self.counters['syslog_router_login'] += 1
            return
        m = RE_UFW.search(msg)
        if m:
            kind = 'tailscale_ke_router' if m['in'] == 'tailscale0' and m['out'] else ('tailscale_ke_vm' if m['in'] == 'tailscale0' else 'vm_masuk')
            self.write(lambda c: c.execute('INSERT INTO remote_access(ts,kind,src,dst,dport,detail) VALUES(?,?,?,?,?,?)',
                                           (ts, kind, m['src'], m['dst'], int(m['dpt']) if m['dpt'] else None, m['proto'])))
            self.counters['remote_access'] += 1
            return
        m = RE_SSHD.search(msg)
        if m:
            self.write(lambda c: (c.execute('INSERT INTO remote_access(ts,kind,src,dst,dport,detail) VALUES(?,?,?,?,?,?)',
                                            (ts, 'ssh_vm_' + ('ok' if m['act'] == 'Accepted' else 'gagal'), m['ip'], 'vm netmon', 22, f"{m['user']} {m['how']}")),
                                  m['act'] == 'Accepted' and ts - self.login_alerted.get(('ssh', m['ip']), 0) > 1800
                                  and (self.login_alerted.__setitem__(('ssh', m['ip']), ts) or True)
                                  and eng.alert(c, 'akses_remote', f"SSH ke VM netmon: {m['user']} dari {m['ip']} ({m['how']})")))
            self.counters['remote_access'] += 1
            return
        if RE_GUARD.search(msg):
            self.write(lambda c: eng.alert(c, 'sistem', 'Router: ' + msg.split('Router', 1)[-1].strip()[:300]))
        m = RE_LOGIN.search(msg)
        if m:
            user, ip, act = m['user'], m['ip'], m['act']
            def f(c):
                c.execute('INSERT INTO events(ts,kind,user,ip,detail) VALUES(?,?,?,?,?)',
                          (ts, {'logged in': 'login', 'logged out': 'logout', 'login failed': 'login_gagal'}[act], user, ip, m['reason']))
                if act == 'logged in':
                    row = c.execute("SELECT id FROM sessions WHERE source='hotspot' AND user=? AND ip=? AND end IS NULL", (user, ip)).fetchone()
                    if not row:
                        d = c.execute("SELECT mac FROM events WHERE ip=? AND kind='dhcp_assigned' AND ts<=? ORDER BY ts DESC LIMIT 1", (ip, ts + 5)).fetchone()
                        u = c.execute('SELECT comment FROM users WHERE user=?', (user,)).fetchone()
                        c.execute("INSERT INTO sessions(source,user,name,ip,mac,start,last_seen) VALUES('hotspot',?,?,?,?,?,?)",
                                  (user, u['comment'] if u else None, ip, d['mac'] if d else None, ts, ts))
                elif act == 'logged out':
                    c.execute("UPDATE sessions SET end=?, last_seen=MAX(last_seen,?) WHERE source='hotspot' AND user=? AND ip=? AND end IS NULL", (ts, ts, user, ip))
            self.write(f); self.counters['syslog_login'] += 1
            return
        m = RE_DHCP.search(msg)
        if m:
            self.write(lambda c: c.execute('INSERT INTO events(ts,kind,ip,mac,detail) VALUES(?,?,?,?,?)',
                       (ts, 'dhcp_' + m['act'], m['ip'], m['mac'].upper(), m['srv'])))
            self.counters['syslog_dhcp'] += 1
            return
        self.counters['syslog_other'] += 1
        self.samples = (getattr(self, 'samples', []) + [msg[-300:]])[-15:]

    def syslog_server(self):
        h, p = self.cfg.hostport('collector', 'syslog_listen')
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 2 * 1024 * 1024)
        s.bind((h, p)); s.settimeout(1)
        log.info('syslog listen %s:%s', h, p)
        while not self.stop.is_set():
            try:
                data, (ip, _) = s.recvfrom(8192)
            except socket.timeout:
                continue
            if self.allowed and ip not in self.allowed and ip != '127.0.0.1':
                continue
            self.handle_syslog(data.decode('utf-8', 'replace'))

    # ---------- polling API (read-only) ----------
    def api(self):
        r = self.cfg
        return RouterOS(r.get('router', 'host'), r.get('router', 'user'), r.get('router', 'password'), port=r.int('router', 'port'))

    def poll_active(self, ros):
        now = int(time.time())
        rows = ros.print('/ip/hotspot/active', ['user', 'address', 'mac-address', 'comment', 'uptime'])
        def f(c):
            seen = set()
            for r in rows:
                user, ip, mac = r.get('user'), r.get('address'), (r.get('mac-address') or '').upper()
                if not user or not ip:
                    continue
                seen.add((user, ip))
                row = c.execute("SELECT id FROM sessions WHERE source='hotspot' AND user=? AND ip=? AND end IS NULL", (user, ip)).fetchone()
                if row:
                    c.execute('UPDATE sessions SET last_seen=?, mac=COALESCE(?,mac), name=COALESCE(?,name) WHERE id=?',
                              (now, mac or None, r.get('comment') or None, row['id']))
                else:
                    start = now - _uptime(r.get('uptime', '0s'))
                    c.execute("INSERT INTO sessions(source,user,name,ip,mac,start,last_seen) VALUES('hotspot',?,?,?,?,?,?)",
                              (user, r.get('comment'), ip, mac, start, now))
            for row in c.execute("SELECT id,user,ip,last_seen FROM sessions WHERE source='hotspot' AND end IS NULL").fetchall():
                if (row['user'], row['ip']) not in seen and now - row['last_seen'] > 90:
                    c.execute('UPDATE sessions SET end=last_seen WHERE id=?', (row['id'],))
            c.execute('INSERT OR REPLACE INTO metrics(ts,key,value) VALUES(?,?,?)', (now - now % 60, 'hotspot_active', len(rows)))
        self.write(f)

    def poll_leases(self, ros):
        now = int(time.time())
        rows = ros.print('/ip/dhcp-server/lease', ['address', 'mac-address', 'host-name', 'server', 'status', 'last-seen'])
        def f(c):
            seen = set()
            for r in rows:
                ip, mac = r.get('address'), (r.get('mac-address') or '').upper()
                if r.get('status') != 'bound' or not ip or not self.is_client(ip):
                    continue
                seen.add((mac, ip))
                host = r.get('host-name') or None
                row = c.execute("SELECT id FROM sessions WHERE source='dhcp' AND mac=? AND ip=? AND end IS NULL", (mac, ip)).fetchone()
                if row:
                    c.execute('UPDATE sessions SET last_seen=?, host=COALESCE(?,host) WHERE id=?', (now, host, row['id']))
                else:
                    c.execute("INSERT INTO sessions(source,ip,mac,host,start,last_seen) VALUES('dhcp',?,?,?,?,?)", (ip, mac, host, now, now))
            for row in c.execute("SELECT id,mac,ip,last_seen FROM sessions WHERE source='dhcp' AND end IS NULL").fetchall():
                if (row['mac'], row['ip']) not in seen:
                    c.execute('UPDATE sessions SET end=last_seen WHERE id=?', (row['id'],))
            # isi MAC & hostname sesi hotspot dari lease
            for r in rows:
                if r.get('host-name') and r.get('address'):
                    c.execute("UPDATE sessions SET host=? WHERE source='hotspot' AND ip=? AND end IS NULL AND host IS NULL",
                              (r['host-name'], r['address']))
        self.write(f)

    def poll_dns(self, ros):
        now = int(time.time())
        rows = ros.print('/ip/dns/cache/all', ['name', 'type', 'data'])
        recs = [(r['data'], r['name'].rstrip('.').lower(), now) for r in rows
                if r.get('type') in ('A', 'AAAA') and r.get('data') and r.get('name')]
        self.write(lambda c: c.executemany('INSERT INTO dns_map(ip,name,last_seen) VALUES(?,?,?) ON CONFLICT(ip,name) DO UPDATE SET last_seen=excluded.last_seen', recs))
        self.write(lambda c: db.set_status(c, 'dns_entries', len(recs)))

    def poll_users(self, ros):
        now = int(time.time())
        rows = ros.print('/ip/hotspot/user', ['name', 'comment', 'profile'])
        self.write(lambda c: c.executemany('INSERT OR REPLACE INTO users(user,comment,profile,updated) VALUES(?,?,?,?)',
                                           [(r.get('name'), r.get('comment'), r.get('profile'), now) for r in rows if r.get('name')]))

    def poll_metrics(self, ros, prev):
        now = int(time.time()); t = now - now % 60
        res = ros.print('/system/resource', ['cpu-load', 'free-memory', 'total-memory', 'uptime'])[0]
        cpus = ros.print('/system/resource/cpu', ['cpu', 'load', 'irq'])
        ifs = {r['name'].strip(): r for r in ros.print('/interface', ['name', 'rx-byte', 'tx-byte', 'running'])}  # nama PPPoE bisa berakhiran spasi
        vals = {'cpu': float(res.get('cpu-load', 0)),
                'mem_free_mb': int(res.get('free-memory', 0)) / 1048576}
        for c in cpus:
            vals[f"{c.get('cpu','cpu')}_load"] = float(c.get('load', 0))
        for name in self.cfg.list('router', 'isp_interfaces') + [self.cfg.get('router', 'hotspot_interface')]:
            r = ifs.get(name.strip())
            if not r:
                continue
            rx, tx = int(r.get('rx-byte', 0)), int(r.get('tx-byte', 0))
            p = prev.get(name)
            if p and now > p[2] and rx >= p[0] and tx >= p[1]:
                key = name.strip().replace(' ', '_')
                vals[f'if_{key}_rx_mbps'] = (rx - p[0]) * 8 / (now - p[2]) / 1e6
                vals[f'if_{key}_tx_mbps'] = (tx - p[1]) * 8 / (now - p[2]) / 1e6
            prev[name] = (rx, tx, now)
        self.write(lambda c: c.executemany('INSERT OR REPLACE INTO metrics(ts,key,value) VALUES(?,?,?)', [(t, k, v) for k, v in vals.items()]))
        self.write(lambda c: db.set_status(c, 'router_uptime', res.get('uptime')))

    def poll_config(self, ros):
        snap = {
            'profiles': ros.print('/ip/hotspot/user/profile', ['name', 'rate-limit', 'shared-users', 'keepalive-timeout', 'address-list']),
            'queue_tree': ros.print('/queue/tree', ['name', 'parent', 'packet-mark', 'limit-at', 'max-limit', 'priority', 'queue', 'disabled', 'comment']),
            'queue_types': ros.print('/queue/type', ['name', 'kind', 'pfifo-limit', 'pcq-rate', 'pcq-classifier']),
            'routes': ros.print('/ip/route', ['dst-address', 'gateway', 'distance', 'routing-mark', 'active', 'disabled', 'comment'], ['dst-address=0.0.0.0/0']),
            'filter_agent': [r for r in ros.print('/ip/firewall/filter', ['chain', 'action', 'comment', 'disabled', 'bytes', 'packets']) if 'AGENT' in r.get('comment', '')],
            'address_lists': _count(ros.print('/ip/firewall/address-list', ['list'])),
            'dns_static_agent': [r for r in ros.print('/ip/dns/static', ['name', 'regexp', 'address', 'comment', 'disabled']) if 'AGENT' in r.get('comment', '')],
            'interfaces': ros.print('/interface', ['name', 'type', 'running', 'disabled', 'comment']),
            'resource': ros.print('/system/resource'),
        }
        self.write(lambda c: c.execute('INSERT OR REPLACE INTO snapshots(name,ts,data) VALUES(?,?,?)', ('router_config', int(time.time()), json.dumps(snap))))

    def poller(self):
        if not self.cfg.get('router', 'host'):
            log.warning('router.host kosong: polling API dimatikan'); return
        jobs = {'active': self.cfg.int('router', 'poll_active_seconds'), 'leases': self.cfg.int('router', 'poll_leases_seconds'),
                'dns': self.cfg.int('router', 'poll_dns_seconds'), 'users': self.cfg.int('router', 'poll_users_seconds'),
                'metrics': self.cfg.int('router', 'poll_metrics_seconds'), 'config': self.cfg.int('router', 'poll_config_seconds')}
        last = {k: 0 for k in jobs}; prev = {}; ros = None
        while not self.stop.is_set():
            now = time.time()
            due = [k for k, iv in jobs.items() if now - last[k] >= iv]
            if due:
                try:
                    if ros is None:
                        ros = self.api().connect()
                    for k in due:
                        if k == 'metrics':
                            self.poll_metrics(ros, prev)
                        else:
                            getattr(self, 'poll_' + k)(ros)
                        last[k] = time.time()
                    self.write(lambda c: db.set_status(c, 'router_api', 'ok'))
                    if self.api_fail_since and time.time() - self.api_fail_since > 300:
                        self.write(lambda c: eng.alert(c, 'sistem', 'Router API kembali bisa dihubungi.'))
                    self.api_fail_since = None
                except Exception as e:
                    log.warning('polling gagal: %s', e)
                    if self.api_fail_since is None:
                        self.api_fail_since = time.time(); self.api_alerted = False
                    elif time.time() - self.api_fail_since > 300 and not self.api_alerted:
                        self.api_alerted = True
                        self.write(lambda c: eng.alert(c, 'sistem', f'Router API tidak bisa dihubungi >5 menit: {e}'))
                    self.write(lambda c: db.set_status(c, 'router_api', f'gagal: {e}'))
                    try:
                        ros and ros.close()
                    finally:
                        ros = None
                    self.stop.wait(30)
            self.stop.wait(5)

    # ---------- loop utama ----------
    def maintenance(self):
        last_ret = 0
        while not self.stop.wait(self.cfg.int('collector', 'flush_seconds')):
            self.flush()
            self.write(lambda c: self.engine.tick(c))
            if time.time() - last_ret > 3600:
                with self.db_lock:
                    n = db.retention(self.con, self.cfg.int('general', 'retention_days'))
                    db.set_status(self.con, 'last_retention', f'{n} baris dihapus'); self.con.commit()
                last_ret = time.time()

    def notifier(self):
        con = db.connect(self.dbpath)  # koneksi sendiri: panggilan jaringan Telegram tidak menahan kunci DB collector
        while not self.stop.wait(15):
            try:
                self.engine.telegram_send(con); con.commit()
            except Exception:
                con.rollback(); log.exception('notifikasi gagal')

    def run(self):
        ts = [threading.Thread(target=t, daemon=True, name=t.__name__) for t in (self.flow_server, self.syslog_server, self.poller, self.maintenance, self.notifier)]
        for t in ts: t.start()
        # systemd mengirim SIGTERM saat restart: tangkap agar agregat 5 menit terakhir tetap ditulis (tidak hilang)
        signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
        try:
            while all(t.is_alive() for t in ts[:2]):
                time.sleep(2)
        except KeyboardInterrupt:
            pass
        self.stop.set(); self.flush()


def _uptime(s):
    tot, num = 0, ''
    mult = {'w': 604800, 'd': 86400, 'h': 3600, 'm': 60, 's': 1}
    for ch in s:
        if ch.isdigit():
            num += ch
        elif ch in mult and num:
            tot += int(num) * mult[ch]; num = ''
    return tot


def _count(rows):
    out = defaultdict(int)
    for r in rows:
        out[r.get('list', '?')] += 1
    return dict(sorted(out.items()))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('-c', '--config'); a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s')
    Collector(Config(a.config)).run()


if __name__ == '__main__':
    main()
