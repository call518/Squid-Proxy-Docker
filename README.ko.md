# Squid 캐시 프록시 (Docker)

[English](README.md)

Squid 7(`squid-openssl`) 기반의 자체 호스팅 캐시 프록시이며, Docker Compose로 실행합니다.

- **기본 사용**은 바로 시작할 수 있습니다. HTTP는 캐시하고, HTTPS는 그대로 통과시킵니다. 관리할 인증서가 없습니다.
- **고급 사용(선택)**: Squid의 **SSL-Bump**로 HTTPS를 복호화해서 HTTPS도 캐시할 수 있습니다. 이 경우 클라이언트가 신뢰하는 로컬 CA가 필요합니다.

## 목차

- [특징](#특징)
- [모드 한눈에 보기](#모드-한눈에-보기)
- [요구 사항](#요구-사항)
- [저장소 파일](#저장소-파일)
- [설정 (`.env`)](#설정-env)
- [빠른 시작 (기본 모드)](#빠른-시작-기본-모드)
- [클라이언트 프록시 설정](#클라이언트-프록시-설정)
- [투명 방식 (Intercept)](#투명-방식-intercept)
- [포트](#포트)
- [비표준 포트를 쓰는 사이트](#비표준-포트를-쓰는-사이트)
- [고급: HTTPS 캐시 (SSL-Bump)](#고급-https-캐시-ssl-bump)
- [운영](#운영)
- [모니터링 (SquidStats, 선택)](#모니터링-squidstats-선택)
- [테스트](#테스트)
- [릴리스와 CHANGELOG](#릴리스와-changelog)
- [문제 해결](#문제-해결)
- [보안 주의 사항](#보안-주의-사항)
- [제약 사항](#제약-사항)

## 특징

- **캐시 프록시**: 메모리 캐시 2 GB, 디스크 캐시 10 GB, 객체당 최대 512 MB.
- **바로 실행 가능**: 기본 모드는 CA도, 클라이언트 쪽 인증서 설정도 필요 없습니다.
- **선택 기능: HTTPS 캐시 (SSL-Bump)**
  - 설정 하나(`SSL_BUMP_MODE`)로 켭니다.
  - 도메인 목록으로 복호화할 사이트를 정합니다.
  - 원 서버 인증서 검증은 유지됩니다. 인증서가 잘못된 HTTPS 사이트는 거부합니다(HTTP 503).
- **두 가지 클라이언트 방식**. 같은 설정과 같은 포트 번호를 사용합니다.
  - **명시적 프록시**: 클라이언트에 `host:13128`을 프록시로 지정합니다.
  - **투명(intercept)**: iptables가 TCP 80/443을 Squid로 돌리므로 클라이언트에 프록시 설정이 필요 없습니다.
- **사설망에서만 접근 허용**: RFC 1918, CGNAT, 링크 로컬, localhost.

## 모드 한눈에 보기

HTTPS 처리 방식은 `.env`의 `SSL_BUMP_MODE`로 정합니다([설정](#설정-env) 참고).

| `SSL_BUMP_MODE` | HTTP | HTTPS | CA 필요 | 대상 |
|---|---|---|---|---|
| **`off`** (기본값) | 캐시 | 통과 (복호화·캐시 안 함) | 아니요 | 모든 사용자. 여기서 시작하세요. |
| `splice` | 캐시 | `ssl-bump-domains.list`의 사이트만 복호화·캐시 | 예 | 고급: 정해진 몇몇 HTTPS 사이트만 캐시 |
| `bump` | 캐시 | `ssl-splice-domains.list`를 뺀 모든 사이트 복호화·캐시 | 예 | 고급: HTTPS를 최대한 캐시 |

클라이언트 방식(명시적/투명)은 `SSL_BUMP_MODE`와 독립적입니다. 어떤 조합이든 동작합니다.

## 요구 사항

| 위치 | 내용 |
|---|---|
| 프록시 호스트 | Docker Engine과 Docker Compose v2. Docker 29.10.1, Compose 5.8.1에서 테스트했습니다. 투명 방식 override 파일이 `!reset` 병합 태그를 씁니다. 이전 버전에는 이 태그와 관련된 병합 버그가 있으므로 Compose 2.24.4 이상을 권장합니다. |
| 프록시 호스트 (투명 방식만) | Linux 호스트, root 권한, `iptables`. 다른 장비의 트래픽까지 가로채려면 이 호스트가 그 장비들의 게이트웨이여야 하고, IP 포워딩이 켜져 있어야 합니다. |
| 프록시 호스트 (SSL-Bump만) | `bash`, `openssl` (`generate-ca.sh`, `generate-crl.sh` 실행용). 두 스크립트 모두 OpenSSL 1.1.1k로, `generate-crl.sh`는 OpenSSL 3.5.5로도 테스트했습니다. |
| 각 클라이언트 (SSL-Bump만) | `certs/squid-ca.crt` 신뢰 등록. Windows 클라이언트는 `certs/squid-ca.crl`도 필요합니다. [Windows 클라이언트: CRL](#windows-클라이언트-crl) 참고 |

## 저장소 파일

| 파일 | 용도 |
|---|---|
| `docker-compose.yaml` | 기본 서비스 정의입니다. 명시적 프록시 방식이며 포트는 `SQUID_PORT:SQUID_PORT`(기본 `13128:13128`)입니다. 주요 값(`SSL_BUMP_MODE` 등)은 기본값을 두고 `.env`에서 읽습니다. [설정](#설정-env) 참고 |
| `docker-compose.intercept.yaml` | 투명 방식을 켜는 override 파일입니다. 컨테이너를 host 네트워크로 전환합니다. |
| `docker-compose.squidstats.yaml`, `squidstats.env.example` | 선택 사항인 SquidStats 모니터링 패널과 그 설정 템플릿입니다. [모니터링](#모니터링-squidstats-선택) 참고 |
| `run-squid.sh`, `run-squid-and-squidstats.sh`, `run-squid-intercept.sh`, `run-squid-intercept-and-squidstats.sh` | 구성별 시작 스크립트입니다. [운영](#운영) 참고 |
| `reload-squid-conf.sh` | 실행 중인 컨테이너에서 설정을 검사하거나(`check`), 검사한 뒤 재시작 없이 다시 읽게 합니다(`apply`). [운영](#운영) 참고 |
| `squidstats.env`, `squidstats-data/` | SquidStats: 내 설정(비밀번호, 키 포함)과 DB(`SQUIDSTATS_DATA_DIR` 기본값)입니다. git에서 제외됩니다. |
| `.env.template` | `.env`의 템플릿입니다. Docker Compose가 읽는 설정(`SSL_BUMP_MODE`, `SQUIDSTATS_VERSION` 등)이 들어 있습니다. |
| `.env` | 템플릿에서 복사한 내 Compose 설정입니다. git에서 제외됩니다. SquidStats 패널에 필요하며, Squid만 쓸 때는 없어도 기본값으로 동작합니다. |
| `squid.conf.template` | `squid.conf`의 템플릿입니다. 한 번 복사해서 씁니다. [빠른 시작](#빠른-시작-기본-모드) 참고 |
| `squid.conf` | 템플릿에서 복사한 실제 Squid 설정(ACL, 캐시, 로그)입니다. 모드별 파일을 include합니다. git에서 제외되므로 로컬 수정이 커밋되지 않습니다. |
| `modes/off.conf` | `SSL_BUMP_MODE=off`용 포트와 규칙 |
| `modes/ssl-bump.conf` | `SSL_BUMP_MODE=splice`/`bump`용 포트와 SSL-Bump 규칙 |
| `entrypoint.sh` | 컨테이너 시작 스크립트입니다. `SSL_BUMP_MODE` 값을 확인하고, 모드 파일을 고르고, 인증서를 준비한 뒤 Squid를 실행합니다. |
| `iptables-intercept.example.sh` | 투명 방식용 NAT 규칙 예시입니다. **자동으로 적용되지 않습니다.** |
| `iptables-policy-route.example.sh` | 클라이언트의 HTTP/HTTPS를 다른 호스트의 Squid로 라우팅하는 NAT 게이트웨이용 규칙 예시입니다. **자동으로 적용되지 않습니다.** [Squid를 다른 호스트에 둘 때](#squid를-다른-호스트에-둘-때-정책-라우팅) 참고 |
| `generate-ca.sh` | SSL-Bump: `certs/`에 로컬 CA를 만들고, 이어서 `generate-crl.sh`로 CRL을 만듭니다. 기존 CA는 덮어쓰지 않으며, 이전 CA의 CRL 파일이 남아 있으면 새로 시작하지 않습니다. |
| `generate-crl.sh` | SSL-Bump: 기존 CA를 바꾸지 않고 CA의 CRL(`certs/squid-ca.crl`)을 만들거나 갱신합니다. [Windows 클라이언트: CRL](#windows-클라이언트-crl) 참고 |
| `ssl-bump-domains.list` | SSL-Bump: **항상 복호화**할 사이트 |
| `ssl-splice-domains.list` | SSL-Bump: **절대 복호화하지 않을** 사이트. bump 목록보다 우선합니다. |
| `certs/` | SSL-Bump: CA 인증서와 키(`squid-ca.crt`, `squid-ca.key`), CRL(`squid-ca.crl`)과 그 데이터베이스(`index.txt`, `crlnumber`, `ca.sha256`). git에서 제외되고, 이미지 빌드 컨텍스트에도 들어가지 않습니다. |
| `data/` | 디스크 캐시(`SQUID_DATA_DIR` 기본값) (git 제외) |
| `logs/` | 로그(`SQUID_LOGS_DIR` 기본값): `access.log`(표준 형식), `access_custom.log`(사용자 정의 형식), `cache.log`와 회전된 `.0`–`.13` 파일(`LOG_ROTATE_KEEP`), logrotate 상태 파일 `.logrotate.status` (git 제외) |
| `Dockerfile`, `build-squid-docker-image.sh` | `call518/squid-openssl` 이미지를 빌드합니다(Ubuntu 26.04 + `squid-openssl`). |
| `.dockerignore` | 이미지 빌드에 `Dockerfile`만 보내므로 `certs/`, `.env` 등 로컬 파일은 빌더에 전달되지 않습니다. 이미지는 빌드 컨텍스트에서 파일을 복사하지 않습니다. |
| `tests/`, `pyproject.toml`, `uv.lock` | 통합 테스트(pytest, uv로 관리). [테스트](#테스트) 참고 |
| `.github/workflows/release.yml`, `scripts/generate_changelog.py`, `scripts/publish_release.py`, `scripts/check_release.py` | push한 태그마다 GitHub Release를 만들고, Git 태그로 생성한 `CHANGELOG.md`를 첨부. [릴리스와 CHANGELOG](#릴리스와-changelog) 참고 |
| `domains.list`, `ips.list` | 현재 설정에서는 쓰이지 않습니다. `squid.conf`에서 해당 ACL이 주석 처리되어 있습니다. |

## 설정 (`.env`)

`docker-compose.yaml`의 주요 값은 저장소 디렉터리의 `.env`에서 읽습니다. 값마다 `docker-compose.yaml`에 기본값이 있고 `.env.template`의 값과 같으므로, Squid만 쓸 때는 `.env`가 없어도 됩니다. 값을 바꾸려면:

```bash
cp .env.template .env      # 최초 1회. 이후 .env를 고칩니다
docker compose up -d       # 또는 run-*.sh 스크립트. 컨테이너를 재생성합니다
```

| 설정 | 기본값 | 효과 |
|---|---|---|
| `SQUID_IMAGE` | `call518/squid-openssl:7.7` | Squid 이미지 |
| `TIMEZONE` | `Asia/Seoul` | Squid와 SquidStats 컨테이너의 시간대(`TZ`). `LOG_ROTATE_AT`이 이 시간대를 따릅니다. |
| `SSL_BUMP_MODE` | `off` | HTTPS 처리 방식: `off`, `splice`, `bump`. [고급: HTTPS 캐시 (SSL-Bump)](#고급-https-캐시-ssl-bump) 참고 |
| `LOG_ROTATE_AT` | `00:00` | 하루 한 번 로그를 회전하는 시각(`HH:MM`) 또는 `off`. [운영](#운영) 참고 |
| `LOG_ROTATE_KEEP` | `14` | 로그마다 남길 이전 파일 수(`.0`부터 `.N-1`까지), 1–999 |
| `SQUID_PORT` | `13128` | 클라이언트가 지정하는 명시적 프록시 포트. 호스트에도 같은 번호로 공개되며, SquidStats 패널도 이 포트를 씁니다. [포트](#포트) 참고 |
| `SQUID_INTERCEPT_HTTP_PORT`, `SQUID_INTERCEPT_HTTPS_PORT` | `13129`, `13130` | 투명 방식: TCP 80 / 443을 리디렉트하는 포트. `iptables-intercept.example.sh`도 `.env`에서 읽습니다. [포트](#포트) 참고 |
| `SQUID_DATA_DIR` | `./data` | 디스크 캐시를 둘 호스트 디렉터리. 예: 다른 디스크 |
| `SQUID_LOGS_DIR` | `./logs` | 로그를 둘 호스트 디렉터리. SquidStats 패널도 이 위치에서 로그를 읽습니다. |
| `SQUIDSTATS_PORT` | `5000` | SquidStats 패널 포트. 호스트와 컨테이너 안이 같은 번호입니다. Squid의 네트워크를 함께 쓰므로 Squid의 세 포트와 달라야 합니다. |
| `SQUIDSTATS_PUBLISH_HOST` | `127.0.0.1` | 브리지 모드: 패널을 게시할 호스트 주소. `127.0.0.1`이면 이 호스트에서만, `0.0.0.0`이나 특정 호스트 주소면 다른 장비에서도 열립니다. |
| `SQUIDSTATS_DATA_DIR` | `./squidstats-data` | 패널 DB를 둘 호스트 디렉터리. `SQUID_DATA_DIR`처럼 호스트 경로만 쓸 수 있습니다. |
| `SQUIDSTATS_VERSION`, `SQUIDSTATS_LISTEN_HOST` | | SquidStats 패널. [모니터링](#모니터링-squidstats-선택) 참고 |

`SQUID_DATA_DIR`, `SQUID_LOGS_DIR`에는 호스트 경로만 쓸 수 있습니다. 다른 디스크는 그 디스크를 마운트한 경로를 지정하세요. `squid-data`처럼 경로가 아닌 값은 Compose가 named volume(이름 있는 볼륨)으로 해석하는데, `docker-compose.yaml`에 선언된 볼륨이 없으므로 `refers to undefined volume` 오류로 기동이 멈춥니다. 상대 경로는 저장소 디렉터리 기준입니다. 디렉터리가 없으면 Docker가 만들고, Squid(uid 13, `proxy`)가 기동할 때마다 두 디렉터리의 소유권을 가져갑니다. 기존 캐시나 로그를 옮기려면 컨테이너를 멈추고 소유권을 유지한 채 복사한 뒤(`cp -a data/. /mnt/cache/squid/`), 경로를 지정하고 다시 기동하세요. 이 README의 예시는 `logs/`를 쓰므로, 다른 `SQUID_LOGS_DIR`을 쓰면 그 위치에서 로그를 보세요.

셸 환경 변수로 준 값이 `.env`보다 우선합니다. 저장소를 업데이트해서 `.env.template`이 바뀌어도 내 `.env`는 그대로이니 두 파일을 비교해 보세요.

## 빠른 시작 (기본 모드)

프록시 호스트의 저장소 디렉터리에서 실행합니다. CA나 인증서 설정은 필요 없습니다.

**1. 프록시 시작**

먼저 템플릿에서 `squid.conf`를 만듭니다(최초 1회). `docker-compose.yaml`이 `./squid.conf`를 마운트하는데, 파일이 없으면 Docker가 그 이름으로 빈 디렉터리를 만들고 Squid는 시작하지 못합니다. 저장소를 업데이트한 뒤에는 `diff squid.conf.template squid.conf`로 템플릿 변경 사항을 확인하고, 필요한 부분을 반영하세요.

```bash
cp squid.conf.template squid.conf
docker compose up -d
docker logs Squad-Proxy 2>&1 | grep -E "SSL_BUMP_MODE|Accepting HTTP Socket"
```

기대 출력:

```
SSL_BUMP_MODE: off
... Accepting HTTP Socket connections at ... local=0.0.0.0:13128 ...
```

**2. 확인**

```bash
# HTTP: 두 번째 요청은 캐시에서 응답
for i in 1 2; do curl -s -o /dev/null -w "%{http_code}\n" -x http://127.0.0.1:13128 http://deb.debian.org/debian/README; done
# HTTPS: 사이트의 원래 인증서 그대로 통과
curl -s -o /dev/null -w "%{http_code}\n" -x http://127.0.0.1:13128 https://example.com/
tail -n 3 logs/access.log
```

로그에서 첫 번째 HTTP 요청은 `TCP_MISS`, 두 번째는 `TCP_MEM_HIT`, HTTPS 요청은 `CONNECT ... TCP_TUNNEL`로 기록됩니다.

**3. 클라이언트에 `PROXY_HOST:13128` 지정**

[클라이언트 프록시 설정](#클라이언트-프록시-설정)을 참고하세요. 클라이언트 설정 없이 쓰고 싶다면 [투명 방식](#투명-방식-intercept)을 참고하세요.

기본 사용은 여기까지입니다. HTTPS도 캐시하려면 [고급: HTTPS 캐시 (SSL-Bump)](#고급-https-캐시-ssl-bump)로 이어서 진행하세요.

## 클라이언트 프록시 설정

명시적 방식에만 해당합니다. 투명 방식에서는 클라이언트에 프록시 설정이 필요 없습니다. `PROXY_HOST`는 프록시 호스트 주소로 바꿉니다.

**셸 및 대부분의 CLI 도구:**

```bash
export http_proxy=http://PROXY_HOST:13128
export https_proxy=http://PROXY_HOST:13128   # 여기서도 스킴은 http://
export no_proxy=localhost,127.0.0.1
```

**모든 사용자에게 영구 적용 (권장):** 설정을 새 파일 `/etc/profile.d/proxy.sh`에 넣습니다. `/etc/bashrc`나 `/etc/profile`은 고치지 마세요. 패키지가 관리하는 파일이라서, 업데이트 때 새 버전이 `.rpmnew`로 따로 저장될 수 있습니다.

```bash
# /etc/profile.d/proxy.sh
PROXY_URL="http://PROXY_HOST:13128"
NO_PROXY_LIST="localhost,127.0.0.1"
export http_proxy="$PROXY_URL" https_proxy="$PROXY_URL" no_proxy="$NO_PROXY_LIST"
export HTTP_PROXY="$PROXY_URL" HTTPS_PROXY="$PROXY_URL" NO_PROXY="$NO_PROXY_LIST"
unset PROXY_URL NO_PROXY_LIST
```

- 소문자와 대문자 이름을 모두 설정합니다. 도구마다 읽는 이름이 다릅니다. 예를 들어 curl은 `http_proxy`는 읽지만 `HTTP_PROXY`는 무시합니다.
- 새 셸부터 적용됩니다(다시 로그인하거나 새 터미널을 엽니다). `env | grep -i _proxy`로 확인합니다.
- 이 파일을 읽는 셸:

  | 배포판 | 로그인 셸 | 비로그인 셸 |
  |---|---|---|
  | RHEL / Rocky / Alma | 예, `/etc/profile`이 읽음 | 예, `/etc/bashrc`가 읽음 |
  | Debian / Ubuntu | 예, `/etc/profile`이 읽음 | 아니요, `/etc/bash.bashrc`는 읽지 않음 |

  Debian/Ubuntu에서는 `/etc/environment`에도 같은 값을 넣으세요. 이 파일은 `export` 없이 `KEY=VALUE` 형식으로 씁니다.
- 셸 설정이 적용되지 않는 곳:
  - `sudo`는 기본적으로 이 변수들을 지웁니다. 패키지 관리자의 자체 설정(아래 apt, dnf)을 쓰거나, `visudo`로 `env_keep`에 추가하세요.
  - Docker 데몬 같은 systemd 서비스는 drop-in 파일에 `Environment=`를 넣어야 합니다(`systemctl edit <서비스>`).
  - cron 작업은 crontab 안에 변수를 직접 적어야 합니다.
- SSL-Bump를 쓴다면 그 머신에 [CA를 먼저 신뢰 등록](#클라이언트에-ca-신뢰-등록)하세요. 그렇지 않으면 프록시를 쓰는 모든 프로그램에서 HTTPS가 실패합니다.
- 프록시가 돌고 있는 호스트 자신에는 설정하지 마세요.

**apt** (`/etc/apt/apt.conf.d/95proxy`):

```
Acquire::http::Proxy "http://PROXY_HOST:13128";
Acquire::https::Proxy "http://PROXY_HOST:13128";
```

**dnf / yum** (`/etc/dnf/dnf.conf` 또는 `/etc/yum.conf`의 `[main]` 아래):

```
proxy=http://PROXY_HOST:13128
```

**브라우저:** HTTP 프록시를 `PROXY_HOST`, 포트 `13128`로 지정하고, HTTPS에도 같은 프록시를 쓰도록 설정합니다.

## 투명 방식 (Intercept)

투명 방식에서는 클라이언트가 평소처럼 접속하고, iptables가 TCP 80/443을 Squid로 돌립니다.
모든 `SSL_BUMP_MODE`에서 동작합니다. `off`에서는 가로챈 HTTPS를 그대로 통과시킵니다. 13128 포트의 명시적 방식도 동시에 계속 쓸 수 있습니다.

**host 네트워크를 쓰는 이유:** 리디렉트된 트래픽을 처리하려면 Squid가 커널의 NAT 테이블에서 원래 목적지를 조회해야 합니다. 이 조회는 Squid가 iptables 규칙과 같은 네트워크 네임스페이스에 있을 때만 됩니다. 그래서 이 방식은 컨테이너를 `network_mode: host`로 실행합니다.

host 네트워크에서는 Docker 포트 매핑(`ports:`/`-p`)이 적용되지 않습니다. Squid가 설정에 적힌 포트로 호스트에서 직접 수신합니다. 컨테이너 안팎의 포트 번호를 같게 둔 이유가 이것입니다.

**1. 투명 방식으로 시작** (같은 서비스이므로 명시적 방식 컨테이너를 대체합니다):

```bash
docker compose -f docker-compose.yaml -f docker-compose.intercept.yaml up -d
docker inspect -f '{{.HostConfig.NetworkMode}}' Squad-Proxy     # → host
```

**2. NAT 규칙을 검토한 뒤 프록시 호스트에서 root로 적용:**

```bash
# 이 호스트 자신의 트래픽만 리디렉트:
sudo ./iptables-intercept.example.sh

# 이 호스트를 게이트웨이로 쓰는 클라이언트도 리디렉트 (eth1 = LAN 쪽 인터페이스):
sudo LAN_IF=eth1 ./iptables-intercept.example.sh
```

스크립트는 네 가지를 합니다.
- TCP 80 → `SQUID_INTERCEPT_HTTP_PORT`(기본 13129), TCP 443 → `SQUID_INTERCEPT_HTTPS_PORT`(기본 13130)로 리디렉트합니다. 두 값은 스크립트 옆의 `.env`(Docker Compose가 쓰는 파일)에서 읽으므로 Squid의 포트와 같고, 규칙을 추가하기 전에 출력합니다. 환경 변수로 준 값이 우선하며, `ENV_FILE`로 다른 파일을 지정할 수 있습니다.
- `BYPASS_DST`에 있는 목적지는 건드리지 않습니다(기본값 `127.0.0.0/8`). 이 예외가 없으면 프록시 호스트의 80/443 포트에서 돌고 있는 로컬 서비스로 가는 요청까지 Squid로 넘어가서 403으로 거부됩니다.
- Squid 자신이 내보내는 트래픽은 `proxy` 사용자의 uid(13)로 구분해 리디렉트에서 제외합니다. 그래야 Squid로 되돌아오지 않습니다.
- 다른 장비에서 두 투명 방식 포트로 직접 접속하는 것을 차단합니다.

**예외 (`BYPASS_DST`):** 투명 방식에서는 `no_proxy` 같은 클라이언트 설정이 아무 효과가 없습니다. 규칙에 걸리는 트래픽은 모두 리디렉트되기 때문입니다. `BYPASS_DST`가 그 역할을 대신합니다. 가로채지 않을 목적지를 CIDR로, 공백으로 구분해 적습니다. 예를 들어 내부 서버에는 직접 접속하게 하려면:

```bash
sudo BYPASS_DST="127.0.0.0/8 10.0.0.0/8 192.168.0.0/16" LAN_IF=eth1 ./iptables-intercept.example.sh
```

값을 직접 지정할 때도 `127.0.0.0/8`은 목록에 남겨 두세요.

**3. 확인** (프록시 설정이 없는 클라이언트에서):

```bash
curl -s -o /dev/null -w "%{http_code}\n" http://deb.debian.org/debian/README
curl -s -o /dev/null -w "%{http_code}\n" https://example.com/
tail -n 3 logs/access.log    # ... ORIGINAL_DST 항목
```

**참고:**
- 규칙은 재부팅하면 **사라집니다.** `iptables-save`, `netfilter-persistent` 등 배포판 도구로 저장하세요.
- 규칙을 지우려면 같은 `iptables` 명령을 `-A` 대신 `-D`로 실행합니다. 현재 규칙은 `sudo iptables -t nat -S`, `sudo iptables -t mangle -S`로 확인합니다.
- 명시적 방식만 쓰도록 되돌리려면 규칙을 지운 뒤 `docker compose up -d`를 실행합니다.

### Squid를 다른 호스트에 둘 때 (정책 라우팅)

NAT 게이트웨이(라우터)가 클라이언트 트래픽을 처리하고 Squid는 별도 호스트에서 돌 때 씁니다. 클라이언트는 설정이 필요 없고, HTTP/HTTPS 제어는 게이트웨이에서만 합니다.

```
클라이언트 ──▶ NAT 게이트웨이 ──(TCP 80/443, 주소 그대로 라우팅)──▶ Squid 호스트 ──▶ 인터넷
```

**게이트웨이에서 DNAT를 쓰지 않는 이유:** Squid는 원래 목적지를 자기 호스트의 커널에 물어서 알아냅니다(`SO_ORIGINAL_DST`). 게이트웨이에서 DNAT하면 그 기록이 게이트웨이에만 남아서, Squid가 어디로 접속해야 할지 알 수 없습니다. 정책 라우팅에서는 게이트웨이가 주소를 바꾸지 않고, 표시한 패킷을 Squid 호스트에게 다음 경로(next hop)로 넘깁니다. 리디렉트는 Squid 호스트가 직접 합니다.

**조건:** Squid 호스트는 게이트웨이 인터페이스 중 하나와 같은 서브넷(L2)에 있어야 합니다. 다음 경로는 직접 닿을 수 있어야 하기 때문입니다. 라우터를 건너야 하면 GRE 같은 터널이 필요하며, 이 저장소에는 그 예시가 없습니다.

**1. Squid 호스트** (host 네트워크를 쓰는 Linux, 최초 1회): 위 1~2단계대로 투명 방식으로 띄우고, `LAN_IF`는 게이트웨이 쪽 인터페이스로 지정합니다. 기본 경로(또는 클라이언트 대역으로 가는 경로)는 게이트웨이를 가리켜야 합니다.

```bash
docker compose -f docker-compose.yaml -f docker-compose.intercept.yaml up -d
sudo LAN_IF=eth0 ./iptables-intercept.example.sh
```

**2. 게이트웨이** (`iptables-policy-route.example.sh`를 먼저 검토하고 게이트웨이에 복사한 뒤 root로 실행).

스크립트 설정은 환경 변수로 넘깁니다. 같은 줄에서 명령 앞에 붙이며, 스크립트 파일은 수정하지 않습니다. `LAN_IF`와 `PROXY_IP`는 필수입니다. 모든 값은 먼저 검사합니다. 값이 빠졌거나 형식이 틀리면(없는 인터페이스, IPv4 주소나 CIDR이 아닌 값) 이유와 사용법을 출력하고, 아무것도 바꾸지 않은 채 멈춥니다.

| 변수 | 값 | 확인 방법 |
|---|---|---|
| `LAN_IF` (필수) | 게이트웨이의 클라이언트 쪽 인터페이스. 클라이언트의 기본 게이트웨이 주소가 붙어 있는 인터페이스입니다. 게이트웨이에 실제로 있어야 합니다 | 게이트웨이에서 `ip -br addr` |
| `PROXY_IP` (필수) | Squid 호스트의 IPv4 주소. 게이트웨이 인터페이스 중 하나와 같은 서브넷이어야 합니다 | Squid 호스트에서 `ip -br addr` |
| `BYPASS_DST` | Squid로 보내지 않을 목적지 CIDR, 공백으로 구분. 예외를 두지 않으려면 `none`. 기본값: `10.0.0.0/8 172.16.0.0/12 192.168.0.0/16`(사설 대역) | |
| `FWMARK`, `TABLE` | 패킷 표시 값과 라우팅 테이블 번호(양의 10진수). 기본값: `2`, `201` | |

예시: 게이트웨이의 `eth0`은 인터넷 쪽, `eth1`(`192.168.10.1/24`)은 클라이언트의 게이트웨이이고, Squid 호스트는 `192.168.10.20`입니다.

```bash
sudo sysctl -w net.ipv4.ip_forward=1

# 이어서 Squid 호스트 위치에 따라 둘 중 하나만 실행:
# (a) Squid 호스트가 클라이언트 LAN(LAN_IF와 같은 서브넷)에 있을 때: 클라이언트에게 ICMP redirect를 보내지 않음
sudo sysctl -w net.ipv4.conf.all.send_redirects=0 net.ipv4.conf.eth1.send_redirects=0
# (b) Squid 호스트가 게이트웨이의 다른 인터페이스(여기서는 eth2) 쪽에 있을 때: 그 인터페이스의 역경로 검사를 느슨하게
sudo sysctl -w net.ipv4.conf.all.rp_filter=2 net.ipv4.conf.eth2.rp_filter=2

sudo LAN_IF=eth1 PROXY_IP=192.168.10.20 ./iptables-policy-route.example.sh
```

적용이 끝나면 스크립트가 상태(아래 `status`)를 출력합니다. 값을 바꿔 다시 실행하면 이전 규칙에 덧붙이지 않고 새 규칙으로 바꿉니다.

게이트웨이에서 확인과 삭제:

```bash
# 규칙, 경로, sysctl 표시. 끝에 "RESULT: OK", 또는 "RESULT: NOT OK"와 MISSING 항목(종료 코드 1)
sudo ./iptables-policy-route.example.sh status
# 규칙 삭제
sudo ./iptables-policy-route.example.sh remove
```

`status`는 규칙마다 패킷 수(`pkts`)도 보여 줍니다. 클라이언트에서 웹 페이지를 열 때 MARK 규칙의 수가 늘면 트래픽이 Squid로 라우팅되고 있는 것입니다. `status`와 `remove`에는 `LAN_IF`와 `PROXY_IP`가 필요 없습니다. 다만 적용할 때 `FWMARK`나 `TABLE`을 바꿨다면 같은 값을 넘기세요.

스크립트가 하는 일:
- `LAN_IF`로 들어온 TCP 80/443에 표시를 붙이고, 표시된 패킷을 `PROXY_IP`로 라우팅합니다(`ip rule` + 라우팅 테이블 `TABLE`, 기본 201). iptables 규칙은 `PREROUTING`에서 넘어가는 전용 mangle 체인 `SQUID_POLICY_ROUTE`에 둡니다. 다시 실행하거나 `remove`할 때 이 체인으로 기존 규칙을 찾습니다. 라우팅 테이블 `TABLE`은 이 스크립트 전용으로 써야 합니다.
- Squid 자신의 트래픽(`-s PROXY_IP`)과 `BYPASS_DST`의 목적지(기본값은 사설 대역이라 내부 서버에는 직접 접속)는 제외합니다.
- 위의 `sysctl` 값은 설정하지 않으며, 규칙은 재부팅하면 사라집니다.

클라이언트는 Squid가 허용하는 대역(`squid.conf`의 `localnet` ACL, 기본은 사설 대역)에 있어야 합니다. 게이트웨이가 주소를 바꾸지 않으므로 Squid 로그에는 클라이언트 자신의 주소가 찍힙니다.

## 포트

모든 모드에서 컨테이너 안팎의 포트 번호가 같습니다.

| 포트 | 방식 | 용도 | 접근 경로 |
|---|---|---|---|
| `SQUID_PORT` (기본 13128) | 명시적 | 클라이언트가 지정하는 프록시 포트 | 브리지 모드: `SQUID_PORT:SQUID_PORT`로 공개. host 모드: 호스트 포트 `SQUID_PORT` |
| `SQUID_INTERCEPT_HTTP_PORT` (기본 13129) | 투명 | 리디렉트된 HTTP (TCP 80) | iptables 리디렉트로만 |
| `SQUID_INTERCEPT_HTTPS_PORT` (기본 13130) | 투명 | 리디렉트된 HTTPS (TCP 443) | iptables 리디렉트로만 |

세 포트 모두 `.env`에서 정하며, 서로 다른 포트 번호(1–65535)여야 합니다. `entrypoint.sh`가 기동할 때마다 `modes/*.conf`의 `@SQUID_PORT@`, `@SQUID_INTERCEPT_HTTP_PORT@`, `@SQUID_INTERCEPT_HTTPS_PORT@` 자리표시자를 이 값으로 치환하고, `Ports: explicit ..., intercept HTTP ..., intercept HTTPS ...`를 출력합니다. 값이 잘못되면 그 설정 이름을 담은 `ERROR:` 줄을 출력하고 종료합니다. Compose는 `SQUID_PORT`를 공개하고(브리지 모드), SquidStats 패널도 이 값을 쓰며, `iptables-intercept.example.sh`는 같은 `.env`에서 두 투명 방식 포트를 읽습니다. 바꾼 뒤에는 `docker compose up -d`로 반영하세요. 이 README의 예시는 기본값을 씁니다.

> [!IMPORTANT]
> **`.env`로 정해지지 않음 — 포트를 바꾼 뒤 직접 고쳐야 합니다:**
> - **이미 적용한 iptables 규칙**은 이전 투명 방식 포트로 그대로 남습니다. 먼저 같은 `iptables` 명령을 `-A` 대신 `-D`와 **이전** 포트 번호로 실행해 지운 뒤, `iptables-intercept.example.sh`를 다시 실행하세요.
> - **클라이언트와 방화벽:** 클라이언트의 프록시 설정(`SQUID_PORT`)과, 이전 포트에 대한 호스트 방화벽 규칙을 고치세요.

## 비표준 포트를 쓰는 사이트

기본적으로 HTTPS(`CONNECT`)는 443 포트만, 일반 HTTP는 80·21·488 포트만 허용됩니다. 예를 들어 `https://host:8443/`은 403으로 거부되고 `TCP_DENIED`로 기록됩니다.
주석만 풀면 쓸 수 있는 샘플이 준비되어 있습니다.

**명시적 방식** – `squid.conf`의 `Safe_ports` 블록 아래:

```
#acl SSL_ports port 8443      # 8443 포트 HTTPS: 두 줄 모두 주석 해제
#acl Safe_ports port 8443
#acl Safe_ports port 8080     # 8080 포트 HTTP
```

`docker exec Squad-Proxy squid-openssl -k reconfigure`로 반영합니다. 넓은 범위보다 필요한 포트만 지정하세요. 범위를 열면 클라이언트가 그 범위의 어떤 포트로든 터널을 열 수 있습니다. SSL-Bump를 켠 경우 이런 사이트도 다른 사이트와 똑같이 복호화·캐시됩니다.

**투명 방식** – 규칙이 없는 다른 포트의 트래픽은 원 서버로 **직접** 연결됩니다. 방화벽이 막지 않으면 접속은 되지만 캐시되지 않습니다. `iptables-intercept.example.sh` 끝부분에 8443을 HTTPS 투명 방식 포트로, 8080을 HTTP 투명 방식 포트로 보내는 샘플이 있습니다. 해당 포트의 트래픽이 **모두** HTTPS일 때만 HTTPS 포트로, 모두 평문 HTTP일 때만 HTTP 포트로 보내세요.

## 고급: HTTPS 캐시 (SSL-Bump)

> 선택 기능입니다. HTTPS 콘텐츠까지 캐시해야 하고, 모든 클라이언트에 CA 인증서를 등록할 수 있을 때만 사용하세요.

### 동작 원리

HTTPS는 처음부터 끝까지 암호화되어 있어서, 일반 프록시는 통과만 시킬 수 있습니다. SSL-Bump를 켜면 Squid가 클라이언트가 신뢰하는 중간자 역할을 합니다.

```
                    ┌──────────────── Squid ────────────────┐
클라이언트 ─HTTPS─▶ │ 1. 사이트 이름(SNI) 확인               │
(로컬 CA 신뢰)       │ 2. bump?  → 복호화 → 캐시 → 원 서버     │ ──▶ 원 서버
                    │    splice? → 복호화 없이 그대로 통과     │
                    └───────────────────────────────────────┘
```

- **bump**(복호화): Squid가 그 사이트용 인증서를 로컬 CA로 즉석에서 서명해 클라이언트에 보여 줍니다. 그다음 요청 내용을 읽고, 캐시에서 응답하거나 원 서버에서 가져옵니다. **응답을 캐시할 수 있습니다.**
- **splice**(통과): 기본 모드와 같습니다. **캐시되지 않으며**, 그 사이트에는 클라이언트에 CA가 필요 없습니다.

**로컬 CA**는 `certs/squid-ca.crt`(클라이언트에 배포)와 `certs/squid-ca.key`(비밀)로 이루어집니다. Squid는 이 CA로 사이트별 인증서에 서명합니다. CA의 CRL인 `certs/squid-ca.crl`(Windows 클라이언트에 배포)은 Squid가 사용하지 않습니다. [Windows 클라이언트: CRL](#windows-클라이언트-crl) 참고.

### 켜는 방법

**1. 로컬 CA 생성 (최초 1회)**

```bash
./generate-ca.sh            # 기본 유효기간: 3653일 (10년 이상)
# ./generate-ca.sh 7305     # 또는 일수를 직접 지정
```

`certs/squid-ca.crt`와 `certs/squid-ca.key`를 만든 뒤 `generate-crl.sh`를 실행해 CRL(`certs/squid-ca.crl`, CA 만료 때까지 유효)과 그 데이터베이스(`certs/index.txt`, `certs/crlnumber`, `certs/ca.sha256`)를 추가합니다.

**2. `.env`에서 모드 선택** ([복호화 대상 정하기](#복호화-대상-정하기) 참고):

```
SSL_BUMP_MODE=bump      # 또는 splice
```

**3. 반영 및 확인**

```bash
docker compose up -d
URL=https://cdn.jsdelivr.net/npm/jquery@3.7.1/dist/jquery.min.js
for i in 1 2; do
  curl -s -o /dev/null -w "%{http_code}\n" --cacert certs/squid-ca.crt -x http://127.0.0.1:13128 "$URL"
done
tail -n 4 logs/access_custom.log
```

첫 번째 `GET https://...` 줄은 `TCP_MISS`로, 두 번째 줄은 `TCP_MEM_HIT` 또는 `TCP_HIT`로 끝납니다. HTTPS 응답이 캐시에서 제공되었다는 뜻입니다.

**4. 모든 클라이언트에 CA 신뢰 등록** (다음 절)

다시 끄려면 `.env`에서 `SSL_BUMP_MODE=off`로 바꾸고 `docker compose up -d`를 실행합니다. `data/`의 캐시는 유지됩니다.

### 클라이언트에 CA 신뢰 등록

`certs/squid-ca.crt`를 각 클라이언트에 복사합니다. **`squid-ca.key`는 절대 복사하지 마세요.**

> `SSL_BUMP_MODE=bump`일 때 CA를 등록하지 않은 클라이언트는, 프록시를 거치는 **모든** HTTPS 사이트에서 인증서 오류가 납니다. splice 목록에 있는 사이트만 예외입니다.

**운영체제 신뢰 저장소** (대부분의 프로그램이 사용):

| OS | 명령 |
|---|---|
| Debian / Ubuntu | `sudo cp squid-ca.crt /usr/local/share/ca-certificates/squid-ca.crt && sudo update-ca-certificates` |
| RHEL / Rocky / Alma | `sudo cp squid-ca.crt /etc/pki/ca-trust/source/anchors/ && sudo update-ca-trust` |
| Windows (관리자 권한) | `certutil -addstore -f Root squid-ca.crt`, 이어서 CRL: [Windows 클라이언트: CRL](#windows-클라이언트-crl) 참고 |
| macOS | `sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain squid-ca.crt` |

**자체 신뢰 저장소를 쓰는 프로그램**은 따로 등록해야 합니다.

| 프로그램 | 방법 |
|---|---|
| Firefox | 설정 → 개인 정보 및 보안 → 인증서 → 인증서 보기 → 인증 기관 → 가져오기 |
| Node.js | `export NODE_EXTRA_CA_CERTS=/path/to/squid-ca.crt` |
| Python `requests` | `export REQUESTS_CA_BUNDLE=/path/to/bundle.pem`. 이 번들에 CA가 들어 있어야 합니다. 예를 들어 위의 OS 등록을 마친 뒤의 시스템 번들(Debian/Ubuntu는 `/etc/ssl/certs/ca-certificates.crt`)을 쓰면 됩니다. |
| pip | `export PIP_CERT=/path/to/bundle.pem` (위와 같은 번들) |
| Java | `keytool -importcert -cacerts -alias squid-ca -file squid-ca.crt -storepass changeit -noprompt` |
| curl (일회성) | `curl --cacert squid-ca.crt ...` |

### Windows 클라이언트: CRL

**필요한 이유.** CRL(Certificate Revocation List, 인증서 폐기 목록)은 CA가 폐기한 인증서를 나열하고 그 CA가 서명한 목록입니다. Windows TLS 라이브러리인 Schannel을 쓰는 Windows 프로그램(예: Windows에 포함된 `curl.exe`)은 각 인증서가 폐기되었는지 확인합니다. Squid가 서명하는 사이트별 인증서에는 CRL이나 OCSP 위치가 없으므로, CA만 설치된 상태에서는 이 확인을 마칠 수 없어 연결이 실패합니다.

```
CRYPT_E_NO_REVOCATION_CHECK (0x80092012)
```

CA의 CRL을 클라이언트에 설치하면 폐기 확인을 끄지 않고도 확인을 마칠 수 있습니다. Windows에서 확인한 결과: CRL이 없으면 오류가 나고, 설치하면 사라지며, 제거하면 다시 납니다. 테스트의 Linux curl 클라이언트는 CRL 없이도 SSL-Bump를 거쳐 동작합니다.

**파일** (모두 `certs/`에 있음):

| 파일 | 내용 | 클라이언트 배포 |
|---|---|---|
| `squid-ca.crl` | CRL. DER 형식이며 `squid-ca.key`로 서명됩니다. 기본으로 CA 만료 때까지 유효 | Windows 클라이언트 |
| `index.txt` | CRL 데이터베이스: 이 CA의 폐기 기록(`openssl ca` 형식). 보통 비어 있음 | 아니요 |
| `crlnumber` | 다음 CRL의 번호(16진수). CRL마다 번호가 커집니다. | 아니요 |
| `ca.sha256` | 이 데이터베이스가 속한 CA의 SHA-256 지문. 다른 `squid-ca.crt`로 실행하면 거부합니다. | 아니요 |

`generate-crl.sh`는 처음 실행할 때 `index.txt`, `crlnumber`, `ca.sha256`이 모두 없으면 만들고, 그 뒤로는 있는 그대로 씁니다. 초기화하지 않으며, 실행할 때마다 `crlnumber`만 증가합니다. `index.txt`와 `crlnumber`가 `ca.sha256` 없이 이미 있으면(직접 만들었거나 이전 버전 스크립트로 만든 경우), 기존 `squid-ca.crl`이 `squid-ca.crt`로 검증될 때만 `ca.sha256`을 추가하고 기존 `crlnumber`에서 이어 갑니다. `index.txt`의 기록(예: `openssl ca -revoke`로 추가한 것)은 유지되고 새 CRL마다 들어갑니다. 스크립트는 `squid-ca.crl`을 교체하기 전에 새 CRL이 `squid-ca.crt`로 서명 검증되는지, 예상한 번호를 담고 있는지 확인하며, 작업 파일(PEM CRL, OpenSSL 설정)은 끝날 때 삭제합니다. `squid-ca.crt`와 `squid-ca.key`는 바꾸지 않습니다. Squid는 CRL을 읽지 않으므로 CRL을 만들거나 갱신해도 재시작할 필요가 없습니다.

**유효기간.** 기본으로 CRL은 CA가 만료될 때까지 유효합니다. `nextUpdate`를 CA의 `notAfter`보다 60초 앞으로 정합니다. CRL 유효기간을 CA와 맞춰야 할 의무는 없습니다. 하지만 여기서 CRL의 역할은 Windows 폐기 확인을 통과시키는 것이고, 새 CRL은 모든 Windows 클라이언트에 직접 등록해야 하므로, CA만큼 유효한 CRL이면 갱신할 필요가 없습니다. 대가: 나중에 폐기한 인증서는 새 CRL을 배포해야 클라이언트에 알려집니다. Squid의 사이트별 인증서는 `index.txt`에 기록되지 않습니다. 짧은 유효기간(일수 지정)을 쓰면 대신 정기적으로 갱신해야 합니다.

**기존 CA에 CRL 만들기.** `generate-crl.sh`가 생기기 전에 만든 CA에는 `squid-ca.crt`와 `squid-ca.key`만 있습니다. CA를 새로 만들지 말고 다음을 실행합니다.

```bash
./generate-crl.sh           # 기본 유효기간: CA 만료 때까지
# ./generate-crl.sh 730     # 또는 일수를 직접 지정 (1-99999)
```

CRL의 `nextUpdate`(만료일)를 출력하며, 그 날짜가 CA 자체의 만료일보다 늦으면 경고합니다. `index.txt`와 `crlnumber`가 이미 있으면(예: 직접 만든 경우) 위에서 설명한 대로 그대로 씁니다.

**Windows에 설치** (관리자 권한 명령 프롬프트에서, 복사한 파일이 있는 폴더에서). CA는 `Root`(신뢰할 수 있는 루트 인증 기관)에, CRL은 `CA`(중간 인증 기관)에 넣으며, 둘 다 로컬 컴퓨터 저장소입니다.

```bat
certutil -addstore -f Root squid-ca.crt
certutil -addstore -f CA squid-ca.crl
```

**확인과 제거.** 아래 `certutil` 명령의 `"Squid Proxy Local CA"`는 CA의 Common Name이며, Microsoft `certutil` 문서는 이것을 CRL 일치 토큰("CRL issuer Common Name")으로 받습니다. 이 README를 위해 Windows에서 실행한 것은 위의 설치 명령뿐이고, 아래 두 명령은 실행하지 않았습니다.

| 작업 | 명령 (Windows, 관리자 권한) |
|---|---|
| 설치된 CRL과 그 `NextUpdate` 보기 | `certutil -store CA "Squid Proxy Local CA"` |
| CRL 제거 | `certutil -delstore CA "Squid Proxy Local CA"` |

프록시 호스트에서는 `openssl crl -inform DER -in certs/squid-ca.crl -noout -lastupdate -nextupdate -crlnumber`로 같은 날짜와 CRL 번호를 볼 수 있습니다.

**만료 전 갱신.** `nextUpdate` 날짜가 지나면 CRL은 더 이상 최신이 아니어서 Windows가 폐기 확인에 쓸 수 없으며, 같은 오류가 다시 날 것으로 예상됩니다(만료 후 동작은 테스트하지 않음). 기본 유효기간이면 이 날짜는 CA 자체의 만료일이고, 그때는 어차피 CA를 교체해야 합니다([CA 교체](#ca-교체)). 일수를 지정했거나, 클라이언트에 알려야 할 폐기 기록이 `index.txt`에 추가되었으면 CRL을 갱신합니다. `nextUpdate` 전에:

1. 프록시 호스트에서 `./generate-crl.sh`를 실행합니다(필요하면 일수 지정). CA는 그대로입니다.
2. 새 `certs/squid-ca.crl`을 각 Windows 클라이언트에 복사합니다.
3. 각 클라이언트에서 이전 CRL을 제거하고 새 CRL을 설치한 뒤, 새 것만 보이는지 확인합니다.

   ```bat
   certutil -delstore CA "Squid Proxy Local CA"
   certutil -addstore -f CA squid-ca.crl
   certutil -store CA "Squid Proxy Local CA"
   ```

`Root`의 CA 인증서는 바뀌지 않으므로 따로 할 일이 없습니다.

### 복호화 대상 정하기

Squid는 HTTPS 연결마다 사이트 이름(SNI)을 보고 처리 방식을 정합니다. 규칙은 **위에서부터** 확인하며, 처음 일치한 규칙이 적용됩니다.

| 순서 | 규칙 | 설정 위치 |
|---|---|---|
| 1 | `ssl-splice-domains.list`에 있음 → **splice** (복호화 안 함) | 파일 |
| 2 | `ssl-bump-domains.list`에 있음 → **bump** (복호화, 캐시 가능) | 파일 |
| 3 | 그 밖의 모든 사이트 → `SSL_BUMP_MODE=splice`면 `splice`, `SSL_BUMP_MODE=bump`면 `bump` | `.env` |

| `SSL_BUMP_MODE` | 효과 | 적합한 경우 |
|---|---|---|
| `splice` | bump 목록**만** 복호화 | 패키지 저장소, 레지스트리처럼 정해진 사이트만 캐시하고 부작용을 최소화하고 싶을 때 |
| `bump` | splice 목록을 **제외한** 전부 복호화 | 최대한 많이 캐시하고 싶을 때 |

복호화하면 안 되는 사이트(은행, 인증서 고정(certificate pinning)을 쓰는 앱 등)는 `ssl-splice-domains.list`에 넣으세요.

**목록 형식:** 한 줄에 하나씩 씁니다. 앞에 점(`.`)을 붙이면 그 도메인과 모든 하위 도메인이 일치합니다. `#`으로 시작하는 줄은 주석입니다.

```
.archive.ubuntu.com      # archive.ubuntu.com 및 *.archive.ubuntu.com
pypi.org                 # 정확히 pypi.org만
```

**변경 사항 반영:**

| 변경한 것 | 반영 방법 |
|---|---|
| `ssl-bump-domains.list` / `ssl-splice-domains.list` | `docker exec Squad-Proxy squid-openssl -k reconfigure` |
| `.env`의 `SSL_BUMP_MODE` | `docker compose up -d` (컨테이너 재생성) |

> 목록이 비어 있어도 괜찮습니다. 이 경우 시작할 때 `WARNING: empty ACL ...` 경고가 나오지만 문제없습니다.

### CA 교체

키가 유출되었거나 만료된 경우 등:

```bash
rm certs/squid-ca.crt certs/squid-ca.key
# CRL 파일은 이전 CA의 것: 기록으로 보관하되 비켜 둠
OLD=certs/old-$(date +%Y%m%d)
mkdir "$OLD" && mv certs/squid-ca.crl certs/index.txt certs/crlnumber certs/ca.sha256 "$OLD"/
./generate-ca.sh
docker compose restart
```

이전 CA의 `squid-ca.crl`, `index.txt`, `crlnumber`, `ca.sha256`이 `certs/`에 남아 있으면 `generate-ca.sh`는 실행을 거부합니다. 새 CA가 자기 CRL 데이터베이스로 시작하도록 하기 위해서입니다.

그다음 모든 클라이언트에 새 `squid-ca.crt`를 등록하고, 이전 CA는 제거합니다. Windows에서는 CRL도 교체합니다(이전 CRL 제거 후 새 `squid-ca.crl` 추가, [Windows 클라이언트: CRL](#windows-클라이언트-crl) 참고). 사이트별 인증서 DB는 시작할 때마다 새로 만들어지므로, 이전 CA로 만든 인증서가 남지 않습니다.

## 운영

| 작업 | 명령 |
|---|---|
| 시작 / compose 변경 반영 | `docker compose up -d` (투명 방식은 `-f docker-compose.intercept.yaml` 추가) |
| SquidStats 패널과 함께 시작 | [모니터링](#모니터링-squidstats-선택) 참고 |
| 중지 | `docker compose down` |
| `squid.conf`, `modes/*.conf` 또는 도메인 목록 다시 읽기 | `docker exec Squad-Proxy squid-openssl -k reconfigure` |
| 같은 작업, 검사 후 반영 | `./reload-squid-conf.sh check`(문법 검사만) 또는 `./reload-squid-conf.sh apply`(검사 후 다시 읽기). 둘 다 먼저 컨테이너가 현재 `./squid.conf`를 보고 있는지 확인합니다. `apply`는 검사를 통과할 때만 다시 읽게 하고, 그 뒤 Squid가 계속 실행 중인지 확인합니다. |
| 재시작 (`entrypoint.sh`도 다시 실행) | `docker compose restart` |
| 컨테이너 출력 | `docker logs Squad-Proxy` |
| 접근 / 캐시 로그 | `logs/access.log`, `logs/access_custom.log`, `logs/cache.log` |
| 이미지 빌드 | `./build-squid-docker-image.sh` (Docker Hub push 전에 확인을 묻습니다) |
| 로그 즉시 회전 | `docker exec Squad-Proxy logrotate -f -s /var/log/squid/.logrotate.status /etc/squid/logrotate.conf` |

**시작 스크립트:** 각 스크립트는 한 가지 구성의 파일로 `docker compose ... up -d --remove-orphans`를 실행합니다. 어느 디렉터리에서 실행해도 됩니다. `--remove-orphans`는 다른 구성에서 남은 SquidStats 컨테이너를 지웁니다.

| 스크립트 | Squid 방식 | SquidStats 패널 | Compose 파일 |
|---|---|---|---|
| `./run-squid.sh` | 명시적 (bridge 네트워크) | 없음 | `docker-compose.yaml` |
| `./run-squid-and-squidstats.sh` | 명시적 (bridge 네트워크) | 있음, `127.0.0.1:5000` | + `docker-compose.squidstats.yaml` |
| `./run-squid-intercept.sh` | 투명 (host 네트워크) | 없음 | + `docker-compose.intercept.yaml` |
| `./run-squid-intercept-and-squidstats.sh` | 투명 (host 네트워크) | 있음, 호스트의 `127.0.0.1:5000` (`SQUIDSTATS_LISTEN_HOST`로 변경 가능) | + 둘 다 |

스크립트는 iptables 규칙을 적용하지 않고(투명 방식, [투명 방식](#투명-방식-intercept) 참고), `.env`와 `squidstats.env`도 만들지 않습니다(패널, [모니터링](#모니터링-squidstats-선택) 참고).

**로그 회전:** 컨테이너 안의 logrotate가 `logs/`의 로그(`*.log`: `access.log`, `access_custom.log`, `cache.log`)를 하루 한 번 회전합니다. 실행은 cron이 `.env`의 `LOG_ROTATE_AT` 시각(기본 `00:00`, 컨테이너 시간대 `TIMEZONE` 기준)에 합니다. 현재 파일은 `.0`이 되고 이전 파일은 번호가 하나씩 올라가며, `LOG_ROTATE_KEEP`(기본 14)개의 이전 파일(`.0`–`.13`)을 남기고 가장 오래된 파일은 지웁니다. 이전 파일은 압축하지 않습니다. 이름을 바꾼 뒤 logrotate가 `squid-openssl -k rotate`를 실행해 Squid가 로그를 다시 열게 합니다. 이를 위해 `squid.conf`에 `logfile_rotate 0`이 필요합니다(아니면 Squid가 파일 이름을 한 번 더 바꾸므로, 컨테이너가 오류와 함께 종료합니다).

logrotate는 달력 날짜 기준으로 하루 최대 한 번 회전하고, 마지막 회전 날짜를 `logs/.logrotate.status`에 기록하므로 컨테이너를 다시 만들어도 날짜가 유지됩니다. 컨테이너가 기동할 때마다 한 번 더 실행되므로, `LOG_ROTATE_AT`에 컨테이너가 꺼져 있었다면 놓친 회전은 다음 기동 때 이루어집니다. 상태 파일이 없는 첫 기동에서는 날짜만 기록하므로 첫 회전은 다음 날입니다. 날짜 기준이므로 기동 시 회전이나 수동 회전(`logrotate -f`, 위 표 참고)도 그날의 회전으로 치며, 그날 예정된 회전은 다음 날로 넘어갑니다.

`LOG_ROTATE_AT=off`로 두면 자동 회전을 끕니다(cron도, 기동 시 회전도 없음). 예를 들어 호스트의 logrotate가 파일 이름을 바꾸고 `squid-openssl -k rotate`를 실행하는 경우입니다. 값을 바꾼 뒤에는 `docker compose up -d`로 반영하세요. 회전할 때마다 `docker logs`에 `Rotated logs`가 찍히고, logrotate 오류도 그곳에 나옵니다.

**접근 로그:** `squid.conf`에 `access_log` 줄이 두 개 있어 모든 요청이 두 파일에 함께 기록됩니다.

| 파일 | 형식 | 필드 |
|---|---|---|
| `access.log` | Squid 표준 native 형식(내장 `logformat squid`). 이 형식을 요구하는 도구용 | `시각 경과-ms 클라이언트 <캐시 결과>/<HTTP 상태> 바이트 메서드 URL 사용자 <가져온 방법>/<피어> 콘텐츠-타입` |
| `access_custom.log` | `squid.conf`의 `custom_logformat` | `로컬-시각 클라이언트 - 사용자 [메서드 URL HTTP/버전] 상태 바이트 "Referer" "User-Agent" <캐시 결과>:<가져온 방법>` |

하나만 남기려면 다른 `access_log` 줄을 지우고 `docker exec Squad-Proxy squid-openssl -k reconfigure`를 실행하세요.

**캐시 결과 읽는 법:** `access.log`에서는 네 번째 필드(`/` 앞), `access_custom.log`에서는 마지막 필드(`:` 앞)입니다.

| 값 | 의미 |
|---|---|
| `TCP_MISS` | 원 서버에서 가져왔습니다. 캐시 가능하면 저장됩니다. |
| `TCP_HIT` / `TCP_MEM_HIT` | 디스크 / 메모리 캐시에서 응답했습니다. |
| `TCP_REFRESH_*` | 캐시된 사본을 원 서버와 재검증했습니다. |
| `TCP_TUNNEL` | HTTPS를 복호화 없이 통과시켰습니다(기본 모드 또는 splice된 사이트). |
| `TCP_DENIED` | 접근 규칙에 의해 차단되었습니다. |
| `ORIGINAL_DST` | 투명 방식: 원래 목적지 주소로 전달했습니다. |

SSL-Bump에서 복호화된 HTTPS 연결은 `CONNECT` 줄 다음에 `GET https://...` 줄들이 기록됩니다.

## 모니터링 (SquidStats, 선택)

[SquidStats](https://github.com/kaelthasmanu/SquidStats)는 Squid의 `access.log`와 캐시 관리자(cache manager)를 읽어 사용자별 트래픽, 현재 연결, 캐시 통계를 보여 주는 외부 웹 패널(MIT 라이선스)입니다. `docker-compose.squidstats.yaml`이 Squid 옆에 이 패널을 띄웁니다. Squid만 쓸 때(`docker compose up -d`)는 기존과 같습니다.

### 패널 시작하기

**1. 설정 파일 만들기 (최초 1회)**

```bash
cp .env.template .env                       # SQUIDSTATS_VERSION: SquidStats 릴리스
cp squidstats.env.example squidstats.env    # 패널 비밀번호와 키
python3 -c 'import secrets; print(secrets.token_hex(32))'   # 두 번 실행: 아래 키마다 값 하나씩
```

`squidstats.env`를 고칩니다.

| 키 | 값 |
|---|---|
| `FIRST_PASSWORD` | 패널 `admin` 사용자의 비밀번호 |
| `SECRET_KEY` | 위 명령 출력 중 하나 |
| `JWT_SECRET_KEY` | 나머지 출력 |

두 파일 모두 git에서 제외됩니다. `.env`가 없으면 `set SQUIDSTATS_VERSION in .env (cp .env.template .env)`를 출력하고 기동하지 않습니다.

**2. Squid와 패널 기동**

```bash
docker compose -f docker-compose.yaml -f docker-compose.squidstats.yaml up -d
```

- 첫 기동 때 `SQUIDSTATS_VERSION`의 릴리스로 SquidStats 이미지를 빌드합니다(약 2분). 이후에는 만들어 둔 이미지를 씁니다.
- **다른 릴리스로 바꾸기:** `.env`의 `SQUIDSTATS_VERSION`을 바꾸고 다시 기동합니다. 이 값 하나가 빌드할 릴리스와 이미지 태그(`squidstats:<버전>`)를 함께 정하므로, 새 릴리스가 자동으로 빌드됩니다.
- Squid 컨테이너도 다시 만들어지므로 몇 초 동안 프록시가 끊깁니다.

**3. 패널 열기**

- Docker 호스트에서 `http://127.0.0.1:5000`(`.env`의 `SQUIDSTATS_PUBLISH_HOST`, `SQUIDSTATS_PORT`). 대시보드는 로그인 없이 보입니다.
- **Admin** 화면: 사용자 `admin`, 비밀번호 `FIRST_PASSWORD`.
- `FIRST_PASSWORD`는 첫 기동 때 `admin` 사용자를 만들 때 **한 번만** 쓰입니다. 나중에 바꿔도 적용되지 않으니, 비밀번호는 패널에서 바꾸세요. 지금 값으로 처음부터 다시 하려면 패널을 멈추고 `squidstats-data/`를 지운 뒤(수집한 통계도 함께 지워짐) 다시 기동합니다.

### 명령

패널을 쓰는 동안에는 모든 `docker compose` 명령에 **두 파일을 함께** 지정합니다. 두 번째 파일 없이 실행하면 패널 포트가 빠진 채로 Squid가 다시 만들어집니다.

| 작업 | 명령 |
|---|---|
| 기동, 또는 변경 적용 | `./run-squid-and-squidstats.sh`, 또는 `docker compose -f docker-compose.yaml -f docker-compose.squidstats.yaml up -d` |
| Squid와 패널 중지 | `docker compose -f docker-compose.yaml -f docker-compose.squidstats.yaml down` |
| 패널만 재시작 | `docker restart Squad-Proxy-Stats` |
| 패널 출력 보기 | `docker logs Squad-Proxy-Stats` |
| Squid만 쓰도록 되돌리기 | `./run-squid.sh` |

`docker compose ...`만 입력하려면 `.env`에서 다음 줄의 주석을 풉니다.

```
COMPOSE_FILE=docker-compose.yaml:docker-compose.squidstats.yaml
```

### 패널에서 보이는 것

| 보이는 것 | 이유 |
|---|---|
| **Squid Server: N/A** | `squid.conf`가 Squid 버전을 숨기는데(`httpd_suppress_version_string on`, `reply_header_access Server deny all`), 패널은 그 헤더에서 버전을 읽습니다. 통계에는 영향이 없습니다. |
| **Squid**, **Web** 버튼 | Squid / SquidStats 업데이트 기능입니다. 이 구성에서는 아무 일도 하지 않습니다. SquidStats 이미지에 `squid` 프로그램과 `.git` 디렉터리가 없기 때문입니다. 실행 중인 Squid에는 영향이 없습니다. |
| Squid 설정 화면(ACL, 사용량 제한, delay pool, 사용자 차단, reload) | 동작하지 않습니다. `squid.conf`와 로그를 읽기 전용으로 붙여서 패널은 모니터링만 합니다. 설정은 `squid.conf`를 직접 고치고 `docker exec Squad-Proxy squid-openssl -k reconfigure`로 반영합니다. |
| PDF 보고서 | 동작합니다. 릴리스 이미지에 빠진 라이브러리를 빌드할 때 추가합니다. |

### 연결 방식

SquidStats는 Squid 컨테이너의 네트워크를 함께 쓰므로 캐시 관리자에 `127.0.0.1:<SQUID_PORT>`(기본 13128)로 접속합니다. 이 주소는 `squid.conf`가 이미 허용합니다(`http_access allow localhost manager`). 다른 곳에서는 여전히 캐시 관리자에 접근할 수 없습니다. 패널은 `logs/access.log`(표준 형식)를 읽고, 자체 DB는 `squidstats-data/`에 둡니다.

패널 포트는 기본적으로 `127.0.0.1`에만 게시됩니다. 다른 장비에서 열려면(`.env`의 `SQUIDSTATS_PUBLISH_HOST=0.0.0.0` 또는 특정 호스트 주소) 먼저 강한 비밀번호를 지정하세요. 패널은 외부 애플리케이션이며, 이 저장소는 그 접근 제어를 테스트하지 않습니다.

**투명 방식:** 이때도 패널은 Squid의 네트워크를 함께 쓰며, 그 네트워크가 호스트 네트워크입니다. 여기서는 포트 게시가 적용되지 않으므로 패널이 대기할 주소를 `SQUIDSTATS_LISTEN_HOST`로 지정하고(기본값 `0.0.0.0`, 호스트의 모든 인터페이스), 투명 방식 override는 마지막에 지정합니다.

```bash
SQUIDSTATS_LISTEN_HOST=127.0.0.1 docker compose -f docker-compose.yaml \
  -f docker-compose.squidstats.yaml -f docker-compose.intercept.yaml up -d
```

테스트는 대기 주소와 이 파일 조합을 확인하지만, 실제 host 네트워크 기동은 확인하지 않습니다(호스트 포트를 쓰게 되므로).

## 테스트

`tests/`의 통합 테스트는 실제 `docker-compose.yaml` 서비스를 모드별로 띄우고, 컨테이너에서 실제 클라이언트 요청을 보냅니다.

**요구 사항:** Docker와 Compose v2, [uv](https://docs.astral.sh/uv/), `bash`, `openssl`, 인터넷 연결. 테스트는 `cdn.jsdelivr.net`, `deb.debian.org`, `example.com`, `expired.badssl.com`에 요청을 보냅니다.

```bash
uv sync                          # 최초 1회: pytest가 들어 있는 .venv 생성
uv run pytest                    # 전체 테스트 (약 6분, 첫 실행은 이미지 약 1.5GB를 받고 SquidStats 이미지를 빌드하느라(약 2분) 더 걸림)
uv run pytest -m "not clients and not squidstats"   # 클라이언트 이미지 검사와 SquidStats 검사 제외 (추가 이미지 내려받기·빌드 없음, 약 4~5분)
uv run pytest tests/test_off.py  # 파일 하나만
```

**격리:** 테스트는 전용 Compose 프로젝트 `test-squid-proxy-docker`와 전용 네트워크(이름이 `test-squid-proxy-docker-`로 시작), 임시 캐시·로그·CA·도메인 목록을 쓰며, 호스트 포트를 공개하지 않습니다. 실행을 시작할 때 중단된 이전 실행이 이 이름들로 남긴 것을 먼저 지우므로, 테스트를 동시에 두 개 실행하지 마세요. 테스트는 로컬 `squid.conf`와 `.env`가 아니라 `squid.conf.template`과 `.env.template`을 씁니다. 실행 중인 `Squad-Proxy`, 저장소의 `certs/`·`data/`·`logs/`, 호스트 iptables는 건드리지 않습니다. 컨테이너와 네트워크는 끝나면 삭제됩니다.

| 파일 | 확인하는 내용 |
|---|---|
| `test_config.py` | 스크립트 문법. `docker-compose.yaml`, 투명 방식 override(host 네트워크, 포트 없음), SquidStats overlay(네트워크 공유, 패널 포트는 기본적으로 127.0.0.1에만, `EXPOSE` 없음, `SQUIDSTATS_PORT`·`SQUIDSTATS_PUBLISH_HOST`·`SQUIDSTATS_DATA_DIR` 반영. 투명 방식 override와 함께면 게시 포트 없음, 지정한 대기 주소), 테스트 override의 유효성. `.env`가 없으면 설정이 `.env.template`과 같은 기본값을 갖는지, env 파일의 값이 `SQUID_PORT`(같은 번호로 공개, 패널 포트 포함)와 캐시·로그 디렉터리(패널의 로그 마운트 포함)까지 Squid 서비스에 반영되는지, 경로 대신 이름을 넣으면 `refers to undefined volume`으로 멈추는지. `SQUIDSTATS_VERSION` 하나가 빌드할 릴리스와 이미지 태그를 함께 정하고, 값이 없으면 overlay가 멈추는지. 로컬 파일(`.env`, `squidstats.env`, `squidstats-data/`)과 `certs/`의 CA·CRL 파일이 git에서 제외되는지 |
| `test_ca.py` | `generate-ca.sh`: CA 확장, 키 권한 `600`, 10년 이상 유효기간, 덮어쓰기 거부 |
| `test_crl.py` | `generate-crl.sh`(`generate-ca.sh`가 실행하는 경우 포함): `certs/`에 정확히 여섯 파일. CA로 검증되고 CA 키를 가리키며, 번호 1이고 기본으로 `nextUpdate`가 CA 만료 직전인 DER CRL(더 긴 일수는 경고). `ca.sha256`에 CA 지문. 파일 권한. 갱신 시 CA와 폐기 기록 유지(테스트 폐기 항목이 계속 포함됨), CRL 번호 증가, 작업 파일 없음. CRL 파일이 없는 기존 CA에 파일 생성. `ca.sha256` 없는 기존 데이터베이스는 그 CRL이 CA로 검증되면 이어서 사용. 아무것도 바꾸지 않고 거부: 일부만 있는 데이터베이스, 다른 CA의 데이터베이스, `ca.sha256`도 이 CA의 CRL도 없는 데이터베이스, 잘못된 일수, CA 없음, `cRLSign` 없는 CA, 맞지 않는 CA 키. 이전 CA의 CRL 파일이 남아 있으면 `generate-ca.sh` 거부 |
| `test_errors.py` | 잘못된 `SSL_BUMP_MODE`, `LOG_ROTATE_AT`, `LOG_ROTATE_KEEP`, 세 포트 설정 중 어느 하나의 잘못된 값(범위 밖, 숫자 아님), 같은 포트 두 개, CA 없는 `bump`가 모두 명확한 메시지와 함께 종료 |
| `test_off.py` | CA 없이 기동. HTTP 캐시. HTTPS는 원래 인증서로 터널. 요청이 `access.log`(표준 형식)와 `access_custom.log`(사용자 정의 형식)에 함께 기록됨. `reconfigure` 정상. 캐시 관리자(`mgr:info`)는 localhost에서만 응답 |
| `test_bump.py` | CA 없는 클라이언트는 거부. HTTPS 복호화·캐시. 원 서버 인증서 오류 시 503. splice 목록 우선 |
| `test_splice.py` | bump 목록만 복호화 |
| `test_ports.py` | 8443 포트는 기본 거부, `squid.conf.template` 샘플 주석 해제 시 허용. 다른 `SQUID_PORT`를 주면 `off`, `bump` 모드에서 명시적 프록시 포트가 옮겨지고 13128은 닫힘 |
| `test_intercept.py` | `off`·`bump` 모드에서 `iptables-intercept.example.sh`: 게이트웨이 클라이언트와 로컬 트래픽이 가로채지고 캐시됨, 투명 방식 포트 직접 접속 차단, `BYPASS_DST` 목적지(기본 127.0.0.1)는 가로채지 않음 |
| `test_intercept_ports.py` | `.env`의 기본값이 아닌 포트: Squid가 그 포트에서 대기하고, `iptables-intercept.example.sh`가 `.env`에서 읽어(파일이 없으면 기본값, 환경 변수가 우선) 그 포트로 리디렉트하며, 게이트웨이 클라이언트가 가로채지는지. 잘못되거나 같은 포트면 규칙을 추가하기 전에 스크립트가 멈추는지 |
| `test_policy_route.py` | `iptables-policy-route.example.sh`: 게이트웨이 컨테이너 뒤의 프록시 설정 없는 클라이언트가 별도 Squid 컨테이너를 거침. Squid가 클라이언트 LAN에 있는 경우(`off`, `bump`)와 별도 네트워크에 있는 경우(`off`). Squid가 클라이언트 자신의 주소를 보고 `ORIGINAL_DST`를 기록하며 캐시함. 규칙 순서, `BYPASS_DST` 기본값과 `none`, 다시 실행하면 규칙을 바꾸는지, `status`(`ip_forward`가 꺼진 경우 포함)와 `remove`, 잘못된 값이면 규칙을 추가하기 전에 멈추는지도 확인 |
| `test_logrotate.py` | logrotate가 로그 이름을 바꾸고 포그라운드로 도는 Squid가 로그를 다시 엶, 놓친 날은 기동 시 한 번만 회전함, `LOG_ROTATE_AT` 시각에 매일 회전이 실행됨(테스트가 최대 약 2분 기다림), `LOG_ROTATE_KEEP`개의 이전 파일을 남김, `off`이면 cron을 띄우지 않음, 자동 회전이 켜져 있을 때 `logfile_rotate 0`이 없는 `squid.conf`는 오류와 함께 종료 |
| `test_restart.py` | Squid가 정상 종료 없이 강제 종료된 뒤(Windows 재부팅, Docker Desktop 재시작과 같은 상황) 같은 컨테이너가 다시 기동해 요청을 처리함. 남아 있는 PID 파일 때문에 멈추지 않음 |
| `test_clients.py` (마커 `clients`) | README의 클라이언트 절차를 실제 이미지에서 확인: Ubuntu(`update-ca-certificates`, apt 프록시), Rocky 9(`update-ca-trust`, dnf 프록시), Node.js(`NODE_EXTRA_CA_CERTS`), Python(`PIP_CERT`, `REQUESTS_CA_BUNDLE`), Java(`keytool`). 이미지 약 1.5 GB를 내려받습니다. |
| `test_squidstats.py` (마커 `squidstats`) | 실제 Squid 서비스와 SquidStats overlay: 패널이 응답함, 캐시 관리자를 거부당하지 않고 읽음, 오류 로그가 없음, PDF 보고서를 만들 수 있음, `SQUIDSTATS_LISTEN_HOST=127.0.0.1`이면 공유 네트워크 안에서만 패널에 접속됨, 다른 `SQUIDSTATS_PORT`를 주면 패널 포트가 옮겨짐, 다른 클라이언트에게는 캐시 관리자가 여전히 닫혀 있음. 첫 실행은 GitHub에서 이미지를 빌드합니다(약 2분). |
| `test_changelog.py` | 가짜 Git 이력으로 `scripts/generate_changelog.py` 확인 (Docker 불필요) |
| `test_release.py` | `scripts/check_release.py`: 허용하는 태그 형식, wheel과 source distribution의 이름(`pyproject.toml`에서 읽음)·버전 검사 (Docker 불필요) |
| `test_publish_release.py` | 가짜 `git`·`gh` 명령으로 `scripts/publish_release.py` 확인: 릴리스 노트, 이전 릴리스 기준, asset, 게시를 멈추는 검사 (Docker 불필요) |

다루지 않는 것: 컨테이너로 실행할 수 없는 Windows, macOS, Firefox, 그리고 실제 호스트에서 `network_mode: host`로 띄우는 경우. 정책 라우팅 테스트는 별도 장비나 VM이 아니라 Docker 네트워크 위의 컨테이너로 합니다.

## 릴리스와 CHANGELOG

`CHANGELOG.md`는 Git에 두지 않습니다. 태그를 GitHub에 push하면 workflow `.github/workflows/release.yml`이 `scripts/generate_changelog.py`로 그 태그 기준의 `CHANGELOG.md`를 생성하고, `scripts/publish_release.py`가 만드는 해당 태그의 GitHub Release에 첨부합니다. Docker 이미지는 지금처럼 `build-squid-docker-image.sh`로 직접 빌드하고 push합니다.

- **릴리스**는 `1.1.0` 같은 태그입니다. `scripts/check_release.py`는 `v1.1.0`과 pre-release `1.1.0a1`, `1.1.0b1`, `1.1.0rc1`도 허용하며, pre-release는 GitHub pre-release로 게시됩니다. 그 밖의 태그는 workflow가 릴리스를 만들지 않고 실패합니다.
- `CHANGELOG.md`에는 push한 태그까지의 릴리스 태그마다 한 섹션이 최신순으로 들어갑니다. 각 섹션에는 merge가 아닌 커밋이 최신순으로 나열되며, `CHANGELOG.md`만 바꾼 커밋은 제외됩니다. 날짜는 태그 날짜(UTC)입니다. 링크는 `origin` 원격 저장소의 GitHub 주소를 가리킵니다.
- 릴리스 노트에는 마지막으로 게시된 GitHub Release 이후의 전체 커밋 메시지가 들어갑니다(첫 릴리스는 전체 이력). 이미 있는 릴리스는 바꾸지 않습니다.

**새 버전 릴리스** (예: `1.1.0`):

```bash
git tag -a 1.1.0 -m 1.1.0 && git push origin 1.1.0
```

**로컬에서 `CHANGELOG.md` 생성** (이미 있는 태그): `uv run python scripts/generate_changelog.py 1.1.0`. 태그 없이 실행하면 도움말만 출력하고 아무것도 쓰지 않습니다. 이 파일은 커밋하지 않습니다. `.gitignore`가 제외합니다.

## 문제 해결

| 증상 | 원인 / 해결 |
|---|---|
| 컨테이너 종료: `ERROR: SSL_BUMP_MODE must be 'off', 'splice' or 'bump'` | `.env`의 값을 고치세요. |
| 컨테이너 종료: `ERROR: LOG_ROTATE_AT must be HH:MM (00:00-23:59) or 'off'` | 시는 두 자리로 쓰세요. 예: `3:00`이 아니라 `03:00` |
| 컨테이너 종료: `ERROR: LOG_ROTATE_AT needs 'logfile_rotate 0' in squid.conf` | `squid.conf`가 이전 템플릿에서 복사된 것입니다. `logfile_rotate 0`으로 바꾸고(`squid.conf.template` 참고) `docker compose up -d`를 실행하세요. |
| 컨테이너 종료: `ERROR: SQUID_PORT must be a port number 1-65535` (또는 `SQUID_INTERCEPT_HTTP_PORT`, `SQUID_INTERCEPT_HTTPS_PORT`) | `.env`의 그 값을 고치세요. 앞에 0이 없는 숫자여야 합니다. |
| 컨테이너 종료: `ERROR: SQUID_PORT, SQUID_INTERCEPT_HTTP_PORT and SQUID_INTERCEPT_HTTPS_PORT must be different` | `.env`에서 세 포트를 서로 다른 번호로 지정하세요. |
| 컨테이너 종료: `ERROR: /etc/squid/certs/squid-ca.crt not found` | `splice`/`bump`에는 CA가 필요합니다. `./generate-ca.sh`를 실행하거나 `SSL_BUMP_MODE=off`로 바꾸세요. |
| Windows `curl.exe`(또는 다른 Schannel 프로그램): `squid-ca.crt`가 `Root`에 있는데도 `CRYPT_E_NO_REVOCATION_CHECK (0x80092012)` | CRL이 설치되지 않았거나(확인된 원인) 만료되었습니다(테스트하지 않음). 최신 `certs/squid-ca.crl`을 `certutil -addstore -f CA squid-ca.crl`로 설치하세요. `nextUpdate`가 지났으면 먼저 `./generate-crl.sh`로 갱신합니다. [Windows 클라이언트: CRL](#windows-클라이언트-crl) 참고. 확인을 끄지는 마세요(`curl --ssl-no-revoke`). |
| `generate-crl.sh`: `ERROR: ./certs/index.txt or ./certs/crlnumber is missing` | CRL 데이터베이스가 불완전합니다. 빠진 파일을 백업에서 복원하세요. `crlnumber`를 새로 만들면 CRL 번호가 재사용되고, `index.txt`를 새로 만들면 폐기 기록이 사라집니다. |
| `generate-crl.sh`: `ERROR: the CRL database in ./certs belongs to another CA` | `ca.sha256`이 `squid-ca.crt`가 아닌 다른 CA를 가리킵니다. 이전 CRL 파일을 옮기지 않고 CA를 교체했거나, `certs/`에 다른 CA 파일이 있습니다. 아무것도 바뀌지 않았습니다. [CA 교체](#ca-교체) 참고 |
| `generate-crl.sh`: `ERROR: ... exist without ./certs/ca.sha256, and no ./certs/squid-ca.crl signed by ./certs/squid-ca.crt ...` | `index.txt`와 `crlnumber`는 있지만 어느 CA의 것인지 보여 줄 것이 없습니다. 그 데이터베이스로 만든 `squid-ca.crl`을 되돌려 놓고 다시 실행하세요. |
| `generate-ca.sh`: `ERROR: ... already exists (from a previous CA)` | 이전 CA의 CRL 파일이 `certs/`에 남아 있습니다. [CA 교체](#ca-교체)처럼 옮겨 두세요. |
| 클라이언트 오류: `self signed certificate in certificate chain` / `unable to get local issuer certificate` | SSL-Bump가 켜져 있는데 해당 클라이언트나 도구가 CA를 신뢰하지 않습니다. [CA 신뢰 등록](#클라이언트에-ca-신뢰-등록)을 참고하세요. |
| CA를 등록했는데도 특정 앱만 프록시를 거치면 실패 | 인증서 고정을 쓰는 앱일 가능성이 큽니다. 그 앱의 도메인을 `ssl-splice-domains.list`에 추가하고 reconfigure 하세요. |
| `403`, 로그에 `TCP_DENIED` | 허용되지 않은 포트이거나([비표준 포트](#비표준-포트를-쓰는-사이트)), 클라이언트 IP가 사설 대역이 아닙니다(`squid.conf`의 `localnet` ACL). |
| 특정 HTTPS 사이트만 `503` (SSL-Bump) | 원 서버의 인증서가 잘못되었습니다(만료, 이름 불일치, 신뢰할 수 없음). Squid가 의도적으로 거부한 것입니다. |
| HTTPS가 전혀 캐시되지 않음 | `off` 모드와 splice된 사이트(`TCP_TUNNEL`)에서는 정상 동작입니다. HTTPS를 캐시하려면 SSL-Bump를 쓰세요. |
| 항상 `TCP_MISS` | 캐시할 수 없는 응답이거나(`Cache-Control: no-store/private`), 만료 헤더가 없는 `?` 포함 URL입니다(`squid.conf`가 이런 URL에는 기본 유효기간을 주지 않음). |
| 투명 방식: Squid로 트래픽이 오지 않음 | `NetworkMode`가 `host`인지, `sudo iptables -t nat -S`로 규칙이 있는지 확인하세요. |
| `Bind for 0.0.0.0:13128 failed` / address in use | 다른 프로세스가 포트(13128 또는 지정한 포트)를 쓰고 있습니다. `.env`에서 다른 포트를 고르거나 그 프로세스를 멈추세요. `ss -ltnp \| grep 1312`로 확인하세요. |

## 보안 주의 사항

- 사설망과 localhost 클라이언트만 프록시를 쓸 수 있습니다(`localnet` ACL). 프록시 포트(`SQUID_PORT`, 기본 13128)를 인터넷에 노출하지 마세요.
- `access.log`와 `access_custom.log`에는 클라이언트가 요청한 URL이 기록됩니다. 호스트와 `logs/` 접근을 제한하세요.
- **SSL-Bump 사용 시:**
  - **`certs/squid-ca.key`를 보호하세요.** 이 키를 가진 사람은 이 CA를 신뢰하는 모든 클라이언트에 대해 어떤 HTTPS 사이트든 위장할 수 있습니다. 권한 `600`으로 생성되고 git에서 제외됩니다. 클라이언트에는 절대 복사하지 마세요. `generate-crl.sh`는 CRL 서명에 이 키를 읽습니다. CRL(`squid-ca.crl`)은 공개해도 되며, `index.txt`, `crlnumber`, `ca.sha256`은 프록시 호스트에 두고(권한 `600`) 키와 함께 백업합니다.
  - **복호화된 트래픽은 프록시 안에서 평문입니다.** 비밀번호와 쿠키도 포함되며, 쿼리 문자열까지 포함한 전체 HTTPS URL이 `access.log`와 `access_custom.log`에 기록됩니다.
  - 민감한 사이트(은행, 의료, 개인 메일)는 `ssl-splice-domains.list`에 넣거나, 특정 사이트만 캐시하면 된다면 `SSL_BUMP_MODE=splice`를 쓰세요.
  - 원 서버 인증서는 검증됩니다. `sslproxy_cert_error allow all`처럼 검증을 끄는 설정은 넣지 마세요.

## 제약 사항

- `off` 모드에서는 HTTPS가 캐시되지 않습니다. HTTPS 캐시는 SSL-Bump로만 가능합니다.
- 캐시 가능한 응답만 캐시됩니다. 개인화되거나 인증이 필요한 콘텐츠는 보통 캐시되지 않습니다.
- SSL-Bump는 모든 클라이언트가 CA를 신뢰해야 합니다. 인증서 고정을 쓰는 앱은 복호화할 수 없으므로 splice해야 합니다.
- 투명 방식은 TCP만 처리합니다. HTTP/3(QUIC, UDP 443)는 리디렉트되지 않고 프록시를 우회합니다.
- 투명 방식은 Linux 호스트의 host 네트워크와, 직접 관리하는 iptables 규칙이 필요합니다.
- Squid를 다른 호스트에 둘 때는 Squid 호스트가 게이트웨이와 같은 서브넷에 있어야 합니다. 터널(GRE) 예시는 없습니다.
- 이미지 자체의 `CMD`(`Dockerfile`)는 `entrypoint.sh`를 실행하지 않으므로 모드를 선택하지 않습니다. 반드시 `docker compose`로 시작하세요.
