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
#   LOG_ROTATE_AT  HH:MM (container local time, see TZ) at which cron runs
#                  logrotate daily; logrotate also runs once at start, to
#                  catch up on a day missed while the container was down.
#                  Needs "logfile_rotate 0" in squid.conf.
#                  off = no rotation. Default: 00:00
#   LOG_ROTATE_KEEP  number of old files kept per log (.0 ... .N-1), 1-999.
#                  Default: 14
#   SQUID_PORT                  explicit proxy port. Default: 13128
#   SQUID_INTERCEPT_HTTP_PORT   transparent HTTP port. Default: 13129
#   SQUID_INTERCEPT_HTTPS_PORT  transparent HTTPS port. Default: 13130
#                  Ports: 1-65535, all three different. They replace the
#                  @...@ placeholders in modes/*.conf (written to mode.conf).
set -eu

SSL_BUMP_MODE="${SSL_BUMP_MODE:-off}"
LOG_ROTATE_AT="${LOG_ROTATE_AT:-00:00}"
LOG_ROTATE_KEEP="${LOG_ROTATE_KEEP:-14}"
SQUID_PORT="${SQUID_PORT:-13128}"
SQUID_INTERCEPT_HTTP_PORT="${SQUID_INTERCEPT_HTTP_PORT:-13129}"
SQUID_INTERCEPT_HTTPS_PORT="${SQUID_INTERCEPT_HTTPS_PORT:-13130}"
CA_CERT=/etc/squid/certs/squid-ca.crt
CA_KEY=/etc/squid/certs/squid-ca.key
STATE_DIR=/var/lib/squid
SSL_DB="${STATE_DIR}/ssl_db"
MODE_CONF=/etc/squid/mode.conf
LOGROTATE_CONF=/etc/squid/logrotate.conf
# Kept next to the logs, so a recreated container still knows the last rotation.
LOGROTATE_STATE=/var/log/squid/.logrotate.status

mkdir -p "${STATE_DIR}"

# check_port NAME VALUE: exit unless VALUE is a port number 1-65535.
check_port() {
    case "$2" in
        [1-9]|[1-9][0-9]|[1-9][0-9][0-9]|[1-9][0-9][0-9][0-9]|[1-9][0-9][0-9][0-9][0-9])
            [ "$2" -le 65535 ] && return 0 ;;
    esac
    echo "ERROR: $1 must be a port number 1-65535 (got '$2')." >&2
    exit 1
}
check_port SQUID_PORT "${SQUID_PORT}"
check_port SQUID_INTERCEPT_HTTP_PORT "${SQUID_INTERCEPT_HTTP_PORT}"
check_port SQUID_INTERCEPT_HTTPS_PORT "${SQUID_INTERCEPT_HTTPS_PORT}"
if [ "${SQUID_PORT}" = "${SQUID_INTERCEPT_HTTP_PORT}" ] \
        || [ "${SQUID_PORT}" = "${SQUID_INTERCEPT_HTTPS_PORT}" ] \
        || [ "${SQUID_INTERCEPT_HTTP_PORT}" = "${SQUID_INTERCEPT_HTTPS_PORT}" ]; then
    echo "ERROR: SQUID_PORT, SQUID_INTERCEPT_HTTP_PORT and SQUID_INTERCEPT_HTTPS_PORT must be different (got ${SQUID_PORT}, ${SQUID_INTERCEPT_HTTP_PORT}, ${SQUID_INTERCEPT_HTTPS_PORT})." >&2
    exit 1
fi

# render_mode FILE: the mode file with the port placeholders replaced.
render_mode() {
    sed -e "s/@SQUID_PORT@/${SQUID_PORT}/g" \
        -e "s/@SQUID_INTERCEPT_HTTP_PORT@/${SQUID_INTERCEPT_HTTP_PORT}/g" \
        -e "s/@SQUID_INTERCEPT_HTTPS_PORT@/${SQUID_INTERCEPT_HTTPS_PORT}/g" "$1"
}

case "${SSL_BUMP_MODE}" in
    off)
        # Squid requires a certificate on the intercept https_port even though
        # every connection is spliced; it is never presented to clients.
        openssl req -x509 -new -nodes -newkey rsa:2048 -days 3653 \
            -subj "/CN=Squid splice-only placeholder" \
            -keyout "${STATE_DIR}/placeholder.key" \
            -out "${STATE_DIR}/placeholder.crt" 2>/dev/null
        render_mode /etc/squid/modes/off.conf > "${MODE_CONF}"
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
        {
            render_mode /etc/squid/modes/ssl-bump.conf
            echo "ssl_bump ${SSL_BUMP_MODE} all"
        } > "${MODE_CONF}"
        ;;
    *)
        echo "ERROR: SSL_BUMP_MODE must be 'off', 'splice' or 'bump' (got '${SSL_BUMP_MODE}')." >&2
        exit 1
        ;;
esac
echo "SSL_BUMP_MODE: ${SSL_BUMP_MODE}"
# A placeholder this script does not know would reach Squid unreplaced.
if grep -n '@[A-Z_]*@' "${MODE_CONF}" >&2; then
    echo "ERROR: unknown @...@ placeholder left in ${MODE_CONF} (lines above)." >&2
    exit 1
fi
echo "Ports: explicit ${SQUID_PORT}, intercept HTTP ${SQUID_INTERCEPT_HTTP_PORT}, intercept HTTPS ${SQUID_INTERCEPT_HTTPS_PORT}"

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
case "${LOG_ROTATE_KEEP}" in
    [1-9]|[1-9][0-9]|[1-9][0-9][0-9]) ;;
    *)
        echo "ERROR: LOG_ROTATE_KEEP must be a number 1-999 (got '${LOG_ROTATE_KEEP}')." >&2
        exit 1
        ;;
esac
# logrotate renames the logs; "squid -k rotate" must then only reopen them.
# With any other logfile_rotate, Squid would rename them a second time.
if [ "${LOG_ROTATE_AT}" != off ] \
        && ! grep -Eq '^[[:space:]]*logfile_rotate[[:space:]]+0[[:space:]]*(#.*)?$' /etc/squid/squid.conf; then
    echo "ERROR: LOG_ROTATE_AT needs 'logfile_rotate 0' in squid.conf (logrotate renames the logs; see squid.conf.template)." >&2
    exit 1
fi

mkdir -p /var/spool/squid /var/log/squid /run/squid
chown -R proxy:proxy /var/spool/squid /var/log/squid /run/squid "${STATE_DIR}"

# A restart of this container (Windows reboot, Docker Desktop restart, docker
# restart) reuses its filesystem. If Squid was killed without a clean
# shutdown, its PID file is still there with PID 1, which is now this shell,
# and Squid would refuse to start ("already running"). No Squid runs yet at
# this point, so the file is stale.
rm -f /run/squid.pid

# Daily log rotation: cron runs logrotate at LOG_ROTATE_AT. logrotate's
# "daily" rotates once per calendar day (recorded in LOGROTATE_STATE), so an
# extra run the same day does nothing. postrotate makes Squid reopen the logs.
if [ "${LOG_ROTATE_AT}" = off ]; then
    echo "Log rotation: off"
else
    echo "Log rotation: daily at ${LOG_ROTATE_AT}, keeping ${LOG_ROTATE_KEEP} old files"
    cat > "${LOGROTATE_CONF}" <<EOF
/var/log/squid/*.log {
    daily
    rotate ${LOG_ROTATE_KEEP}
    start 0
    missingok
    nocreate
    sharedscripts
    postrotate
        echo "Rotated logs"
        if [ -e /run/squid.pid ]; then /usr/sbin/squid-openssl -k rotate; fi
    endscript
}
EOF
    # The squid package's own fragment (rotate 2, compress) would otherwise be
    # run by the system's daily logrotate job once cron is running.
    rm -f /etc/logrotate.d/squid
    hour="${LOG_ROTATE_AT%:*}"
    minute="${LOG_ROTATE_AT#*:}"
    {
        # Cron jobs get no environment from cron itself; logrotate needs TZ
        # for its calendar day.
        [ -n "${TZ:-}" ] && echo "TZ=${TZ}"
        # The job's output goes to "docker logs" through cron's own stdout:
        # /proc/1/fd belongs to Squid's user (proxy), which root cannot open
        # without CAP_SYS_PTRACE.
        echo "${minute#0} ${hour#0} * * * root /usr/sbin/logrotate -s ${LOGROTATE_STATE} ${LOGROTATE_CONF} >/proc/\$(cat /run/crond.pid)/fd/1 2>&1"
    } > /etc/cron.d/squid-logrotate
    # Catch up on a day missed while the container was down. Squid is not
    # running yet (no PID file), so postrotate does not signal it.
    /usr/sbin/logrotate -s "${LOGROTATE_STATE}" "${LOGROTATE_CONF}" \
        || echo "WARNING: logrotate at start failed" >&2
    # Foreground (-f) child of this shell, so its stdout is the container's;
    # it keeps running after the exec below replaces this shell with Squid.
    cron -f &
fi

/usr/sbin/squid-openssl -N -z

exec /usr/sbin/squid-openssl -N -d 1
