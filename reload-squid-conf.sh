#!/bin/bash
# Check squid.conf in the running Squid container, or check it and make Squid
# reload it without a restart ("squid -k reconfigure"). Also covers
# modes/*.conf and the domain lists, which Squid reads with squid.conf.
# Changes to .env or entrypoint.sh need "docker compose up -d" instead.
set -euo pipefail
cd "$(dirname "$0")"

CONTAINER=Squad-Proxy
SQUID=squid-openssl

usage() {
    cat <<EOF
Usage: $0 <command>

Commands:
  check       Check the configuration syntax only (squid -k parse).
  apply       Check, then reload the configuration (squid -k reconfigure).
  -h, --help  Show this help.

Runs in the container ${CONTAINER}, which must be running.
EOF
}

# Fails when the container reads a different squid.conf than ./squid.conf,
# e.g. after an editor or "sed -i" replaced the file: the single-file bind
# mount keeps the old one until the container is recreated.
check_mounted_file() {
    if ! docker exec "${CONTAINER}" cat /etc/squid/squid.conf | cmp -s - squid.conf; then
        echo "ERROR: ${CONTAINER} does not see the current ./squid.conf" \
            "(file replaced?). Run: docker compose restart" >&2
        return 1
    fi
}

check_syntax() {
    local output
    if ! output=$(docker exec "${CONTAINER}" "${SQUID}" -k parse 2>&1); then
        echo "${output}" >&2
        echo "ERROR: configuration check failed; nothing was applied." >&2
        return 1
    fi
    echo "${output}" | grep -E "WARNING|ERROR" || true
    echo "Configuration check passed."
}

check_running() {
    if [ "$(docker inspect -f '{{.State.Running}}' "${CONTAINER}" 2>/dev/null)" != "true" ]; then
        echo "ERROR: container ${CONTAINER} is not running." >&2
        return 1
    fi
}

case "${1:-}" in
    check)
        check_running
        check_mounted_file
        check_syntax
        ;;
    apply)
        check_running
        check_mounted_file
        check_syntax
        docker exec "${CONTAINER}" "${SQUID}" -k reconfigure
        # The signal is asynchronous: confirm Squid is still running after it.
        sleep 2
        if ! docker exec "${CONTAINER}" "${SQUID}" -k check 2>/dev/null; then
            echo "ERROR: Squid is not running after reconfigure;" \
                "see logs/cache.log and: docker logs ${CONTAINER}" >&2
            exit 1
        fi
        echo "Reconfigure sent; Squid is running. Log: logs/cache.log (Reconfiguring Squid Cache)"
        ;;
    -h | --help)
        usage
        ;;
    "")
        usage
        exit 1
        ;;
    *)
        echo "ERROR: unknown command: $1" >&2
        usage >&2
        exit 1
        ;;
esac
