#!/bin/bash
# Start Squid (explicit proxy mode) and the SquidStats panel on http://127.0.0.1:5000
# (SQUIDSTATS_PUBLISH_HOST and SQUIDSTATS_PORT in .env).
# Needs squidstats.env (see README, Monitoring).
set -euo pipefail
cd "$(dirname "$0")"
docker compose -f docker-compose.yaml -f docker-compose.squidstats.yaml up -d --remove-orphans
