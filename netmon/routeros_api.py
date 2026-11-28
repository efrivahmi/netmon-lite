"""Klien RouterOS API minimal (tanpa dependensi), cukup untuk perintah baca (print)."""
import socket


class ApiError(Exception):
    pass


def _enc_len(n):
    if n < 0x80: return bytes([n])
    if n < 0x4000: return (n | 0x8000).to_bytes(2, 'big')
    if n < 0x200000: return (n | 0xC00000).to_bytes(3, 'big')
    if n < 0x10000000: return (n | 0xE0000000).to_bytes(4, 'big')
    return b'\xF0' + n.to_bytes(4, 'big')


class RouterOS:
    def __init__(self, host, user, password, port=8728, timeout=30):
        self.host, self.user, self.password, self.port, self.timeout = host, user, password, port, timeout
        self.sock = None

    def connect(self):
        self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        self._buf = b''
        r = self._talk(['/login', f'=name={self.user}', f'=password={self.password}'])
        if any(x[0] == '!trap' for x in r):
            raise ApiError('login gagal: ' + str(r))
        return self

    def close(self):
        try:
            if self.sock: self.sock.close()
        finally:
            self.sock = None

    def _recv(self, n):
        while len(self._buf) < n:
            c = self.sock.recv(65536)
            if not c: raise ApiError('koneksi tertutup')
            self._buf += c
        d, self._buf = self._buf[:n], self._buf[n:]
        return d

    def _read_len(self):
        b = self._recv(1)[0]
        if b < 0x80: return b
        if b < 0xC0: return ((b & 0x3F) << 8) | self._recv(1)[0]
        if b < 0xE0: return ((b & 0x1F) << 16) | int.from_bytes(self._recv(2), 'big')
        if b < 0xF0: return ((b & 0x0F) << 24) | int.from_bytes(self._recv(3), 'big')
        return int.from_bytes(self._recv(4), 'big')

    def _send(self, words):
        data = b''.join(_enc_len(len(w.encode())) + w.encode() for w in words) + b'\x00'
        self.sock.sendall(data)

    def _sentence(self):
        words = []
        while True:
            n = self._read_len()
            if n == 0: return words
            words.append(self._recv(n).decode('utf-8', 'replace'))

    def _talk(self, words):
        self._send(words); out = []
        while True:
            s = self._sentence()
            if not s: continue
            out.append(s)
            if s[0] in ('!done', '!fatal'): return out

    def print(self, path, proplist=None, query=None):
        """path contoh '/ip/hotspot/active'. Kembalikan list dict."""
        w = [path.rstrip('/') + '/print']
        if proplist: w.append('=.proplist=' + ','.join(proplist))
        for q in (query or []): w.append('?' + q)
        rows, err = [], None
        for s in self._talk(w):
            if s[0] == '!re':
                d = {}
                for x in s[1:]:
                    if x.startswith('='):
                        k, _, v = x[1:].partition('='); d[k] = v
                rows.append(d)
            elif s[0] in ('!trap', '!fatal'):
                err = s
        if err: raise ApiError(str(err))
        return rows

    def __enter__(self): return self.connect()
    def __exit__(self, *a): self.close()
