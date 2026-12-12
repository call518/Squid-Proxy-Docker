#!/bin/bash
# Start Squid alone, in explicit proxy mode (bridge network, port SQUID_PORT in .env, default 13128).
# --remove-orphans also removes a SquidStats container left from another mode.
set -euo pipefail
cd "$(dirname "$0")"
docker compose -f docker-compose.yaml up -d --remove-orphans
