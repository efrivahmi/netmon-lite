"""netmon-portal: halaman yang dilihat PERANGKAT PENGGUNA (bukan admin) + feed untuk router.

- Halaman peringatan / sanksi: hanya untuk IP yang sedang dikenai peringatan (router mengalihkan HTTP-nya ke sini,
  sehingga HP memunculkan "Masuk ke jaringan Wi-Fi" seperti login HotSpot). Pengguna lain tidak terpengaruh.
- Halaman "Hayo" (situs terlarang) yang dipersonalisasi: nama, akun, jumlah percobaan; mencatat domain + jenis
  browser/perangkat dari User-Agent.
- /feed?k=TOKEN: daftar alamat untuk router (hanya dari IP router).
Layanan ini terpisah dari dashboard admin; tidak ada data orang lain yang bisa dibaca dari sini.
"""
import argparse, html, logging, os, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import apps, db, engine
from .config import Config

log = logging.getLogger('netmon.portal')

PAGE = """<!doctype html><html lang="id"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><style>
body{{margin:0;font:16px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:#f4f5f7;color:#1d2430}}
.box{{max-width:520px;margin:6vh auto;background:#fff;border-radius:14px;padding:26px 24px;box-shadow:0 2px 14px #0001}}
h1{{font-size:22px;margin:0 0 6px}}.lvl{{display:inline-block;padding:3px 10px;border-radius:10px;font-size:13px;background:{badge};color:#fff}}
.who{{background:#f4f5f7;border-radius:10px;padding:10px 14px;margin:14px 0}}.who b{{display:block}}.muted{{color:#6b7380;font-size:13px}}
button{{font:inherit;width:100%;padding:12px;border:0;border-radius:10px;background:#2563eb;color:#fff;margin-top:12px}}
ul{{padding-left:20px}}</style></head><body><div class="box">{body}</div></body></html>"""


# Halaman "Hayo" (situs diblokir): foto tim IT di kartu 3D (static/hayo3d.js + three.js lokal). Tanpa WebGL/JS foto biasa tetap tampil.
HAYO = """<!doctype html><html lang="id"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#070b16"><title>Hayo, cari apa? · Situs diblokir</title>
<link rel="icon" type="image/png" sizes="64x64" href="/__nm/hayo-favicon.png?v={ver}"><link rel="icon" href="/__nm/hayo-favicon.ico?v={ver}" sizes="any"><link rel="apple-touch-icon" href="/__nm/hayo-touch.png?v={ver}"><style>
*{{box-sizing:border-box}}html,body{{margin:0;min-height:100%}}
body{{font:16px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:#e8ecf6;background:#070b16;
  background-image:radial-gradient(1200px 700px at 25% 40%,#1a1030 0%,transparent 60%),radial-gradient(900px 600px at 90% 110%,#0d2347 0%,transparent 60%);overflow-x:hidden}}
#hayo3d{{position:fixed;inset:0;width:100%;height:100%;display:block;z-index:0}}
.wrap{{position:relative;z-index:1;min-height:100vh;display:grid;grid-template-columns:1fr minmax(320px,440px);align-items:center;gap:24px;padding:32px clamp(16px,5vw,64px)}}
.hero{{min-height:200px;display:flex;align-items:center;justify-content:center}}
.photo{{width:min(100%,560px);border-radius:16px;box-shadow:0 0 0 2px #ff5a3c88,0 20px 60px #ff3c2840;transform:rotate(-2deg)}}
html.webgl .photo{{visibility:hidden}}
.photo.noimg{{aspect-ratio:16/9;display:grid;place-items:center;font-size:120px;background:linear-gradient(135deg,#1b2440,#3a1730)}}
.side{{perspective:1100px}}
@property --ang{{syntax:"<angle>";inherits:false;initial-value:0deg}}
.box{{position:relative;background:rgba(13,19,36,.78);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);
  border-radius:22px;padding:26px 24px;box-shadow:0 24px 70px rgba(0,0,0,.5),0 0 60px rgba(255,90,60,.10);
  transform:rotateX(var(--rx,0deg)) rotateY(var(--ry,0deg));transform-style:preserve-3d;transition:transform .25s ease-out;
  animation:card-in 1.1s cubic-bezier(.16,1,.3,1) backwards .35s}}
.box::before{{content:"";position:absolute;inset:-1.5px;border-radius:23px;padding:1.5px;pointer-events:none;
  background:conic-gradient(from var(--ang),#ff5a3c,#ffb020,#5b8cff,#8a5bff,#ff5a3c);
  -webkit-mask:linear-gradient(#000 0 0) content-box,linear-gradient(#000 0 0);-webkit-mask-composite:xor;mask-composite:exclude;
  animation:spin-border 4s linear infinite;opacity:.85}}
.box::after{{content:"";position:absolute;inset:0;border-radius:22px;pointer-events:none;
  background:linear-gradient(115deg,transparent 30%,rgba(255,255,255,.07) 45%,transparent 60%);background-size:250% 100%;animation:sheen 5s ease-in-out infinite 1.6s}}
@keyframes spin-border{{to{{--ang:360deg}}}}
@keyframes sheen{{0%,60%{{background-position:120% 0}}100%{{background-position:-120% 0}}}}
@keyframes card-in{{0%{{opacity:0;transform:translateZ(-260px) rotateY(-38deg) rotateX(12deg)}}60%{{opacity:1}}100%{{opacity:1;transform:none}}}}
.box>*{{position:relative;z-index:1;animation:rise .7s cubic-bezier(.2,.8,.2,1) both}}
.box>:nth-child(1){{animation-delay:.9s}}.box>:nth-child(2){{animation-delay:1.02s}}.box>:nth-child(3){{animation-delay:1.14s}}
.box>:nth-child(4){{animation-delay:1.26s}}.box>:nth-child(5){{animation-delay:1.38s}}.box>:nth-child(6){{animation-delay:1.5s}}
@keyframes rise{{from{{opacity:0;transform:translateY(14px);filter:blur(4px)}}}}
.lvl{{display:inline-flex;align-items:center;gap:7px;padding:4px 12px;border-radius:999px;font-size:12.5px;font-weight:700;letter-spacing:.3px;
  background:rgba(255,90,60,.14);color:#ff8a70;border:1px solid rgba(255,90,60,.35)}}
.lvl::before{{content:"";width:7px;height:7px;border-radius:50%;background:#ff5a3c;box-shadow:0 0 0 0 #ff5a3c;animation:ping 1.6s infinite}}
@keyframes ping{{70%{{box-shadow:0 0 0 7px transparent}}}}
.box>h1{{font-size:clamp(30px,5vw,44px);line-height:1.1;margin:12px 0 8px;letter-spacing:-.5px;
  background:linear-gradient(90deg,#fff 0%,#ffb4a2 30%,#ff6a4a 50%,#ffb4a2 70%,#fff 100%);background-size:200% 100%;
  -webkit-background-clip:text;background-clip:text;color:transparent;animation:rise .7s cubic-bezier(.2,.8,.2,1) both 1.02s,shine 3.5s linear infinite 2s}}
@keyframes shine{{to{{background-position:-200% 0}}}}
.wiggle{{display:inline-block;animation:wig 1.2s ease-in-out infinite;transform-origin:50% 70%}}
@keyframes wig{{0%,100%{{transform:rotate(0)}}25%{{transform:rotate(-14deg) scale(1.15)}}50%{{transform:rotate(10deg)}}75%{{transform:rotate(-6deg) scale(1.1)}}}}
.host{{display:inline-block;padding:1px 8px;border-radius:7px;background:rgba(255,255,255,.08);color:#fff;font-weight:650;word-break:break-all}}
.who{{display:flex;gap:12px;align-items:center;background:rgba(255,255,255,.05);border:1px solid rgba(255,255,255,.07);border-radius:14px;padding:11px 14px;margin:16px 0}}
.av{{flex:none;width:38px;height:38px;border-radius:50%;display:grid;place-items:center;font-weight:800;background:linear-gradient(135deg,#5b8cff,#8a5bff);color:#fff;text-transform:uppercase}}
.who b{{display:block;color:#fff}}.muted{{color:#9aa4ba;font-size:13.5px}}
.count{{display:flex;align-items:center;gap:10px;margin:14px 0 4px;padding:10px 14px;border-radius:12px;background:rgba(255,176,32,.09);border:1px solid rgba(255,176,32,.25);color:#ffd28a;font-size:14px}}
.count b{{font-size:22px;color:#ffb020;min-width:1.4em;text-align:center;font-variant-numeric:tabular-nums}}
.foot{{margin-top:18px;padding-top:14px;border-top:1px solid rgba(255,255,255,.08)}}
.team{{color:#c9d2e6;font-size:13px;margin-top:10px}}
@media (max-width:760px),(max-aspect-ratio:21/20){{
  .wrap{{grid-template-columns:1fr;align-content:start;gap:0;padding:max(14px,env(safe-area-inset-top)) 14px max(18px,env(safe-area-inset-bottom))}}
  .hero{{height:46vh;min-height:230px}}.photo{{width:100%}}.box{{padding:22px 18px}}}}
@media (prefers-reduced-motion:reduce){{.box,.box>*,.box::before,.box::after,h1,.wiggle,.lvl::before{{animation:none!important}}.box{{transform:none}}}}
</style></head><body><canvas id="hayo3d" aria-hidden="true"></canvas>
<main class="wrap"><div class="hero">{photo}</div>
<div class="side"><section class="box">{body}</section></div></main>
<script type="module" src="/__nm/hayo3d.js?v={ver}"></script></body></html>"""

# berkas untuk halaman Hayo; jalur aneh /__nm/ agar tidak bentrok dengan jalur situs yang diblokir (Host = situs itu)
ASSETS = {'/__nm/hayo3d.js': ('hayo3d.js', 'text/javascript; charset=utf-8'),
          '/__nm/three.module.min.js': ('three.module.min.js', 'text/javascript; charset=utf-8'),
          '/__nm/hayo.jpg': ('hayo.jpg', 'image/jpeg'),
          '/__nm/hayo-favicon.ico': ('hayo-favicon.ico', 'image/x-icon'),
          '/__nm/hayo-favicon.png': ('hayo-favicon.png', 'image/png'),
          '/__nm/hayo-touch.png': ('hayo-touch.png', 'image/png'),
          '/favicon.ico': ('hayo-favicon.ico', 'image/x-icon')}  # logo kampus (latar luar transparan)
STATIC = os.path.join(os.path.dirname(__file__), 'static')
_asset_cache = {}


def asset(path):
    name, ctype = ASSETS[path]
    fp = os.path.join(STATIC, name)
    mt = os.path.getmtime(fp)
    ent = _asset_cache.get(path)
    if not ent or ent[0] != mt:
        with open(fp, 'rb') as f:
            ent = _asset_cache[path] = (mt, f.read(), ctype)
    return ent[1], ent[2]


def asset_ver():
    try:
        return str(int(max(os.path.getmtime(os.path.join(STATIC, n)) for n, _ in ASSETS.values() if os.path.exists(os.path.join(STATIC, n)))))
    except OSError:
        return '0'


def esc(s):
    return html.escape(str(s or ''))


class Portal:
    def __init__(self, cfg):
        self.cfg = cfg
        self.dbpath = cfg.get('general', 'db_path')
        self.eng = engine.Engine(cfg)
        self.routers = {x.strip() for x in cfg.get('portal', 'router_ips').split(',') if x.strip()}
        self.rate = {}

    def con(self):
        return db.connect(self.dbpath)


class Handler(BaseHTTPRequestHandler):
    p: Portal = None
    server_version = 'netmon-portal'
    protocol_version = 'HTTP/1.0'
    timeout = 10  # tutup koneksi lambat

    def log_message(self, fmt, *a):
        pass

    def _limited(self):
        ip, now = self.client_address[0], time.time()
        n, t = self.p.rate.get(ip, (0, now))
        if now - t > 60:
            n, t = 0, now
        self.p.rate[ip] = (n + 1, t)
        if len(self.p.rate) > 5000:
            self.p.rate.clear()
        return n > 40

    def _send(self, code, body, ctype='text/html; charset=utf-8', csp="default-src 'none'; style-src 'unsafe-inline'; form-action 'self'", cache=None):
        b = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Cache-Control', cache or 'no-store, no-cache, must-revalidate')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', csp)
        self.send_header('Content-Length', str(len(b)))
        self.send_header('Connection', 'close')
        self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path)
        ip = self.client_address[0]
        if u.path == '/feed':
            if ip not in self.p.routers:
                return self._send(403, 'forbidden', 'text/plain')
            c = self.p.con()
            try:
                tok = engine.feed_token(c)
                if parse_qs(u.query).get('k', [''])[0] != tok:
                    return self._send(403, 'forbidden', 'text/plain')
                txt = self.p.eng.feed(c)
                db.set_status(c, 'feed_terakhir', f'{txt.count(chr(10)) - 2} entri'); c.commit()
                return self._send(200, txt, 'text/plain; charset=utf-8')
            finally:
                c.close()
        if u.path in ASSETS:  # berkas halaman Hayo: tidak dicatat, boleh disimpan browser (versi lewat ?v=)
            try:
                b, ctype = asset(u.path)
            except OSError:
                return self._send(404, 'tidak ada', 'text/plain')
            return self._send(200, b, ctype, csp="default-src 'none'", cache='public, max-age=604800')
        if u.path.startswith('/__nm/'):
            return self._send(404, 'tidak ada', 'text/plain')  # permintaan otomatis browser: jangan dicatat sebagai kunjungan
        if self._limited():
            return self._send(429, 'terlalu banyak permintaan', 'text/plain')
        return self.page(ip)

    def do_POST(self):
        ip = self.client_address[0]
        if self._limited() or urlparse(self.path).path != '/ack':
            return self._send(404, 'tidak ada', 'text/plain')
        c = self.p.con()
        try:
            now = int(time.time())
            person = engine.person_of(c, ip, now)
            n = c.execute("UPDATE sanctions SET ack_ts=? WHERE person=? AND ack_ts IS NULL AND revoked_ts IS NULL "
                          "AND action IN ('peringatan','lambat')", (now, person)).rowcount
            c.execute('INSERT INTO web_hits(ts,ip,page,host,path,ua,device) VALUES(?,?,?,?,?,?,?)',
                      (now, ip, 'ack', '', '/ack', (self.headers.get('User-Agent') or '')[:300], None)); c.commit()
        finally:
            c.close()
        body = ('<h1>Terima kasih</h1><p>Peringatan sudah Anda baca. Akses internet normal kembali dalam ±1 menit.</p>'
                '<p class="muted">Bila halaman ini muncul lagi, berarti ada pelanggaran baru.</p>') if n else \
               '<h1>Tercatat</h1><p>Tidak ada peringatan yang perlu dikonfirmasi.</p>'
        return self._send(200, PAGE.format(title='NetMon', badge='#15803d', body=body))

    def page(self, ip):
        host = (self.headers.get('Host') or '').split(':')[0].lower()[:200]
        ua = (self.headers.get('User-Agent') or '')[:300]
        c = self.p.con()
        try:
            now = int(time.time())
            person = engine.person_of(c, ip, now)
            name = engine.display_name(c, person)
            mode = db.get_setting(c, 'mode', 'uji')
            s = None
            if mode == 'aktif':
                s = c.execute("SELECT * FROM sanctions WHERE person=? AND test=0 AND revoked_ts IS NULL AND (end IS NULL OR end>?) "
                              "AND action IN ('peringatan','lambat','blokir','blokir_admin') ORDER BY start DESC LIMIT 1", (person, now)).fetchone()
            dev = apps.device_of(None, ua); br = apps.browser_of(ua)
            # dialihkan karena peringatan yang baru selesai/dibaca (entri router masih hidup <=5 menit) -> halaman netral;
            # selain itu pasti lewat aturan "hayo" (situs diblokir)
            recent_end = c.execute("SELECT 1 FROM sanctions WHERE person=? AND test=0 AND (ack_ts>=? OR revoked_ts>=? OR (end BETWEEN ? AND ?))",
                                   (person, now - 600, now - 600, now - 600, now)).fetchone()
            hayo = not recent_end
            kind = 'peringatan' if s else ('hayo' if hayo else 'netral')
            c.execute('INSERT INTO web_hits(ts,ip,page,host,path,ua,device) VALUES(?,?,?,?,?,?,?)',
                      (now, ip, kind, host, self.path[:300], ua, ' / '.join(x for x in (dev, br) if x)))
            if kind == 'hayo' and host and not host.replace('.', '').isdigit():
                # lengkapi catatan pelanggaran terakhir dari IP ini dengan domain dari Host header (tanpa perlu logging DNS)
                # + bukti tindakan pengguna: halaman dibuka di browser (bukan pemeriksa jaringan otomatis)
                r = c.execute('SELECT rowid, name FROM violations WHERE ip=? AND ts>=? AND (name IS NULL OR name=?) ORDER BY ts DESC LIMIT 1',
                              (ip, now - 120, host)).fetchone()
                if r:
                    from .violation import analyse
                    cat, app, intent = analyse('situs', host)
                    evid = ' / '.join(x for x in (dev, br) if x) if br and 'otomatis' not in br else None
                    c.execute('UPDATE violations SET name=?, category=?, app=?, intent=?, evidence=COALESCE(?, evidence) WHERE rowid=?',
                              (host, cat, app, intent, evid, r[0]))
            cnt = c.execute('SELECT COUNT(*) FROM violations WHERE person=? AND ts>=?', (person, now - 86400)).fetchone()[0] if not person.startswith('ip:') else 0
            c.commit()
            account = '' if person.startswith(('mac:', 'ip:')) else person
            who = f'<div class="who"><b>{esc(name)}</b><span class="muted">{esc(account)}{" · " if account else ""}IP {esc(ip)}</span></div>'
            if s:
                act = {'peringatan': 'Peringatan', 'lambat': f'Kecepatan diturunkan ke {s["rate_mbps"] or 1} Mbps',
                       'blokir': 'Internet diputus sementara', 'blokir_admin': 'Internet diputus sampai ditinjau admin'}[s['action']]
                until = '' if s['end'] is None else f'<p class="muted">Berlaku sampai {time.strftime("%d/%m/%Y %H:%M", time.localtime(s["end"]))} WIB.</p>'
                btn = '' if s['action'] in ('blokir', 'blokir_admin') or s['ack_ts'] else \
                      '<form method="post" action="/ack"><button type="submit">Saya mengerti</button></form>'
                body = (f'<span class="lvl">{esc(s["rule_name"])}</span><h1>{esc(act)}</h1>{who}<p>{esc(s["message"])}</p>'
                        f'<p class="muted">Tercatat {s["count"] or cnt} pelanggaran dalam 24 jam terakhir.</p>{until}{btn}'
                        '<p class="muted">Pertanyaan atau keberatan: hubungi bagian IT kampus.</p>')
                return self._send(200, PAGE.format(title='Peringatan jaringan kampus', badge='#c2410c', body=body))
            if kind == 'netral':  # dialihkan karena peringatan yang baru saja selesai/dibaca
                body = ('<h1>Peringatan sudah selesai</h1><p>Akses internet Anda normal kembali dalam ±1 menit. '
                        'Silakan muat ulang halaman sebentar lagi.</p><p class="muted">Pertanyaan: bagian IT kampus.</p>')
                return self._send(200, PAGE.format(title='NetMon', badge='#15803d', body=body))
            who3 = (f'<div class="who"><span class="av">{esc((name or "?")[:1])}</span><div><b>{esc(name)}</b>'
                    f'<span class="muted">{esc(account)}{" · " if account else ""}IP {esc(ip)}</span></div></div>') if account or not person.startswith('ip:') else ''
            shown = esc(host) if host and not host.replace('.', '').isdigit() else ''
            body = (f'<span class="lvl">Situs diblokir</span><h1>Hayo, cari apa?</h1>{who3}'
                    f'<p>Situs {f"<span class=host>{shown}</span>" if shown else "ini"} tidak boleh dibuka dari jaringan kampus. '
                    f'{esc(self.p.cfg.get("branding", "hayo_message"))} <span class=wiggle>🤣</span></p>'
                    + (f'<div class="count"><b>{cnt}</b><span>percobaan tercatat hari ini. Percobaan berulang dapat dikenai sanksi.</span></div>' if cnt else '')
                    + '<div class="foot"><p class="muted">Gunakan internet kampus untuk belajar. Ada pertanyaan atau merasa ini keliru? Hubungi bagian IT kampus.</p>'
                    f'<p class="team">— {esc(self.p.cfg.get("branding", "team_name"))} {esc(self.p.cfg.get("branding", "org_name"))}</p></div>')
            # foto opsional: taruh static/hayo.jpg (16:9) bila ingin foto tim; tanpa foto tampil kartu emoji
            photo = ('<img class="photo" src="/__nm/hayo.jpg?v=' + asset_ver() + '" alt="Foto tim IT" width="1024" height="576">'
                     if os.path.exists(os.path.join(STATIC, 'hayo.jpg')) else '<div class="photo noimg" aria-hidden="true">🙈</div>')
            return self._send(200, HAYO.format(body=body, ver=asset_ver(), photo=photo),
                              csp="default-src 'none'; style-src 'unsafe-inline'; script-src 'self'; img-src 'self'; form-action 'self'")
        finally:
            c.close()


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('-c', '--config'); a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s')
    cfg = Config(a.config)
    Handler.p = Portal(cfg)
    h, p = cfg.hostport('portal', 'listen')
    srv = ThreadingHTTPServer((h, p), Handler); srv.daemon_threads = True
    log.info('portal listen http://%s:%s', h, p)
    srv.serve_forever()


if __name__ == '__main__':
    main()
