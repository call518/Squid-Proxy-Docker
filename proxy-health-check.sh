#!/usr/bin/env bash
# Health check for the Squid proxy (Squid-Proxy-Docker), plus Mihomo and the
# Windows certificate event logs where they exist.
# Read-only: changes no configuration. The active tests send real requests
# through the proxies; they appear in the proxies' logs.
# Requires: Bash 4+, docker, awk, curl, openssl (host), systemd for Mihomo.
set -uo pipefail
export LC_ALL=C

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
WIN_SCRIPT="$SCRIPT_DIR/proxy-health-check-windows.ps1"

usage() {
    cat <<'HELP'
사용법: ./proxy-health-check.sh [옵션]

옵션
  --minutes N        직전 N분의 로그를 분석 (1-10080, 기본 30)
  --container ID     Squid 컨테이너 이름 또는 ID
                     (기본: Compose 서비스 squid-container, 없으면 SQUID_PORT를 공개한 컨테이너)
  --logs-only        실제 통신 테스트(HTTPS 경유, Splice 인증서 확인) 생략
  --windows          Windows 인증서 이벤트(Schannel, CAPI2) 점검
                     WSL에서는 powershell.exe로 이 PC의 이벤트 로그를 읽음.
                     그 밖의 호스트에서는 Windows 클라이언트에서
                     proxy-health-check-windows.ps1을 직접 실행하도록 안내
  -h, --help         도움말

환경 변수
  SQUID_PORT=13128         Squid 명시적 프록시 포트
  SQUID_CONTAINER=         --container와 같음
  MIHOMO_UNIT=mihomo       Mihomo systemd 유닛. 없으면 Mihomo 점검은 해당 없음
  MIHOMO_PORT=7890         Mihomo HTTP 프록시 포트
  MIHOMO_WARN_MAX=5        이 건수 이상의 Mihomo 경고·오류 로그를 경고로 판정
  PROBE_URL=https://www.gstatic.com/generate_204   경유 테스트 URL (HTTP 204 기대)
  NO_COLOR=1               색상 끄기

종료 코드
  0 이상 없음 · 1 확인 필요 또는 점검 불가 · 2 실제 통신 테스트 실패 · 64 잘못된 인수

로그 집계는 장애를 확정하는 근거가 아닙니다. 로그는 현재 파일과,
기간이 걸치면 직전에 회전된 .0 파일까지 읽습니다.
HELP
}

die_usage() { printf 'ERROR: %s\n\n' "$1" >&2; usage >&2; exit 64; }

mins=30
container=${SQUID_CONTAINER:-}
sp=${SQUID_PORT:-13128}
mihomo_unit=${MIHOMO_UNIT:-mihomo}
mp=${MIHOMO_PORT:-7890}
mihomo_warn_max=${MIHOMO_WARN_MAX:-5}
probe_url=${PROBE_URL:-https://www.gstatic.com/generate_204}
active=1
win=0
while (($#)); do
    case "$1" in
        -h|--help) usage; exit 0 ;;
        --logs-only) active=0 ;;
        --windows) win=1 ;;
        --minutes|--container)
            (($# >= 2)) || die_usage "$1 needs a value"
            if [[ $1 == --minutes ]]; then mins=$2; else container=$2; fi
            shift ;;
        *) die_usage "unknown option: $1" ;;
    esac
    shift
done
[[ $mins =~ ^[1-9][0-9]{0,4}$ ]] && ((mins <= 10080)) || die_usage "--minutes must be 1-10080 (got '$mins')"
for v in "$sp" "$mp"; do
    [[ $v =~ ^[1-9][0-9]{0,4}$ ]] && ((v <= 65535)) || die_usage "port must be 1-65535 (got '$v')"
done
[[ $mihomo_warn_max =~ ^[0-9]{1,6}$ ]] || die_usage "MIHOMO_WARN_MAX must be a number (got '$mihomo_warn_max')"
[[ $container =~ ^([a-zA-Z0-9][a-zA-Z0-9_.-]*)?$ ]] || die_usage "invalid container name '$container'"

# --- Output ----------------------------------------------------------------
if [[ -t 1 && -z ${NO_COLOR:-} ]]; then
    C_OK=$'\e[32m' C_WARN=$'\e[33m' C_FAIL=$'\e[31m' C_INFO=$'\e[36m'
    C_DIM=$'\e[2m' C_B=$'\e[1m' C_0=$'\e[0m'
else
    C_OK='' C_WARN='' C_FAIL='' C_INFO='' C_DIM='' C_B='' C_0=''
fi
RULE='════════════════════════════════════════════════════════════════════════'
THIN='────────────────────────────────────────────────────────────────────────'

# pad TEXT WIDTH: TEXT padded with spaces to WIDTH terminal columns. Counts
# bytes (LC_ALL=C); a non-ASCII character is taken as 3 bytes, 2 columns
# (Hangul).
pad() {
    local s=$1 w=$2 t d
    t=${s//[ -~]/}
    d=$((${#s} - ${#t} + ${#t} * 2 / 3))
    printf '%s%*s' "$s" $((w > d ? w - d : 0)) ''
}
tag() {
    case $1 in
        OK) printf '%s[ OK ]%s' "$C_OK" "$C_0" ;;
        WARN) printf '%s[WARN]%s' "$C_WARN" "$C_0" ;;
        FAIL) printf '%s[FAIL]%s' "$C_FAIL" "$C_0" ;;
        INFO) printf '%s[INFO]%s' "$C_INFO" "$C_0" ;;
        NA) printf '%s[ -- ]%s' "$C_DIM" "$C_0" ;;
    esac
}
section() { printf '\n%s%s%s\n%s%s%s\n' "$C_B" "$1" "$C_0" "$C_DIM" "$THIN" "$C_0"; }
kv() { printf '  %s %s\n' "$(pad "$1" 22)" "$2"; }
note() { printf '  %s%s%s\n' "$C_DIM" "$1" "$C_0"; }
subhead() { printf '\n  %s\n' "$1"; }
# table_rows: "COUNT|TEXT" lines on stdin, largest first, at most $1 rows.
table_rows() {
    sort -t'|' -k1,1nr | head -n "$1" | while IFS='|' read -r n text; do
        printf '    %7d  %s\n' "$n" "$text"
    done
}

rc=0
n_ok=0 n_warn=0 n_fail=0 n_na=0
issues=()
# check STATUS LABEL DETAIL: print one result row and count it.
check() {
    local st=$1 label=$2 detail=${3:-}
    case $st in
        OK) ((n_ok++)) ;;
        WARN) ((n_warn++)); ((rc < 1)) && rc=1; issues+=("$st|$label|$detail") ;;
        FAIL) ((n_fail++)); rc=2; issues+=("$st|$label|$detail") ;;
        NA) ((n_na++)) ;;
    esac
    printf '  %s %s %s\n' "$(tag "$st")" "$(pad "$label" 26)" "$detail"
}

now=$(date +%s)
since=$((now - mins * 60))

# --- Squid container -------------------------------------------------------
find_container() {
    local ids
    command -v docker >/dev/null || return 1
    ids=$(timeout 10 docker ps -q --filter label=com.docker.compose.service=squid-container 2>/dev/null)
    [[ -n $ids ]] || ids=$(timeout 10 docker ps -q --filter "publish=$sp" 2>/dev/null)
    [[ $ids =~ ^[0-9a-f]+$ ]] && printf '%s' "$ids"
}
[[ -n $container ]] || container=$(find_container) || container=''
squid_name='' bump_mode='' container_note='찾지 못함'
if [[ -n $container ]]; then
    if squid_name=$(docker inspect -f '{{if .State.Running}}{{.Name}}{{end}}' "$container" 2>/dev/null) \
            && [[ -n $squid_name ]]; then
        squid_name=${squid_name#/}
        bump_mode=$(docker exec "$container" printenv SSL_BUMP_MODE 2>/dev/null) || bump_mode='off'
    else
        container_note="'$container' 없음 또는 실행 중 아님"
        container=''
    fi
fi

# --- Header ----------------------------------------------------------------
printf '%s\n  %s프록시 상태 점검 보고서%s\n%s\n' "$RULE" "$C_B" "$C_0" "$RULE"
kv '점검 시각' "$(date -d "@$now" '+%Y-%m-%d %H:%M:%S %Z')"
kv '분석 기간' "직전 ${mins}분 ($(date -d "@$since" '+%m-%d %H:%M') ~ $(date -d "@$now" '+%m-%d %H:%M'))"
kv '점검 범위' "$( ((active)) && echo '로그 분석 + 실제 통신 테스트' || echo '로그 분석만 (--logs-only)')$( ((win)) && echo ' + Windows 이벤트')"
if [[ -n $squid_name ]]; then
    kv 'Squid 컨테이너' "$squid_name (${container:0:12}) · SSL_BUMP_MODE=$bump_mode"
else
    kv 'Squid 컨테이너' "$container_note"
fi

# Lines of the given logs in the container: the current file, and the
# rotated .0 file when it was written within the period.
read_logs() {
    docker exec "$container" sh -c '
        since=$1; shift
        for f in "$@"; do
            [ -f "$f.0" ] && [ -n "$(find "$f.0" -newermt "@$since" 2>/dev/null)" ] && cat "$f.0"
            [ -f "$f" ] && cat "$f"
        done' sh "$since" "$@"
}

# --- 1. access.log ---------------------------------------------------------
section '1. Squid 접근 로그 (access.log)'
tunnels=''
if [[ -z $container ]]; then
    check WARN 'Squid 컨테이너' "${container_note}. --container로 지정"
else
    # Squid native format: time elapsed client code/status bytes method URL ...
    # Output lines: M|key|value (metrics), T|table|count|text, U|host|count (tunnels).
    if acc=$(read_logs /var/log/squid/access.log | awk -v s="$since" -v e="$now" '
        function host(u) {
            u = tolower(u); sub(/^[a-z]+:\/\//, "", u); sub(/[\/?#].*/, "", u); sub(/^.*@/, "", u)
            return (u ~ /^[a-z0-9._:-]+$/ && length(u) <= 253) ? u : "(unknown)"
        }
        $1 ~ /^[0-9]+[.][0-9]+$/ && $1 + 0 >= s && $1 + 0 <= e + 1 {
            n++; split($4, a, "/"); tag = a[1]; code = a[2]; m = $6; h = host($7)
            if (code == 101) ws++
            # Certificates Squid fetches itself (SSL-Bump): client "-".
            if ($3 == "-" && m == "GET" && tolower($7) ~ /[.](crt|cer|der)([?]|$)/) {
                if (code == 200) certok++; else { certbad++; T["certfail|" code " " h]++ }
            }
            if (tag == "TCP_TUNNEL" && m == "CONNECT") U[h]++
            # In bump mode a denied CONNECT is followed by the bumped request
            # answered with the error page (NONE_NONE/403): count the denial once.
            if (tag == "NONE_NONE" && code == 403 && m != "CONNECT") next
            if (tag ~ /DENIED/) { denied++; T["denied|" h]++; next }
            if (m == "CONNECT" && tag ~ /ABORTED/) { aborted++; T["aborted|" h]++; next }
            if (code ~ /^5/) { c5++; T["5xx|" code " " h]++; next }
            if (code ~ /^4/) c4++
        }
        END {
            printf "M|n|%d\nM|ws|%d\nM|certok|%d\nM|certbad|%d\nM|denied|%d\nM|aborted|%d\nM|c5|%d\nM|c4|%d\n",
                n, ws, certok, certbad, denied, aborted, c5, c4
            for (k in T) { split(k, p, "|"); print "T|" p[1] "|" T[k] "|" p[2] }
            for (h in U) print "U|" h "|" U[h]
        }'); then
        declare -A M=()
        while IFS='|' read -r _ k v; do M[$k]=$v; done < <(grep '^M|' <<<"$acc")
        rows() { grep "^T|$1|" <<<"$acc" | cut -d'|' -f3-; }
        tunnels=$(grep '^U|' <<<"$acc" | cut -d'|' -f2-)

        kv '전체 요청' "${M[n]}건"
        kv 'WebSocket 연결 (101)' "${M[ws]}건"
        kv '인증서 자동 다운로드' "성공 ${M[certok]} · 실패 ${M[certbad]}"
        kv '정책 차단 (DENIED)' "${M[denied]}건"
        kv 'HTTP 4xx (차단 제외)' "${M[c4]}건"
        echo
        if ((M[n] > 0)); then check OK '요청 기록' "${M[n]}건"
        else check WARN '요청 기록' '기간 내 요청 없음'; fi
        if ((M[aborted] > 0)); then check WARN '중단된 CONNECT' "${M[aborted]}건"
        else check OK '중단된 CONNECT' '0건'; fi
        if ((M[c5] > 0)); then check WARN 'HTTP 5xx 응답' "${M[c5]}건"
        else check OK 'HTTP 5xx 응답' '0건'; fi
        if ((M[certbad] > 0)); then check WARN '인증서 자동 다운로드' "실패 ${M[certbad]}건"
        else check OK '인증서 자동 다운로드' "실패 0건 (성공 ${M[certok]}건)"; fi
        check INFO '정책 차단' "${M[denied]}건 (설정된 차단으로 정상일 수 있음, 판정 제외)"

        if ((M[aborted] > 0)); then subhead '중단된 CONNECT · 호스트별 상위 10'; rows aborted | table_rows 10; fi
        if ((M[c5] > 0)); then subhead 'HTTP 5xx · 코드/호스트별 상위 10'; rows 5xx | table_rows 10; fi
        if ((M[certbad] > 0)); then subhead '인증서 다운로드 실패 · 상위 10'; rows certfail | table_rows 10; fi
        if ((M[denied] > 0)); then subhead '정책 차단 · 호스트별 상위 5 (참고)'; rows denied | table_rows 5; fi
    else
        check WARN 'access.log' '읽기 실패'
    fi
fi

# --- 2. cache.log ----------------------------------------------------------
section '2. Squid 오류 로그 (cache.log)'
if [[ -z $container ]]; then
    check NA 'cache.log' 'Squid 컨테이너 없음'
elif start=$(docker exec "$container" date -d "@$since" '+%Y/%m/%d %H:%M:%S') \
        && end=$(docker exec "$container" date -d "@$now" '+%Y/%m/%d %H:%M:%S'); then
    # Lines start with "YYYY/MM/DD HH:MM:SS|" in the container's time zone;
    # continuation lines (indented) fall outside the range and are skipped.
    if cl=$(read_logs /var/log/squid/cache.log | awk -v s="$start" -v e="$end" '
        { t = substr($0, 1, 19); if (t < s || t > e) next }
        /SSL unknown certificate error/ { k = "cert" }
        !k && /Cannot accept a TLS connection/ { k = "tls" }
        !k && /FATAL:/ { k = "fatal" }
        !k && /ERROR:/ { k = "other" }
        k {
            c[k]++; msg = $0
            sub(/^[^|]*[|] */, "", msg)
            gsub(/conn[0-9]+|FD [0-9]+|local=[^ ]+|remote=[^ ]+|flags=[0-9]+|master[0-9]+/, "", msg)
            gsub(/  +/, " ", msg); msgs[substr(msg, 1, 100)]++; k = ""
        }
        END {
            printf "C|cert|%d\nC|tls|%d\nC|fatal|%d\nC|other|%d\n", c["cert"], c["tls"], c["fatal"], c["other"]
            for (x in msgs) print "X|" msgs[x] "|" x
        }'); then
        declare -A C=()
        while IFS='|' read -r _ k v; do C[$k]=$v; done < <(grep '^C|' <<<"$cl")
        for pair in 'cert|인증서 검증 오류' 'tls|TLS 연결 수락 실패' 'fatal|FATAL'; do
            k=${pair%%|*} label=${pair#*|}
            if ((C[$k] > 0)); then check WARN "$label" "${C[$k]}건"; else check OK "$label" '0건'; fi
        done
        check INFO '기타 ERROR' "${C[other]}건 (판정 제외)"
        if grep -q '^X|' <<<"$cl"; then
            subhead '오류 메시지 · 상위 5'
            grep '^X|' <<<"$cl" | cut -d'|' -f2- | table_rows 5
        fi
    else
        check WARN 'cache.log' '읽기 실패'
    fi
else
    check WARN 'cache.log' '컨테이너 시간 확인 실패'
fi

# --- 3. SSL splice ---------------------------------------------------------
section '3. SSL Splice 확인 (ssl-splice-domains 목록)'
if [[ -z $container ]]; then
    check NA 'Splice 확인' 'Squid 컨테이너 없음'
elif [[ $bump_mode != bump ]]; then
    check NA 'Splice 확인' "SSL_BUMP_MODE=$bump_mode (bump 모드에서만 해당)"
else
    splice=$(docker exec "$container" cat /etc/squid/ssl-splice-domains.list 2>/dev/null \
        | sed -e 's/#.*//' -e 's/[[:space:]]//g' | grep -v '^$') || splice=''
    hosts=$(grep -v '^[.]' <<<"$splice" | grep -E '^[A-Za-z0-9.-]+$' | head -n 10)
    wild=$(grep -c '^[.]' <<<"$splice")
    if [[ -z $hosts ]]; then
        check NA 'Splice 확인' '목록에 개별 호스트 없음'
    elif ((!active)); then
        check NA 'Splice 인증서 확인' '--logs-only'
    elif ! command -v openssl >/dev/null; then
        check NA 'Splice 인증서 확인' '호스트에 openssl 없음'
    else
        ca=$(docker exec "$container" openssl x509 -in /etc/squid/certs/squid-ca.crt -noout -subject -nameopt RFC2253 2>/dev/null) || ca=''
        ca=${ca#subject=}
        while read -r h; do
            n=$(grep -m1 "^$h:443|" <<<"$tunnels" | cut -d'|' -f2)
            if pem=$(timeout 10 openssl s_client -proxy "127.0.0.1:$sp" -connect "$h:443" -servername "$h" </dev/null 2>/dev/null) \
                    && issuer=$(openssl x509 -noout -issuer -nameopt RFC2253 <<<"$pem" 2>/dev/null); then
                issuer=${issuer#issuer=}
                cn=$(sed -n 's/^CN=\([^,]*\).*/\1/p' <<<"$issuer")
                if [[ -n $ca && $issuer == "$ca" ]]; then
                    check FAIL "$h" "Squid CA로 재발급됨: Splice 미적용"
                elif [[ -z $ca ]]; then
                    check WARN "$h" "발급자 ${cn:-$issuer} (Squid CA를 읽지 못해 비교 불가)"
                else
                    check OK "$h" "원본 인증서 (${cn:-$issuer}) · 기간 내 터널 ${n:-0}건"
                fi
            else
                check FAIL "$h" '프록시 경유 인증서 조회 실패'
            fi
        done <<<"$hosts"
    fi
    ((wild > 0)) && note "도메인 단위 항목(.example.com 형식) ${wild}개는 직접 확인하지 않음"
    note '발급자 확인은 Splice 적용 여부만 보여 줌. 클라이언트의 인증서 검증 성공을 보장하지 않음'
fi

# --- 4. Active tests -------------------------------------------------------
mihomo_present=0
if command -v systemctl >/dev/null && systemctl cat "$mihomo_unit" >/dev/null 2>&1; then mihomo_present=1; fi
[[ -n ${MIHOMO_PORT:-} ]] && mihomo_present=1

section '4. 실제 통신 테스트'
probe() {
    local label=$1 port=$2 out
    if out=$(curl -q --noproxy '' -x "http://127.0.0.1:$port" -sS --connect-timeout 4 --max-time 10 \
            -o /dev/null -w '%{http_code} %{time_total}' "$probe_url" 2>&1); then
        local code=${out%% *} t
        t=$(printf '%.2f' "${out#* }")
        if [[ $code == 204 ]]; then check OK "$label" "HTTP 204 · ${t}s"
        else check FAIL "$label" "HTTP $code (204 기대)"; fi
    else
        check FAIL "$label" "연결 실패: ${out##*curl: }"
    fi
}
if ((!active)); then
    check NA '경유 테스트' '--logs-only'
else
    note "대상: $probe_url"
    probe "Squid :$sp 경유 HTTPS" "$sp"
    if ((mihomo_present)); then probe "Mihomo :$mp 경유 HTTPS" "$mp"
    else check NA "Mihomo 경유 HTTPS" "Mihomo 없음 (유닛 $mihomo_unit)"; fi
fi

# --- 5. Mihomo -------------------------------------------------------------
section '5. Mihomo'
if ((!mihomo_present)); then
    check NA 'Mihomo' "유닛 $mihomo_unit 없음"
else
    state=$(systemctl is-active "$mihomo_unit" 2>/dev/null) || true
    if [[ $state == active ]]; then check OK '서비스 상태' 'active'
    else check WARN '서비스 상태' "${state:-unknown}"; fi
    # Mihomo logs: time="..." level=warning msg="..."
    if jl=$(journalctl -u "$mihomo_unit" --since "@$since" --until "@$now" --no-pager -q -o cat 2>/dev/null); then
        mw=$(awk '/level=(warning|warn|error|fatal)/' <<<"$jl")
        nw=$(grep -c . <<<"$mw")
        if ((nw >= mihomo_warn_max && nw > 0)); then
            check WARN '경고·오류 로그' "${nw}건 (기준 ${mihomo_warn_max}건 이상)"
        else
            check OK '경고·오류 로그' "${nw}건 (기준 ${mihomo_warn_max}건 미만)"
        fi
        if ((nw > 0)); then
            subhead '최근 경고·오류 · 최대 3건'
            tail -n 3 <<<"$mw" | awk '{
                t = ""; if (match($0, /time="[^"]+"/)) t = substr($0, RSTART + 17, 8)
                lv = ""; if (match($0, /level=[a-z]+/)) lv = substr($0, RSTART + 6, RLENGTH - 6)
                msg = $0; if (match($0, /msg="[^"]*"/)) msg = substr($0, RSTART + 5, RLENGTH - 6)
                printf "    %s  %-7s %s\n", t, lv, substr(msg, 1, 110)
            }'
        fi
    else
        check WARN '경고·오류 로그' 'journalctl 조회 실패 (권한 확인)'
    fi
fi

# --- 6. Windows ------------------------------------------------------------
if ((win)); then
    section '6. Windows 인증서 이벤트 (Schannel, CAPI2)'
    if command -v powershell.exe >/dev/null && command -v wslpath >/dev/null && [[ -r $WIN_SCRIPT ]]; then
        note '대상: 이 PC (WSL에서 powershell.exe로 조회)'
        if wout=$(powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass \
                -File "$(wslpath -w "$WIN_SCRIPT")" -Minutes "$mins" -Machine 2>/dev/null | tr -d '\r'); then
            while IFS='|' read -r name state total ids; do
                [[ -n $name ]] || continue
                case $state in
                    ok)
                        if ((total > 0)); then check WARN "$name" "${total}건 (이벤트 ID별: ${ids//,/, })"
                        else check OK "$name" '0건'; fi ;;
                    disabled)
                        check INFO "$name" '로그 비활성 (판정 제외)'
                        [[ $name == CAPI2 ]] && note '켜기 (관리자 권한): wevtutil sl Microsoft-Windows-CAPI2/Operational /e:true' ;;
                    *) check WARN "$name" '로그 조회 실패' ;;
                esac
            done <<<"$wout"
            note 'Windows 전체의 이벤트이므로 프록시와 무관한 항목이 섞일 수 있음'
        else
            check WARN 'Windows 이벤트' 'powershell.exe 실행 실패'
        fi
    else
        check NA 'Windows 이벤트' '이 호스트에서는 조회 불가 (WSL 아님)'
        note 'Windows 클라이언트에서 직접 실행:'
        note '  powershell -NoProfile -ExecutionPolicy Bypass -File .\proxy-health-check-windows.ps1 -Minutes '"$mins"
    fi
fi

# --- Summary ---------------------------------------------------------------
case $rc in
    0) verdict="${C_OK}이상 없음${C_0}" ;;
    1) verdict="${C_WARN}확인 필요${C_0}" ;;
    *) verdict="${C_FAIL}실패${C_0}" ;;
esac
printf '\n%s\n  %s종합 판정%s  %s  (종료 코드 %d)\n' "$RULE" "$C_B" "$C_0" "$verdict" "$rc"
printf '  정상 %d · 경고 %d · 실패 %d · 해당 없음 %d\n' "$n_ok" "$n_warn" "$n_fail" "$n_na"
if ((${#issues[@]})); then
    printf '\n  확인할 항목\n'
    for i in "${issues[@]}"; do
        IFS='|' read -r st label detail <<<"$i"
        printf '  %s %s %s\n' "$(tag "$st")" "$(pad "$label" 26)" "$detail"
    done
fi
printf '%s\n' "$RULE"
exit "$rc"
