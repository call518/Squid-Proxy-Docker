#!/bin/sh
# Container start script: selects the SSL-Bump mode, then runs Squid in foreground.
#
# Environment:
#   SSL_BUMP_MODE  off    = plain proxy: HTTP cached, HTTPS passed through
#                           (not decrypted, not cached). No CA needed.
#                  splice = decrypt (and cache) only ssl-bump-domains.list
#                  bump   = decrypt (and cache) everything except
#                           ssl-splice-domains.list
#                  splice/bump need the CA in /etc/squid/certs (./generate-ca.sh).
#                  Default: off
#   LOG_ROTATE_AT  HH:MM (container local time, see TZ) at which the logs are
#                  rotated daily with "squid -k rotate"; squid.conf
#                  logfile_rotate sets how many old files are kept.
#                  off = no rotation. Default: 00:00
set -eu

SSL_BUMP_MODE="${SSL_BUMP_MODE:-off}"
LOG_ROTATE_AT="${LOG_ROTATE_AT:-00:00}"
CA_CERT=/etc/squid/certs/squid-ca.crt
CA_KEY=/etc/squid/certs/squid-ca.key
STATE_DIR=/var/lib/squid
SSL_DB="${STATE_DIR}/ssl_db"
MODE_CONF=/etc/squid/mode.conf

mkdir -p "${STATE_DIR}"

case "${SSL_BUMP_MODE}" in
    off)
        # Squid requires a certificate on the intercept https_port even though
        # every connection is spliced; it is never presented to clients.
        openssl req -x509 -new -nodes -newkey rsa:2048 -days 3653 \
            -subj "/CN=Squid splice-only placeholder" \
            -keyout "${STATE_DIR}/placeholder.key" \
            -out "${STATE_DIR}/placeholder.crt" 2>/dev/null
        echo "include /etc/squid/modes/off.conf" > "${MODE_CONF}"
        ;;
    splice|bump)
        for f in "${CA_CERT}" "${CA_KEY}"; do
            if [ ! -r "${f}" ]; then
                echo "ERROR: ${f} not found. SSL_BUMP_MODE=${SSL_BUMP_MODE} needs the CA: run ./generate-ca.sh on the host first." >&2
                exit 1
            fi
        done
        # Per-site certificates are signed by the current CA, so rebuild the
        # certificate DB on every start (cheap) instead of keeping stale entries.
        rm -rf "${SSL_DB}"
        /usr/lib/squid/security_file_certgen -c -s "${SSL_DB}" -M 16MB
        printf '%s\n' "include /etc/squid/modes/ssl-bump.conf" \
            "ssl_bump ${SSL_BUMP_MODE} all" > "${MODE_CONF}"
        ;;
    *)
        echo "ERROR: SSL_BUMP_MODE must be 'off', 'splice' or 'bump' (got '${SSL_BUMP_MODE}')." >&2
        exit 1
        ;;
esac
echo "SSL_BUMP_MODE: ${SSL_BUMP_MODE}"

case "${LOG_ROTATE_AT}" in
    off) ;;
    [0-2][0-9]:[0-5][0-9])
        if ! date -d "today ${LOG_ROTATE_AT}" >/dev/null 2>&1; then
            echo "ERROR: LOG_ROTATE_AT must be HH:MM (00:00-23:59) or 'off' (got '${LOG_ROTATE_AT}')." >&2
            exit 1
        fi
        ;;
    *)
        echo "ERROR: LOG_ROTATE_AT must be HH:MM (00:00-23:59) or 'off' (got '${LOG_ROTATE_AT}')." >&2
        exit 1
        ;;
esac

mkdir -p /var/spool/squid /var/log/squid /run/squid
chown -R proxy:proxy /var/spool/squid /var/log/squid /run/squid "${STATE_DIR}"

# A restart of this container (Windows reboot, Docker Desktop restart, docker
# restart) reuses its filesystem. If Squid was killed without a clean
# shutdown, its PID file is still there with PID 1, which is now this shell,
# and Squid would refuse to start ("already running"). No Squid runs yet at
# this point, so the file is stale.
rm -f /run/squid.pid

/usr/sbin/squid-openssl -N -z

# Daily log rotation. Runs in the background and keeps running after the exec
# below replaces this shell with Squid.
if [ "${LOG_ROTATE_AT}" = off ]; then
    echo "Log rotation: off"
else
    echo "Log rotation: daily at ${LOG_ROTATE_AT}"
    (
        while :; do
            now=$(date +%s)
            next=$(date -d "today ${LOG_ROTATE_AT}" +%s)
            if [ "${next}" -le "${now}" ]; then
                next=$(date -d "tomorrow ${LOG_ROTATE_AT}" +%s)
            fi
            sleep $((next - now))
            echo "Rotating logs"
            /usr/sbin/squid-openssl -k rotate || echo "WARNING: squid -k rotate failed" >&2
        done
    ) &
fi

exec /usr/sbin/squid-openssl -N -d 1
