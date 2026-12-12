#!/bin/bash
# Start Squid in transparent (intercept) mode and the SquidStats panel.
# Host network, Linux host only. The panel listens on the host's loopback
# (http://127.0.0.1:5000; port: SQUIDSTATS_PORT in .env) unless
# SQUIDSTATS_LISTEN_HOST is set.
# Needs squidstats.env (see README, Monitoring). The iptables rules are not
# applied here: review and run iptables-intercept.example.sh yourself.
set -euo pipefail
cd "$(dirname "$0")"
export SQUIDSTATS_LISTEN_HOST="${SQUIDSTATS_LISTEN_HOST:-127.0.0.1}"
docker compose -f docker-compose.yaml -f docker-compose.squidstats.yaml -f docker-compose.intercept.yaml \
    up -d --remove-orphans
