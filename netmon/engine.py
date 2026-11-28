"""Mesin aturan NetMon: sanksi bertingkat, pengecualian, izin VPN, perangkat hilang, dugaan VPN, notifikasi Telegram,
dan "feed" daftar alamat yang diambil router tiap menit (router yang menarik; NetMon tidak memegang akses tulis router).

Pengaman:
- mode 'uji' (bawaan): sanksi hanya dicatat (test=1), feed TIDAK berisi entri sanksi.
- hanya IP di client_networks yang bisa masuk feed; general.exempt_ips & jaringan lain tidak mungkin.
- setiap entri feed punya timeout pendek (FEED_TTL) dan diperbarui tiap menit: NetMon mati -> semua sanksi habis sendiri.
"""
import ipaddress, json, logging, secrets, time, urllib.parse, urllib.request

from . import apps, db

log = logging.getLogger('netmon.engine')
FEED_TTL = 300
ACTIONS = {'peringatan': 'Peringatan di HP pelanggar', 'telegram': 'Hanya notifikasi Telegram ke admin',
           'lambat': 'Kecepatan diturunkan', 'blokir': 'Internet diputus sementara', 'blokir_admin': 'Diputus sampai dibuka admin'}
RATES = (1, 2, 5)  # Mbps yang disiapkan di router (antrean AGENT-SANKSI-<n>M)
CATEGORIES = {'situs': 'Situs porno/judi', 'vpn': 'Memakai VPN (membuka aplikasi / menyambung)', 'dugaan_vpn': 'Dugaan VPN (pola trafik) — hanya untuk ditinjau, tidak dihitung otomatis',
              'vpn_latar': 'Aplikasi VPN terpasang, data latar belakang — tidak dihitung',
              'diblokir_lain': 'Situs lain yang diblokir pemerintah (mis. Temu, DuckDuckGo)', 'iklan/aplikasi': 'Iklan/aplikasi latar belakang — tidak dihitung'}
EVENT_SECONDS = 600  # percobaan berulang dalam 10 menit dihitung 1 kejadian (aplikasi VPN/iklan mencoba ulang terus)
FIXED_EXEMPT_IPS = set()  # diisi dari general.exempt_ips saat Engine dibuat
TUNNEL_MIN_BYTES = 20 * 1048576  # >= 20 MB dalam 15 menit
# jaringan layanan besar yang sering dihubungi langsung lewat IP (tanpa DNS): bukan VPN
KNOWN_SERVICE_NETS = [ipaddress.ip_network(n) for n in (
    '91.108.0.0/16', '149.154.160.0/20', '95.161.64.0/20',                                   # Telegram
    '57.144.0.0/14', '157.240.0.0/16', '31.13.24.0/21', '31.13.64.0/18', '179.60.192.0/22', '163.70.128.0/17',  # Meta/WhatsApp
    '74.125.0.0/16', '142.250.0.0/15', '172.217.0.0/16', '216.58.192.0/19', '173.194.0.0/16', '108.177.0.0/17', '209.85.128.0/17',  # Google
    '17.0.0.0/8',                                                                             # Apple
    '23.0.0.0/12', '23.32.0.0/11', '23.192.0.0/11', '2.16.0.0/13', '104.64.0.0/10', '184.24.0.0/13',  # Akamai
    '52.84.0.0/15', '54.230.0.0/16', '13.32.0.0/15', '199.232.0.0/16', '151.101.0.0/16',     # CloudFront, Fastly
    '118.98.0.0/16', '36.64.0.0/11', '180.240.0.0/16', '140.213.0.0/16', '14.102.0.0/16', '202.169.32.0/19',  # cache ISP Indonesia
    '128.116.0.0/16',                                                                         # Roblox
    '71.18.0.0/16', '162.128.0.0/16', '161.117.0.0/16',                                       # ByteDance/TikTok, Alibaba
    '45.57.0.0/17', '198.38.96.0/19',                                                         # Netflix
    '13.64.0.0/11', '20.0.0.0/8', '40.64.0.0/10', '52.96.0.0/11',                             # Microsoft
    '104.16.0.0/13', '104.24.0.0/14', '172.64.0.0/13',                                                        # Cloudflare CDN (WARP diblokir terpisah)
)]
VPN_PORTS = {(17, 51820): 'WireGuard', (17, 1194): 'OpenVPN', (6, 1194): 'OpenVPN', (17, 1701): 'L2TP', (6, 1723): 'PPTP'}


def known_service(ip):
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return True
    return (not a.is_global) or any(a in n for n in KNOWN_SERVICE_NETS)


def person_of(c, ip, ts, mac=None):
    """Akun HotSpot atau 'mac:XX' (jaringan tanpa login) pemegang IP pada waktu ts."""
    r = c.execute("SELECT user FROM sessions WHERE source='hotspot' AND ip=? AND start<=? AND COALESCE(end,last_seen)>=? "
                  "ORDER BY start DESC LIMIT 1", (ip, ts + 60, ts - 120)).fetchone()
    if r and r['user']:
        return r['user']
    if not mac:
        r = c.execute("SELECT mac FROM sessions WHERE ip=? AND mac IS NOT NULL AND start<=? AND COALESCE(end,last_seen)>=? "
                      "ORDER BY start DESC LIMIT 1", (ip, ts + 60, ts - 600)).fetchone()
        mac = r['mac'] if r else None
    return f'mac:{mac.upper()}' if mac else f'ip:{ip}'


def current_ips(c, person, now):
    if person.startswith('mac:'):
        q = ("SELECT DISTINCT ip FROM sessions WHERE mac=? AND end IS NULL AND last_seen>=?", (person[4:], now - 900))
    elif person.startswith('ip:'):
        return [person[3:]]
    else:
        q = ("SELECT DISTINCT ip FROM sessions WHERE source='hotspot' AND user=? AND end IS NULL AND last_seen>=?", (person, now - 300))
    return [r[0] for r in c.execute(*q)]


def display_name(c, person):
    if person.startswith(('mac:', 'ip:')):
        r = c.execute('SELECT host FROM sessions WHERE mac=? AND host IS NOT NULL ORDER BY last_seen DESC LIMIT 1', (person[4:],)).fetchone()
        return r[0] if r else person
    r = c.execute('SELECT comment FROM users WHERE user=?', (person,)).fetchone()
    return (r[0] if r and r[0] else person)


def exempt(c, person, ips=()):
    if any(ip in FIXED_EXEMPT_IPS for ip in ips):
        return 'admin'
    rows = {(r['kind'], r['value']) for r in c.execute('SELECT kind, value FROM exemptions')}
    if person.startswith('mac:'):
        return 'perangkat' if ('mac', person[4:]) in rows else None
    if ('user', person) in rows:
        return 'akun'
    p = c.execute('SELECT profile FROM users WHERE user=?', (person,)).fetchone()
    if p and ('profile', p[0]) in rows:
        return f'profil {p[0]}'
    r = c.execute("SELECT mac FROM sessions WHERE source='hotspot' AND user=? AND mac IS NOT NULL ORDER BY last_seen DESC LIMIT 1", (person,)).fetchone()
    if r and ('mac', r[0]) in rows:
        return 'perangkat'
    return None


def vpn_allowed(c, person, now):
    if person.startswith('mac:'):
        q = ("SELECT 1 FROM vpn_allow WHERE kind='mac' AND value=? AND expires>?", (person[4:], now))
    else:
        q = ("SELECT 1 FROM vpn_allow WHERE kind='user' AND value=? AND expires>?", (person, now))
    return bool(c.execute(*q).fetchone())


def alert(c, kind, text):
    c.execute('INSERT INTO alerts(ts,kind,text) VALUES(?,?,?)', (int(time.time()), kind, text[:3500]))


class Engine:
    def __init__(self, cfg):
        self.cfg = cfg
        FIXED_EXEMPT_IPS.update(x.strip() for x in cfg.get('general', 'exempt_ips').split(',') if x.strip())
        self.nets = cfg.nets('general', 'client_networks')
        self.bucket = cfg.int('general', 'bucket_seconds')
        self.last_vpn_scan = 0

    def is_client(self, ip):
        try:
            a = ipaddress.ip_address(ip)
        except ValueError:
            return False
        return any(a in n for n in self.nets) and ip not in FIXED_EXEMPT_IPS

    # ---------- sanksi ----------
    def evaluate(self, c, now=None):
        now = int(now or time.time())
        mode = db.get_setting(c, 'mode', 'uji')
        rules = [dict(r) for r in c.execute('SELECT * FROM rules WHERE enabled=1 ORDER BY threshold DESC, ord DESC')]
        if not rules:
            return 0
        maxwin = max(max(r['window_h'], r['days'] * 24) for r in rules) * 3600
        # isi person untuk catatan lama yang belum punya
        for r in c.execute('SELECT rowid, ip, ts, mac FROM violations WHERE person IS NULL AND ts>=? LIMIT 2000', (now - maxwin,)).fetchall():
            c.execute('UPDATE violations SET person=? WHERE rowid=?', (person_of(c, r['ip'], r['ts'], r['mac']), r['rowid']))
        people = [r[0] for r in c.execute('SELECT DISTINCT person FROM violations WHERE ts>=? AND person IS NOT NULL', (now - maxwin,))]
        made = 0
        for p in people:
            if p.startswith('ip:'):
                continue  # pemilik IP tidak diketahui saat kejadian: tidak boleh dikenai sanksi (bisa salah orang)
            ips = current_ips(c, p, now)
            ex = exempt(c, p, ips)
            allowed_vpn = vpn_allowed(c, p, now)
            for rule in rules:  # dari ambang tertinggi: hanya tingkat tertinggi yang terpenuhi yang dijatuhkan
                cats = [x for x in rule['categories'].split(',') if x]
                if allowed_vpn:
                    cats = [x for x in cats if x not in ('vpn', 'dugaan_vpn')]
                if not cats:
                    continue
                win = rule['window_h'] * 3600
                ph = ','.join('?' * len(cats))
                cnt = c.execute(f"SELECT COUNT(DISTINCT ts/{EVENT_SECONDS}) FROM violations WHERE person=? AND ts>=? AND intent='aksi' AND category IN ({ph})",
                                (p, now - win, *cats)).fetchone()[0]
                ok = cnt >= rule['threshold']
                if ok and rule['days']:  # syarat tambahan: berulang di N hari berbeda
                    d = c.execute(f"SELECT COUNT(DISTINCT (ts+25200)/86400) FROM violations WHERE person=? AND ts>=? AND intent='aksi' AND category IN ({ph})",
                                  (p, now - rule['days'] * 86400, *cats)).fetchone()[0]
                    ok = d >= rule['days']
                if not ok:
                    continue
                if c.execute('SELECT 1 FROM sanctions WHERE person=? AND rule_id=? AND start>=?', (p, rule['id'], now - win)).fetchone():
                    break  # tingkat ini sudah dijatuhkan dalam jendelanya
                name = display_name(c, p)
                if ex:
                    alert(c, 'pelanggaran', f'{name} ({p}) memenuhi "{rule["name"]}" ({cnt}x) tetapi DIKECUALIKAN ({ex}); tidak ada sanksi.')
                    c.execute('INSERT INTO sanctions(person,name,rule_id,rule_name,action,start,end,message,test,count,revoked_ts,revoked_by) '
                              'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)', (p, name, rule['id'], rule['name'], 'dikecualikan', now, now, ex, 1, cnt, now, 'pengecualian'))
                    break
                end = None if rule['action'] == 'blokir_admin' else now + (rule['duration_min'] or 60) * 60
                if rule['action'] == 'telegram':
                    end = now
                test = 0 if mode == 'aktif' else 1
                c.execute('INSERT INTO sanctions(person,name,rule_id,rule_name,action,rate_mbps,start,end,message,test,count) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                          (p, name, rule['id'], rule['name'], rule['action'], rule['rate_mbps'], now, end, rule['message'], test, cnt))
                desc = ACTIONS.get(rule['action'], rule['action']) + (f' {rule["rate_mbps"]} Mbps' if rule['action'] == 'lambat' else '')
                dur = 'sampai dibuka admin' if end is None else ('' if rule['action'] == 'telegram' else f'{(end - now) // 60} menit')
                alert(c, 'sanksi', f'{"[MODE UJI - tidak diterapkan] " if test else ""}{name} ({p}): {rule["name"]} - {desc} {dur}. '
                                   f'{cnt} kejadian pelanggaran dalam {rule["window_h"]} jam. IP sekarang: {", ".join(ips) or "-"}')
                made += 1
                break
        return made

    # ---------- perangkat hilang ----------
    def watch(self, c, now=None):
        now = int(now or time.time())
        for w in c.execute('SELECT * FROM watch WHERE active=1').fetchall():
            if w['kind'] == 'user':
                q = "SELECT * FROM sessions WHERE user=? AND last_seen>=? ORDER BY last_seen DESC LIMIT 1"
            elif w['kind'] == 'mac':
                q = "SELECT * FROM sessions WHERE mac=? AND last_seen>=? ORDER BY last_seen DESC LIMIT 1"
            else:
                q = "SELECT * FROM sessions WHERE host LIKE ? AND last_seen>=? ORDER BY last_seen DESC LIMIT 1"
            val = w['value'].upper() if w['kind'] == 'mac' else (f"%{w['value']}%" if w['kind'] == 'host' else w['value'])
            s = c.execute(q, (val, w['created'])).fetchone()
            if not s:
                continue
            if s['last_seen'] != w['last_seen_ts']:
                c.execute('UPDATE watch SET last_seen_ts=?, last_ip=? WHERE id=?', (s['last_seen'], s['ip'], w['id']))
            # peringatan saat muncul lagi: maksimal 1x per 30 menit
            if now - s['last_seen'] <= 180 and (not w['last_alert'] or now - w['last_alert'] > 1800):
                alert(c, 'perangkat_hilang', f'PERANGKAT DICARI TERLIHAT: {w["kind"]} {w["value"]} ({w["note"] or ""}) - IP {s["ip"]}, '
                                             f'akun {s["user"] or "-"}, MAC {s["mac"] or "-"}, nama HP {s["host"] or "-"}, '
                                             f'jaringan {"HotSpot" if s["user"] else "tanpa login"}, '
                                             f'{time.strftime("%d/%m %H:%M", time.localtime(s["last_seen"]))}')
                c.execute('UPDATE watch SET last_alert=? WHERE id=?', (now, w['id']))

    # ---------- dugaan VPN ----------
    def vpn_scan(self, c, now=None):
        """Tiap 15 menit, dua pola (dicatat 'dugaan_vpn', maks 1x/jam/orang, TIDAK dihitung sanksi otomatis):
        1. koneksi ke port VPN standar / GRE yang membawa data;
        2. terowongan lewat port 443: trafik besar & terus-menerus ke IP yang tidak pernah dicari lewat DNS siapa pun
           dan bukan jaringan layanan besar yang dikenal (Telegram, Meta, Google, Apple, CDN...).
           Ini pola VPN tersamar (V2Ray/Trojan/Psiphon/WARP-MASQUE) yang tidak bisa dibedakan router tanpa DPI."""
        now = int(now or time.time())
        if now - self.last_vpn_scan < 900:
            return
        t0 = self.last_vpn_scan or now - 900
        self.last_vpn_scan = now
        rows = c.execute('SELECT client_ip, remote_ip, remote_port, proto, SUM(bytes_up+bytes_down) b, MIN(bucket) t, COUNT(DISTINCT bucket) nb FROM flows '
                         'WHERE bucket>=? GROUP BY client_ip, remote_ip, remote_port, proto', (t0 - t0 % self.bucket,)).fetchall()
        for r in rows:
            if not self.is_client(r['client_ip']):
                continue
            label = VPN_PORTS.get((r['proto'], r['remote_port'])) or ('GRE/PPTP' if r['proto'] == 47 else None)
            if label:
                if r['b'] < 20000:
                    continue
                detail = f'{label} ke {r["remote_ip"]}:{r["remote_port"]}, {r["b"] // 1024} KB'
            elif (r['remote_port'] == 443 and r['b'] >= TUNNEL_MIN_BYTES and r['nb'] >= 2 and not known_service(r['remote_ip'])
                  and not c.execute('SELECT 1 FROM dns_map WHERE ip=? LIMIT 1', (r['remote_ip'],)).fetchone()):
                label = 'Terowongan 443 ke IP tanpa nama domain'
                detail = f'{label}: {r["remote_ip"]} ({"UDP" if r["proto"] == 17 else "TCP"}), {r["b"] // 1048576} MB, {r["nb"] * self.bucket // 60} menit'
            else:
                continue
            p = person_of(c, r['client_ip'], r['t'])
            if c.execute("SELECT 1 FROM violations WHERE person=? AND category='dugaan_vpn' AND ts>=?", (p, now - 3600)).fetchone():
                continue
            c.execute('INSERT INTO violations(ts,kind,ip,dst,dport,proto,raw,name,category,person,app,intent) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                      (r['t'], 'dugaan_vpn', r['client_ip'], r['remote_ip'], r['remote_port'], str(r['proto']),
                       detail, None, 'dugaan_vpn', p, label, 'latar'))

    def new_vpn_domains(self, c, days=3):
        """Domain mirip VPN yang diminta perangkat dan belum diblokir (untuk tombol Blokir)."""
        since = int(time.time()) - days * 86400
        blocked = {r[0] for r in c.execute('SELECT domain FROM vpn_block')}
        out = {}
        for r in c.execute('SELECT name, SUM(count) n, MAX(blocked) bl, COUNT(DISTINCT client_ip) u, MAX(last_ts) l FROM dns_queries '
                           'INDEXED BY dnsq_bucket WHERE bucket>=? GROUP BY name', (since,)):
            if r['bl'] or not apps.looks_vpn(r['name']):
                continue
            base = '.'.join(r['name'].split('.')[-2:])
            if base in blocked or r['name'] in blocked:
                continue
            o = out.setdefault(base, {'domain': base, 'names': [], 'count': 0, 'devices': 0, 'last': 0})
            o['names'].append(r['name']); o['count'] += r['n']; o['devices'] = max(o['devices'], r['u']); o['last'] = max(o['last'], r['l'] or 0)
        return sorted(out.values(), key=lambda x: -x['count'])[:100]

    # ---------- feed untuk router ----------
    def feed(self, c, now=None):
        """Teks baris 'KODE IP DETIK' / 'D KODE IP'. Diurutkan prioritas, dibatasi 3800 byte (batas fetch RouterOS v6)."""
        now = int(now or time.time())
        mode = db.get_setting(c, 'mode', 'uji')
        lines, seen = [], set()

        def add(code, ip, ttl=FEED_TTL):
            if (code, ip) in seen or not self.is_client(ip):
                return
            seen.add((code, ip)); lines.append(f'{code} {ip} {int(max(60, min(ttl, 3600)))}')
        if mode == 'aktif':
            for s in c.execute('SELECT * FROM sanctions WHERE test=0 AND revoked_ts IS NULL AND (end IS NULL OR end>?) '
                               "AND action IN ('peringatan','lambat','blokir','blokir_admin') ORDER BY start DESC LIMIT 300", (now,)).fetchall():
                ips = current_ips(c, s['person'], now)
                if exempt(c, s['person'], ips):
                    continue
                ttl = FEED_TTL if s['end'] is None else min(FEED_TTL, s['end'] - now)
                for ip in ips:
                    if s['action'] in ('blokir', 'blokir_admin'):
                        add('B', ip, ttl); add('P', ip, ttl)
                    elif s['action'] == 'lambat':
                        rate = min(RATES, key=lambda x: abs(x - (s['rate_mbps'] or 1)))
                        add(f'L{rate}', ip, ttl)
                        if not s['ack_ts']:
                            add('P', ip, min(ttl, 1800))
                    elif s['action'] == 'peringatan' and not s['ack_ts']:
                        add('P', ip, ttl)
        for v in c.execute('SELECT * FROM vpn_allow WHERE expires>?', (now,)).fetchall():
            person = v['value'] if v['kind'] == 'user' else 'mac:' + v['value'].upper()
            for ip in current_ips(c, person, now):
                add('V', ip, min(FEED_TTL, v['expires'] - now))
        # domain VPN baru yang diblokir admin: IP-nya (dari cache DNS router) masuk AGENT-BLOK-VPN
        xs = 0
        for b in c.execute('SELECT domain FROM vpn_block').fetchall():
            for r in c.execute("SELECT DISTINCT ip FROM dns_map WHERE (name=? OR name LIKE ?) AND last_seen>=?", (b[0], '%.' + b[0], now - 86400)):
                ip = r[0]
                try:
                    a = ipaddress.ip_address(ip)
                except ValueError:
                    continue
                if a.version != 4 or not a.is_global or ('X', ip) in seen or xs >= 100:
                    continue
                seen.add(('X', ip)); lines.append(f'X {ip} 3600'); xs += 1
        # hapus segera: peringatan yang sudah di-klik "Saya mengerti" / sanksi yang dicabut (10 menit terakhir)
        dels = []
        for s in c.execute('SELECT person, ack_ts, revoked_ts, action FROM sanctions WHERE (ack_ts>? OR revoked_ts>?)', (now - 600, now - 600)).fetchall():
            for ip in current_ips(c, s['person'], now):
                if s['revoked_ts']:
                    for code in ('P', 'B', 'L1', 'L2', 'L5'):
                        if (code, ip) not in seen:
                            dels.append(f'D {code} {ip}')
                elif ('P', ip) not in seen:
                    dels.append(f'D P {ip}')
        out, size = ['NETMON1'], 8
        prio = {'B': 0, 'L': 1, 'P': 2, 'V': 3, 'X': 4}
        lines.sort(key=lambda s: prio.get(s[0], 9))
        for ln in sorted(set(dels)) + lines:  # hapus dulu (kecil & penting), lalu putus > lambat > peringatan > izin > blokir VPN
            if size + len(ln) + 1 > 3800:
                break
            out.append(ln); size += len(ln) + 1
        out.append('END')
        return '\n'.join(out) + '\n'

    # ---------- Telegram ----------
    def telegram_send(self, c):
        tok, chat = db.get_setting(c, 'tg_token'), db.get_setting(c, 'tg_chat')
        if not tok or not chat:
            c.execute('UPDATE alerts SET sent=2 WHERE sent=0'); c.commit(); return
        kinds = set((db.get_setting(c, 'tg_kinds', 'sanksi,perangkat_hilang,sistem,akses_remote') or '').split(','))
        pending = c.execute('SELECT id, kind, text FROM alerts WHERE sent=0 ORDER BY id LIMIT 20').fetchall()
        c.commit()  # jangan tahan transaksi selama panggilan jaringan
        for a in pending:
            if a['kind'] not in kinds:
                st = 2
            else:
                ok = telegram_call(tok, 'sendMessage', {'chat_id': chat, 'text': f'NetMon Kampus\n{a["text"]}', 'disable_web_page_preview': 'true'})
                st = 1 if ok and ok.get('ok') else 3
            c.execute('UPDATE alerts SET sent=? WHERE id=?', (st, a['id'])); c.commit()

    def tick(self, c, now=None):
        now = int(now or time.time())
        self.vpn_scan(c, now)
        self.evaluate(c, now)
        self.watch(c, now)
        # sanksi yang habis waktunya
        c.execute('UPDATE sanctions SET ack_ts=COALESCE(ack_ts,end) WHERE end IS NOT NULL AND end<=? AND ack_ts IS NULL', (now,))


def telegram_call(token, method, params, timeout=10):
    try:
        data = urllib.parse.urlencode(params).encode()
        with urllib.request.urlopen(f'https://api.telegram.org/bot{token}/{method}', data=data, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except Exception as e:
        log.warning('telegram %s gagal: %s', method, str(e).replace(token, '***'))
        return None


def feed_token(c):
    t = db.get_setting(c, 'feed_token')
    if not t:
        t = secrets.token_hex(16); db.set_setting(c, 'feed_token', t); c.commit()
    return t
