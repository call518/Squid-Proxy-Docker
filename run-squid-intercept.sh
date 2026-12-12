#!/bin/bash
# Start Squid alone, in transparent (intercept) mode: host network, Linux host only.
# The iptables rules are not applied here: review and run
# iptables-intercept.example.sh yourself (see README, Transparent Mode).
# --remove-orphans also removes a SquidStats container left from another mode.
set -euo pipefail
cd "$(dirname "$0")"
docker compose -f docker-compose.yaml -f docker-compose.intercept.yaml up -d --remove-orphans
