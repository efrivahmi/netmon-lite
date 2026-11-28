"""netmon-admin: kelola akun admin dashboard. Contoh: python3 -m netmon.admin add ep"""
import argparse, getpass, sys, time
from . import db
from .config import Config
from .web import hash_pw


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('-c', '--config')
    ap.add_argument('cmd', choices=['add', 'passwd', 'del', 'list', 'retention'])
    ap.add_argument('username', nargs='?'); ap.add_argument('--password-stdin', action='store_true')
    a = ap.parse_args(); cfg = Config(a.config); con = db.connect(cfg.get('general', 'db_path'))
    if a.cmd == 'list':
        for r in con.execute('SELECT username, created FROM admins'): print(r['username'], time.strftime('%F %T', time.localtime(r['created'])))
        return
    if a.cmd == 'retention':
        print(db.retention(con, cfg.int('general', 'retention_days')), 'baris dihapus'); return
    if not a.username: sys.exit('username wajib')
    if a.cmd == 'del':
        con.execute('DELETE FROM admins WHERE username=?', (a.username,)); con.commit(); print('dihapus'); return
    pw = sys.stdin.readline().strip() if a.password_stdin else getpass.getpass('Password baru: ')
    if len(pw) < 10: sys.exit('password minimal 10 karakter')
    if not a.password_stdin and getpass.getpass('Ulangi: ') != pw: sys.exit('tidak sama')
    con.execute('INSERT INTO admins(username,pwhash,created) VALUES(?,?,?) ON CONFLICT(username) DO UPDATE SET pwhash=excluded.pwhash',
                (a.username, hash_pw(pw), int(time.time()))); con.commit(); print('ok')


if __name__ == '__main__':
    main()
