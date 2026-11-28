"""netmon-web: dashboard & API (stdlib http.server), login wajib + jejak audit."""
import argparse, base64, csv, hashlib, hmac, io, ipaddress, json, logging, mimetypes, os, re, secrets, subprocess, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import violation, apps, db, engine, xlsx
from .config import Config

log = logging.getLogger('netmon.web')
STATIC = os.path.join(os.path.dirname(__file__), 'static')
PROTO = {1: 'ICMP', 6: 'TCP', 17: 'UDP', 47: 'GRE', 50: 'ESP'}
PORTS = {443: 'HTTPS', 80: 'HTTP', 53: 'DNS', 853: 'DoT', 123: 'NTP', 3478: 'STUN/Meet', 5222: 'WhatsApp/XMPP',
         5228: 'Google Play', 8801: 'Zoom', 1194: 'OpenVPN', 51820: 'WireGuard', 1701: 'L2TP', 500: 'IPsec', 4500: 'IPsec-NAT'}


# ---------- password ----------
def hash_pw(pw, salt=None, it=200000):
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac('sha256', pw.encode(), salt.encode(), it).hex()
    return f'pbkdf2${it}${salt}${h}'


def check_pw(pw, stored):
    try:
        _, it, salt, h = stored.split('$')
        return hmac.compare_digest(hash_pw(pw, salt, int(it)).split('$')[3], h)
    except Exception:
        return False


class App:
    def __init__(self, cfg):
        self.cfg = cfg
        self.dbpath = cfg.get('general', 'db_path')
        db.connect(self.dbpath).close()  # pastikan skema ada
        self.allowed = cfg.nets('web', 'allowed_networks')
        sec = cfg.get('web', 'secret')
        if not sec:
            p = os.path.join(os.path.dirname(os.path.abspath(self.dbpath)), 'web.secret')
            if not os.path.exists(p):
                with open(os.open(p, os.O_WRONLY | os.O_CREAT, 0o600), 'w') as f:
                    f.write(secrets.token_hex(32))
            sec = open(p).read().strip()
        self.secret = sec.encode()
        self.session_s = cfg.int('web', 'session_hours') * 3600
        self.bucket = cfg.int('general', 'bucket_seconds')
        self.fails = {}
        self._cache, self._cache_lock, self._busy = {}, threading.Condition(), set()

    def cached(self, key, version, fn, max_age=3600, placeholder=None):
        """Hasil berat (pindai flows/dns_queries) disimpan sampai data berubah (versi = bucket terakhir, tiap 5 menit).
        Versi lama tetap dikirim seketika sementara versi baru dihitung di latar (satu per kunci), agar dashboard tidak
        menunggu pemindaian disk VM dan permintaan tidak menumpuk."""
        with self._cache_lock:
            while True:
                now = time.time()
                ent = self._cache.get(key)
                if ent and ent[0] == version and now - ent[1] < max_age:
                    return ent[2]
                stale = ent is not None and now - ent[1] < 6 * 3600
                fallback = ent[2] if stale else placeholder
                background = stale or placeholder is not None
                if key not in self._busy:
                    self._busy.add(key)
                    break
                if background:
                    return fallback
                self._cache_lock.wait()
        if background:
            try:
                threading.Thread(target=self._refresh, args=(key, version, fn), daemon=True).start()
            except RuntimeError:
                with self._cache_lock:
                    self._busy.discard(key)
                    self._cache_lock.notify_all()
                raise
            return fallback
        return self._refresh(key, version, fn, foreground=True)

    def _refresh(self, key, version, fn, foreground=False):
        try:
            c = self.con()
            try:
                val = fn(c)
            finally:
                c.close()
            with self._cache_lock:
                self._cache[key] = (version, time.time(), val)
                if len(self._cache) > 48:  # buang yang paling lama
                    for k in sorted(self._cache, key=lambda k: self._cache[k][1])[:len(self._cache) - 48]:
                        self._cache.pop(k, None)
            return val
        except Exception:
            if foreground:
                raise
            log.exception('refresh cache %s gagal', key)
        finally:
            with self._cache_lock:
                self._busy.discard(key)
                self._cache_lock.notify_all()

    def data_version(self, c):
        """Bucket terakhir di flows & dns_queries (indeks, cepat)."""
        a = c.execute('SELECT MAX(bucket) FROM flows').fetchone()[0] or 0
        b = c.execute('SELECT MAX(bucket) FROM dns_queries').fetchone()[0] or 0
        return (a, b)

    def range_key(self, t0, t1):
        """Kunci cache rentang: 'sampai sekarang' dinormalkan ke ('now', panjang) agar tidak berganti tiap menit."""
        now, b = int(time.time()), self.bucket
        if t1 >= now - 2 * b:
            return ('now', (t1 - t0) // b)
        return (t0 // b, t1 // b)

    def con(self):
        return db.connect(self.dbpath)

    def token(self, user):
        exp = int(time.time()) + self.session_s
        msg = f'{user}|{exp}'
        sig = hmac.new(self.secret, msg.encode(), hashlib.sha256).hexdigest()
        return base64.urlsafe_b64encode(f'{msg}|{sig}'.encode()).decode()

    def verify(self, tok):
        try:
            user, exp, sig = base64.urlsafe_b64decode(tok.encode()).decode().split('|')
            good = hmac.new(self.secret, f'{user}|{exp}'.encode(), hashlib.sha256).hexdigest()
            if hmac.compare_digest(sig, good) and int(exp) > time.time():
                return user
        except Exception:
            pass
        return None

    def audit(self, admin, ip, action, detail=''):
        c = self.con()
        try:
            c.execute('INSERT INTO audit(ts,admin,ip,action,detail) VALUES(?,?,?,?,?)', (int(time.time()), admin, ip, action, str(detail)[:500])); c.commit()
        finally:
            c.close()


# ---------- query helpers ----------
def _rng(q, default_h=24):
    now = int(time.time())
    t1 = int(q.get('to', [now])[0] or now)
    t0 = int(q.get('from', [t1 - default_h * 3600])[0] or t1 - default_h * 3600)
    return min(t0, t1), max(t0, t1)


def _table_counts(c):
    return {t: c.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in ('flows', 'sessions', 'events', 'violations', 'dns_map', 'users')}


def _names(c, ips):
    out = {}
    ips = list(set(ips))
    for i in range(0, len(ips), 500):
        part = ips[i:i + 500]
        for r in c.execute(f'SELECT ip,name,last_seen FROM dns_map WHERE ip IN ({",".join("?"*len(part))}) ORDER BY last_seen DESC', part):
            out.setdefault(r['ip'], []).append(r['name'])
    return out


def _session_rows(c, where, args, t0, t1):
    return [dict(r) for r in c.execute(
        f'SELECT s.*, u.comment AS user_comment, u.profile FROM sessions s LEFT JOIN users u ON u.user=s.user '
        f'WHERE ({where}) AND s.start <= ? AND COALESCE(s.end, s.last_seen) >= ? ORDER BY s.start DESC, s.id DESC LIMIT 500',
        (*args, t1, t0))]


def _fmt(t):
    return time.strftime('%d/%m/%Y %H:%M', time.localtime(t)) if t else ''


def personLabel(p):
    p = p or ''
    return 'perangkat ' + p[4:] if p.startswith('mac:') else ('IP ' + p[3:] if p.startswith('ip:') else p)


def _session_rows_many(c, where, args, t0, t1):
    """Seperti _session_rows tetapi tanpa batas 500 (untuk pencocokan massal)."""
    return [dict(r) for r in c.execute(
        f'SELECT s.*, u.comment AS user_comment, u.profile FROM sessions s LEFT JOIN users u ON u.user=s.user '
        f'WHERE ({where}) AND s.start <= ? AND COALESCE(s.end, s.last_seen) >= ? ORDER BY s.start DESC, s.id DESC', (*args, t1, t0))]


def who_had(c, ip, t0, t1):
    rows = _session_rows(c, 's.ip=?', (ip,), t0, t1)
    return [{'source': r['source'], 'user': r['user'], 'name': r['name'] or r['user_comment'], 'mac': r['mac'],
             'host': r['host'], 'device': apps.device_of(r['host']), 'start': r['start'], 'end': r['end'] or r['last_seen']} for r in rows]


def activity(c, windows, bucket, limit=300):
    """windows: list (ip, t0, t1). Ringkasan per tujuan + garis waktu."""
    per, tl = {}, {}
    for ip, a, b in windows:
        for r in c.execute('SELECT bucket,remote_ip,remote_port,proto,bytes_up,bytes_down,conns FROM flows '
                           'WHERE client_ip=? AND bucket>=? AND bucket<=?', (ip, a - a % bucket, b)):
            k = (r['remote_ip'], r['remote_port'], r['proto'])
            p = per.setdefault(k, {'up': 0, 'down': 0, 'conns': 0, 'first': r['bucket'], 'last': r['bucket']})
            p['up'] += r['bytes_up']; p['down'] += r['bytes_down']; p['conns'] += r['conns']
            p['first'] = min(p['first'], r['bucket']); p['last'] = max(p['last'], r['bucket'])
            t = tl.setdefault(r['bucket'], [0, 0]); t[0] += r['bytes_up']; t[1] += r['bytes_down']
    names = _names(c, [k[0] for k in per])
    rows = []
    for (rip, port, proto), v in per.items():
        n = names.get(rip, [])
        rows.append({'remote_ip': rip, 'port': port, 'service': PORTS.get(port, ''), 'proto': PROTO.get(proto, str(proto)),
                     'names': n[:3], 'names_more': max(0, len(n) - 3), **v})
    rows.sort(key=lambda x: x['up'] + x['down'], reverse=True)
    # ringkas per domain (kemungkinan)
    dom = {}
    for r in rows:
        key = _base_domain(r['names'][0]) if r['names'] else r['remote_ip']
        d = dom.setdefault(key, {'name': key, 'bytes': 0, 'conns': 0, 'first': r['first'], 'last': r['last'], 'guess': bool(r['names'])})
        d['bytes'] += r['up'] + r['down']; d['conns'] += r['conns']
        d['first'] = min(d['first'], r['first']); d['last'] = max(d['last'], r['last'])
    return {'destinations': rows[:limit], 'domains': sorted(dom.values(), key=lambda x: x['bytes'], reverse=True)[:100],
            'timeline': sorted([[k, v[0], v[1]] for k, v in tl.items()]),
            'total_up': sum(r['up'] for r in rows), 'total_down': sum(r['down'] for r in rows)}


def _base_domain(n):
    parts = n.split('.')
    if len(parts) >= 3 and parts[-2] in ('co', 'ac', 'go', 'or', 'web', 'my', 'sch', 'net', 'com') and len(parts[-1]) == 2:
        return '.'.join(parts[-3:])
    return '.'.join(parts[-2:])


def _device_info(ip, ua):
    info = {'perangkat': apps.device_of(None, ua), 'browser': apps.browser_of(ua)}
    try:
        if ipaddress.ip_address(ip) in ipaddress.ip_network('100.64.0.0/10'):
            out = subprocess.run(['tailscale', 'whois', '--json', ip], capture_output=True, text=True, timeout=3).stdout
            j = json.loads(out or '{}')
            info['tailscale'] = {'user': (j.get('UserProfile') or {}).get('LoginName'), 'device': (j.get('Node') or {}).get('ComputedName') or (j.get('Node') or {}).get('Name')}
    except Exception:
        pass
    return json.dumps({k: v for k, v in info.items() if v})


IP_RE = re.compile(r'^\d+\.\d+\.\d+\.\d+$')
MAC_RE = re.compile(r'^[0-9A-Fa-f]{2}([:-][0-9A-Fa-f]{2}){5}$')


def brand(cfg):
    """Nama tampilan dari [branding] + kunci metrik ISP (if_<nama interface>_rx_mbps) sesuai urutan router.isp_interfaces."""
    g = lambda k: cfg.get('branding', k)
    labels = [x.strip() for x in g('isp_labels').split(',')]
    isps = [{'key': 'if_' + n.strip().replace(' ', '_'), 'label': labels[i] if i < len(labels) and labels[i] else f'ISP {i + 1}'}
            for i, n in enumerate(cfg.list('router', 'isp_interfaces'))]
    hs = cfg.get('router', 'hotspot_interface').strip()
    return {'site': g('site_name'), 'org': g('org_name'), 'team': g('team_name'), 'isps': isps,
            'hotspot_key': 'if_' + hs.replace(' ', '_') if hs else ''}


class Handler(BaseHTTPRequestHandler):
    app: App = None
    server_version = 'netmon'

    def log_message(self, fmt, *a):
        log.info('%s %s', self.client_address[0], fmt % a)

    # ---- dasar ----
    def _allowed(self):
        try:
            ip = ipaddress.ip_address(self.client_address[0])
            return any(ip in n for n in self.app.allowed)
        except ValueError:
            return False

    def _json(self, obj, code=200, headers=None):
        b = json.dumps(obj, default=str).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)

    def _user(self):
        for part in (self.headers.get('Cookie') or '').split(';'):
            k, _, v = part.strip().partition('=')
            if k == 'nm':
                return self.app.verify(v)
        return None

    def _sec_headers(self):
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:")

    def _static(self, path):
        rel = 'index.html' if path in ('/', '') else ('favicon.ico' if path == '/favicon.ico' else path[len('/static/'):])
        fp = os.path.normpath(os.path.join(STATIC, rel))
        if not fp.startswith(STATIC) or not os.path.isfile(fp):
            self.send_error(404); return
        b = open(fp, 'rb').read()
        if fp.endswith('index.html'):
            # nomor versi per file: HP/browser langsung memakai tampilan terbaru setelah pembaruan (tidak tertahan cache lama)
            def ver(m):
                f = os.path.join(STATIC, m.group(2).decode())
                v = int(os.path.getmtime(f)) if os.path.exists(f) else 0
                return m.group(1) + m.group(2) + b'?v=' + str(v).encode() + m.group(3)
            b = re.sub(rb'(/static/)([A-Za-z0-9_.-]+\.(?:js|css))(")', ver, b)
        etag = '"%x-%x"' % (int(os.path.getmtime(fp)), len(b))
        if self.headers.get('If-None-Match') == etag:
            self.send_response(304); self.send_header('ETag', etag); self.end_headers(); return
        self.send_response(200)
        self.send_header('Content-Type', (mimetypes.guess_type(fp)[0] or 'application/octet-stream') + ('; charset=utf-8' if fp.endswith(('.html', '.js', '.css')) else ''))
        if fp.endswith('three.module.min.js'):
            self.send_header('Cache-Control', 'public, max-age=604800')  # pustaka 670 KB, versi tetap
        else:
            self.send_header('Cache-Control', 'no-cache')  # selalu cek ke server (304 bila tidak berubah)
        self.send_header('ETag', etag)
        self._sec_headers(); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        if not self._allowed():
            self.send_error(403); return
        u = urlparse(self.path)
        if not u.path.startswith('/api/'):
            return self._static(u.path)
        user = self._user()
        if u.path == '/api/me':
            return self._json({'user': user})
        if u.path == '/api/brand':  # nama instansi & ISP untuk tampilan (bukan data rahasia, dipakai juga di halaman login)
            return self._json(brand(self.app.cfg))
        if not user:
            return self._json({'error': 'login'}, 401)
        q = parse_qs(u.query)
        files = {'/api/report.csv': self._csv, '/api/report.xlsx': self._xlsx_report, '/api/export.xlsx': self._xlsx_network}
        if u.path in files:
            c = self.app.con()
            try:
                return files[u.path](c, q, user)
            except ValueError as e:
                return self._json({'error': str(e)}, 400)
            finally:
                c.close()
        fn = getattr(self, 'api_' + u.path[5:].replace('/', '_'), None)
        if not fn:
            return self._json({'error': 'tidak ada'}, 404)
        c = self.app.con()
        try:
            return self._json(fn(c, q, user))
        except Exception as e:
            log.exception('api error'); return self._json({'error': str(e)}, 500)
        finally:
            c.close()

    def do_POST(self):
        if not self._allowed():
            self.send_error(403); return
        n = min(int(self.headers.get('Content-Length') or 0), 10000)
        try:
            body = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            body = {}
        ip = self.client_address[0]
        if self.path == '/api/login':
            f = self.app.fails.get(ip, [0, 0])
            if f[0] >= 5 and time.time() - f[1] < 300:
                return self._json({'error': 'terlalu banyak percobaan, tunggu 5 menit'}, 429)
            c = self.app.con()
            try:
                row = c.execute('SELECT pwhash FROM admins WHERE username=?', (body.get('username', ''),)).fetchone()
            finally:
                c.close()
            if row and check_pw(body.get('password', ''), row['pwhash']):
                self.app.fails.pop(ip, None)
                self.app.audit(body['username'], ip, 'login', _device_info(ip, self.headers.get('User-Agent')))
                return self._json({'ok': True}, headers={'Set-Cookie': f'nm={self.app.token(body["username"])}; HttpOnly; SameSite=Strict; Path=/; Max-Age={self.app.session_s}'})
            self.app.fails[ip] = [f[0] + 1, time.time()]
            self.app.audit(body.get('username', '?'), ip, 'login_gagal')
            return self._json({'error': 'username/password salah'}, 401)
        if self.path == '/api/logout':
            u = self._user()
            if u:
                self.app.audit(u, ip, 'logout')
            return self._json({'ok': True}, headers={'Set-Cookie': 'nm=; Path=/; Max-Age=0'})
        user = self._user()
        if not user:
            return self._json({'error': 'login'}, 401)
        if self.headers.get('X-NetMon') != '1':  # cegah CSRF: hanya fetch() dari dashboard yang mengirim header ini
            return self._json({'error': 'permintaan ditolak'}, 403)
        fn = getattr(self, 'post_' + self.path[5:].replace('/', '_'), None) if self.path.startswith('/api/') else None
        if not fn:
            return self._json({'error': 'tidak ada'}, 404)
        c = self.app.con()
        try:
            res = fn(c, body, user)
            c.commit()
            self.app.audit(user, ip, 'ubah_' + self.path[5:], json.dumps({k: ('***' if k == 'token' else v) for k, v in body.items()}, default=str)[:450])
            return self._json(res)
        except ValueError as e:
            return self._json({'error': str(e)}, 400)
        except Exception as e:
            log.exception('post error'); return self._json({'error': str(e)}, 500)
        finally:
            c.close()

    # ---- API ----
    def api_status(self, c, q, user):
        st = {r['key']: {'value': r['value'], 'ts': r['ts']} for r in c.execute('SELECT * FROM status')}
        hour = int(time.time()) // 3600  # COUNT(*) pada tabel besar = baca seluruh tabel dari disk: cukup sekali sejam
        cnt = self.app.cached(('counts',), hour, _table_counts, 7200, placeholder={})
        size = sum(os.path.getsize(self.app.dbpath + s) for s in ('', '-wal') if os.path.exists(self.app.dbpath + s))
        last_flow = c.execute('SELECT MAX(bucket) FROM flows').fetchone()[0]
        return {'status': st, 'counts': cnt, 'db_mb': round(size / 1048576, 1), 'last_flow_bucket': last_flow,
                'retention_days': self.app.cfg.int('general', 'retention_days'), 'now': int(time.time())}

    def api_overview(self, c, q, user):
        t0, t1 = _rng(q, 24)
        keys = [r[0] for r in c.execute('SELECT DISTINCT key FROM metrics WHERE ts>=?', (t0,))]
        series = {k: [[r['ts'], r['value']] for r in c.execute('SELECT ts,value FROM metrics WHERE key=? AND ts>=? AND ts<=? ORDER BY ts', (k, t0, t1))] for k in keys}
        heavy = self.app.cached(('overview',) + self.app.range_key(t0, t1), self.app.data_version(c)[0],
                                lambda c2: self._overview_flows(c2, t0, t1))
        viol = c.execute("SELECT COUNT(*), COUNT(DISTINCT ip) FROM violations WHERE ts>=? AND ts<=? AND intent='aksi'", (t0, t1)).fetchone()
        return {'from': t0, 'to': t1, 'series': series, **heavy, 'violations': viol[0], 'violators': viol[1]}

    def _overview_flows(self, c, t0, t1):
        """Satu kali baca flows untuk klien teratas, tujuan teratas dan garis waktu (dulu tiga kali pindai)."""
        cl, rem, tlm = {}, {}, {}
        for ip, rip, b, up, down, conns in c.execute('SELECT client_ip, remote_ip, bucket, bytes_up, bytes_down, conns FROM flows '
                                                     'WHERE bucket>=? AND bucket<=?', (t0, t1)):
            x = cl.get(ip)
            if x is None:
                x = cl[ip] = [0, 0, 0]
            x[0] += up; x[1] += down; x[2] += conns
            y = rem.get(rip)
            if y is None:
                y = rem[rip] = [0, set()]
            y[0] += up + down; y[1].add(ip)
            z = tlm.get(b)
            if z is None:
                z = tlm[b] = [0, 0]
            z[0] += up; z[1] += down
        top = [{'client_ip': ip, 'up': v[0], 'down': v[1], 'conns': v[2]}
               for ip, v in sorted(cl.items(), key=lambda kv: -(kv[1][0] + kv[1][1]))[:15]]
        for r in top:
            r['who'] = who_had(c, r['client_ip'], t0, t1)[:3]
        rtop = sorted(rem.items(), key=lambda kv: -kv[1][0])[:200]
        names = _names(c, [ip for ip, _ in rtop]); dom = {}
        for rip, (b, users) in rtop:
            n = names.get(rip)
            k = _base_domain(n[0]) if n else rip
            d = dom.setdefault(k, {'name': k, 'bytes': 0, 'users': 0}); d['bytes'] += b; d['users'] = max(d['users'], len(users))
        return {'top_clients': top, 'top_domains': sorted(dom.values(), key=lambda x: x['bytes'], reverse=True)[:20],
                'timeline': [[b, v[0], v[1]] for b, v in sorted(tlm.items())]}

    def api_search(self, c, q, user):
        term = (q.get('q', [''])[0]).strip()
        t0, t1 = _rng(q, 24 * 7)
        self.app.audit(user, self.client_address[0], 'cari', f'{term} {t0}-{t1}')
        if not term:
            return {'results': []}
        if IP_RE.match(term):
            where, args = 's.ip=?', (term,)
        elif MAC_RE.match(term):
            where, args = 's.mac=?', (term.upper().replace('-', ':'),)
        else:
            like = f'%{term}%'
            us = [r[0] for r in c.execute('SELECT user FROM users WHERE user=? OR comment LIKE ? LIMIT 50', (term, like))]
            ph = ','.join('?' * len(us)) or "''"
            where = f's.user IN ({ph}) OR s.user=? OR s.name LIKE ? OR s.host LIKE ?'
            args = (*us, term, like, like)
        rows = _session_rows(c, where, args, t0, t1)
        for r in rows:
            r['device'] = apps.device_of(r['host'])
        return {'results': rows}

    def api_activity(self, c, q, user):
        t0, t1 = _rng(q, 24)
        wins, label = [], ''
        if q.get('session'):
            s = c.execute('SELECT * FROM sessions WHERE id=?', (int(q['session'][0]),)).fetchone()
            if s:
                a, b = max(s['start'], t0), min(s['end'] or s['last_seen'], t1)
                wins.append((s['ip'], a, b)); label = f"sesi {s['user'] or s['host'] or ''} {s['ip']}"
        elif q.get('user'):
            u = q['user'][0]
            for s in _session_rows(c, 's.user=?', (u,), t0, t1):
                wins.append((s['ip'], max(s['start'], t0), min(s['end'] or s['last_seen'], t1)))
            label = f'akun {u}'
        elif q.get('ip'):
            wins.append((q['ip'][0], t0, t1)); label = f"IP {q['ip'][0]}"
        self.app.audit(user, self.client_address[0], 'lihat_aktivitas', f'{label} {t0}-{t1}')
        res = activity(c, wins, self.app.bucket)
        res['windows'] = wins; res['label'] = label
        amb = []
        for ip, a, b in wins:  # bucket yang tersentuh >1 pemegang IP: trafik bisa tercampur
            holders = who_had(c, ip, a - self.app.bucket, b + self.app.bucket)
            keys = {(h['mac'] or h['user'] or h['host']) for h in holders}  # sesi hotspot & dhcp perangkat sama = satu orang
            if len(keys) > 1:
                amb.append({'ip': ip, 'holders': holders})
        res['ambiguous'] = amb
        if q.get('ip'):
            res['who'] = who_had(c, q['ip'][0], t0, t1)
        dq = {}
        for ip, a, b in wins:
            for r in c.execute('SELECT name, SUM(count) n, MAX(blocked) bl, MIN(first_ts) f, MAX(last_ts) l FROM dns_queries '
                               'WHERE client_ip=? AND bucket>=? AND bucket<=? GROUP BY name', (ip, a - a % self.app.bucket, b)):
                d = dq.setdefault(r['name'], {'name': r['name'], 'count': 0, 'blocked': 0, 'first': r['f'], 'last': r['l']})
                d['count'] += r['n']; d['blocked'] = max(d['blocked'], r['bl']); d['first'] = min(d['first'], r['f']); d['last'] = max(d['last'], r['l'])
        res['dns'] = sorted(dq.values(), key=lambda x: (-x['blocked'], -x['count']))[:300]
        res['apps'] = apps.app_usage(c, wins, self.app.bucket)
        res['violations'] = [dict(r) for ip, a, b in wins for r in c.execute('SELECT * FROM violations WHERE ip=? AND ts>=? AND ts<=? ORDER BY ts', (ip, a - 120, b + 120))]
        res['events'] = [dict(r) for ip, a, b in wins for r in c.execute('SELECT * FROM events WHERE ip=? AND ts>=? AND ts<=? ORDER BY ts LIMIT 200', (ip, a - 600, b + 600))]
        return res

    def api_violations(self, c, q, user):
        t0, t1 = _rng(q, 24 * 7)
        self.app.audit(user, self.client_address[0], 'lihat_pelanggaran', f'{t0}-{t1}')
        flt = q.get('tampil', ['aksi'])[0]
        cond = " AND intent='aksi'" if flt == 'aksi' else (" AND COALESCE(intent,'latar')<>'aksi'" if flt == 'latar' else '')
        rows = [dict(r) for r in c.execute('SELECT ts,kind,ip,mac,dst,dport,proto,name,category,app,intent,evidence,raw FROM violations '
                                           f'WHERE ts>=? AND ts<=?{cond} ORDER BY ts DESC LIMIT 3000', (t0, t1))]
        totals = {r[0] or 'latar': r[1] for r in c.execute('SELECT intent, COUNT(*) FROM violations WHERE ts>=? AND ts<=? GROUP BY intent', (t0, t1))}
        rule_cats = counted_categories(c)
        agg = {}
        # sesi dimuat sekali untuk semua IP/MAC (dulu 1-2 kueri per baris x 3000 baris)
        by_ip, by_mac = {}, {}
        ips = sorted({r['ip'] for r in rows}); macs = sorted({r['mac'] for r in rows if r['mac']})
        for col, vals, idx, pad in (('ip', ips, by_ip, 120), ('mac', macs, by_mac, 86400)):
            for i in range(0, len(vals), 400):
                part = vals[i:i + 400]
                for x in _session_rows_many(c, f's.{col} IN ({",".join("?" * len(part))})', part, t0 - pad, t1 + pad):
                    idx.setdefault(x[col], []).append(x)
        for r in rows:
            w = [x for x in by_ip.get(r['ip'], []) if x['start'] <= r['ts'] + 120 and (x['end'] or x['last_seen']) >= r['ts'] - 120]
            by_ip_hit = bool(w)
            if not w and r['mac']:  # cadangan: cocokkan MAC dengan sesi terdekat (±1 hari)
                w = [x for x in by_mac.get(r['mac'], []) if x['start'] <= r['ts'] + 86400 and (x['end'] or x['last_seen']) >= r['ts'] - 86400][:1]
            w = [{'source': x['source'], 'user': x['user'], 'name': x['name'] or x['user_comment'], 'mac': x['mac'], 'host': x['host'],
                  **({'device': apps.device_of(x['host'])} if by_ip_hit else {}), 'start': x['start'], 'end': x['end'] or x['last_seen']} for x in w]
            r['who'] = w[0] if w else None
            key = (w[0]['user'] or w[0]['host'] or r['mac']) if w else (r['mac'] or r['ip'])
            r['what'] = violation.describe(r)
            r['counted'] = r['intent'] == 'aksi' and r['category'] in rule_cats
            r.pop('raw', None)
            a = agg.setdefault(key, {'key': key, 'name': (w[0]['name'] if w else None), 'count': 0, 'counted': 0, 'events': set(),
                                     'vpn': 0, 'situs': 0, 'first': r['ts'], 'last': r['ts'], 'ips': set(), 'acts': {}})
            cat = r['category'] or 'belum diketahui'
            a['count'] += 1; a[cat] = a.get(cat, 0) + 1; a['ips'].add(r['ip'])
            if r['counted']:
                a['counted'] += 1; a['events'].add(r['ts'] // engine.EVENT_SECONDS)
            label = f"{violation.CAT_LABEL.get(cat, cat)}: {r['app'] or r['name'] or r['dst']}"
            act = a['acts'].setdefault(label, {'label': label, 'n': 0, 'intent': r['intent'], 'counted': r['counted'], 'evidence': None})
            act['n'] += 1; act['evidence'] = act['evidence'] or r['evidence']
            a['first'] = min(a['first'], r['ts']); a['last'] = max(a['last'], r['ts'])
        for a in agg.values():
            a['ips'] = sorted(a['ips'])
            a['events'] = len(a['events'])  # kejadian (percobaan berulang <=10 menit = 1) — yang dihitung Aturan Sanksi
            a['acts'] = sorted(a['acts'].values(), key=lambda x: (not x['counted'], x['intent'] != 'aksi', -x['n']))[:8]
        return {'rows': rows[:500], 'all_rows': rows if q.get('_all') else None,
                'people': sorted(agg.values(), key=lambda x: (x['events'], x['count']), reverse=True),
                'totals': totals, 'filter': flt, 'rule_categories': sorted(rule_cats)}

    def api_config(self, c, q, user):
        r = c.execute("SELECT ts,data FROM snapshots WHERE name='router_config'").fetchone()
        self.app.audit(user, self.client_address[0], 'lihat_konfigurasi')
        return {'ts': r['ts'], 'data': json.loads(r['data'])} if r else {'ts': None, 'data': None}


    def api_audit(self, c, q, user):
        return {'rows': [dict(r) for r in c.execute('SELECT * FROM audit ORDER BY ts DESC LIMIT 500')],
                'remote': [dict(r) for r in c.execute('SELECT * FROM remote_access ORDER BY ts DESC LIMIT 300')]}

    # ---------- realtime ----------
    def api_live(self, c, q, user):
        now = int(time.time())
        m = {r['key']: r['value'] for r in c.execute('SELECT key, value FROM metrics WHERE ts=(SELECT MAX(ts) FROM metrics WHERE key=\'cpu\')')}
        cpu = [[r['ts'], r['value']] for r in c.execute("SELECT ts, value FROM metrics WHERE key='cpu' AND ts>=? ORDER BY ts", (now - 3600,))]
        active = c.execute("SELECT COUNT(*) FROM sessions WHERE end IS NULL AND last_seen>=?", (now - 300,)).fetchone()[0]
        ver = self.app.data_version(c); b0 = ver[0]
        # klien & DNS teratas hanya berubah tiap flush (5 menit): disimpan per versi data, bukan dihitung tiap 10 detik
        top, dns = self.app.cached(('live',), ver, lambda c2: self._live_heavy(c2, b0, now))
        top = [dict(r) for r in top]; dns = [dict(r) for r in dns]
        for r in top:
            r['who'] = who_had(c, r['client_ip'], now - 900, now)[:1]
        for r in dns:
            a = apps.app_of(r['name']); r['app'] = a[0] if a else None
        viol = [dict(r) for r in c.execute("SELECT ts, kind, ip, name, category, person, app, intent, evidence, dst, dport, raw FROM violations "
                                           "WHERE ts>=? AND intent='aksi' ORDER BY ts DESC LIMIT 20", (now - 3600,))]
        for x in viol:
            x['what'] = violation.describe(x); x.pop('raw', None)
        alerts = [dict(r) for r in c.execute('SELECT ts, kind, text FROM alerts ORDER BY id DESC LIMIT 10')]
        return {'now': now, 'metrics': m, 'cpu': cpu, 'active': active, 'top': top, 'dns': dns, 'violations': viol, 'alerts': alerts,
                'last_flow': b0, 'mode': db.get_setting(c, 'mode', 'uji')}

    def _live_heavy(self, c, b0, now):
        # INDEXED BY: tanpa ini SQLite membaca SELURUH tabel (urut klien / urut nama) demi 5-10 menit data terakhir
        top = [dict(r) for r in c.execute('SELECT client_ip, SUM(bytes_up) up, SUM(bytes_down) down FROM flows INDEXED BY flows_bucket '
                                          'WHERE bucket>=? GROUP BY client_ip ORDER BY SUM(bytes_up+bytes_down) DESC LIMIT 10', (b0 - self.app.bucket,))]
        dns = [dict(r) for r in c.execute('SELECT name, SUM(count) n, COUNT(DISTINCT client_ip) u, MAX(blocked) bl FROM dns_queries INDEXED BY dnsq_bucket '
                                          'WHERE bucket>=? GROUP BY name ORDER BY n DESC LIMIT 25', (now - 600 - now % self.app.bucket,))]
        return top, dns

    # ---------- aplikasi ----------
    def _windows(self, c, q, t0, t1):
        wins, label = [], ''
        if q.get('session'):
            s = c.execute('SELECT * FROM sessions WHERE id=?', (int(q['session'][0]),)).fetchone()
            if s:
                wins.append((s['ip'], max(s['start'], t0), min(s['end'] or s['last_seen'], t1))); label = f"sesi {s['user'] or s['host'] or ''} {s['ip']}"
        elif q.get('user'):
            u = q['user'][0]
            for s in _session_rows(c, 's.user=? OR s.mac=?', (u, u.upper()), t0, t1):
                wins.append((s['ip'], max(s['start'], t0), min(s['end'] or s['last_seen'], t1)))
            label = f'akun {u}'
        elif q.get('ip'):
            wins.append((q['ip'][0], t0, t1)); label = f"IP {q['ip'][0]}"
        return wins, label

    def api_apps(self, c, q, user):
        t0, t1 = _rng(q, 24)
        if q.get('session') or q.get('user') or q.get('ip'):
            wins, label = self._windows(c, q, t0, t1)
            return {'label': label, 'apps': apps.app_usage(c, wins, self.app.bucket)}
        # ringkasan seluruh jaringan dari permintaan DNS (pasti) per aplikasi; berat -> disimpan per bucket
        return self.app.cached(('apps',) + self.app.range_key(t0, t1), self.app.data_version(c)[1],
                               lambda c2: self._apps_all(c2, t0, t1))

    def _apps_all(self, c, t0, t1):
        agg = {}
        for r in c.execute('SELECT name, client_ip, bucket, count FROM dns_queries WHERE bucket>=? AND bucket<=?', (t0 - t0 % self.app.bucket, t1)):
            a = apps.app_of(r['name'])
            if not a:
                continue
            o = agg.setdefault(a[0], {'app': a[0], 'category': a[1], 'queries': 0, 'devices': set(), 'slots': set()})
            o['queries'] += r['count']; o['devices'].add(r['client_ip']); o['slots'].add((r['client_ip'], r['bucket']))
        out = []
        for o in agg.values():
            bh = [0] * 24
            for _, b in o['slots']:
                bh[((b + 25200) // 3600) % 24] += 1
            out.append({'app': o['app'], 'category': o['category'], 'queries': o['queries'], 'devices': len(o['devices']),
                        'device_minutes': len(o['slots']) * self.app.bucket // 60, 'by_hour': bh})
        return {'apps': sorted(out, key=lambda x: -x['device_minutes']), 'from': t0, 'to': t1}

    # ---------- aturan & sanksi ----------
    def api_rules(self, c, q, user):
        return {'rules': [dict(r) for r in c.execute('SELECT * FROM rules ORDER BY threshold, ord')], 'actions': engine.ACTIONS,
                'categories': engine.CATEGORIES, 'rates': engine.RATES, 'mode': db.get_setting(c, 'mode', 'uji')}

    def post_rules_save(self, c, body, user):
        rules = body.get('rules') or []
        if len(rules) > 20:
            raise ValueError('maksimal 20 aturan')
        clean = []
        for i, r in enumerate(rules):
            act = r.get('action')
            if act not in engine.ACTIONS:
                raise ValueError(f'sanksi tidak dikenal: {act}')
            cats = [x for x in (r.get('categories') or []) if x in engine.CATEGORIES]
            if not cats:
                raise ValueError(f'aturan "{r.get("name")}" belum memilih jenis pelanggaran')
            thr, win = int(r.get('threshold') or 0), int(r.get('window_h') or 0)
            if thr < 1 or not 1 <= win <= 240:
                raise ValueError('ambang minimal 1, jendela 1-240 jam')
            rate = int(r['rate_mbps']) if act == 'lambat' else None
            if act == 'lambat' and rate not in engine.RATES:
                raise ValueError(f'kecepatan harus salah satu dari {engine.RATES} Mbps')
            dur = None if act in ('blokir_admin', 'telegram') else int(r.get('duration_min') or 60)
            if dur is not None and not 5 <= dur <= 10080:
                raise ValueError('durasi 5 menit - 7 hari')
            clean.append((i, 1 if r.get('enabled', True) else 0, str(r.get('name') or f'Tingkat {i+1}')[:80], thr, win,
                          int(r.get('days') or 0), ','.join(cats), act, rate, dur, str(r.get('message') or '')[:500], r.get('id')))
        ids = [x[-1] for x in clean if x[-1]]
        c.execute(f'DELETE FROM rules WHERE id NOT IN ({",".join("?" * len(ids)) or "NULL"})', ids)
        for x in clean:
            if x[-1] and c.execute('SELECT 1 FROM rules WHERE id=?', (x[-1],)).fetchone():
                c.execute('UPDATE rules SET ord=?,enabled=?,name=?,threshold=?,window_h=?,days=?,categories=?,action=?,rate_mbps=?,duration_min=?,message=? WHERE id=?', x)
            else:
                c.execute('INSERT INTO rules(ord,enabled,name,threshold,window_h,days,categories,action,rate_mbps,duration_min,message) VALUES(?,?,?,?,?,?,?,?,?,?,?)', x[:-1])
        return {'ok': True}

    def post_mode_set(self, c, body, user):
        m = body.get('mode')
        if m not in ('uji', 'aktif'):
            raise ValueError('mode harus uji/aktif')
        db.set_setting(c, 'mode', m)
        engine.alert(c, 'sistem', f'Mode sanksi diubah ke {m.upper()} oleh {user}.')
        return {'ok': True, 'mode': m}

    def api_sanctions(self, c, q, user):
        t0, t1 = _rng(q, 24 * 7)
        rows = [dict(r) for r in c.execute('SELECT * FROM sanctions WHERE start>=? AND start<=? ORDER BY start DESC LIMIT 500', (t0, t1))]
        now = int(time.time())
        for r in rows:
            r['active'] = r['revoked_ts'] is None and (r['end'] is None or r['end'] > now) and r['action'] not in ('telegram', 'dikecualikan')
            r['ips'] = engine.current_ips(c, r['person'], now) if r['active'] else []
        return {'rows': rows, 'mode': db.get_setting(c, 'mode', 'uji')}

    def post_sanction_revoke(self, c, body, user):
        n = c.execute('UPDATE sanctions SET revoked_ts=?, revoked_by=? WHERE id=? AND revoked_ts IS NULL', (int(time.time()), user, int(body['id']))).rowcount
        if not n:
            raise ValueError('sanksi tidak ditemukan / sudah dicabut')
        return {'ok': True}

    # ---------- pengecualian ----------
    def api_exemptions(self, c, q, user):
        profiles = [dict(r) for r in c.execute('SELECT profile, COUNT(*) n FROM users GROUP BY profile ORDER BY n DESC')]
        return {'rows': [dict(r) for r in c.execute('SELECT * FROM exemptions ORDER BY kind, value')], 'profiles': profiles,
                'fixed': [f'{ip} (general.exempt_ips)' for ip in sorted(engine.FIXED_EXEMPT_IPS)] +
                         ['Jaringan di luar general.client_networks (perangkat jaringan, server, PC kantor) tidak pernah dikenai sanksi',
                          'Alamat di daftar AGENT-BLOK-EXEMPT router (perangkat bypass)']}

    def api_users(self, c, q, user):
        term = (q.get('q', [''])[0]).strip()
        if len(term) < 2:
            return {'rows': []}
        like = f'%{term}%'
        return {'rows': [dict(r) for r in c.execute('SELECT user, comment, profile FROM users WHERE user LIKE ? OR comment LIKE ? ORDER BY user LIMIT 30', (like, like))]}

    def post_exempt_add(self, c, body, user):
        kind, val = body.get('kind'), str(body.get('value') or '').strip()
        if kind not in ('profile', 'user', 'mac') or not val:
            raise ValueError('jenis harus profil/akun/MAC dan nilai wajib diisi')
        if kind == 'mac':
            if not MAC_RE.match(val):
                raise ValueError('format MAC salah')
            val = val.upper().replace('-', ':')
        if kind == 'profile' and not c.execute('SELECT 1 FROM users WHERE profile=?', (val,)).fetchone():
            raise ValueError('profil tidak ada di data MikroTik')
        if kind == 'user' and not c.execute('SELECT 1 FROM users WHERE user=?', (val,)).fetchone():
            raise ValueError('akun tidak ada di data MikroTik')
        c.execute('INSERT OR IGNORE INTO exemptions(kind,value,reason,admin,created) VALUES(?,?,?,?,?)', (kind, val, str(body.get('reason') or '')[:200], user, int(time.time())))
        return {'ok': True}

    def post_exempt_del(self, c, body, user):
        c.execute('DELETE FROM exemptions WHERE id=?', (int(body['id']),)); return {'ok': True}

    # ---------- VPN ----------
    def api_vpn(self, c, q, user):
        now = int(time.time())
        return {'allow': [dict(r) | {'active': r['expires'] > now} for r in c.execute('SELECT * FROM vpn_allow ORDER BY expires DESC')],
                'blocked_extra': [dict(r) for r in c.execute('SELECT * FROM vpn_block ORDER BY created DESC')],
                'new_domains': self.app.cached(('vpn_new', len(list(c.execute('SELECT 1 FROM vpn_block')))), self.app.data_version(c)[1],
                                               lambda c2: engine.Engine(self.app.cfg).new_vpn_domains(c2)),
                'blocked_builtin': ['Cloudflare WARP / 1.1.1.1 (domain, DoH 162.159.36.1 & 46.1, 4 rentang WARP)', 'NordVPN', 'Turbo VPN', 'LetsVPN',
                                    'ProtonVPN', 'Windscribe', 'Surfshark', 'Hotspot Shield', 'Psiphon', 'Urban VPN', 'ExpressVPN',
                                    'VPN browser Transsion/Infinix', 'DNS terenkripsi publik (DoT port 853, DoH)'],
                'attempts': [dict(r) for r in c.execute("SELECT person, COUNT(*) n, MAX(ts) last FROM violations WHERE category IN ('vpn','dugaan_vpn') AND ts>=? GROUP BY person ORDER BY n DESC LIMIT 50", (now - 7 * 86400,))]}

    def post_vpn_allow_add(self, c, body, user):
        kind, val = body.get('kind'), str(body.get('value') or '').strip()
        days = float(body.get('days') or 0)
        if kind not in ('user', 'mac') or not val:
            raise ValueError('pilih akun atau MAC')
        if not 0 < days <= 365:
            raise ValueError('masa berlaku 1 jam - 365 hari')
        if not str(body.get('reason') or '').strip():
            raise ValueError('alasan wajib diisi')
        if kind == 'mac':
            if not MAC_RE.match(val):
                raise ValueError('format MAC salah')
            val = val.upper().replace('-', ':')
        elif not c.execute('SELECT 1 FROM users WHERE user=?', (val,)).fetchone():
            raise ValueError('akun tidak ada di data MikroTik')
        c.execute('INSERT INTO vpn_allow(kind,value,reason,expires,admin,created) VALUES(?,?,?,?,?,?)',
                  (kind, val, str(body['reason'])[:200], int(time.time() + days * 86400), user, int(time.time())))
        return {'ok': True}

    def post_vpn_allow_del(self, c, body, user):
        c.execute('UPDATE vpn_allow SET expires=? WHERE id=?', (int(time.time()), int(body['id']))); return {'ok': True}

    def post_vpn_block_add(self, c, body, user):
        d = str(body.get('domain') or '').strip().lower().rstrip('.')
        if not re.fullmatch(r'[a-z0-9-]+(\.[a-z0-9-]+)+', d) or not apps.looks_vpn(d) and not body.get('force'):
            raise ValueError('domain tidak valid / tidak tampak seperti VPN')
        c.execute('INSERT OR IGNORE INTO vpn_block(domain,admin,created) VALUES(?,?,?)', (d, user, int(time.time())))
        return {'ok': True, 'note': 'Diblokir: IP domain ini (dari cache DNS router) dikirim ke daftar AGENT-BLOK-VPN router dalam ±1 menit.'}

    def post_vpn_block_del(self, c, body, user):
        c.execute('DELETE FROM vpn_block WHERE id=?', (int(body['id']),)); return {'ok': True}

    # ---------- perangkat hilang ----------
    def api_watch(self, c, q, user):
        rows = [dict(r) for r in c.execute('SELECT * FROM watch ORDER BY active DESC, created DESC')]
        for r in rows:
            v = r['value']
            if r['kind'] == 'user':
                where, args = 's.user=?', (v,)
            elif r['kind'] == 'mac':
                where, args = 's.mac=?', (v.upper(),)
            else:
                where, args = 's.host LIKE ?', (f'%{v}%',)
            r['history'] = _session_rows(c, where, args, int(time.time()) - 7 * 86400, int(time.time()))[:30]
        return {'rows': rows}

    def post_watch_add(self, c, body, user):
        kind, val = body.get('kind'), str(body.get('value') or '').strip()
        if kind not in ('user', 'mac', 'host') or len(val) < 3:
            raise ValueError('isi akun / MAC / nama HP (min. 3 huruf)')
        c.execute('INSERT INTO watch(kind,value,note,admin,created) VALUES(?,?,?,?,?)', (kind, val.upper() if kind == 'mac' else val, str(body.get('note') or '')[:200], user, int(time.time())))
        return {'ok': True}

    def post_watch_del(self, c, body, user):
        c.execute('UPDATE watch SET active=0 WHERE id=?', (int(body['id']),)); return {'ok': True}

    # ---------- pengaturan (Telegram, feed router) ----------
    def api_settings(self, c, q, user):
        tok = db.get_setting(c, 'tg_token')
        sent = {r[0]: r[1] for r in c.execute('SELECT sent, COUNT(*) FROM alerts GROUP BY sent')}
        return {'tg_set': bool(tok), 'tg_token_hint': ('…' + tok[-4:]) if tok else '', 'tg_chat': db.get_setting(c, 'tg_chat', ''),
                'tg_chat_name': db.get_setting(c, 'tg_chat_name', ''), 'tg_kinds': db.get_setting(c, 'tg_kinds', 'sanksi,perangkat_hilang,sistem,akses_remote'),
                'alerts_sent': sent, 'mode': db.get_setting(c, 'mode', 'uji'), 'feed_token': engine.feed_token(c),
                'feed_status': c.execute("SELECT value, ts FROM status WHERE key='feed_terakhir'").fetchone() and dict(c.execute("SELECT value, ts FROM status WHERE key='feed_terakhir'").fetchone())}

    def post_tg_save(self, c, body, user):
        if body.get('token'):
            tok = str(body['token']).strip()
            if not re.fullmatch(r'\d{5,12}:[A-Za-z0-9_-]{30,}', tok):
                raise ValueError('format token BotFather salah (contoh: 123456789:AA...)')
            me = engine.telegram_call(tok, 'getMe', {})
            if not me or not me.get('ok'):
                raise ValueError('token ditolak Telegram')
            db.set_setting(c, 'tg_token', tok); db.set_setting(c, 'tg_bot', me['result'].get('username', ''))
        if 'chat' in body:
            db.set_setting(c, 'tg_chat', str(body['chat']).strip()); db.set_setting(c, 'tg_chat_name', str(body.get('chat_name') or '')[:100])
        if 'kinds' in body:
            db.set_setting(c, 'tg_kinds', ','.join(k for k in body['kinds'] if k in ('pelanggaran', 'sanksi', 'perangkat_hilang', 'sistem', 'akses_remote')))
        return {'ok': True}

    def post_tg_detect(self, c, body, user):
        tok = db.get_setting(c, 'tg_token')
        if not tok:
            raise ValueError('simpan token dulu')
        r = engine.telegram_call(tok, 'getUpdates', {'limit': 100})
        chats = {}
        for u in (r or {}).get('result', []):
            m = u.get('message') or u.get('my_chat_member') or u.get('channel_post') or {}
            ch = m.get('chat') or {}
            if ch.get('id'):
                chats[ch['id']] = {'id': ch['id'], 'name': ch.get('title') or ' '.join(x for x in (ch.get('first_name'), ch.get('last_name')) if x) or ch.get('username'), 'type': ch.get('type')}
        return {'chats': list(chats.values())}

    def post_tg_test(self, c, body, user):
        tok, chat = db.get_setting(c, 'tg_token'), db.get_setting(c, 'tg_chat')
        if not tok or not chat:
            raise ValueError('token dan chat belum diatur')
        r = engine.telegram_call(tok, 'sendMessage', {'chat_id': chat, 'text': f'NetMon Kampus: uji notifikasi oleh {user} berhasil.'})
        if not r or not r.get('ok'):
            raise ValueError('gagal mengirim (cek chat / bot sudah di-/start)')
        return {'ok': True}

    def post_tg_clear(self, c, body, user):
        c.execute("DELETE FROM settings WHERE key IN ('tg_token','tg_chat','tg_chat_name','tg_bot')"); return {'ok': True}

    # ---------- laporan per orang ----------
    def api_report(self, c, q, user):
        t0, t1 = _rng(q, 24 * 7)
        term = (q.get('user', [''])[0]).strip()
        self.app.audit(user, self.client_address[0], 'laporan', f'{term} {t0}-{t1}')
        if not term:
            raise ValueError('akun/MAC wajib')
        mac = term.upper().replace('-', ':') if MAC_RE.match(term) else None
        info = dict(c.execute('SELECT * FROM users WHERE user=?', (term,)).fetchone() or {}) if not mac else {}
        sess = _session_rows(c, 's.mac=?' if mac else 's.user=?', (mac or term,), t0, t1)
        wins = [(s['ip'], max(s['start'], t0), min(s['end'] or s['last_seen'], t1)) for s in sess]
        person = f'mac:{mac}' if mac else term
        viol = [dict(r) for r in c.execute('SELECT ts, kind, ip, mac, name, category, dst, dport, app, intent, evidence, raw FROM violations '
                                           'WHERE person=? AND ts>=? AND ts<=? ORDER BY ts', (person, t0, t1))]
        rule_cats = counted_categories(c)
        for v in viol:
            v['what'] = violation.describe(v); v.pop('raw', None)
            v['counted'] = v['intent'] == 'aksi' and v['category'] in rule_cats
        sanc = [dict(r) for r in c.execute('SELECT * FROM sanctions WHERE person=? AND start>=? AND start<=? ORDER BY start', (person, t0, t1))]
        act = activity(c, wins, self.app.bucket, limit=50)
        devices = sorted({(s['mac'], s['host'], apps.device_of(s['host'])) for s in sess if s['mac']}, key=str)
        hits = [dict(r) for ip, a, b in wins for r in c.execute('SELECT ts, page, host, device FROM web_hits WHERE ip=? AND ts>=? AND ts<=?', (ip, a, b))]
        return {'term': term, 'info': info, 'sessions': sess, 'violations': viol, 'sanctions': sanc, 'apps': apps.app_usage(c, wins, self.app.bucket),
                'domains': act['domains'][:40], 'total_up': act['total_up'], 'total_down': act['total_down'],
                'devices': [{'mac': d[0], 'host': d[1], 'type': d[2]} for d in devices], 'web_hits': hits[:50],
                'from': t0, 'to': t1, 'generated': int(time.time()), 'by': user}

    # ---------- ekspor Excel ----------
    def _send_file(self, data, name, ctype):
        self.send_response(200)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Disposition', f'attachment; filename="{name}"')
        self.send_header('Cache-Control', 'no-store'); self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data)

    def _xlsx_report(self, c, q, user):
        """Laporan LENGKAP satu orang/perangkat: ringkasan, sesi, pelanggaran, sanksi, aplikasi, semua domain, setiap koneksi, setiap permintaan DNS."""
        rep = self.api_report(c, q, user)
        t0, t1 = rep['from'], rep['to']
        wins = [(s['ip'], max(s['start'], t0), min(s['end'] or s['last_seen'], t1)) for s in rep['sessions']]
        self.app.audit(user, self.client_address[0], 'ekspor_lengkap', f"{rep['term']} {t0}-{t1}")
        mb = lambda b: round((b or 0) / 1048576, 2)
        info, b = rep['info'], self.app.bucket
        LIMIT = 200000
        flows, dns = [], []
        for ip, a, z in wins:
            if len(flows) < LIMIT:
                flows += [(r[0], ip, *r[1:]) for r in c.execute(
                    'SELECT bucket, remote_ip, remote_port, proto, bytes_down, bytes_up, conns FROM flows '
                    'WHERE client_ip=? AND bucket>=? AND bucket<=? ORDER BY bucket', (ip, a - a % b, z))]
            if len(dns) < LIMIT:
                dns += [(r[0], ip, *r[1:]) for r in c.execute(
                    'SELECT bucket, name, qtype, count, blocked FROM dns_queries WHERE client_ip=? AND bucket>=? AND bucket<=? ORDER BY bucket',
                    (ip, a - a % b, z))]
        flows.sort(); dns.sort()
        names = _names(c, list({r[2] for r in flows}))
        act = activity(c, wins, b, limit=100000)
        title = f"Laporan NetMon — {info.get('comment') or ''} {rep['term']}".strip()
        period = f"Rentang {_fmt(t0)} s/d {_fmt(t1)} · dibuat {_fmt(rep['generated'])} oleh {user}"
        tot_v = sum(1 for v in rep['violations'] if v['counted'])
        sheets = [
            xlsx.Sheet('Ringkasan', [('Keterangan', 34, 'text'), ('Isi', 60, 'text')], [
                ('Akun / MAC', rep['term']), ('Nama', info.get('comment') or ''), ('Profil HotSpot', info.get('profile') or ''),
                ('Rentang mulai', _fmt(t0)), ('Rentang selesai', _fmt(t1)),
                ('Jumlah sesi', len(rep['sessions'])), ('Total unduh (MB)', mb(act['total_down'])), ('Total unggah (MB)', mb(act['total_up'])),
                ('Pelanggaran dihitung sanksi', tot_v), ('Semua catatan pelanggaran', len(rep['violations'])), ('Sanksi', len(rep['sanctions'])),
                ('Perangkat', '; '.join(f"{d['mac']} {d['host'] or ''} {d['type'] or ''}".strip() for d in rep['devices']) or '-'),
                ('Catatan', 'Isi pesan dan isi halaman HTTPS tidak direkam. Nama domain dari DNS = pasti; nama untuk IP tujuan (CDN) = kemungkinan.'),
            ], title=title, notes=[period]),
            xlsx.Sheet('Sesi', [('Mulai', 17, 'dt'), ('Selesai', 17, 'dt'), ('Durasi (menit)', 11, 'int'), ('Sumber', 10, 'text'), ('Akun', 16, 'text'),
                                ('Nama', 24, 'text'), ('IP', 16, 'text'), ('MAC', 19, 'text'), ('Nama HP', 20, 'text'), ('Jenis perangkat', 16, 'text')],
                       [(s['start'], s['end'] or s['last_seen'], max(0, ((s['end'] or s['last_seen']) - s['start']) // 60), s['source'], s['user'],
                         s['name'] or s.get('user_comment'), s['ip'], s['mac'], s['host'], apps.device_of(s['host'])) for s in sorted(rep['sessions'], key=lambda x: x['start'])],
                       title='Sesi login / perangkat', notes=[period]),
            xlsx.Sheet('Pelanggaran', [('Waktu', 17, 'dt'), ('Yang dilakukan', 60, 'text'), ('Dihitung sanksi', 14, 'text'), ('Kategori', 16, 'text'),
                                       ('Aplikasi / domain', 28, 'text'), ('IP', 16, 'text'), ('Tujuan', 22, 'text'), ('Bukti browser', 22, 'text')],
                       [(v['ts'], v['what'], 'ya' if v['counted'] else ('tidak (otomatis)' if v['intent'] != 'aksi' else 'tidak (kategori di luar aturan)'),
                         violation.CAT_LABEL.get(v['category'], v['category'] or ''), v['app'] or v['name'], v['ip'], f"{v['dst'] or ''}:{v['dport'] or ''}".strip(':'),
                         v['evidence']) for v in rep['violations']], title='Pelanggaran', notes=[period]),
            xlsx.Sheet('Sanksi', [('Mulai', 17, 'dt'), ('Tingkat', 28, 'text'), ('Sanksi', 18, 'text'), ('Kecepatan (Mbps)', 12, 'num'),
                                  ('Sampai', 17, 'dt'), ('Mode uji', 9, 'text'), ('Dicabut oleh', 16, 'text')],
                       [(s['start'], s['rule_name'], engine.ACTIONS.get(s['action'], s['action']), s.get('rate_mbps'), s['end'], 'ya' if s['test'] else 'tidak',
                         s.get('revoked_by')) for s in rep['sanctions']], title='Sanksi', notes=[period]),
            xlsx.Sheet('Aplikasi', [('Aplikasi', 24, 'text'), ('Kategori', 16, 'text'), ('Waktu aktif (menit)', 14, 'int'), ('Data (MB)', 12, 'num'), ('Permintaan DNS', 13, 'int')],
                       [(a['app'], a['category'], a['minutes'], mb(a['bytes']), a['dns']) for a in rep['apps']],
                       title='Aplikasi yang dipakai', notes=['Waktu aktif = jumlah interval 5 menit yang ada trafik/DNS ke aplikasi tersebut.']),
            xlsx.Sheet('Domain', [('Domain (kemungkinan)', 34, 'text'), ('Data (MB)', 12, 'num'), ('Koneksi', 10, 'int'), ('Pertama', 17, 'dt'), ('Terakhir', 17, 'dt')],
                       [(d['name'], mb(d['bytes']), d['conns'], d['first'], d['last']) for d in act['domains']], title='Semua tujuan per domain', notes=[period]),
            xlsx.Sheet('Koneksi detail', [('Waktu (5 menit)', 17, 'dt'), ('IP perangkat', 16, 'text'), ('IP tujuan', 17, 'text'), ('Kemungkinan nama', 34, 'text'),
                                          ('Layanan', 13, 'text'), ('Port', 8, 'int'), ('Protokol', 9, 'text'), ('Unduh (MB)', 11, 'num'), ('Unggah (MB)', 11, 'num'), ('Koneksi', 9, 'int')],
                       [(r[0], r[1], r[2], ', '.join((names.get(r[2]) or [])[:2]), PORTS.get(r[3], ''), r[3], PROTO.get(r[4], str(r[4])), mb(r[5]), mb(r[6]), r[7])
                        for r in flows[:LIMIT]], title='Setiap koneksi (per 5 menit)',
                       notes=[period] + ([f'Dipotong pada {LIMIT:,} baris.'] if len(flows) > LIMIT else [])),
            xlsx.Sheet('DNS detail', [('Waktu (5 menit)', 17, 'dt'), ('IP perangkat', 16, 'text'), ('Domain diminta', 44, 'text'), ('Jenis', 7, 'text'),
                                      ('Jumlah', 9, 'int'), ('Diblokir', 9, 'text')],
                       [(r[0], r[1], r[2], r[3], r[4], 'ya' if r[5] else '') for r in dns[:LIMIT]], title='Setiap permintaan DNS (pasti)',
                       notes=[period] + ([f'Dipotong pada {LIMIT:,} baris.'] if len(dns) > LIMIT else [])),
        ]
        fn = f'netmon-{re.sub("[^A-Za-z0-9_-]", "_", rep["term"])}-{time.strftime("%Y%m%d", time.localtime(t0))}-{time.strftime("%Y%m%d", time.localtime(t1))}.xlsx'
        return self._send_file(xlsx.build(sheets), fn, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

    def _xlsx_network(self, c, q, user):
        """Seluruh jaringan pada rentang: semua sesi, semua pelanggaran (dengan siapa), semua sanksi, ringkasan per orang."""
        t0, t1 = _rng(q, 24)
        if t1 - t0 > 8 * 86400:
            raise ValueError('rentang maksimal 8 hari')
        self.app.audit(user, self.client_address[0], 'ekspor_jaringan', f'{t0}-{t1}')
        period = f'Rentang {_fmt(t0)} s/d {_fmt(t1)} · dibuat {_fmt(int(time.time()))} oleh {user}'
        sess = _session_rows_many(c, '1=1', (), t0, t1)
        qv = dict(q); qv['tampil'] = ['semua']; qv['_all'] = ['1']
        v = self.api_violations(c, qv, user)
        sanc = [dict(r) for r in c.execute('SELECT * FROM sanctions WHERE start>=? AND start<=? ORDER BY start', (t0, t1))]
        tag = lambda r: 'ya' if r['counted'] else ('tidak (otomatis)' if r['intent'] != 'aksi' else 'tidak (kategori di luar aturan)')
        sheets = [
            xlsx.Sheet('Ringkasan per orang', [('Siapa (akun/MAC)', 22, 'text'), ('Nama', 26, 'text'), ('Kejadian dihitung', 12, 'int'), ('Semua catatan', 11, 'int'),
                                               ('Yang dilakukan', 70, 'text'), ('Pertama', 17, 'dt'), ('Terakhir', 17, 'dt'), ('IP', 22, 'text')],
                       [(p['key'], p['name'], p['events'], p['count'], '; '.join(f"{a['label']} ×{a['n']}" for a in p['acts']), p['first'], p['last'], ', '.join(p['ips']))
                        for p in v['people']], title='Pelanggaran per orang/perangkat', notes=[period, 'Kejadian = percobaan dalam 10 menit yang sama dihitung 1.']),
            xlsx.Sheet('Pelanggaran', [('Waktu', 17, 'dt'), ('Akun', 16, 'text'), ('Nama', 24, 'text'), ('MAC', 19, 'text'), ('IP', 16, 'text'),
                                       ('Yang dilakukan', 60, 'text'), ('Dihitung sanksi', 14, 'text'), ('Kategori', 18, 'text')],
                       [(r['ts'], (r['who'] or {}).get('user'), (r['who'] or {}).get('name'), r['mac'] or (r['who'] or {}).get('mac'), r['ip'], r['what'], tag(r),
                         violation.CAT_LABEL.get(r['category'], r['category'] or '')) for r in v['all_rows']],
                       title='Semua catatan pelanggaran', notes=[period]),
            xlsx.Sheet('Sanksi', [('Mulai', 17, 'dt'), ('Siapa', 22, 'text'), ('Nama', 24, 'text'), ('Tingkat', 28, 'text'), ('Sanksi', 18, 'text'),
                                  ('Sampai', 17, 'dt'), ('Mode uji', 9, 'text'), ('Dicabut oleh', 16, 'text')],
                       [(s['start'], personLabel(s['person']), s.get('name'), s['rule_name'], engine.ACTIONS.get(s['action'], s['action']), s['end'],
                         'ya' if s['test'] else 'tidak', s.get('revoked_by')) for s in sanc], title='Sanksi', notes=[period]),
            xlsx.Sheet('Sesi', [('Mulai', 17, 'dt'), ('Selesai', 17, 'dt'), ('Durasi (menit)', 11, 'int'), ('Sumber', 10, 'text'), ('Akun', 16, 'text'),
                                ('Nama', 24, 'text'), ('Profil', 12, 'text'), ('IP', 16, 'text'), ('MAC', 19, 'text'), ('Nama HP', 20, 'text')],
                       [(s['start'], s['end'] or s['last_seen'], max(0, ((s['end'] or s['last_seen']) - s['start']) // 60), s['source'], s['user'],
                         s['name'] or s.get('user_comment'), s.get('profile'), s['ip'], s['mac'], s['host']) for s in sorted(sess, key=lambda x: x['start'])],
                       title='Semua sesi (siapa memakai IP mana, kapan)', notes=[period]),
        ]
        fn = f'netmon-jaringan-{time.strftime("%Y%m%d", time.localtime(t0))}-{time.strftime("%Y%m%d", time.localtime(t1))}.xlsx'
        return self._send_file(xlsx.build(sheets), fn, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

    def _csv(self, c, q, user):
        rep = self.api_report(c, q, user)
        buf = io.StringIO(); w = csv.writer(buf, delimiter=';')  # ';' = pemisah kolom Excel berbahasa Indonesia (langsung terbuka per kolom)
        n1 = lambda x: f'{x:.1f}'.replace('.', ',')  # desimal koma
        f = lambda t: time.strftime('%Y-%m-%d %H:%M', time.localtime(t)) if t else ''
        w.writerow(['Laporan NetMon', rep['term'], rep['info'].get('comment', ''), f'{f(rep["from"])} s/d {f(rep["to"])}', f'dibuat {f(rep["generated"])} oleh {user}'])
        w.writerow([]); w.writerow(['SESI', 'sumber', 'akun', 'nama', 'IP', 'MAC', 'nama HP', 'mulai', 'selesai'])
        for s in rep['sessions']:
            w.writerow(['', s['source'], s['user'], s['name'] or s.get('user_comment'), s['ip'], s['mac'], s['host'], f(s['start']), f(s['end'] or s['last_seen'])])
        w.writerow([]); w.writerow(['PELANGGARAN', 'waktu', 'yang dilakukan', 'dihitung sanksi', 'kategori', 'domain', 'IP', 'tujuan'])
        for v in rep['violations']:
            w.writerow(['', f(v['ts']), v['what'], 'ya' if v['counted'] else ('tidak (otomatis)' if v['intent'] != 'aksi' else 'tidak (kategori tidak masuk aturan)'), v['category'], v['name'], v['ip'], f"{v['dst']}:{v['dport'] or ''}"])
        w.writerow([]); w.writerow(['SANKSI', 'waktu', 'aturan', 'sanksi', 'sampai', 'mode uji', 'dicabut'])
        for s in rep['sanctions']:
            w.writerow(['', f(s['start']), s['rule_name'], s['action'], f(s['end']) if s['end'] else 'sampai admin', 'ya' if s['test'] else 'tidak', s['revoked_by'] or ''])
        w.writerow([]); w.writerow(['APLIKASI', 'aplikasi', 'kategori', 'menit aktif', 'data (MB)', 'permintaan DNS'])
        for a in rep['apps']:
            w.writerow(['', a['app'], a['category'], a['minutes'], n1(a['bytes'] / 1048576), a['dns']])
        w.writerow([]); w.writerow(['DOMAIN (kemungkinan)', 'domain', 'data (MB)', 'koneksi', 'pertama', 'terakhir'])
        for d in rep['domains']:
            w.writerow(['', d['name'], n1(d['bytes'] / 1048576), d['conns'], f(d['first']), f(d['last'])])
        b = buf.getvalue().encode('utf-8-sig')
        self.send_response(200)
        self.send_header('Content-Type', 'text/csv; charset=utf-8')
        self.send_header('Content-Disposition', f'attachment; filename="netmon-{re.sub("[^A-Za-z0-9_-]", "_", rep["term"])}.csv"')
        self.send_header('Cache-Control', 'no-store'); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)

def counted_categories(c):
    """Kategori yang dipakai minimal satu Aturan Sanksi aktif."""
    cats = set()
    for r in c.execute('SELECT categories FROM rules WHERE enabled=1'):
        cats.update(x for x in (r[0] or '').split(',') if x)
    return cats


def _warm(app):
    """Isi cache halaman berat (24 jam terakhir) sesaat setelah start, agar pembukaan pertama tidak menunggu disk."""
    time.sleep(5)
    h = Handler.__new__(Handler); h.app = app; h.client_address = ('127.0.0.1', 0)
    for name in ('live', 'overview', 'apps', 'vpn', 'status'):
        c = app.con()
        try:
            getattr(h, 'api_' + name)(c, {}, None)
        except Exception:
            log.exception('warm %s gagal', name)
        finally:
            c.close()
    log.info('cache awal siap')


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('-c', '--config'); a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s')
    cfg = Config(a.config)
    Handler.app = App(cfg)
    threading.Thread(target=_warm, args=(Handler.app,), daemon=True, name='warm').start()
    h, p = cfg.hostport('web', 'listen')
    srv = ThreadingHTTPServer((h, p), Handler)
    srv.daemon_threads = True
    log.info('web listen http://%s:%s', h, p)
    srv.serve_forever()


if __name__ == '__main__':
    main()
