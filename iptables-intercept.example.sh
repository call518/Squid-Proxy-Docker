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
#   SQUID_INTERCEPT_HTTP_PORT / SQUID_INTERCEPT_HTTPS_PORT
#              ports TCP 80 / 443 are redirected to. Read from ENV_FILE, the
#              same .env that Docker Compose uses, so they match the ports
#              Squid listens on. Defaults (no file or no key): 13129 / 13130,
#              as in docker-compose.yaml. A value given in the environment
#              takes precedence, as with Docker Compose.
#   ENV_FILE   .env to read the ports from. Default: .env next to this script
#
# Remove rules by re-running the same commands with -D instead of -A.
#
# ============================================================================
# The ports are printed before any rule is added: check them. Rules already
# added with OTHER port values stay in place. Remove them first by re-running
# the same commands with -D instead of -A, with the OLD values, e.g.
#   iptables -t nat -D OUTPUT -p tcp --dport 80 -m owner ! --uid-owner 13 -j REDIRECT --to-ports 13129
# ============================================================================
set -euo pipefail

LAN_IF="${LAN_IF:-}"
PROXY_UID="${PROXY_UID:-13}"
BYPASS_DST="${BYPASS_DST:-127.0.0.0/8}"
ENV_FILE="${ENV_FILE:-$(dirname "$0")/.env}"

# env_value KEY: the value of KEY in ENV_FILE (last assignment wins), without
# surrounding quotes or a trailing " # comment". The file is parsed, not
# sourced, so nothing in it runs as shell code.
env_value() {
    [[ -f "${ENV_FILE}" ]] || return 0
    sed -n "s/^[[:space:]]*$1=//p" "${ENV_FILE}" | tail -n 1 |
        sed -e 's/[[:space:]]\+#.*$//' -e 's/[[:space:]]*$//' \
            -e 's/^"\(.*\)"$/\1/' -e "s/^'\(.*\)'$/\1/"
}

HTTP_PORT="${SQUID_INTERCEPT_HTTP_PORT:-$(env_value SQUID_INTERCEPT_HTTP_PORT)}"
HTTPS_PORT="${SQUID_INTERCEPT_HTTPS_PORT:-$(env_value SQUID_INTERCEPT_HTTPS_PORT)}"
HTTP_PORT="${HTTP_PORT:-13129}"
HTTPS_PORT="${HTTPS_PORT:-13130}"
for port in "${HTTP_PORT}" "${HTTPS_PORT}"; do
    if [[ ! "${port}" =~ ^[1-9][0-9]{0,4}$ ]] || (( port > 65535 )); then
        echo "ERROR: intercept ports must be port numbers 1-65535 (got '${HTTP_PORT}' and '${HTTPS_PORT}')." >&2
        exit 1
    fi
done
if [[ "${HTTP_PORT}" == "${HTTPS_PORT}" ]]; then
    echo "ERROR: SQUID_INTERCEPT_HTTP_PORT and SQUID_INTERCEPT_HTTPS_PORT must be different (both ${HTTP_PORT})." >&2
    exit 1
fi
echo "Intercept ports: TCP 80 -> ${HTTP_PORT}, TCP 443 -> ${HTTPS_PORT} (ENV_FILE: ${ENV_FILE})"

# Block direct client connections to the intercept ports: they must only be
# reached through NAT redirection (mangle runs before nat REDIRECT).
# "! -i lo" keeps this host's own redirected traffic (re-enters via lo with
# the already rewritten port) working.
iptables -t mangle -A PREROUTING ! -i lo -p tcp --dport "${HTTP_PORT}" -j DROP
iptables -t mangle -A PREROUTING ! -i lo -p tcp --dport "${HTTPS_PORT}" -j DROP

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
    iptables -t nat -A PREROUTING -i "${LAN_IF}" -p tcp --dport 80  -j REDIRECT --to-ports "${HTTP_PORT}"
    iptables -t nat -A PREROUTING -i "${LAN_IF}" -p tcp --dport 443 -j REDIRECT --to-ports "${HTTPS_PORT}"
fi

# Traffic generated on this host itself (excluding Squid's own traffic).
iptables -t nat -A OUTPUT -p tcp --dport 80  -m owner ! --uid-owner "${PROXY_UID}" -j REDIRECT --to-ports "${HTTP_PORT}"
iptables -t nat -A OUTPUT -p tcp --dport 443 -m owner ! --uid-owner "${PROXY_UID}" -j REDIRECT --to-ports "${HTTPS_PORT}"

# Sites on non-standard ports. Without a rule here such traffic bypasses Squid
# (works if not firewalled, but is not cached). To intercept, uncomment and
# adjust; Squid connects to the original destination IP:port.
# Redirect a port to HTTPS_PORT only if ALL traffic on it is TLS (HTTPS), and
# to HTTP_PORT only if it is plain HTTP; other protocols on that port will break.
# Explicit proxy mode needs the matching SSL_ports/Safe_ports ACLs in squid.conf
# instead.
#
# - HTTPS on 8443:
#if [[ -n "${LAN_IF}" ]]; then
#    iptables -t nat -A PREROUTING -i "${LAN_IF}" -p tcp --dport 8443 -j REDIRECT --to-ports "${HTTPS_PORT}"
#fi
#iptables -t nat -A OUTPUT -p tcp --dport 8443 -m owner ! --uid-owner "${PROXY_UID}" -j REDIRECT --to-ports "${HTTPS_PORT}"
#
# - HTTP on 8080:
#if [[ -n "${LAN_IF}" ]]; then
#    iptables -t nat -A PREROUTING -i "${LAN_IF}" -p tcp --dport 8080 -j REDIRECT --to-ports "${HTTP_PORT}"
#fi
#iptables -t nat -A OUTPUT -p tcp --dport 8080 -m owner ! --uid-owner "${PROXY_UID}" -j REDIRECT --to-ports "${HTTP_PORT}"
