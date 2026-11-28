"""Skema & akses SQLite (WAL, auto_vacuum incremental)."""
import os, sqlite3, time

SCHEMA = """
CREATE TABLE IF NOT EXISTS flows (
  bucket INTEGER NOT NULL, client_ip TEXT NOT NULL, remote_ip TEXT NOT NULL, remote_port INTEGER NOT NULL,
  proto INTEGER NOT NULL, bytes_up INTEGER NOT NULL DEFAULT 0, bytes_down INTEGER NOT NULL DEFAULT 0,
  pkts INTEGER NOT NULL DEFAULT 0, conns INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (client_ip, bucket, remote_ip, remote_port, proto)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS flows_bucket ON flows(bucket);
CREATE INDEX IF NOT EXISTS flows_remote ON flows(remote_ip, bucket);
CREATE TABLE IF NOT EXISTS sessions (
  id INTEGER PRIMARY KEY, source TEXT NOT NULL, user TEXT, name TEXT, ip TEXT NOT NULL, mac TEXT,
  host TEXT, start INTEGER NOT NULL, last_seen INTEGER NOT NULL, end INTEGER);
CREATE INDEX IF NOT EXISTS sessions_ip ON sessions(ip, start);
CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user, start);
CREATE INDEX IF NOT EXISTS sessions_mac ON sessions(mac, start);
CREATE INDEX IF NOT EXISTS sessions_open ON sessions(source, end);
CREATE TABLE IF NOT EXISTS events (ts INTEGER NOT NULL, kind TEXT NOT NULL, user TEXT, ip TEXT, mac TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS events_ts ON events(ts);
CREATE INDEX IF NOT EXISTS events_ip ON events(ip, ts);
CREATE TABLE IF NOT EXISTS violations (ts INTEGER NOT NULL, kind TEXT NOT NULL, ip TEXT NOT NULL, mac TEXT,
  dst TEXT, dport INTEGER, proto TEXT, raw TEXT);
CREATE INDEX IF NOT EXISTS violations_ts ON violations(ts);
CREATE INDEX IF NOT EXISTS violations_ip ON violations(ip, ts);
CREATE TABLE IF NOT EXISTS dns_map (ip TEXT NOT NULL, name TEXT NOT NULL, last_seen INTEGER NOT NULL,
  PRIMARY KEY (ip, name)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS users (user TEXT PRIMARY KEY, comment TEXT, profile TEXT, updated INTEGER);
CREATE TABLE IF NOT EXISTS metrics (ts INTEGER NOT NULL, key TEXT NOT NULL, value REAL, PRIMARY KEY (key, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS snapshots (name TEXT PRIMARY KEY, ts INTEGER, data TEXT);
CREATE TABLE IF NOT EXISTS admins (username TEXT PRIMARY KEY, pwhash TEXT NOT NULL, created INTEGER);
CREATE TABLE IF NOT EXISTS audit (ts INTEGER NOT NULL, admin TEXT, ip TEXT, action TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS audit_ts ON audit(ts);
CREATE TABLE IF NOT EXISTS dns_queries (bucket INTEGER NOT NULL, client_ip TEXT NOT NULL, name TEXT NOT NULL,
  qtype TEXT NOT NULL, count INTEGER NOT NULL DEFAULT 0, blocked INTEGER NOT NULL DEFAULT 0, first_ts INTEGER, last_ts INTEGER,
  PRIMARY KEY (client_ip, bucket, name, qtype)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS dnsq_bucket ON dns_queries(bucket);
CREATE INDEX IF NOT EXISTS dnsq_name ON dns_queries(name, bucket);
CREATE TABLE IF NOT EXISTS status (key TEXT PRIMARY KEY, value TEXT, ts INTEGER);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS rules (id INTEGER PRIMARY KEY, ord INTEGER NOT NULL DEFAULT 0, enabled INTEGER NOT NULL DEFAULT 1,
  name TEXT NOT NULL, threshold INTEGER NOT NULL, window_h INTEGER NOT NULL, days INTEGER NOT NULL DEFAULT 0,
  categories TEXT NOT NULL, action TEXT NOT NULL, rate_mbps INTEGER, duration_min INTEGER, message TEXT);
CREATE TABLE IF NOT EXISTS exemptions (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, value TEXT NOT NULL, reason TEXT,
  admin TEXT, created INTEGER, UNIQUE(kind, value));
CREATE TABLE IF NOT EXISTS vpn_allow (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, value TEXT NOT NULL, reason TEXT,
  expires INTEGER NOT NULL, admin TEXT, created INTEGER);
CREATE TABLE IF NOT EXISTS vpn_block (id INTEGER PRIMARY KEY, domain TEXT NOT NULL UNIQUE, admin TEXT, created INTEGER);
CREATE TABLE IF NOT EXISTS sanctions (id INTEGER PRIMARY KEY, person TEXT NOT NULL, name TEXT, rule_id INTEGER, rule_name TEXT,
  action TEXT NOT NULL, rate_mbps INTEGER, start INTEGER NOT NULL, end INTEGER, message TEXT, test INTEGER NOT NULL DEFAULT 0,
  count INTEGER, ack_ts INTEGER, revoked_ts INTEGER, revoked_by TEXT);
CREATE INDEX IF NOT EXISTS sanctions_person ON sanctions(person, start);
CREATE TABLE IF NOT EXISTS watch (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, value TEXT NOT NULL, note TEXT, admin TEXT,
  created INTEGER, active INTEGER NOT NULL DEFAULT 1, last_seen_ts INTEGER, last_ip TEXT, last_alert INTEGER);
CREATE TABLE IF NOT EXISTS alerts (id INTEGER PRIMARY KEY, ts INTEGER NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL, sent INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS alerts_ts ON alerts(ts);
CREATE TABLE IF NOT EXISTS web_hits (ts INTEGER NOT NULL, ip TEXT NOT NULL, page TEXT, host TEXT, path TEXT, ua TEXT, device TEXT);
CREATE INDEX IF NOT EXISTS web_hits_ip ON web_hits(ip, ts);
CREATE TABLE IF NOT EXISTS remote_access (ts INTEGER NOT NULL, kind TEXT, src TEXT, dst TEXT, dport INTEGER, detail TEXT);
"""

DEFAULT_RULES = [  # usulan bertingkat; semua bisa diubah di menu Aturan Sanksi
    (1, 'Tingkat 1 - peringatan', 1, 24, 0, 'situs,vpn', 'peringatan', None, 60,
     'Perangkat Anda tercatat mencoba membuka situs/aplikasi yang dilarang di jaringan kampus. Ini peringatan pertama.'),
    (2, 'Tingkat 2 - kecepatan diturunkan', 3, 24, 0, 'situs,vpn', 'lambat', 1, 60,
     'Anda sudah 3 kali mencoba membuka situs/aplikasi terlarang dalam 24 jam. Kecepatan internet diturunkan selama 1 jam.'),
    (3, 'Tingkat 3 - diputus 1 jam', 5, 24, 0, 'situs,vpn', 'blokir', None, 60,
     'Anda sudah 5 kali mencoba membuka situs/aplikasi terlarang dalam 24 jam. Internet diputus selama 1 jam.'),
    (4, 'Tingkat 4 - diputus, menunggu admin', 10, 24, 0, 'situs,vpn', 'blokir_admin', None, None,
     'Pelanggaran berulang. Internet diputus sampai ditinjau admin. Silakan temui bagian IT kampus.'),
]


def connect(path, readonly=False):
    if not readonly:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        new = not os.path.exists(path)
    con = sqlite3.connect(f'file:{path}?mode=ro' if readonly else path, uri=readonly, timeout=30,
                          check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA busy_timeout=30000')
    if not readonly:
        if new:
            con.execute('PRAGMA auto_vacuum=INCREMENTAL')
        con.execute('PRAGMA journal_mode=WAL')
        con.execute('PRAGMA synchronous=NORMAL')
        con.executescript(SCHEMA)
        cols = {r[1] for r in con.execute('PRAGMA table_info(violations)')}
        if 'name' not in cols:
            con.execute('ALTER TABLE violations ADD COLUMN name TEXT')
            con.execute('ALTER TABLE violations ADD COLUMN category TEXT')
        if 'person' not in cols:
            con.execute('ALTER TABLE violations ADD COLUMN person TEXT')
        if not con.execute("SELECT 1 FROM settings WHERE key='classify_v2'").fetchone():
            # kategori v2: VPN / porno-judi / diblokir lain dipisah; sanksi mode uji lama dihapus agar dihitung ulang
            from .collector import classify
            for r in con.execute('SELECT rowid, name FROM violations WHERE name IS NOT NULL').fetchall():
                con.execute('UPDATE violations SET category=? WHERE rowid=?', (classify(r[1]), r[0]))
            con.execute('DELETE FROM sanctions WHERE test=1')
            con.execute("INSERT INTO settings(key,value) VALUES('classify_v2','1')")
        for col in ('app', 'intent', 'evidence'):
            if col not in cols:
                con.execute(f'ALTER TABLE violations ADD COLUMN {col} TEXT')
        if not con.execute("SELECT 1 FROM settings WHERE key='classify_v3'").fetchone():
            # v3: dinilai dari tindakan pengguna (aksi/latar), nama aplikasi VPN, CDN tidak lagi salah dianggap porno/judi
            from .violation import analyse
            for r in con.execute('SELECT rowid, kind, name, dst, dport, proto FROM violations').fetchall():
                cat, app, intent = analyse(r[1], r[2], r[3], r[4], r[5])
                con.execute('UPDATE violations SET category=?, app=?, intent=? WHERE rowid=?', (cat, app, intent, r[0]))
            con.execute("UPDATE violations SET evidence=(SELECT w.device FROM web_hits w WHERE w.ip=violations.ip AND w.page='hayo' "
                        "AND w.host=violations.name AND w.ts BETWEEN violations.ts-120 AND violations.ts+300 LIMIT 1) WHERE name IS NOT NULL")
            con.execute('DELETE FROM sanctions WHERE test=1')  # sanksi mode uji dihitung ulang dengan aturan baru
            con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('classify_v3','1')")  # 3 layanan bisa start bersamaan
        if not con.execute('SELECT 1 FROM settings WHERE key=?', ('rules_seeded',)).fetchone():
            con.executemany('INSERT INTO rules(ord,name,threshold,window_h,days,categories,action,rate_mbps,duration_min,message) '
                            'VALUES(?,?,?,?,?,?,?,?,?,?)', DEFAULT_RULES)
            con.execute("INSERT INTO settings(key,value) VALUES('rules_seeded','1')")
        con.commit()
    return con


def set_status(con, key, value):
    con.execute('INSERT INTO status(key,value,ts) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, ts=excluded.ts',
                (key, str(value), int(time.time())))


def get_setting(con, key, default=None):
    r = con.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
    return r[0] if r else default


def set_setting(con, key, value):
    con.execute('INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, str(value)))


def retention(con, days):
    cut = int(time.time()) - days * 86400
    n = 0
    for t, col in (('flows', 'bucket'), ('dns_queries', 'bucket'), ('events', 'ts'), ('violations', 'ts'), ('metrics', 'ts'), ('audit', 'ts'),
                   ('alerts', 'ts'), ('web_hits', 'ts'), ('remote_access', 'ts')):
        if t == 'audit':
            cut_a = int(time.time()) - max(days, 90) * 86400  # jejak akses admin disimpan lebih lama (90 hari)
            n += con.execute(f'DELETE FROM {t} WHERE {col} < ?', (cut_a,)).rowcount
        else:
            n += con.execute(f'DELETE FROM {t} WHERE {col} < ?', (cut,)).rowcount
    n += con.execute('DELETE FROM sessions WHERE COALESCE(end,last_seen) < ?', (cut,)).rowcount
    n += con.execute('DELETE FROM dns_map WHERE last_seen < ?', (cut,)).rowcount
    n += con.execute('DELETE FROM sanctions WHERE COALESCE(end, start) < ? AND (end IS NOT NULL OR revoked_ts IS NOT NULL)', (cut,)).rowcount
    n += con.execute('DELETE FROM vpn_allow WHERE expires < ?', (cut,)).rowcount
    con.commit()
    con.execute('PRAGMA incremental_vacuum')
    # PASSIVE: TRUNCATE menunggu pembaca panjang (dashboard) sambil memegang kunci tulis -> tulisan collector gagal 'database is locked'
    con.execute('PRAGMA wal_checkpoint(PASSIVE)')
    con.commit()
    return n
