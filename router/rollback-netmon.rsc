# Rollback AGENT-NETMON-20261124: kembalikan seperti sebelum NetMon.
/system scheduler remove [find name~"^AGENT-NETMON"]
/system script remove [find name=AGENT-NETMON-CPU-GUARD]
/ip traffic-flow set enabled=no interfaces=all active-flow-timeout=30m inactive-flow-timeout=15s
/ip traffic-flow target remove [find port=2055]
/ip firewall mangle remove [find comment~"^AGENT-NETMON-20261124"]
/system logging remove [find action=netmon]
/system logging action remove [find name=netmon]
/ip service set [find name=api] disabled=yes address=""
/user remove [find name=netmon]
/user group remove [find name=netmon-ro]
