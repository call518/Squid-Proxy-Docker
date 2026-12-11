# Test client image for tests/run-tests.sh: curl plus networking tools.
FROM ubuntu:26.04

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        curl \
        ca-certificates \
        openssl \
        iptables \
        iproute2 \
    && rm -rf /var/lib/apt/lists/*
