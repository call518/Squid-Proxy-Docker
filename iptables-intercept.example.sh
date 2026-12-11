#!/bin/bash
# EXAMPLE iptables rules for transparent (intercept) mode. Review and adapt
# before running as root on the host where Squid runs with
# docker-compose.intercept.yaml (host network). Not applied automatically.
#
#   LAN_IF     interface receiving client traffic when this host is the
#              clients' gateway (leave empty to skip gateway rules)
#   PROXY_UID  uid Squid runs as (proxy = 13 in the image); its own outgoing
#              traffic must not be redirected back to itself
#   BYPASS_DST space-separated destination CIDRs that are never intercepted
#              (the transparent-mode equivalent of no_proxy). Default
#              127.0.0.0/8, so local services on 80/443 stay reachable. Add
#              internal networks if they should be reached directly, e.g.
#              BYPASS_DST="127.0.0.0/8 10.0.0.0/8 192.168.0.0/16"
#
# Remove rules by re-running the same commands with -D instead of -A.
set -euo pipefail

LAN_IF="${LAN_IF:-}"
PROXY_UID="${PROXY_UID:-13}"
BYPASS_DST="${BYPASS_DST:-127.0.0.0/8}"

# Block direct client connections to the intercept ports: they must only be
# reached through NAT redirection (mangle runs before nat REDIRECT).
# "! -i lo" keeps this host's own redirected traffic (re-enters via lo with
# the already rewritten port) working.
iptables -t mangle -A PREROUTING ! -i lo -p tcp --dport 13129 -j DROP
iptables -t mangle -A PREROUTING ! -i lo -p tcp --dport 13130 -j DROP

# Destinations that are never intercepted. These RETURN rules must come before
# the REDIRECT rules below, because the first matching rule wins.
for dst in ${BYPASS_DST}; do
    if [[ -n "${LAN_IF}" ]]; then
        iptables -t nat -A PREROUTING -i "${LAN_IF}" -d "${dst}" -j RETURN
    fi
    iptables -t nat -A OUTPUT -d "${dst}" -j RETURN
done

# Clients that use this host as gateway.
if [[ -n "${LAN_IF}" ]]; then
    iptables -t nat -A PREROUTING -i "${LAN_IF}" -p tcp --dport 80  -j REDIRECT --to-ports 13129
    iptables -t nat -A PREROUTING -i "${LAN_IF}" -p tcp --dport 443 -j REDIRECT --to-ports 13130
fi

# Traffic generated on this host itself (excluding Squid's own traffic).
iptables -t nat -A OUTPUT -p tcp --dport 80  -m owner ! --uid-owner "${PROXY_UID}" -j REDIRECT --to-ports 13129
iptables -t nat -A OUTPUT -p tcp --dport 443 -m owner ! --uid-owner "${PROXY_UID}" -j REDIRECT --to-ports 13130

# Sites on non-standard ports. Without a rule here such traffic bypasses Squid
# (works if not firewalled, but is not cached). To intercept, uncomment and
# adjust; Squid connects to the original destination IP:port.
# Redirect a port to 13130 only if ALL traffic on it is TLS (HTTPS), and to
# 13129 only if it is plain HTTP; other protocols on that port will break.
# Explicit proxy mode needs the matching SSL_ports/Safe_ports ACLs in squid.conf
# instead.
#
# - HTTPS on 8443:
#if [[ -n "${LAN_IF}" ]]; then
#    iptables -t nat -A PREROUTING -i "${LAN_IF}" -p tcp --dport 8443 -j REDIRECT --to-ports 13130
#fi
#iptables -t nat -A OUTPUT -p tcp --dport 8443 -m owner ! --uid-owner "${PROXY_UID}" -j REDIRECT --to-ports 13130
#
# - HTTP on 8080:
#if [[ -n "${LAN_IF}" ]]; then
#    iptables -t nat -A PREROUTING -i "${LAN_IF}" -p tcp --dport 8080 -j REDIRECT --to-ports 13129
#fi
#iptables -t nat -A OUTPUT -p tcp --dport 8080 -m owner ! --uid-owner "${PROXY_UID}" -j REDIRECT --to-ports 13129
