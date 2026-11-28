"""Parser NetFlow v9 / IPFIX berbasis template (format ekspor RouterOS 6 /ip traffic-flow).

Template disimpan per (exporter, observation/source id, template id). Record dikembalikan sebagai dict
dengan nama field yang dipakai aplikasi. Waktu flow v9 relatif uptime -> dikonversi memakai header.
"""
import ipaddress, struct

FIELDS = {  # id: nama
    1: 'bytes', 2: 'packets', 4: 'proto', 5: 'tos', 6: 'tcp_flags', 7: 'src_port', 8: 'src_ip',
    9: 'src_mask', 10: 'in_if', 11: 'dst_port', 12: 'dst_ip', 13: 'dst_mask', 14: 'out_if', 15: 'next_hop',
    21: 'last_switched', 22: 'first_switched', 27: 'src_ip6', 28: 'dst_ip6', 32: 'icmp_type',
    56: 'src_mac', 57: 'dst_mac', 80: 'dst_mac_post', 81: 'src_mac_post',
    152: 'flow_start_ms', 160: 'sys_init_ms', 153: 'flow_end_ms', 150: 'flow_start_s', 151: 'flow_end_s',
    225: 'nat_src_ip', 226: 'nat_dst_ip', 227: 'nat_src_port', 228: 'nat_dst_port',
}
IP_FIELDS = {'src_ip', 'dst_ip', 'next_hop', 'nat_src_ip', 'nat_dst_ip'}
MAC_FIELDS = {'src_mac', 'dst_mac', 'dst_mac_post', 'src_mac_post'}


def _val(name, raw):
    if name in IP_FIELDS and len(raw) == 4:
        return str(ipaddress.IPv4Address(raw))
    if name in ('src_ip6', 'dst_ip6') and len(raw) == 16:
        return str(ipaddress.IPv6Address(raw))
    if name in MAC_FIELDS:
        return ':'.join(f'{b:02X}' for b in raw)
    return int.from_bytes(raw, 'big')


class FlowParser:
    def __init__(self):
        self.templates = {}  # (exporter, domain, tid) -> [(fid, len)]
        self.stats = {'packets': 0, 'records': 0, 'no_template': 0, 'errors': 0}

    def parse(self, data, exporter='?', recv_ts=None):
        """Kembalikan list record dict. recv_ts: epoch detik saat paket diterima (fallback)."""
        self.stats['packets'] += 1
        try:
            ver, = struct.unpack_from('!H', data, 0)
            if ver == 9:
                return self._v9(data, exporter)
            if ver == 10:
                return self._ipfix(data, exporter)
        except Exception:
            self.stats['errors'] += 1
        return []

    # ---- NetFlow v9 ----
    def _v9(self, d, exp):
        _, count, uptime_ms, unix_s, seq, src_id = struct.unpack_from('!HHIIII', d, 0)
        base = unix_s * 1000 - uptime_ms  # epoch ms saat uptime=0
        off, out = 20, []
        while off + 4 <= len(d):
            fsid, flen = struct.unpack_from('!HH', d, off)
            if flen < 4:
                break
            body = d[off + 4: off + flen]
            if fsid == 0:
                self._templates(body, exp, src_id, ipfix=False)
            elif fsid >= 256:
                out += self._data(body, exp, src_id, fsid, base_ms=base)
            off += flen
        return out

    # ---- IPFIX ----
    def _ipfix(self, d, exp):
        _, length, export_s, seq, dom = struct.unpack_from('!HHIII', d, 0)
        off, out = 16, []
        while off + 4 <= min(length, len(d)):
            sid, slen = struct.unpack_from('!HH', d, off)
            if slen < 4:
                break
            body = d[off + 4: off + slen]
            if sid == 2:
                self._templates(body, exp, dom, ipfix=True)
            elif sid >= 256:
                out += self._data(body, exp, dom, sid, base_ms=None, export_s=export_s)
            off += slen
        return out

    def _templates(self, b, exp, dom, ipfix):
        off = 0
        while off + 4 <= len(b):
            tid, n = struct.unpack_from('!HH', b, off); off += 4
            fields = []
            for _ in range(n):
                fid, flen = struct.unpack_from('!HH', b, off); off += 4
                if ipfix and fid & 0x8000:  # enterprise
                    off += 4; fid = 0x10000 | (fid & 0x7fff)
                fields.append((fid, flen))
            self.templates[(exp, dom, tid)] = fields

    def _data(self, b, exp, dom, tid, base_ms=None, export_s=None):
        t = self.templates.get((exp, dom, tid))
        if not t:
            self.stats['no_template'] += 1
            return []
        size = sum(l for _, l in t)
        out, off = [], 0
        while size and off + size <= len(b):
            r = {}
            for fid, flen in t:
                name = FIELDS.get(fid)
                if name:
                    r[name] = _val(name, b[off:off + flen])
                off += flen
            # waktu (epoch detik)
            if 'flow_start_ms' in r:
                r['start'] = r['flow_start_ms'] / 1000; r['end'] = r.get('flow_end_ms', r['flow_start_ms']) / 1000
            elif 'flow_start_s' in r:
                r['start'] = r['flow_start_s']; r['end'] = r.get('flow_end_s', r['flow_start_s'])
            elif 'first_switched' in r and 'sys_init_ms' in r:  # IPFIX RouterOS: relatif systemInitTime
                r['start'] = (r['sys_init_ms'] + r['first_switched']) / 1000
                r['end'] = (r['sys_init_ms'] + r.get('last_switched', r['first_switched'])) / 1000
            elif 'first_switched' in r and base_ms is not None:
                r['start'] = (base_ms + r['first_switched']) / 1000
                r['end'] = (base_ms + r.get('last_switched', r['first_switched'])) / 1000
            elif export_s:
                r['start'] = r['end'] = export_s
            out.append(r); self.stats['records'] += 1
        return out


def read_pcap_udp(path):
    """Generator (src_ip, dst_port, payload) dari pcap ethernet sederhana (untuk test)."""
    with open(path, 'rb') as f:
        d = f.read()
    off = 24
    while off + 16 <= len(d):
        _, _, il, _ = struct.unpack_from('<IIII', d, off); p = d[off + 16: off + 16 + il]; off += 16 + il
        eth = struct.unpack_from('!H', p, 12)[0]; o = 14
        if eth == 0x8100:
            eth = struct.unpack_from('!H', p, 16)[0]; o = 18
        if eth != 0x0800 or p[o + 9] != 17:
            continue
        ihl = (p[o] & 15) * 4; src = str(ipaddress.IPv4Address(p[o + 12:o + 16]))
        dport = struct.unpack_from('!H', p, o + ihl + 2)[0]
        yield src, dport, p[o + ihl + 8:]
