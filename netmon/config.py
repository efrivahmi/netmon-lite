"""Konfigurasi dari file INI (default /etc/netmon/netmon.conf) atau env NETMON_CONF."""
import configparser, ipaddress, os

DEFAULTS = {
    'general': {'db_path': '/var/lib/netmon/netmon.db', 'retention_days': '10', 'bucket_seconds': '300',
                'client_networks': '', 'timezone_label': 'WIB',
                'exempt_ips': ''},  # IP yang tidak pernah dikenai sanksi (mis. komputer admin), pisahkan koma
    'collector': {'flow_listen': '0.0.0.0:2055', 'syslog_listen': '0.0.0.0:5514',
                  'allowed_exporters': '', 'flush_seconds': '60'},
    'router': {'host': '', 'port': '8728', 'user': '', 'password': '',
               'poll_active_seconds': '60', 'poll_leases_seconds': '300', 'poll_dns_seconds': '900',
               'poll_users_seconds': '21600', 'poll_metrics_seconds': '60', 'poll_config_seconds': '1800',
               'isp_interfaces': '', 'hotspot_interface': ''},
    'web': {'listen': '0.0.0.0:8088', 'allowed_networks': '127.0.0.0/8',
            'secret': '', 'session_hours': '8'},
    'portal': {'listen': '0.0.0.0:8090', 'router_ips': ''},
    # tampilan: nama instansi, tim, dan nama ISP (urutan sama dengan router.isp_interfaces)
    'branding': {'site_name': 'NetMon', 'org_name': 'Kampus Anda', 'team_name': 'Tim IT', 'isp_labels': 'ISP 1,ISP 2',
                 'hayo_message': 'Kami lihat kok'},
}


class Config:
    def __init__(self, path=None):
        self.path = path or os.environ.get('NETMON_CONF', '/etc/netmon/netmon.conf')
        cp = configparser.ConfigParser(interpolation=None)
        cp.read_dict(DEFAULTS)
        if os.path.exists(self.path):
            cp.read(self.path, encoding='utf-8')
        self.cp = cp

    def get(self, sec, key):
        return self.cp.get(sec, key)

    def int(self, sec, key):
        return self.cp.getint(sec, key)

    def hostport(self, sec, key):
        h, _, p = self.get(sec, key).rpartition(':')
        return h or '0.0.0.0', int(p)

    def nets(self, sec, key):
        return [ipaddress.ip_network(x.strip(), strict=False) for x in self.get(sec, key).split(',') if x.strip()]

    def list(self, sec, key):
        # spasi di akhir nama interface (mis. "pppoe-out1 ") dipertahankan
        return [x for x in self.get(sec, key).split(',') if x.strip()]
