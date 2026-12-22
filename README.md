# Squid Caching Proxy (Docker)

[한국어](README.ko.md)

A self-hosted caching proxy built on Squid 7 (`squid-openssl`), packaged for Docker Compose.

- **Basic use** works out of the box. HTTP is cached, and HTTPS passes through untouched, with no certificates to manage.
- **Advanced use (optional):** Squid's **SSL-Bump** can decrypt HTTPS so that it can be cached too. This needs a local CA that your clients trust.

## Contents

- [Features](#features)
- [Modes at a Glance](#modes-at-a-glance)
- [Requirements](#requirements)
- [Repository Files](#repository-files)
- [Settings (`.env`)](#settings-env)
- [Quick Start (Basic Mode)](#quick-start-basic-mode)
- [Pointing Clients at the Proxy](#pointing-clients-at-the-proxy)
- [Transparent Mode (Intercept)](#transparent-mode-intercept)
- [Ports](#ports)
- [Sites on Non-Standard Ports](#sites-on-non-standard-ports)
- [Advanced: HTTPS Caching (SSL-Bump)](#advanced-https-caching-ssl-bump)
- [Operations](#operations)
- [Monitoring (SquidStats, optional)](#monitoring-squidstats-optional)
- [Tests](#tests)
- [Releases and CHANGELOG](#releases-and-changelog)
- [Troubleshooting](#troubleshooting)
- [Security Notes](#security-notes)
- [Limitations](#limitations)

## Features

- **Caching proxy**: memory cache 2 GB, disk cache 10 GB, objects up to 512 MB.
- **Ready to run**: the default mode needs no CA and no client-side certificate setup.
- **Optional HTTPS caching (SSL-Bump)**:
  - Turned on with one setting, `SSL_BUMP_MODE`.
  - Per-domain lists control which sites are decrypted.
  - Origin certificates are still verified: an HTTPS site with an invalid certificate is refused (HTTP 503).
- **Two client modes**, using the same configuration and the same port numbers:
  - **Explicit proxy**: clients are configured to use `host:13128`.
  - **Transparent (intercept)**: iptables redirects TCP 80/443 to Squid, so clients need no proxy setting.
- **Access limited to private networks** (RFC 1918, CGNAT, link-local, localhost).

## Modes at a Glance

How HTTPS is handled is chosen with `SSL_BUMP_MODE` in `.env` (see [Settings](#settings-env)):

| `SSL_BUMP_MODE` | HTTP | HTTPS | CA needed | For |
|---|---|---|---|---|
| **`off`** (default) | cached | passed through (not decrypted, not cached) | no | Everyone. Start here. |
| `splice` | cached | only sites in `ssl-bump-domains.list` are decrypted and cached | yes | Advanced: cache a few known HTTPS sites |
| `bump` | cached | every site except `ssl-splice-domains.list` is decrypted and cached | yes | Advanced: cache as much HTTPS as possible |

The client mode (explicit or transparent) is independent of `SSL_BUMP_MODE`. Every combination works.

## Requirements

| Where | What |
|---|---|
| Proxy host | Docker Engine with Docker Compose v2. Tested with Docker 29.10.1 and Compose 5.8.1. The transparent-mode override uses the `!reset` merge tag. Compose 2.24.4 or later is recommended, because older releases have merge bugs around this tag. |
| Proxy host (transparent mode only) | A Linux host, root access, and `iptables`. To intercept other machines' traffic, the host must also be their gateway, with IP forwarding enabled. |
| Proxy host (SSL-Bump only) | `bash` and `openssl`, to run `generate-ca.sh` and `generate-crl.sh`. Both are tested with OpenSSL 1.1.1k; `generate-crl.sh` also with OpenSSL 3.5.5. |
| Each client (SSL-Bump only) | Trust in `certs/squid-ca.crt`. Windows clients also need `certs/squid-ca.crl`; see [Windows clients: the CRL](#windows-clients-the-crl). |

## Repository Files

| File | Purpose |
|---|---|
| `docker-compose.yaml` | Main service definition. Uses explicit proxy mode with port `SQUID_PORT:SQUID_PORT` (default `13128:13128`). Its main values (`SSL_BUMP_MODE` and others) come from `.env`, with defaults. See [Settings](#settings-env). |
| `docker-compose.intercept.yaml` | Override that turns on transparent mode by switching the container to host networking. |
| `docker-compose.squidstats.yaml`, `squidstats.env.example` | Optional SquidStats monitoring panel and its settings template. See [Monitoring](#monitoring-squidstats-optional). |
| `run-squid.sh`, `run-squid-and-squidstats.sh`, `run-squid-intercept.sh`, `run-squid-intercept-and-squidstats.sh` | Start scripts, one per setup. See [Operations](#operations). |
| `reload-squid-conf.sh` | Checks the configuration in the running container (`check`), or checks it and reloads it without a restart (`apply`). See [Operations](#operations). |
| `squidstats.env`, `squidstats-data/` | SquidStats: your settings (with passwords and keys) and its database (default `SQUIDSTATS_DATA_DIR`). Ignored by git. |
| `.env.template` | Template for `.env`: settings that Docker Compose reads, such as `SSL_BUMP_MODE` and `SQUIDSTATS_VERSION`. |
| `.env` | Your Compose settings, copied from the template. Ignored by git. Needed for the SquidStats panel; Squid alone runs without it, with the defaults. |
| `squid.conf.template` | Template for `squid.conf`. Copy it once; see [Quick Start](#quick-start-basic-mode). |
| `squid.conf` | Your Squid configuration, copied from the template: ACLs, cache, logs. It includes the mode-specific file. Ignored by git, so local edits stay local. |
| `modes/off.conf` | Ports and rules for `SSL_BUMP_MODE=off`. |
| `modes/ssl-bump.conf` | Ports and SSL-Bump rules for `SSL_BUMP_MODE=splice` and `bump`. |
| `entrypoint.sh` | Container start script. Validates `SSL_BUMP_MODE`, selects the mode file, prepares certificates, then starts Squid. |
| `iptables-intercept.example.sh` | Example NAT rules for transparent mode. They are **not applied automatically**. |
| `iptables-policy-route.example.sh` | Example rules for a NAT gateway that routes clients' HTTP/HTTPS to Squid on another host. **Not applied automatically.** See [Squid on another host](#squid-on-another-host-policy-routing). |
| `generate-ca.sh` | SSL-Bump: creates the local CA in `certs/`, then its CRL with `generate-crl.sh`. It refuses to overwrite an existing CA, or to start over the CRL files of a previous CA. |
| `generate-crl.sh` | SSL-Bump: creates or renews the CRL of the existing CA (`certs/squid-ca.crl`), without changing the CA. See [Windows clients: the CRL](#windows-clients-the-crl). |
| `ssl-bump-domains.list` | SSL-Bump: sites that are **always decrypted**. |
| `ssl-splice-domains.list` | SSL-Bump: sites that are **never decrypted**. This list wins over the bump list. |
| `certs/` | SSL-Bump: CA certificate and key (`squid-ca.crt`, `squid-ca.key`), the CRL (`squid-ca.crl`) and its database (`index.txt`, `crlnumber`, `ca.sha256`). Ignored by git and kept out of the image build context. |
| `data/` | Disk cache (default `SQUID_DATA_DIR`). Ignored by git. |
| `logs/` | Logs (default `SQUID_LOGS_DIR`): `access.log` (standard format), `access_custom.log` (custom format) and `cache.log`, plus rotated `.0`–`.13` files (`LOG_ROTATE_KEEP`) and logrotate's state file `.logrotate.status`. Ignored by git. |
| `Dockerfile`, `build-squid-docker-image.sh` | Build the `call518/squid-openssl` image (Ubuntu 26.04 with `squid-openssl`). |
| `.dockerignore` | Sends only `Dockerfile` to the image build, so `certs/`, `.env` and the other local files never reach the builder. The image copies no files from the build context. |
| `tests/`, `pyproject.toml`, `uv.lock` | Integration tests (pytest, managed with uv). See [Tests](#tests). |
| `.github/workflows/release.yml`, `scripts/generate_changelog.py`, `scripts/publish_release.py`, `scripts/check_release.py` | GitHub Release for each pushed tag, with `CHANGELOG.md` generated from Git tags attached. See [Releases and CHANGELOG](#releases-and-changelog). |
| `domains.list`, `ips.list` | Not used by the current configuration: the matching ACLs in `squid.conf` are commented out. |

## Settings (`.env`)

The main values of `docker-compose.yaml` are read from `.env` in the repository directory. Each has a default in `docker-compose.yaml`, equal to the value in `.env.template`, so Squid alone runs without `.env`. To change one:

```bash
cp .env.template .env      # once; then edit .env
docker compose up -d       # or a run-*.sh script; recreates the container
```

| Setting | Default | Effect |
|---|---|---|
| `SQUID_IMAGE` | `call518/squid-openssl:7.7` | Squid image. |
| `TIMEZONE` | `Asia/Seoul` | Time zone (`TZ`) of the Squid and SquidStats containers. `LOG_ROTATE_AT` uses it. |
| `SSL_BUMP_MODE` | `off` | HTTPS handling: `off`, `splice` or `bump`. See [Advanced: HTTPS Caching (SSL-Bump)](#advanced-https-caching-ssl-bump). |
| `LOG_ROTATE_AT` | `00:00` | Daily log rotation time (`HH:MM`) or `off`. See [Operations](#operations). |
| `LOG_ROTATE_KEEP` | `14` | Old files kept per log (`.0` up to `.N-1`), 1–999. |
| `SQUID_PORT` | `13128` | Explicit proxy port that clients configure. Published on the host under the same number; the SquidStats panel uses it. See [Ports](#ports). |
| `SQUID_INTERCEPT_HTTP_PORT`, `SQUID_INTERCEPT_HTTPS_PORT` | `13129`, `13130` | Transparent mode: ports that TCP 80 / 443 are redirected to. `iptables-intercept.example.sh` reads them from `.env` too. See [Ports](#ports). |
| `SQUID_DATA_DIR` | `./data` | Host directory for the disk cache, for example on another disk. |
| `SQUID_LOGS_DIR` | `./logs` | Host directory for the logs. The SquidStats panel reads the logs from here as well. |
| `SQUIDSTATS_PORT` | `5000` | SquidStats panel port, the same number on the host and inside. It shares Squid's network, so it must differ from Squid's three ports. |
| `SQUIDSTATS_PUBLISH_HOST` | `127.0.0.1` | Bridge mode: host address the panel is published on. `127.0.0.1` keeps it on this host; `0.0.0.0` or one host address opens it to other machines. |
| `SQUIDSTATS_DATA_DIR` | `./squidstats-data` | Host directory for the panel's database. Host paths only, as for `SQUID_DATA_DIR`. |
| `SQUIDSTATS_VERSION`, `SQUIDSTATS_LISTEN_HOST` | | SquidStats panel. See [Monitoring](#monitoring-squidstats-optional). |

`SQUID_DATA_DIR` and `SQUID_LOGS_DIR` take host paths only; for another disk, give the path where it is mounted. A value that is not a path, such as `squid-data`, is read by Compose as a named volume, which `docker-compose.yaml` does not declare, so the start stops with `refers to undefined volume`. Relative paths start at the repository directory. Docker creates a missing directory, and Squid (uid 13, `proxy`) takes ownership of both at each start. To move an existing cache or logs, stop the container, copy the directory with its ownership (`cp -a data/. /mnt/cache/squid/`), set the path and start again. The examples in this README use `logs/`; with another `SQUID_LOGS_DIR`, read the logs there.

Values set in the shell environment take precedence over `.env`. A newer `.env.template` does not change your `.env`; compare them after an update of this repository.

## Quick Start (Basic Mode)

Run these steps on the proxy host, from the repository directory. No CA or certificate setup is needed.

**1. Start the proxy**

Create `squid.conf` from the template first (once). `docker-compose.yaml` mounts `./squid.conf`; if it does not exist, Docker creates an empty directory with that name instead and Squid does not start. After updating the repository, check for template changes with `diff squid.conf.template squid.conf` and merge the ones you want.

```bash
cp squid.conf.template squid.conf
docker compose up -d
docker logs Squad-Proxy 2>&1 | grep -E "SSL_BUMP_MODE|Accepting HTTP Socket"
```

Expected output:

```
SSL_BUMP_MODE: off
... Accepting HTTP Socket connections at ... local=0.0.0.0:13128 ...
```

**2. Verify**

```bash
# HTTP: the second request is served from the cache
for i in 1 2; do curl -s -o /dev/null -w "%{http_code}\n" -x http://127.0.0.1:13128 http://deb.debian.org/debian/README; done
# HTTPS: passes through with the site's real certificate
curl -s -o /dev/null -w "%{http_code}\n" -x http://127.0.0.1:13128 https://example.com/
tail -n 3 logs/access.log
```

In the log, the first HTTP request shows `TCP_MISS`, the second shows `TCP_MEM_HIT`, and the HTTPS request shows `CONNECT ... TCP_TUNNEL`.

**3. Point your clients at `PROXY_HOST:13128`**

See [Pointing Clients at the Proxy](#pointing-clients-at-the-proxy). If you prefer no client configuration at all, see [Transparent Mode](#transparent-mode-intercept).

That is all for basic use. To also cache HTTPS, continue with [Advanced: HTTPS Caching (SSL-Bump)](#advanced-https-caching-ssl-bump).

## Pointing Clients at the Proxy

Explicit mode only. In transparent mode, clients need no proxy setting. Replace `PROXY_HOST` with the proxy host's address.

**Shell and most CLI tools:**

```bash
export http_proxy=http://PROXY_HOST:13128
export https_proxy=http://PROXY_HOST:13128   # the scheme is http:// here too
export no_proxy=localhost,127.0.0.1
```

**All users, persistent (recommended):** put the settings in a new file, `/etc/profile.d/proxy.sh`. Do not edit `/etc/bashrc` or `/etc/profile`: they are package-managed files, and updates may ship a replacement as `.rpmnew`.

```bash
# /etc/profile.d/proxy.sh
PROXY_URL="http://PROXY_HOST:13128"
NO_PROXY_LIST="localhost,127.0.0.1"
export http_proxy="$PROXY_URL" https_proxy="$PROXY_URL" no_proxy="$NO_PROXY_LIST"
export HTTP_PROXY="$PROXY_URL" HTTPS_PROXY="$PROXY_URL" NO_PROXY="$NO_PROXY_LIST"
unset PROXY_URL NO_PROXY_LIST
```

- Set both the lowercase and the uppercase names: tools differ. For example, curl reads `http_proxy` but ignores `HTTP_PROXY`.
- It takes effect in new shells (log in again or open a new terminal). Check with `env | grep -i _proxy`.
- Which shells read it:

  | Distribution | Login shells | Non-login shells |
  |---|---|---|
  | RHEL / Rocky / Alma | yes, via `/etc/profile` | yes, via `/etc/bashrc` |
  | Debian / Ubuntu | yes, via `/etc/profile` | no, `/etc/bash.bashrc` does not read it |

  On Debian/Ubuntu, also put the same values in `/etc/environment`. That file uses `KEY=VALUE` lines without `export`.
- Not covered by shell settings:
  - `sudo` drops these variables by default. Use the package manager's own setting (apt and dnf below), or add them to `env_keep` with `visudo`.
  - systemd services such as the Docker daemon need `Environment=` in a drop-in (`systemctl edit <service>`).
  - cron jobs need the variables in the crontab.
- With SSL-Bump on, [trust the CA](#trusting-the-ca-on-clients) on the machine **first**; otherwise HTTPS fails for every program that uses the proxy.
- Do not set this on the proxy host itself.

**apt** (`/etc/apt/apt.conf.d/95proxy`):

```
Acquire::http::Proxy "http://PROXY_HOST:13128";
Acquire::https::Proxy "http://PROXY_HOST:13128";
```

**dnf / yum** (`/etc/dnf/dnf.conf` or `/etc/yum.conf`, under `[main]`):

```
proxy=http://PROXY_HOST:13128
```

**Browsers:** set an HTTP proxy of `PROXY_HOST`, port `13128`, and use it for HTTPS as well.

## Transparent Mode (Intercept)

In transparent mode, clients send traffic normally and iptables redirects TCP 80/443 to Squid.
It works with every `SSL_BUMP_MODE`. With `off`, intercepted HTTPS is passed through untouched. Explicit mode on port 13128 keeps working at the same time.

**Why host networking:** for redirected traffic, Squid must look up the original destination from the kernel's NAT table. That only works when Squid runs in the same network namespace as the iptables rules, so this mode runs the container with `network_mode: host`. In host networking, Docker port mappings (`ports:`/`-p`) do not apply. Squid listens on the host directly, on the ports in its configuration. That is why the container uses the same port numbers inside and outside.

**1. Start in transparent mode** (this replaces the explicit-mode container, because it is the same service):

```bash
docker compose -f docker-compose.yaml -f docker-compose.intercept.yaml up -d
docker inspect -f '{{.HostConfig.NetworkMode}}' Squad-Proxy     # → host
```

**2. Review, then apply the NAT rules as root on the proxy host:**

```bash
# Redirect only this host's own traffic:
sudo ./iptables-intercept.example.sh

# Also redirect clients that use this host as their gateway (eth1 = LAN-side interface):
sudo LAN_IF=eth1 ./iptables-intercept.example.sh
```

The script does four things:
- Redirects TCP 80 → `SQUID_INTERCEPT_HTTP_PORT` (default 13129) and TCP 443 → `SQUID_INTERCEPT_HTTPS_PORT` (default 13130). It reads both from the `.env` next to it, the one Docker Compose uses, so they match Squid's ports, and prints them before adding any rule. A value given in the environment takes precedence; `ENV_FILE` names another file.
- Leaves destinations in `BYPASS_DST` alone (default `127.0.0.0/8`). Without this, local services on ports 80/443 of the proxy host would be redirected to Squid and refused with 403.
- Excludes Squid's own outgoing traffic, by the uid of the `proxy` user (13), so that it is not redirected back to Squid.
- Blocks direct connections to the two intercept ports from other machines.

**Exceptions (`BYPASS_DST`):** in transparent mode, client settings such as `no_proxy` have no effect, because everything that matches the rules is redirected. `BYPASS_DST` is the equivalent: a space-separated list of destination CIDRs that are never intercepted. For example, to reach internal servers directly:

```bash
sudo BYPASS_DST="127.0.0.0/8 10.0.0.0/8 192.168.0.0/16" LAN_IF=eth1 ./iptables-intercept.example.sh
```

Keep `127.0.0.0/8` in the list when you set it.

**3. Verify** from a client, without any proxy setting:

```bash
curl -s -o /dev/null -w "%{http_code}\n" http://deb.debian.org/debian/README
curl -s -o /dev/null -w "%{http_code}\n" https://example.com/
tail -n 3 logs/access.log    # ... ORIGINAL_DST entries
```

**Notes:**
- The rules are **not persistent** across reboots. Save them with your distribution's tool, e.g. `iptables-save` or `netfilter-persistent`.
- To remove a rule, run the same `iptables` command with `-D` instead of `-A`. List the current rules with `sudo iptables -t nat -S` and `sudo iptables -t mangle -S`.
- To go back to explicit-only mode: remove the rules, then run `docker compose up -d`.

### Squid on another host (policy routing)

Use this when a NAT gateway (router) carries the clients' traffic and Squid runs on a separate host. Clients need no settings, and HTTP/HTTPS is controlled on the gateway only.

```
clients ──▶ NAT gateway ──(TCP 80/443, routed unchanged)──▶ Squid host ──▶ Internet
```

**Why not DNAT on the gateway:** Squid finds the original destination by asking its own host's kernel (`SO_ORIGINAL_DST`). After a DNAT on the gateway, that record exists only on the gateway, so Squid cannot tell where to connect. With policy routing, the gateway does not change the addresses: it forwards the marked packets to the Squid host as the next hop, and the Squid host redirects them itself.

**Requirement:** the Squid host must be in the same subnet as one of the gateway's interfaces (L2), because a next hop must be directly reachable. Across routers, a tunnel such as GRE is needed; this repository has no example for that.

**1. Squid host** (Linux with host networking, once): start in transparent mode as in steps 1–2 above, with `LAN_IF` = the interface that faces the gateway. Its default route (or a route to the client networks) must point to the gateway.

```bash
docker compose -f docker-compose.yaml -f docker-compose.intercept.yaml up -d
sudo LAN_IF=eth0 ./iptables-intercept.example.sh
```

**2. Gateway** (review `iptables-policy-route.example.sh` first, copy it to the gateway, run as root).

The script takes its settings as environment variables, given in front of the command on the same line. Do not edit the script for them. `LAN_IF` and `PROXY_IP` are required. All values are checked first: if one is missing or malformed (unknown interface, not an IPv4 address or CIDR), the script prints the reason and a usage line and stops before changing anything.

| Variable | Value | How to find it |
|---|---|---|
| `LAN_IF` (required) | The gateway's client-side interface: the one that holds the clients' default gateway address. Must exist on the gateway | `ip -br addr` on the gateway |
| `PROXY_IP` (required) | The Squid host's IPv4 address, in the same subnet as one of the gateway's interfaces | `ip -br addr` on the Squid host |
| `BYPASS_DST` | Destination CIDRs not sent to Squid, space-separated; `none` for no exceptions. Default: `10.0.0.0/8 172.16.0.0/12 192.168.0.0/16` (private ranges) | |
| `FWMARK`, `TABLE` | Packet mark and routing table number (positive decimal numbers). Defaults: `2`, `201` | |

Example: the gateway's `eth0` faces the Internet, `eth1` (`192.168.10.1/24`) is the clients' gateway, and the Squid host is `192.168.10.20`.

```bash
sudo sysctl -w net.ipv4.ip_forward=1

# Then ONE of the following, depending on where the Squid host is:
# (a) Squid host on the client LAN (same subnet as LAN_IF): stop ICMP redirects to the clients
sudo sysctl -w net.ipv4.conf.all.send_redirects=0 net.ipv4.conf.eth1.send_redirects=0
# (b) Squid host on another gateway interface (here eth2): loose reverse-path filtering there
sudo sysctl -w net.ipv4.conf.all.rp_filter=2 net.ipv4.conf.eth2.rp_filter=2

sudo LAN_IF=eth1 PROXY_IP=192.168.10.20 ./iptables-policy-route.example.sh
```

After applying, the script prints the status (below). Running it again with changed values replaces the previous rules instead of adding to them.

Check and remove on the gateway:

```bash
# Rules, routes and sysctls; ends with "RESULT: OK", or "RESULT: NOT OK" and the MISSING items (exit status 1)
sudo ./iptables-policy-route.example.sh status
# Delete the rules
sudo ./iptables-policy-route.example.sh remove
```

`status` also shows packet counters (`pkts`) for each rule: if the MARK rule's counter rises while a client opens a web page, the traffic is being routed to Squid. `status` and `remove` need no `LAN_IF` or `PROXY_IP`, but use the same `FWMARK` and `TABLE` as when applying, if those were changed.

The script:
- Marks TCP 80/443 arriving on `LAN_IF` and routes marked packets via `PROXY_IP` (`ip rule` + routing table `TABLE`, default 201). The iptables rules are kept in their own mangle chain, `SQUID_POLICY_ROUTE`, jumped to from `PREROUTING`; that is how a re-run or `remove` finds them. Routing table `TABLE` must be used by this script only.
- Leaves out Squid's own traffic (`-s PROXY_IP`) and destinations in `BYPASS_DST` (by default the private ranges, so internal servers are reached directly).
- Does not set the `sysctl` values above, and its rules are not persistent (they are lost on reboot).

Clients must be in a range that Squid allows (the `localnet` ACL in `squid.conf`; private ranges by default). Squid logs the client's own address, because the gateway does not translate it.

## Ports

All ports are the same inside the container and on the host, in every mode.

| Port | Mode | Purpose | Reachable from |
|---|---|---|---|
| `SQUID_PORT` (default 13128) | Explicit | Proxy port that clients configure | Bridge mode: published `SQUID_PORT:SQUID_PORT`. Host mode: host port `SQUID_PORT`. |
| `SQUID_INTERCEPT_HTTP_PORT` (default 13129) | Transparent | Redirected HTTP (TCP 80) | Through iptables redirection only |
| `SQUID_INTERCEPT_HTTPS_PORT` (default 13130) | Transparent | Redirected HTTPS (TCP 443) | Through iptables redirection only |

All three ports are set in `.env` and must be different port numbers (1–65535). At each start `entrypoint.sh` replaces the `@SQUID_PORT@`, `@SQUID_INTERCEPT_HTTP_PORT@` and `@SQUID_INTERCEPT_HTTPS_PORT@` placeholders in `modes/*.conf` with them, and prints `Ports: explicit ..., intercept HTTP ..., intercept HTTPS ...`. An invalid value stops the container with an `ERROR:` line naming the setting. Compose publishes `SQUID_PORT` (bridge mode), the SquidStats panel uses it, and `iptables-intercept.example.sh` reads the two intercept ports from the same `.env`. Apply a change with `docker compose up -d`. The examples in this README use the defaults.

> [!IMPORTANT]
> **Not set from `.env` — after changing a port, update by hand:**
> - **iptables rules already applied** with the old intercept ports stay in place. Remove them first: run the same `iptables` commands with `-D` instead of `-A` and the **old** port numbers. Then run `iptables-intercept.example.sh` again.
> - **Clients and firewalls:** update the clients' proxy settings (`SQUID_PORT`) and any host firewall rule for the old ports.

## Sites on Non-Standard Ports

By default, HTTPS (`CONNECT`) is allowed only to port 443, and plain HTTP only to ports 80, 21 and 488. For example, `https://host:8443/` is rejected with 403 and logged as `TCP_DENIED`.
Commented samples are ready to uncomment:

**Explicit mode** – in `squid.conf`, below the `Safe_ports` block:

```
#acl SSL_ports port 8443      # HTTPS on 8443: uncomment both lines
#acl Safe_ports port 8443
#acl Safe_ports port 8080     # HTTP on 8080
```

Apply with `docker exec Squad-Proxy squid-openssl -k reconfigure`. List exact ports rather than wide ranges: a range lets clients open tunnels to any port in it. With SSL-Bump on, these sites are decrypted and cached like any others.

**Transparent mode** – without a rule, traffic on other ports goes **directly** to the origin. It works unless it is firewalled, but it is not cached. Samples at the end of `iptables-intercept.example.sh` redirect 8443 to the HTTPS intercept port and 8080 to the HTTP one. Redirect a port to the HTTPS intercept port only if **all** traffic on it is HTTPS, and to the HTTP one only if all of it is plain HTTP.

## Advanced: HTTPS Caching (SSL-Bump)

> Optional. Use it only if you need HTTPS content to be cached and you can install a CA certificate on every client.

### How it works

HTTPS is encrypted end to end, so a normal proxy can only pass it through. With SSL-Bump, Squid acts as a trusted man in the middle:

```
                    ┌──────────────── Squid ────────────────┐
Client ──HTTPS──▶  │ 1. read site name (SNI)               │
(trusts local CA)   │ 2. bump?  → decrypt → cache → origin  │ ──▶ Origin server
                    │    splice? → pass through untouched   │
                    └───────────────────────────────────────┘
```

- **bump** (decrypt): Squid shows the client a certificate for the site, signed on the fly by your local CA. It then reads the request and serves it from the cache or fetches it from the origin. **Responses can be cached.**
- **splice** (pass through): the same as basic mode. **Nothing is cached**, and the client needs no CA for that site.

The **local CA** consists of `certs/squid-ca.crt` (distributed to clients) and `certs/squid-ca.key` (secret). Squid uses it to sign the per-site certificates. Its CRL, `certs/squid-ca.crl` (distributed to Windows clients), is not used by Squid; see [Windows clients: the CRL](#windows-clients-the-crl).

### Turning it on

**1. Create the local CA (once)**

```bash
./generate-ca.sh            # default validity: 3653 days (10 years or more)
# ./generate-ca.sh 7305     # or choose the number of days
```

This creates `certs/squid-ca.crt` and `certs/squid-ca.key`, then runs `generate-crl.sh`, which adds the CRL (`certs/squid-ca.crl`, valid until the CA expires) and its database (`certs/index.txt`, `certs/crlnumber`, `certs/ca.sha256`).

**2. Choose the mode** in `.env` (see [Choosing what gets decrypted](#choosing-what-gets-decrypted)):

```
SSL_BUMP_MODE=bump      # or splice
```

**3. Apply and verify**

```bash
docker compose up -d
URL=https://cdn.jsdelivr.net/npm/jquery@3.7.1/dist/jquery.min.js
for i in 1 2; do
  curl -s -o /dev/null -w "%{http_code}\n" --cacert certs/squid-ca.crt -x http://127.0.0.1:13128 "$URL"
done
tail -n 4 logs/access_custom.log
```

The first `GET https://...` line ends with `TCP_MISS`, and the second with `TCP_MEM_HIT` or `TCP_HIT`. That means the HTTPS response was served from the cache.

**4. Trust the CA on every client** (next section).

To turn it off again, set `SSL_BUMP_MODE=off` in `.env` and run `docker compose up -d`. The cache in `data/` is kept.

### Trusting the CA on clients

Copy `certs/squid-ca.crt` to each client. **Never copy `squid-ca.key`.**

> With `SSL_BUMP_MODE=bump`, a client that does not trust the CA gets a certificate error on **every** HTTPS site it reaches through the proxy, except the sites in the splice list.

**Operating system trust stores** (used by most programs):

| OS | Command |
|---|---|
| Debian / Ubuntu | `sudo cp squid-ca.crt /usr/local/share/ca-certificates/squid-ca.crt && sudo update-ca-certificates` |
| RHEL / Rocky / Alma | `sudo cp squid-ca.crt /etc/pki/ca-trust/source/anchors/ && sudo update-ca-trust` |
| Windows (administrator) | `certutil -addstore -f Root squid-ca.crt`, then the CRL: see [Windows clients: the CRL](#windows-clients-the-crl) |
| macOS | `sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain squid-ca.crt` |

**Programs with their own trust store** need it separately:

| Program | How |
|---|---|
| Firefox | Settings → Privacy & Security → Certificates → View Certificates → Authorities → Import |
| Node.js | `export NODE_EXTRA_CA_CERTS=/path/to/squid-ca.crt` |
| Python `requests` | `export REQUESTS_CA_BUNDLE=/path/to/bundle.pem`. The bundle must include the CA, e.g. the system bundle after the OS step above: `/etc/ssl/certs/ca-certificates.crt` on Debian/Ubuntu. |
| pip | `export PIP_CERT=/path/to/bundle.pem` (same bundle as above) |
| Java | `keytool -importcert -cacerts -alias squid-ca -file squid-ca.crt -storepass changeit -noprompt` |
| curl (one-off) | `curl --cacert squid-ca.crt ...` |

### Windows clients: the CRL

**Why it is needed.** A CRL (certificate revocation list) is a list, signed by a CA, of the certificates that the CA has revoked. Windows programs that use Schannel, the Windows TLS library (for example `curl.exe` that comes with Windows), check whether each certificate is revoked. The per-site certificates that Squid signs carry no CRL or OCSP location, so with only the CA installed that check cannot complete, and the connection fails:

```
CRYPT_E_NO_REVOCATION_CHECK (0x80092012)
```

Installing the CA's CRL on the client lets the check complete, without turning revocation checking off. This was confirmed on Windows: the error appears without the CRL, disappears once it is installed, and returns when it is removed. The Linux curl client in the tests works through SSL-Bump without the CRL.

**Files** (all in `certs/`):

| File | Content | Goes to clients |
|---|---|---|
| `squid-ca.crl` | The CRL, DER format, signed by `squid-ca.key`. Valid until the CA expires, by default. | Windows clients |
| `index.txt` | The CRL database: revocation records of this CA, in `openssl ca` format. Usually empty. | No |
| `crlnumber` | Number of the next CRL (hexadecimal). Each CRL gets a higher number. | No |
| `ca.sha256` | SHA-256 fingerprint of the CA that the database belongs to. A run with another `squid-ca.crt` is refused. | No |

`generate-crl.sh` creates `index.txt`, `crlnumber` and `ca.sha256` on its first run, when none of them exists, and from then on uses them as they are: it never resets them, and each run only increments `crlnumber`. If `index.txt` and `crlnumber` already exist without `ca.sha256` (made by hand or by an earlier version of the script), it adds `ca.sha256` only after the existing `squid-ca.crl` verifies against `squid-ca.crt`, and continues from the existing `crlnumber`. Records in `index.txt` (for example added with `openssl ca -revoke`) are kept and listed in every new CRL. Before it replaces `squid-ca.crl`, the script checks that the new CRL verifies against `squid-ca.crt` and carries the expected number; work files (PEM CRL, OpenSSL configuration) are removed when it ends. It never changes `squid-ca.crt` or `squid-ca.key`. Squid does not read the CRL, so creating or renewing it needs no restart.

**Validity.** By default the CRL is valid until the CA expires: its `nextUpdate` is set 60 seconds before the CA's `notAfter`. A CRL does not have to match the CA's validity, but here its job is to let the Windows revocation check succeed, and every new CRL must be installed on every Windows client by hand, so a CRL that lasts as long as the CA needs no renewal. The cost: a certificate you revoke later is only known to the clients once you distribute a new CRL. Squid's per-site certificates are not recorded in `index.txt`. A shorter validity (a number of days) forces regular renewal instead.

**Creating the CRL for an existing CA.** A CA created before `generate-crl.sh` existed has only `squid-ca.crt` and `squid-ca.key`. Do not create a new CA; run:

```bash
./generate-crl.sh           # default validity: until the CA expires
# ./generate-crl.sh 730     # or choose the number of days (1-99999)
```

It prints the CRL's `nextUpdate` (its expiry) and warns if that date is later than the CA's own expiry. If `index.txt` and `crlnumber` already exist (for example made by hand), they are used as they are; see above.

**Installing on Windows** (Command Prompt as administrator, in the folder with the copied files). The CA goes in `Root` (trusted root CAs), the CRL in `CA` (intermediate CAs), both in the local computer stores:

```bat
certutil -addstore -f Root squid-ca.crt
certutil -addstore -f CA squid-ca.crl
```

**Checking and removing.** In the `certutil` commands below, `"Squid Proxy Local CA"` is the CA's Common Name, which Microsoft's `certutil` documentation accepts as the CRL match token ("CRL issuer Common Name"). Only the installing commands above were run on Windows for this README; these two were not.

| Task | Command (Windows, administrator) |
|---|---|
| Show the installed CRL, with its `NextUpdate` | `certutil -store CA "Squid Proxy Local CA"` |
| Remove the CRL | `certutil -delstore CA "Squid Proxy Local CA"` |

On the proxy host, `openssl crl -inform DER -in certs/squid-ca.crl -noout -lastupdate -nextupdate -crlnumber` shows the same dates and the CRL number.

**Renewing before it expires.** After its `nextUpdate` date a CRL is no longer current, and Windows cannot use it for the revocation check; expect the same error to return (the behavior after expiry was not tested). With the default validity this date is the CA's own expiry, when the CA must be replaced anyway ([Replacing the CA](#replacing-the-ca)). Renew the CRL when you chose a number of days, or when `index.txt` gained a revocation record that clients should learn about. Before `nextUpdate`:

1. On the proxy host: `./generate-crl.sh` (optionally with the number of days). The CA stays the same.
2. Copy the new `certs/squid-ca.crl` to each Windows client.
3. On each client, remove the old CRL, install the new one, and check that only the new one is listed:

   ```bat
   certutil -delstore CA "Squid Proxy Local CA"
   certutil -addstore -f CA squid-ca.crl
   certutil -store CA "Squid Proxy Local CA"
   ```

The CA certificate in `Root` does not change and needs no action.

### Choosing what gets decrypted

Squid makes the decision for each HTTPS connection based on the site name (SNI). Rules are checked **from top to bottom**, and the first match wins:

| Order | Rule | Source |
|---|---|---|
| 1 | Site is in `ssl-splice-domains.list` → **splice** (never decrypt) | file |
| 2 | Site is in `ssl-bump-domains.list` → **bump** (decrypt, cacheable) | file |
| 3 | Any other site → `splice` if `SSL_BUMP_MODE=splice`, `bump` if `SSL_BUMP_MODE=bump` | `.env` |

| `SSL_BUMP_MODE` | Effect | Suits |
|---|---|---|
| `splice` | Decrypt **only** the bump list | Caching a few known sites (package mirrors, registries) with minimal side effects |
| `bump` | Decrypt everything **except** the splice list | Caching as much as possible |

Put sites that must not be decrypted (banking, apps using certificate pinning) in `ssl-splice-domains.list`.

**List format:** one entry per line. A leading dot matches the domain and all of its subdomains. Lines starting with `#` are comments.

```
.archive.ubuntu.com      # archive.ubuntu.com and *.archive.ubuntu.com
pypi.org                 # exactly pypi.org
```

**Applying changes:**

| What changed | Apply with |
|---|---|
| `ssl-bump-domains.list` / `ssl-splice-domains.list` | `docker exec Squad-Proxy squid-openssl -k reconfigure` |
| `SSL_BUMP_MODE` in `.env` | `docker compose up -d` (recreates the container) |

> An empty list is valid. Squid then logs `WARNING: empty ACL ...` at startup, which is harmless.

### Replacing the CA

For example, after a key leak or expiry:

```bash
rm certs/squid-ca.crt certs/squid-ca.key
# The CRL files belong to the old CA: keep them as a record, out of the way.
OLD=certs/old-$(date +%Y%m%d)
mkdir "$OLD" && mv certs/squid-ca.crl certs/index.txt certs/crlnumber certs/ca.sha256 "$OLD"/
./generate-ca.sh
docker compose restart
```

`generate-ca.sh` refuses to run while `squid-ca.crl`, `index.txt`, `crlnumber` or `ca.sha256` of the old CA are still in `certs/`, so that the new CA starts its own CRL database.

Then install the new `squid-ca.crt` on every client and remove the old CA from them. On Windows, also replace the CRL (remove the old one, add the new `squid-ca.crl`; see [Windows clients: the CRL](#windows-clients-the-crl)). The per-site certificate DB is rebuilt on every start, so no stale certificates remain.

## Operations

| Task | Command |
|---|---|
| Start / update after a compose change | `docker compose up -d` (add `-f docker-compose.intercept.yaml` for transparent mode) |
| Start with the SquidStats panel | See [Monitoring](#monitoring-squidstats-optional) |
| Stop | `docker compose down` |
| Reload `squid.conf`, `modes/*.conf` or the domain lists | `docker exec Squad-Proxy squid-openssl -k reconfigure` |
| Same, with checks first | `./reload-squid-conf.sh check` (syntax only) or `./reload-squid-conf.sh apply` (check, then reload). Both first confirm the container sees the current `./squid.conf`; `apply` reloads only if the check passes and then confirms Squid is still running. |
| Restart (also re-runs `entrypoint.sh`) | `docker compose restart` |
| Container output | `docker logs Squad-Proxy` |
| Access / cache logs | `logs/access.log`, `logs/access_custom.log`, `logs/cache.log` |
| Build the image | `./build-squid-docker-image.sh` (it asks before pushing to Docker Hub) |
| Rotate the logs now | `docker exec Squad-Proxy logrotate -f -s /var/log/squid/.logrotate.status /etc/squid/logrotate.conf` |

**Start scripts:** each runs `docker compose ... up -d --remove-orphans` with the files of one setup, from any directory. `--remove-orphans` removes a SquidStats container left from another setup.

| Script | Squid mode | SquidStats panel | Compose files |
|---|---|---|---|
| `./run-squid.sh` | Explicit (bridge network) | No | `docker-compose.yaml` |
| `./run-squid-and-squidstats.sh` | Explicit (bridge network) | Yes, `127.0.0.1:5000` | + `docker-compose.squidstats.yaml` |
| `./run-squid-intercept.sh` | Transparent (host network) | No | + `docker-compose.intercept.yaml` |
| `./run-squid-intercept-and-squidstats.sh` | Transparent (host network) | Yes, host's `127.0.0.1:5000` (`SQUIDSTATS_LISTEN_HOST` overrides) | + both |

The scripts do not apply iptables rules (transparent mode, see [Transparent Mode](#transparent-mode-intercept)) or create `.env` and `squidstats.env` (panel, see [Monitoring](#monitoring-squidstats-optional)).

**Log rotation:** logrotate in the container rotates the logs in `logs/` (`*.log`: `access.log`, `access_custom.log`, `cache.log`) once a day. cron runs it at `LOG_ROTATE_AT` in `.env` (default `00:00`, in the container's time zone, `TIMEZONE`). The current file becomes `.0`, older files move up one number, and `LOG_ROTATE_KEEP` (default 14) old files are kept (`.0`–`.13`); the oldest is deleted. Old files are not compressed. After renaming, logrotate runs `squid-openssl -k rotate`, which makes Squid reopen its logs; this needs `logfile_rotate 0` in `squid.conf` (otherwise Squid would rename the files a second time, and the container exits with an error).

logrotate rotates at most once per calendar day and records the last rotation in `logs/.logrotate.status`, so the date survives a recreated container. It also runs at each container start: if the container was down at `LOG_ROTATE_AT`, the missed rotation happens at the next start. On the first start without the state file it only records the date, so the first rotation is on the next day. Because the check is per calendar day, a rotation at start or by hand (`logrotate -f`, see the table above) also counts for that day, and the scheduled one is then skipped until the next day.

`LOG_ROTATE_AT=off` turns the schedule off (no cron, no rotation at start), for example when the host's logrotate renames the files and runs `squid-openssl -k rotate` instead. Apply a change with `docker compose up -d`. Each rotation prints `Rotated logs` in `docker logs`; logrotate's errors appear there as well.

**Access logs:** `squid.conf` has two `access_log` lines, so every request is written to both files:

| File | Format | Fields |
|---|---|---|
| `access.log` | Squid's standard native format (built-in `logformat squid`), for tools that expect it | `time elapsed-ms client <cache result>/<HTTP status> bytes method URL user <how it was fetched>/<peer> content-type` |
| `access_custom.log` | `custom_logformat` in `squid.conf` | `local-time client - user [method URL HTTP/version] status bytes "Referer" "User-Agent" <cache result>:<how it was fetched>` |

To keep only one of them, remove the other `access_log` line and run `docker exec Squad-Proxy squid-openssl -k reconfigure`.

**Reading the cache result:** in `access.log` it is the fourth field (before `/`), in `access_custom.log` the last field (before `:`).

| Value | Meaning |
|---|---|
| `TCP_MISS` | Fetched from the origin. Stored in the cache if cacheable. |
| `TCP_HIT` / `TCP_MEM_HIT` | Served from the disk / memory cache |
| `TCP_REFRESH_*` | Cached copy revalidated with the origin |
| `TCP_TUNNEL` | HTTPS passed through without decryption (basic mode, or a spliced site) |
| `TCP_DENIED` | Blocked by an access rule |
| `ORIGINAL_DST` | Transparent mode: forwarded to the original destination address |

With SSL-Bump, a decrypted HTTPS connection shows a `CONNECT` line followed by `GET https://...` lines.

## Monitoring (SquidStats, optional)

[SquidStats](https://github.com/kaelthasmanu/SquidStats) is a third-party web panel (MIT license) that shows per-user traffic, active connections and cache statistics from Squid's `access.log` and cache manager. `docker-compose.squidstats.yaml` runs it next to Squid. Squid alone (`docker compose up -d`) works as before.

### Starting the panel

**1. Create the settings files (once)**

```bash
cp .env.template .env                       # SQUIDSTATS_VERSION: the SquidStats release
cp squidstats.env.example squidstats.env    # the panel's password and keys
python3 -c 'import secrets; print(secrets.token_hex(32))'   # run twice: one value per key below
```

Edit `squidstats.env`:

| Key | Value |
|---|---|
| `FIRST_PASSWORD` | Password of the panel's `admin` user |
| `SECRET_KEY` | One output of the command above |
| `JWT_SECRET_KEY` | The other output |

Both files are ignored by git. Without `.env`, the start stops with `set SQUIDSTATS_VERSION in .env (cp .env.template .env)`.

**2. Start Squid and the panel**

```bash
docker compose -f docker-compose.yaml -f docker-compose.squidstats.yaml up -d
```

- The first start builds the SquidStats image of the release in `SQUIDSTATS_VERSION` (about 2 minutes); later starts reuse it.
- **Another release:** change `SQUIDSTATS_VERSION` in `.env` and start again. That one value names both the release that is built and the image tag (`squidstats:<version>`), so the new release is built automatically.
- The Squid container is recreated as well, so the proxy is down for a few seconds.

**3. Open the panel**

- On the Docker host: `http://127.0.0.1:5000` (`SQUIDSTATS_PUBLISH_HOST` and `SQUIDSTATS_PORT` in `.env`). The dashboard needs no login.
- **Admin** pages: user `admin`, password `FIRST_PASSWORD`.
- `FIRST_PASSWORD` is used only once, when the `admin` user is created at the first start. Changing it later has no effect; change the password in the panel instead. To start over with the current value, stop the panel, delete `squidstats-data/` (this also deletes the collected statistics) and start again.

### Commands

Give **both files** to every `docker compose` command while the panel runs. Without the second file, Compose recreates Squid without the panel's port.

| Task | Command |
|---|---|
| Start, or apply a change | `./run-squid-and-squidstats.sh`, or `docker compose -f docker-compose.yaml -f docker-compose.squidstats.yaml up -d` |
| Stop Squid and the panel | `docker compose -f docker-compose.yaml -f docker-compose.squidstats.yaml down` |
| Restart the panel only | `docker restart Squad-Proxy-Stats` |
| Panel output | `docker logs Squad-Proxy-Stats` |
| Back to Squid only | `./run-squid.sh` |

To type only `docker compose ...`, enable this line in `.env`:

```
COMPOSE_FILE=docker-compose.yaml:docker-compose.squidstats.yaml
```

### What to expect in the panel

| You see | Why |
|---|---|
| **Squid Server: N/A** | `squid.conf` hides Squid's version (`httpd_suppress_version_string on`, `reply_header_access Server deny all`), and the panel reads the version from those headers. Statistics are not affected. |
| **Squid** and **Web** buttons | Update Squid / SquidStats. They do nothing here: the SquidStats image has no `squid` program and no `.git` directory. The running Squid is not affected. |
| Squid configuration pages (ACLs, quotas, delay pools, blocking users, reload) | Do not work: `squid.conf` and the logs are mounted read-only, so the panel only monitors. Change `squid.conf` yourself and run `docker exec Squad-Proxy squid-openssl -k reconfigure`. |
| PDF reports | Work: the build adds the libraries that the release image lacks. |

### How it connects

SquidStats shares the Squid container's network, so it reaches the cache manager as `127.0.0.1:<SQUID_PORT>` (default 13128), which `squid.conf` already allows (`http_access allow localhost manager`). The cache manager stays closed to everyone else. The panel reads `logs/access.log` (standard format) and keeps its database in `squidstats-data/`.

The panel's port is published on `127.0.0.1` only, by default. Before opening it to other machines (`SQUIDSTATS_PUBLISH_HOST=0.0.0.0`, or one host address, in `.env`), set a strong password; the panel is a third-party application whose access control this repository does not test.

**Transparent mode:** the panel shares Squid's network there too, which is then the host's network. Port publishing does not apply there, so set where the panel listens with `SQUIDSTATS_LISTEN_HOST` (default `0.0.0.0`, all of the host's interfaces), and give the intercept override last:

```bash
SQUIDSTATS_LISTEN_HOST=127.0.0.1 docker compose -f docker-compose.yaml \
  -f docker-compose.squidstats.yaml -f docker-compose.intercept.yaml up -d
```

The tests cover the listen address and this file combination, but not a real host-network start (it would use the host's ports).

## Tests

Integration tests in `tests/` start the real `docker-compose.yaml` service in each mode and send real client requests from containers.

**Requirements:** Docker with Compose v2, [uv](https://docs.astral.sh/uv/), `bash`, `openssl`, and Internet access. The tests request `cdn.jsdelivr.net`, `deb.debian.org`, `example.com` and `expired.badssl.com`.

```bash
uv sync                          # once: creates .venv with pytest
uv run pytest                    # all tests (about 6 minutes; the first run also pulls about 1.5 GB of images and builds the SquidStats image, about 2 minutes)
uv run pytest -m "not clients and not squidstats"   # skip the client-image and SquidStats checks (no extra image pulls or builds; about 4-5 minutes)
uv run pytest tests/test_off.py  # one file
```

**Isolation:** the tests use their own Compose project, `test-squid-proxy-docker`, and its own networks (names starting with `test-squid-proxy-docker-`), temporary cache, logs, CA and domain lists, and publish no host ports. A run first removes what an interrupted run left under these names, so do not run two test sessions at the same time. The tests use `squid.conf.template` and `.env.template`, not your local `squid.conf` and `.env`. It does not touch a running `Squad-Proxy`, the repository's `certs/`, `data/` and `logs/`, or the host's iptables. Containers and networks are removed afterwards.

| File | What it checks |
|---|---|
| `test_config.py` | Script syntax. Validity of `docker-compose.yaml`, the intercept override (host network, no ports), the SquidStats overlay (shared network, panel port on 127.0.0.1 only by default, no `EXPOSE`; `SQUIDSTATS_PORT`, `SQUIDSTATS_PUBLISH_HOST` and `SQUIDSTATS_DATA_DIR` are used; with the intercept override: no published ports and the chosen listen address) and the test override. Without `.env` the settings take their defaults, equal to `.env.template`, and values in an env file reach the Squid service, including `SQUID_PORT` (published as the same number, and the panel's port) and the cache and log directories (also the panel's log mount); a name instead of a path stops with `refers to undefined volume`. One `SQUIDSTATS_VERSION` names both the built release and the image tag, and the overlay stops without it. The local files (`.env`, `squidstats.env`, `squidstats-data/`) and the CA and CRL files in `certs/` are ignored by git. |
| `test_ca.py` | `generate-ca.sh`: CA extensions, key mode `600`, validity of at least 10 years, refuses to overwrite. |
| `test_crl.py` | `generate-crl.sh`, also as run by `generate-ca.sh`: exactly the six files in `certs/`; a DER CRL that verifies against the CA, names its key and has number 1 and, by default, a `nextUpdate` just before the CA's expiry (a longer number of days warns); `ca.sha256` holds the CA's fingerprint; file modes. Renewal keeps the CA and the revocation records (a test revocation stays listed), increments the CRL number and leaves no work files. An existing CA without CRL files gets them. An existing database without `ca.sha256` is continued once its CRL verifies against the CA. Refused, with nothing changed: a partial database, a database of another CA, a database without `ca.sha256` and without a CRL of this CA, invalid days, a missing CA, a CA without `cRLSign`, a CA key that does not match; `generate-ca.sh` refuses while CRL files of a previous CA remain. |
| `test_errors.py` | An invalid `SSL_BUMP_MODE`, `LOG_ROTATE_AT` or `LOG_ROTATE_KEEP`, an invalid port (out of range, not a number) in any of the three port settings, two equal ports, and `bump` without a CA, all exit with a clear message. |
| `test_off.py` | Starts without a CA. HTTP is cached. HTTPS is tunneled with the real certificate. A request is logged in both `access.log` (standard format) and `access_custom.log` (custom format). `reconfigure` works. The cache manager (`mgr:info`) answers from localhost only. |
| `test_bump.py` | A client without the CA is rejected. HTTPS is decrypted and cached. An invalid origin certificate gives 503. The splice list wins. |
| `test_splice.py` | Only the bump list is decrypted. |
| `test_ports.py` | Port 8443 is denied by default and allowed once the `squid.conf.template` sample is uncommented. Another `SQUID_PORT` moves the explicit proxy port in `off` and `bump` modes, and 13128 is then closed. |
| `test_intercept.py` | `iptables-intercept.example.sh` in `off` and `bump` modes: gateway clients and local traffic are intercepted and cached, direct access to the intercept ports is blocked, and `BYPASS_DST` destinations (127.0.0.1 by default) are not intercepted. |
| `test_intercept_ports.py` | Non-default ports from `.env`: Squid listens on them, `iptables-intercept.example.sh` reads them from a `.env` (defaults without one; the environment takes precedence) and redirects to them, and a gateway client is intercepted. Invalid or equal ports stop the script before any rule is added. |
| `test_policy_route.py` | `iptables-policy-route.example.sh`: a client with no proxy settings behind a gateway container reaches a separate Squid container, with Squid on the client LAN (`off`, `bump`) and on its own network (`off`). Squid sees the client's own address, logs `ORIGINAL_DST` and caches. Also the rule order, the `BYPASS_DST` default and `none`, that a re-run replaces the rules, `status` (including a missing `ip_forward`) and `remove`, and that invalid values stop the script before any rule is added. |
| `test_logrotate.py` | logrotate renames the logs and Squid, running in the foreground, reopens them; a missed day is rotated at start, and only once; the daily rotation runs at the `LOG_ROTATE_AT` time (the test waits for it, up to about 2 minutes); `LOG_ROTATE_KEEP` old files are kept; `off` starts no cron; with the schedule on, a `squid.conf` without `logfile_rotate 0` exits with an error. |
| `test_restart.py` | After Squid is killed without a clean shutdown (as on a Windows reboot or a Docker Desktop restart), the same container starts again and serves requests: the leftover PID file does not stop it. |
| `test_clients.py` (marker `clients`) | The README client steps in real images: Ubuntu (`update-ca-certificates`, apt proxy), Rocky 9 (`update-ca-trust`, dnf proxy), Node.js (`NODE_EXTRA_CA_CERTS`), Python (`PIP_CERT`, `REQUESTS_CA_BUNDLE`) and Java (`keytool`). Pulls about 1.5 GB of images. |
| `test_squidstats.py` (marker `squidstats`) | The SquidStats overlay with the real Squid service: the panel answers, reads the cache manager without being denied and logs no errors, PDF reports can be rendered, `SQUIDSTATS_LISTEN_HOST=127.0.0.1` keeps the panel to the shared network namespace, another `SQUIDSTATS_PORT` moves the panel, and the cache manager stays closed to other clients. The first run builds the image from GitHub (about 2 minutes). |
| `test_changelog.py` | `scripts/generate_changelog.py` against a faked Git history (no Docker needed). |
| `test_release.py` | `scripts/check_release.py`: accepted tag forms, and the name (from `pyproject.toml`) and version checks of a wheel and source distribution (no Docker needed). |
| `test_publish_release.py` | `scripts/publish_release.py` with faked `git` and `gh` commands: release notes, previous-release baseline, assets, and the checks that stop publication (no Docker needed). |

Not covered: Windows, macOS and Firefox, which cannot run in containers, and starting with `network_mode: host` on a real host. The policy-routing tests use containers on Docker networks, not separate machines or VMs.

## Releases and CHANGELOG

`CHANGELOG.md` is not kept in Git. When a tag is pushed to GitHub, the workflow `.github/workflows/release.yml` generates it for that tag with `scripts/generate_changelog.py` and attaches it to the tag's GitHub Release, created by `scripts/publish_release.py`. The Docker image is still built and pushed by hand with `build-squid-docker-image.sh`.

- **Releases** are tags such as `1.1.0`. `scripts/check_release.py` also accepts `v1.1.0` and pre-releases `1.1.0a1`, `1.1.0b1` and `1.1.0rc1`; a pre-release is published as a GitHub pre-release. For any other tag, the workflow fails without creating a release.
- `CHANGELOG.md` holds one section per release tag up to and including the pushed tag, newest first. Each lists its non-merge commits, newest first. Commits that change only `CHANGELOG.md` are left out. Dates are tag dates in UTC. Links point to the GitHub repository of the `origin` remote.
- The release notes list the full commit messages since the last published GitHub Release (the whole history for the first one). An existing release is left unchanged.

**Releasing a new version** (example: `1.1.0`):

```bash
git tag -a 1.1.0 -m 1.1.0 && git push origin 1.1.0
```

**Generating `CHANGELOG.md` locally** for an existing tag: `uv run python scripts/generate_changelog.py 1.1.0`. Without a tag the script only prints its help and writes nothing. Do not commit the file: `.gitignore` excludes it.

## Troubleshooting

| Symptom | Cause / Fix |
|---|---|
| Container exits: `ERROR: SSL_BUMP_MODE must be 'off', 'splice' or 'bump'` | Fix the value in `.env`. |
| Container exits: `ERROR: LOG_ROTATE_AT must be HH:MM (00:00-23:59) or 'off'` | Use two-digit hours, for example `03:00`, not `3:00`. |
| Container exits: `ERROR: LOG_ROTATE_AT needs 'logfile_rotate 0' in squid.conf` | Your `squid.conf` was copied from an older template. Set `logfile_rotate 0` in it (see `squid.conf.template`) and run `docker compose up -d`. |
| Container exits: `ERROR: SQUID_PORT must be a port number 1-65535` (or `SQUID_INTERCEPT_HTTP_PORT`, `SQUID_INTERCEPT_HTTPS_PORT`) | Fix that value in `.env`: a number without leading zeros. |
| Container exits: `ERROR: SQUID_PORT, SQUID_INTERCEPT_HTTP_PORT and SQUID_INTERCEPT_HTTPS_PORT must be different` | Give the three ports different numbers in `.env`. |
| Container exits: `ERROR: /etc/squid/certs/squid-ca.crt not found` | `splice`/`bump` need the CA. Run `./generate-ca.sh`, or set `SSL_BUMP_MODE=off`. |
| Windows `curl.exe` (or another Schannel program): `CRYPT_E_NO_REVOCATION_CHECK (0x80092012)` although `squid-ca.crt` is in `Root` | The CRL is not installed (confirmed cause), or it has expired (not tested). Install the current `certs/squid-ca.crl` with `certutil -addstore -f CA squid-ca.crl`; renew it first with `./generate-crl.sh` if its `nextUpdate` has passed. See [Windows clients: the CRL](#windows-clients-the-crl). Do not turn off the check (`curl --ssl-no-revoke`). |
| `generate-crl.sh`: `ERROR: ./certs/index.txt or ./certs/crlnumber is missing` | The CRL database is incomplete. Restore the missing file from a backup. A new `crlnumber` would reuse CRL numbers, and a new `index.txt` would lose revocation records. |
| `generate-crl.sh`: `ERROR: the CRL database in ./certs belongs to another CA` | `ca.sha256` names another CA than `squid-ca.crt`: the CA was replaced without moving the old CRL files away, or the wrong CA file is in `certs/`. Nothing was changed. See [Replacing the CA](#replacing-the-ca). |
| `generate-crl.sh`: `ERROR: ... exist without ./certs/ca.sha256, and no ./certs/squid-ca.crl signed by ./certs/squid-ca.crt ...` | `index.txt` and `crlnumber` exist, but nothing shows which CA they belong to. Put back the `squid-ca.crl` made with them, then run the script again. |
| `generate-ca.sh`: `ERROR: ... already exists (from a previous CA)` | CRL files of the old CA are still in `certs/`. Move them away as shown in [Replacing the CA](#replacing-the-ca). |
| Client error: `self signed certificate in certificate chain` / `unable to get local issuer certificate` | SSL-Bump is on and that client or tool does not trust the CA. See [Trusting the CA on clients](#trusting-the-ca-on-clients). |
| An app fails through the proxy even though the CA is trusted | The app probably pins certificates. Add its domains to `ssl-splice-domains.list`, then reconfigure. |
| `403` and `TCP_DENIED` in the log | Either the port is not allowed ([Non-Standard Ports](#sites-on-non-standard-ports)), or the client IP is not in a private range (the `localnet` ACL in `squid.conf`). |
| `503` for one HTTPS site (SSL-Bump) | The origin's certificate is invalid (expired, wrong name, untrusted). Squid refuses it on purpose. |
| HTTPS is never cached | Expected in `off` mode, and for spliced sites (`TCP_TUNNEL`). Use SSL-Bump to cache HTTPS. |
| Always `TCP_MISS` | The response is not cacheable (`Cache-Control: no-store/private`), or it is a URL with `?` that has no explicit expiry headers (`squid.conf` gives such URLs no default freshness). |
| Transparent mode: nothing reaches Squid | Check that `NetworkMode` is `host`, and check the rules with `sudo iptables -t nat -S`. |
| `Bind for 0.0.0.0:13128 failed` / address in use | Another process uses the port (13128, or the port you set); choose another port in `.env`, or stop that process. Find it with `ss -ltnp \| grep 1312`. |

## Security Notes

- Only private-network and localhost clients may use the proxy (the `localnet` ACL). Do not expose the proxy port (`SQUID_PORT`, default 13128) to the Internet.
- `access.log` and `access_custom.log` record the URLs that clients request. Restrict access to the host and to `logs/`.
- **With SSL-Bump:**
  - **Protect `certs/squid-ca.key`.** Anyone who holds it can impersonate any HTTPS site to every client that trusts your CA. It is created with mode `600` and is ignored by git. Never copy it to clients. `generate-crl.sh` reads it to sign the CRL. The CRL (`squid-ca.crl`) is public; `index.txt`, `crlnumber` and `ca.sha256` stay on the proxy host (mode `600`), backed up together with the key.
  - **Decrypted traffic is plaintext inside the proxy.** That includes passwords and cookies, and the full HTTPS URLs, including query strings, appear in `access.log` and `access_custom.log`.
  - Keep sensitive sites (banking, health, personal mail) in `ssl-splice-domains.list`, or use `SSL_BUMP_MODE=splice` if only specific sites need caching.
  - Origin certificates are verified. Do not add `sslproxy_cert_error allow all` or similar settings that disable verification.

## Limitations

- In `off` mode, HTTPS is never cached. Only SSL-Bump can cache HTTPS.
- Only cacheable responses are cached. Personalized or authenticated content is usually not cacheable.
- SSL-Bump requires every client to trust the CA. Apps that use certificate pinning cannot be decrypted and must be spliced.
- Transparent mode handles TCP only. HTTP/3 (QUIC, UDP 443) is not redirected and bypasses the proxy.
- Transparent mode needs host networking on a Linux host, and iptables rules that you manage yourself.
- With Squid on another host, the Squid host must be in the same subnet as the gateway. There is no tunnel (GRE) example.
- The image's built-in `CMD` (from `Dockerfile`) does not run `entrypoint.sh`, so it does not select a mode. Start the proxy through `docker compose`.
