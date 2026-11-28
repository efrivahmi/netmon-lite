"""Klasifikasi pelanggaran berdasarkan APA YANG DILAKUKAN pengguna, bukan sekadar domain yang tercatat.

Setiap catatan diberi:
- category : situs / vpn / vpn_latar / iklan/aplikasi / diblokir_lain / dugaan_vpn (kategori yang dipakai Aturan Sanksi)
- app      : nama situs/aplikasi yang dikenali (mis. "Turbo VPN", "Cloudflare WARP", "xnxx.com")
- intent   : 'aksi'  = tindakan pengguna (membuka situs, menyalakan/membuka VPN) -> boleh dihitung sanksi
             'latar' = otomatis di latar belakang (iklan, pelacak, telemetri aplikasi VPN yang hanya terpasang) -> TIDAK dihitung

Hanya catatan intent='aksi' yang dihitung Aturan Sanksi (lihat engine.evaluate).
"""
import ipaddress, re

# ---------- iklan / pelacak / SDK: hampir selalu latar belakang ----------
AD_HINTS = ('pangle', 'trace', 'sentry', 'beacon', 'analytic', 'telemetry', 'metric', 'adx', 'ads.', 'ad.', '-ad', 'adserv',
            'doubleclick', 'appsflyer', 'adjust', 'applovin', 'unity3d', 'mintegral', 'ironsrc', 'tracking', 'track.',
            'log.', 'logs.', 'report', 'stat.', 'stats.', 'push', 'sdk', 'crash', 'onezapp', 'qq.com', 'umeng', 'bytedance',
            'demdex', 'eyeota', 'casalemedia', 'forter', 'onetag', 'adnxs', 'criteo', 'rubiconproject', 'pubmatic', 'taboola',
            'outbrain', 'scorecardresearch', 'moatads', 'adsrvr', 'bidswitch', 'openx', 'smaato', 'inmobi', 'vungle', 'chartboost')

# ---------- CDN / host bersama: nama acak di sini tidak boleh dicocokkan kata kunci (mis. "d1rr...xxx2.cloudfront.net") ----------
CDN_SUFFIX = ('cloudfront.net', 'nflxvideo.net', 'nflximg.net', 'nflxso.net', 'akamaized.net', 'akamaihd.net', 'akamai.net',
              'edgekey.net', 'edgesuite.net', 'line-scdn.net', 'googlevideo.com', 'googleusercontent.com', 'gstatic.com',
              'fbcdn.net', 'cdninstagram.com', 'tiktokcdn.com', 'ibyteimg.com', 'amazonaws.com', 'azureedge.net',
              'fastly.net', 'cloudflare.net', 'r2.dev', 'b-cdn.net', 'kxcdn.com', 'jsdelivr.net', 'ytimg.com')
TWO_LEVEL_TLD = ('co.id', 'ac.id', 'or.id', 'go.id', 'my.id', 'web.id', 'sch.id', 'biz.id', 'co.uk', 'com.sg', 'com.my', 'com.au',
                 'co.jp', 'com.br', 'com.ph', 'co.in', 'com.cn', 'com.hk', 'com.tw', 'co.kr')

# kata kunci kuat: boleh di mana saja pada nama (kecuali CDN)
ADULT_STRONG = re.compile(r'porn|bokep|hentai|xvideos|xnxx|xhamster|redtube|youporn|onlyfans|brazzers|spankbang|chaturbate|'
                          r'stripchat|strip\.chat|javhd|missav|nhentai|rule34|camgirl|livejasmin|'
                          r'judi|gacor|togel|casino|kasino|sbobet|maxwin|bet88|pragmaticplay|slot88|slotgacor')
# kata kunci pendek/ambigu: hanya dicocokkan pada nama domain utama (label sebelum TLD), bukan subdomain/hash acak
ADULT_WEAK = re.compile(r'xxx|sex|nude|naked|jav[0-9]|slot|toto|poker|domino|bet[0-9]|[0-9]bet|qq[0-9]|777|zeus|olympus')

# ---------- aplikasi VPN ----------
VPN_APPS = [  # (label, potongan nama domain)
    ('Cloudflare WARP / 1.1.1.1', ('cloudflareclient', 'cloudflarewarp', 'one.one.one.one')),
    ('Turbo VPN', ('mossturbo', 'mosspf', 'turbovpn')),
    ('Urban VPN', ('urban-vpn', 'urbanvpn')),
    ('LetsVPN', ('letsvpn', 'llvpn')),
    ('NordVPN', ('nordvpn', 'nordcdn')),
    ('ProtonVPN', ('protonvpn',)),
    ('Windscribe', ('windscribe',)),
    ('Surfshark', ('surfshark',)),
    ('Hotspot Shield', ('hotspotshield', 'hsselite')),
    ('Psiphon', ('psiphon',)),
    ('ExpressVPN', ('expressvpn',)),
    ('Hola VPN', ('holavpn', 'hola-vpn', 'hola.org')),
    ('Thunder VPN', ('thundervpn',)),
    ('Secure VPN', ('securevpn',)),
    ('X-VPN', ('xvpn', 'x-vpn')),
    ('Browser VPN Infinix/Transsion', ('transsion', 'shalltry')),
]
VPN_GENERIC = re.compile(r'vpn')
# subdomain yang berarti aplikasi VPN dipakai (dibuka, login, ambil daftar server, menyambung)
VPN_ACTION_LABEL = re.compile(r'^(api|api-?sec|api\d*|auth|authentication|login|account|connect|gateway|gw|config|conf|server|servers|'
                              r'node|nodes|edge|endpoint|www|app|client|register|reg|license|vpn)\d*$')
# port/protokol terowongan yang ditolak router (catatan kind='vpn' dari log firewall)
TUNNEL_PORTS = {(2408, 'UDP'): 'Cloudflare WARP (WireGuard)', (500, 'UDP'): 'IPsec/IKEv2', (4500, 'UDP'): 'IPsec/IKEv2',
                (1701, 'UDP'): 'L2TP', (51820, 'UDP'): 'WireGuard', (1194, 'UDP'): 'OpenVPN', (1194, 'TCP'): 'OpenVPN',
                (1723, 'TCP'): 'PPTP'}
WARP_NETS = [ipaddress.ip_network(n) for n in ('162.159.192.0/22', '162.159.196.0/23', '162.159.198.0/24', '162.159.204.0/24',
                                                 '162.159.36.1/32', '162.159.46.1/32', '188.114.96.0/22')]


def base_label(name):
    """Label nama domain utama: 'www.xnxx.com' -> 'xnxx', 'situs.co.id' -> 'situs'."""
    parts = [p for p in (name or '').lower().rstrip('.').split('.') if p]
    if len(parts) < 2:
        return parts[0] if parts else ''
    if '.'.join(parts[-2:]) in TWO_LEVEL_TLD and len(parts) >= 3:
        return parts[-3]
    return parts[-2]


def is_cdn(n):
    return any(n == s or n.endswith('.' + s) for s in CDN_SUFFIX)


def is_adult_gambling(name):
    n = (name or '').lower().rstrip('.')
    if not n or is_cdn(n):
        return False
    return bool(ADULT_STRONG.search(n) or ADULT_WEAK.search(base_label(n)))


def is_ad(name):
    n = (name or '').lower()
    return any(h in n for h in AD_HINTS)


VPN_SAFE = ('microsoft.com', 'apple.com', 'google.com', 'gstatic.com', 'googleapis.com')


def vpn_app_of(name):
    n = (name or '').lower()
    if any(n == s or n.endswith('.' + s) or s in n for s in VPN_SAFE):
        return None
    for label, pats in VPN_APPS:
        if any(p in n for p in pats):
            return label
    if VPN_GENERIC.search(n):
        return 'Aplikasi VPN lain'
    return None


def classify(name):
    """Kategori domain yang dijawab IP blokir (kompatibel dengan versi lama)."""
    return analyse('situs', name)[0]


def analyse(kind, name=None, dst=None, dport=None, proto=None):
    """-> (category, app, intent). kind: 'situs' (koneksi ke halaman blokir) / 'vpn' (terowongan ditolak) / 'dugaan_vpn'."""
    n = (name or '').lower().rstrip('.')
    if kind == 'dugaan_vpn':
        return 'dugaan_vpn', name or 'terowongan tidak dikenal', 'latar'
    if kind == 'vpn' and not n:
        # router menolak koneksi ke server/terowongan VPN: aplikasi VPN sedang mencoba MENYAMBUNG -> tindakan pengguna
        label = TUNNEL_PORTS.get((int(dport or 0), (proto or '').upper()))
        try:
            warp = any(ipaddress.ip_address(dst) in net for net in WARP_NETS) if dst else False
        except ValueError:
            warp = False
        if warp:
            label = 'Cloudflare WARP' + (f' ({label})' if label and 'WARP' not in label else '')
        return 'vpn', label or 'VPN (server diblokir)', 'aksi'
    if not n:
        return None, None, None
    app = vpn_app_of(n)
    if app:
        sub = n.split('.')[0] if n.count('.') >= 2 else ''
        # domain utama aplikasi atau subdomain api/login/connect = aplikasi dibuka/dipakai
        if not sub or VPN_ACTION_LABEL.match(sub):
            return 'vpn', app, 'aksi'
        return 'vpn_latar', app, 'latar'  # pelacak/iklan/telemetri dari aplikasi VPN yang terpasang
    if is_adult_gambling(n):
        return 'situs', n, 'aksi'
    if is_ad(n):
        return 'iklan/aplikasi', n, 'latar'
    return 'diblokir_lain', n, ('latar' if is_cdn(n) else 'aksi')


CAT_LABEL = {'situs': 'Situs porno/judi', 'vpn': 'Memakai VPN', 'vpn_latar': 'Aplikasi VPN terpasang (latar belakang)',
             'iklan/aplikasi': 'Iklan/pelacak latar belakang', 'diblokir_lain': 'Situs lain yang diblokir pemerintah',
             'dugaan_vpn': 'Dugaan VPN/terowongan (perlu ditinjau)'}


def describe(row):
    """Kalimat 'apa yang dilakukan' untuk tampilan admin & laporan."""
    cat, app, intent = row.get('category'), row.get('app'), row.get('intent')
    name = row.get('name') or ''
    ev = row.get('evidence')
    tail = f' — dibuka di browser ({ev})' if ev else ''
    if cat == 'situs':
        return f'Membuka situs porno/judi {app or name}{tail}'
    if cat == 'vpn':
        if row.get('kind') == 'vpn' and not name:
            return f'Menyalakan VPN: {app} — sambungan ke {row.get("dst")}:{row.get("dport") or ""} ditolak router'
        return f'Membuka aplikasi VPN {app} ({name}) — diblokir'
    if cat == 'vpn_latar':
        return f'{app} terpasang di perangkat, mengirim data latar belakang ({name}); tidak dihitung'
    if cat == 'iklan/aplikasi':
        return f'Iklan/pelacak di aplikasi ({name}); otomatis, tidak dihitung'
    if cat == 'diblokir_lain':
        return f'Membuka {name} (diblokir pemerintah, bukan porno/judi){tail}'
    if cat == 'dugaan_vpn':
        return f'Dugaan VPN/terowongan: {row.get("raw") or app} — perlu ditinjau admin, tidak dihitung otomatis'
    return f'Koneksi ke halaman blokir {row.get("dst")}:{row.get("dport") or ""} (domain tidak diketahui; tidak dihitung)'
