FROM ubuntu:26.04

ENV DEBIAN_FRONTEND=noninteractive
ENV TZ=Asia/Seoul

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        squid-openssl \
        openssl \
        ca-certificates \
        tzdata \
    && ln -snf /usr/share/zoneinfo/${TZ} /etc/localtime \
    && echo "${TZ}" > /etc/timezone \
    && rm -rf /var/lib/apt/lists/*

EXPOSE 13128/tcp

STOPSIGNAL SIGTERM

CMD ["/bin/sh", "-ec", "\
    mkdir -p /var/spool/squid /var/log/squid /run/squid; \
    chown -R proxy:proxy /var/spool/squid /var/log/squid /run/squid; \
    /usr/sbin/squid-openssl -N -z; \
    exec /usr/sbin/squid-openssl -N -d 1"]
