"""Pengenalan aplikasi dari nama domain (DNS) dan jenis perangkat dari hostname DHCP / User-Agent.

Ini petunjuk berbasis nama domain: aplikasi yang memakai CDN bersama atau IP langsung bisa tidak terdeteksi.
"""
import functools, re

# (nama aplikasi, kategori, pola akhiran/potongan domain)
APPS = [
    ('Mobile Legends', 'game', ('mobilelegends.com', 'moonton.com', 'mlbb', 'youngjoygame.com', 'mobilelegends.net', 'mpl.mobilelegends')),
    ('Free Fire', 'game', ('freefiremobile.com', 'ff.garena.com', 'garenanow', 'garena.com', 'garena.co.id')),
    ('PUBG Mobile', 'game', ('pubgmobile.com', 'igamecj.com', 'proximabeta.com', 'gcloudcs.com', 'tencentgames', 'pubg.com')),
    ('Genshin/HoYoverse', 'game', ('hoyoverse.com', 'mihoyo.com', 'yuanshen.com', 'hoyolab.com')),
    ('Roblox', 'game', ('roblox.com', 'rbxcdn.com')),
    ('Clash/Supercell', 'game', ('supercell.com', 'supercell.net', 'clashofclans.com')),
    ('Higgs Domino', 'game', ('higgsgames', 'higgsdomino', 'neptune-studio')),
    ('Steam', 'game', ('steampowered.com', 'steamcontent.com', 'steamstatic.com', 'steamserver.net')),
    ('Valorant/Riot', 'game', ('riotgames.com', 'riotcdn.net', 'playvalorant.com')),
    ('TikTok', 'sosmed', ('tiktok.com', 'tiktokv.com', 'tiktokcdn.com', 'tiktokcdn-us.com', 'byteoversea.com', 'ibytedtos.com', 'ibyteimg.com', 'muscdn.com', 'tiktokw.us')),
    ('Instagram', 'sosmed', ('instagram.com', 'cdninstagram.com', 'ig.me')),
    ('Facebook', 'sosmed', ('facebook.com', 'fbcdn.net', 'fb.com', 'facebook.net', 'fbsbx.com')),
    ('X/Twitter', 'sosmed', ('twitter.com', 'twimg.com', 'x.com', 't.co')),
    ('Snapchat', 'sosmed', ('snapchat.com', 'sc-cdn.net', 'snap-dev.net')),
    ('WhatsApp', 'chat', ('whatsapp.net', 'whatsapp.com', 'wa.me')),
    ('Telegram', 'chat', ('telegram.org', 't.me', 'telegram.me', 'telesco.pe')),
    ('LINE', 'chat', ('line.me', 'line-apps.com', 'line-scdn.net')),
    ('Discord', 'chat', ('discord.com', 'discord.gg', 'discordapp.com', 'discordapp.net', 'discord.media')),
    ('YouTube', 'video', ('youtube.com', 'googlevideo.com', 'ytimg.com', 'youtu.be', 'youtubei.googleapis.com')),
    ('Netflix', 'video', ('netflix.com', 'nflxvideo.net', 'nflximg.net', 'nflxso.net')),
    ('Vidio', 'video', ('vidio.com', 'vidio.static6.com')),
    ('Spotify', 'musik', ('spotify.com', 'scdn.co', 'spotifycdn.com')),
    ('Shopee', 'belanja', ('shopee.co.id', 'shopee.com', 'susercontent.com', 'shopeemobile.com')),
    ('Tokopedia', 'belanja', ('tokopedia.com', 'tokopedia.net')),
    ('Zoom', 'kerja', ('zoom.us', 'zoom.com', 'zoomgov.com')),
    ('Google Meet', 'kerja', ('meet.google.com', 'meet.googleapis.com')),
    ('Microsoft Teams', 'kerja', ('teams.microsoft.com', 'teams.live.com', 'skype.com')),
    ('Google Classroom/Drive', 'kerja', ('classroom.google.com', 'drive.google.com', 'docs.google.com')),
    ('ChatGPT/OpenAI', 'ai', ('openai.com', 'chatgpt.com', 'oaiusercontent.com')),
    ('Claude', 'ai', ('claude.ai', 'anthropic.com')),
    ('Gemini', 'ai', ('gemini.google.com',)),
]
VPN_HINT = re.compile(r'vpn|wireguard|psiphon|ultrasurf|hideme|torguard|torproject|(^|[.-])(proxy|warp|tunnel)([.-]|\d|$)')
# domain VPN yang memang dipakai kampus/layanan sah (jangan disarankan untuk diblokir)
VPN_SAFE = ('microsoft.com', 'apple.com', 'google.com', 'gstatic.com', 'googleapis.com')


@functools.lru_cache(maxsize=50000)
def app_of(name):
    """Nama domain -> (aplikasi, kategori) atau None."""
    n = (name or '').lower().rstrip('.')
    if not n:
        return None
    for app, cat, pats in APPS:
        for p in pats:
            if '.' in p:
                if n == p or n.endswith('.' + p):
                    return app, cat
            elif p in n:
                return app, cat
    return None


def looks_vpn(name):
    n = (name or '').lower()
    return bool(VPN_HINT.search(n)) and not any(n == s or n.endswith('.' + s) for s in VPN_SAFE)


_HOST_PATTERNS = [
    (r'iphone|ipad', 'iPhone/iPad'), (r'macbook|imac|mac-?mini|^mbp', 'Mac'),
    (r'desktop-|laptop-|^win|-pc$|^pc-', 'Windows'),
    (r'samsung|galaxy|^sm-', 'Android (Samsung)'), (r'redmi|xiaomi|^mi-|poco', 'Android (Xiaomi)'),
    (r'oppo|^cph\d', 'Android (OPPO)'), (r'vivo', 'Android (vivo)'), (r'realme|^rmx\d', 'Android (realme)'),
    (r'infinix', 'Android (Infinix)'), (r'tecno', 'Android (Tecno)'), (r'itel', 'Android (itel)'),
    (r'huawei|honor', 'Android (Huawei/Honor)'), (r'nokia', 'Android (Nokia)'), (r'asus|zenfone|rog', 'Android/PC (ASUS)'),
    (r'lenovo|thinkpad', 'Lenovo'), (r'android', 'Android'), (r'ubuntu|linux|debian|fedora', 'Linux'),
    (r'chromebook|chrome', 'Chromebook'),
]


def device_of(host=None, ua=None):
    """Perkiraan jenis perangkat dari hostname DHCP atau User-Agent HTTP."""
    if ua:
        u = ua
        m = re.search(r'Android [\d.]+; ([^;)]+?)(?: Build|\))', u)
        if m:
            return f'Android ({m.group(1).strip()})'
        if 'iPhone' in u: return 'iPhone'
        if 'iPad' in u: return 'iPad'
        if 'Windows' in u: return 'Windows'
        if 'Macintosh' in u: return 'Mac'
        if 'CrOS' in u: return 'Chromebook'
        if 'Linux' in u: return 'Linux'
    h = (host or '').lower()
    for pat, label in _HOST_PATTERNS:
        if re.search(pat, h):
            return label
    return None


def browser_of(ua):
    u = ua or ''
    for pat, name in ((r'EdgA?/', 'Edge'), (r'OPR/|Opera', 'Opera'), (r'SamsungBrowser', 'Samsung Internet'),
                      (r'UCBrowser', 'UC Browser'), (r'MiuiBrowser', 'Mi Browser'), (r'HeyTapBrowser', 'HeyTap'),
                      (r'Firefox/', 'Firefox'), (r'CriOS|Chrome/', 'Chrome'), (r'Safari/', 'Safari')):
        if re.search(pat, u):
            return name
    if 'CaptiveNetworkSupport' in u or 'Dalvik' in u:
        return 'pemeriksa jaringan (otomatis)'
    return None


def app_usage(c, wins, bucket):
    """Ringkasan pemakaian aplikasi untuk jendela (ip, t0, t1): durasi aktif (jumlah interval) + data.

    Sumber: (1) flows yang IP tujuannya dikenal dari cache DNS, (2) permintaan DNS per perangkat (pasti)."""
    out = {}
    for ip, a, b in wins:
        a0 = a - a % bucket
        names = {}
        for r in c.execute('SELECT f.bucket, f.remote_ip, f.bytes_up+f.bytes_down AS b FROM flows f WHERE f.client_ip=? AND f.bucket>=? AND f.bucket<=?',
                           (ip, a0, b)):
            if r['remote_ip'] not in names:
                names[r['remote_ip']] = [x[0] for x in c.execute('SELECT name FROM dns_map WHERE ip=? ORDER BY last_seen DESC LIMIT 5', (r['remote_ip'],))]
            hit = None
            for n in names[r['remote_ip']]:
                hit = app_of(n)
                if hit:
                    break
            if hit:
                o = out.setdefault(hit[0], {'app': hit[0], 'category': hit[1], 'bytes': 0, 'buckets': set(), 'dns': 0, 'first': r['bucket'], 'last': r['bucket']})
                o['bytes'] += r['b']; o['buckets'].add(r['bucket'])
                o['first'] = min(o['first'], r['bucket']); o['last'] = max(o['last'], r['bucket'])
        for r in c.execute('SELECT bucket, name, count FROM dns_queries WHERE client_ip=? AND bucket>=? AND bucket<=?', (ip, a0, b)):
            hit = app_of(r['name'])
            if hit:
                o = out.setdefault(hit[0], {'app': hit[0], 'category': hit[1], 'bytes': 0, 'buckets': set(), 'dns': 0, 'first': r['bucket'], 'last': r['bucket']})
                o['dns'] += r['count']; o['buckets'].add(r['bucket'])
                o['first'] = min(o['first'], r['bucket']); o['last'] = max(o['last'], r['bucket'])
    res = []
    for o in out.values():
        o['minutes'] = len(o['buckets']) * bucket // 60
        bh = [0] * 24  # menit per jam-dalam-hari (WIB = UTC+7)
        for t in o['buckets']:
            bh[((t + 7 * 3600) // 3600) % 24] += bucket // 60
        o['by_hour'] = bh
        o.pop('buckets')
        res.append(o)
    return sorted(res, key=lambda x: (-x['minutes'], -x['bytes']))
