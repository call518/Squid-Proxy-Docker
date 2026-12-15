"""Transparent mode with Squid on another host (iptables-policy-route.example.sh).

Containers stand in for the hosts: a client, a gateway (the NAT server) and
the Squid service. The gateway routes the client's TCP 80/443 unchanged to
Squid, which intercepts them itself with iptables-intercept.example.sh. Two
layouts: Squid on the client LAN, and Squid on its own network behind the
gateway. The client has no proxy settings. Host settings are not touched.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from helpers import (
    CLIENT_IMAGE,
    REPO_DIR,
    URL_HTTP,
    URL_HTTPS,
    Squid,
    apply_rules,
    client,
    is_squid_issuer,
    lines,
    results_for,
    run,
)

ROUTE_SCRIPT = REPO_DIR / "iptables-policy-route.example.sh"

# Gateway prerequisites from the script header (forwarding, no ICMP redirects,
# loose reverse-path filtering). Containers cannot write /proc/sys, so they are
# set at creation.
GATEWAY_SYSCTLS = [
    "net.ipv4.ip_forward=1",
    "net.ipv4.conf.all.send_redirects=0",
    "net.ipv4.conf.default.send_redirects=0",
    "net.ipv4.conf.all.rp_filter=2",
    "net.ipv4.conf.default.rp_filter=2",
]

# Prints the interface that holds an IPv4 address.
DEV_OF = "dev_of() { ip -o -4 addr show | awk -v ip=\"$1\" '{split($4, a, \"/\"); if (a[1] == ip) print $2}'; }"


def docker(*args: str) -> str:
    result = run(["docker", *args])
    assert result.returncode == 0, f"docker {' '.join(args)}:\n{result.stderr}"
    return result.stdout.strip()


def ip_on(container: str, network: str) -> str:
    return docker("inspect", "-f", f'{{{{(index .NetworkSettings.Networks "{network}").IPAddress}}}}', container)


def network_gateway(network: str) -> str:
    return docker("network", "inspect", "-f", "{{range .IPAM.Config}}{{.Gateway}}{{end}}", network)


@dataclass
class Routed:
    squid: Squid
    lan: str  # the client network
    gateway_lan_ip: str  # the clients' default gateway


@pytest.fixture(
    scope="module",
    params=[("off", "lan"), ("bump", "lan"), ("off", "separate")],
    ids=["off-squid-on-lan", "bump-squid-on-lan", "off-squid-on-own-network"],
)
def routed(request: pytest.FixtureRequest, squid: Squid, certs: Path) -> Iterator[Routed]:
    mode, layout = request.param
    squid.start(mode, certs=certs if mode != "off" else None)

    wan = f"{squid.project}-wan"
    lan = squid.network if layout == "lan" else f"{squid.project}-lan"
    networks = [wan] if layout == "lan" else [wan, lan]
    gateway = f"{squid.project}-gw"
    # Fixed names: remove what an interrupted run left.
    run(["docker", "rm", "-f", gateway])
    for network in networks:
        run(["docker", "network", "rm", network])
        docker("network", "create", network)
    try:
        sysctls = [arg for value in GATEWAY_SYSCTLS for arg in ("--sysctl", value)]
        docker(
            "run", "-d", "--name", gateway, "--network", wan, "--cap-add", "NET_ADMIN", *sysctls,
            "-v", f"{ROUTE_SCRIPT}:/route.sh:ro", CLIENT_IMAGE, "sleep", "infinity",
        )  # fmt: skip
        docker("network", "connect", lan, gateway)
        if layout == "separate":
            docker("network", "connect", squid.network, gateway)
        gateway_lan_ip = ip_on(gateway, lan)
        gateway_squid_ip = ip_on(gateway, squid.network)

        # The gateway as a NAT server: Internet via wan with masquerading, then
        # the example script.
        docker(
            "exec", gateway, "bash", "-c",
            f"set -e; {DEV_OF}\n"
            f"lan_if=$(dev_of {gateway_lan_ip}); wan_if=$(dev_of {ip_on(gateway, wan)})\n"
            f'ip route replace default via {network_gateway(wan)} dev "$wan_if"\n'
            'iptables -t nat -A POSTROUTING -o "$wan_if" -j MASQUERADE\n'
            f'LAN_IF="$lan_if" PROXY_IP={squid.ip()} /route.sh',
        )  # fmt: skip

        # The Squid host: Internet and replies to clients via the gateway, and
        # interception of what arrives on its interface.
        docker(
            "run", "--rm", "--network", f"container:{squid.cid}", "--cap-add", "NET_ADMIN",
            CLIENT_IMAGE, "ip", "route", "replace", "default", "via", gateway_squid_ip,
        )  # fmt: skip
        apply_rules(f"container:{squid.cid}")

        yield Routed(squid=squid, lan=lan, gateway_lan_ip=gateway_lan_ip)
    finally:
        run(["docker", "rm", "-f", gateway])
        for network in networks:
            run(["docker", "network", "rm", network])


def test_client_without_proxy_settings_uses_remote_squid(routed: Routed, ca_crt: Path) -> None:
    squid = routed.squid
    mode = squid.env["SQT_MODE"]
    install_ca = "cp /ca/squid-ca.crt /usr/local/share/ca-certificates/ && update-ca-certificates >/dev/null 2>&1"
    mark = squid.log_mark()
    out = lines(
        client(
            f"{install_ca if mode != 'off' else ':'}\n"
            f"ip route replace default via {routed.gateway_lan_ip}\n"
            "hostname -I | awk '{print $1}'\n"
            "curl_code $URL_HTTP; curl_code $URL_HTTP\n"
            "curl_code $URL_HTTPS; curl_code $URL_HTTPS; curl_issuer $URL_HTTPS",
            network=routed.lan,
            ca_crt=ca_crt,
            extra=["--cap-add", "NET_ADMIN"],
        )
    )
    client_ip, codes, issuer = out[0], out[1:5], out[5]
    log = squid.log_since(mark)
    assert codes == ["200 rc=0"] * 4, out

    # Routed, not NATed: Squid sees the client's own address.
    assert log and all(f" {client_ip} - " in line for line in log), log

    http = results_for(log, f"GET {URL_HTTP} ")
    assert http[0] == "TCP_MISS:ORIGINAL_DST"
    assert "HIT" in http[1]

    if mode == "off":
        assert not is_squid_issuer(issuer), issuer
        assert any("TCP_TUNNEL:ORIGINAL_DST" in line for line in log), log
    else:
        assert is_squid_issuer(issuer), issuer
        https = results_for(log, f"GET {URL_HTTPS} ")
        assert https[0] == "TCP_MISS:ORIGINAL_DST"
        assert "HIT" in https[1]


PRIVATE = ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"]
CHAIN = "SQUID_POLICY_ROUTE"
# Prints the Docker gateway, which stands in for PROXY_IP (the next hop must be on-link).
PROXY = "proxy=$(ip route | awk '/^default/ {print $3}')\n"
# Prints the gateway state after the script ran, after a "---" line.
STATE = f"echo ---; iptables -t mangle -S PREROUTING; iptables -t mangle -S {CHAIN}; ip rule; ip route show table 201\n"


def on_gateway(commands: str, env: list[str] | None = None, forward: bool = True) -> list[str]:
    """Run commands in a throwaway container's own network namespace (the gateway)."""
    sysctl = ["--sysctl", f"net.ipv4.ip_forward={int(forward)}"]
    result = run(
        [
            "docker", "run", "--rm", "--cap-add", "NET_ADMIN", *sysctl,
            *[arg for value in env or [] for arg in ("-e", value)],
            "-v", f"{ROUTE_SCRIPT}:/route.sh:ro", CLIENT_IMAGE, "bash", "-c", "exec 2>&1\n" + commands,
        ]
    )  # fmt: skip
    return [line.rstrip() for line in lines(result.stdout)]  # stderr in order with stdout


def after(out: list[str], marker: str) -> list[str]:
    return out[len(out) - out[::-1].index(marker) :]


@pytest.mark.parametrize(
    ("bypass", "expected"),
    [(None, PRIVATE), ("10.0.0.0/8 192.168.0.0/16", ["10.0.0.0/8", "192.168.0.0/16"]), ("none", [])],
    ids=["bypass-default", "bypass-custom", "bypass-none"],
)
def test_rules_order_and_policy_route(client_image: None, bypass: str | None, expected: list[str]) -> None:
    env = [] if bypass is None else [f"BYPASS_DST={bypass}"]
    out = on_gateway(PROXY + 'echo "$proxy"\nLAN_IF=eth0 PROXY_IP="$proxy" /route.sh; echo "rc=$?"\n' + STATE, env)
    proxy, state = out[0], after(out, "---")
    assert "rc=0" in out and "RESULT: OK" in out, out

    assert state.count(f"-A PREROUTING -j {CHAIN}") == 1, state
    rules = [line for line in state if line.startswith(f"-A {CHAIN}")]
    assert all(" -i eth0 " in rule for rule in rules), rules
    assert "--set-xmark 0x2" in rules[-1] and "80,443" in rules[-1], rules  # MARK last
    returns = rules[:-1]
    assert all(rule.endswith("-j RETURN") for rule in returns), rules
    assert returns[0] == f"-A {CHAIN} -s {proxy}/32 -i eth0 -j RETURN", rules
    assert [rule.split("-d ")[1].split()[0] for rule in returns[1:]] == expected, rules
    assert sum("fwmark 0x2 lookup 201" in line for line in state) == 1, state
    assert [line for line in state if line.startswith("default via")] == [f"default via {proxy} dev eth0"], state


def test_rerun_replaces_status_and_remove(client_image: None) -> None:
    out = on_gateway(
        PROXY
        + 'LAN_IF=eth0 PROXY_IP="$proxy" /route.sh >/dev/null\n'
        # Run again with other values: replaces, does not add.
        + 'LAN_IF=lo PROXY_IP="$proxy" BYPASS_DST=none /route.sh >/dev/null; echo "rerun=$?"\n'
        + STATE
        + '/route.sh status >/dev/null; echo "status=$?"\n'
        + '/route.sh remove; echo "remove=$?"\n'
        + '/route.sh status; echo "status=$?"\n'
        + "echo ===; iptables -t mangle -S PREROUTING; ip rule | grep -c fwmark; ip route show table 201 2>&1 | grep -c default\n"
    )  # fmt: skip
    state = after(out, "---")
    state = state[: state.index("status=0")] if "status=0" in state else state
    assert "rerun=0" in out and "status=0" in out, out
    assert state.count(f"-A PREROUTING -j {CHAIN}") == 1, state
    rules = [line for line in state if line.startswith(f"-A {CHAIN}")]
    assert len(rules) == 2 and all(" -i lo " in rule for rule in rules), rules  # Squid RETURN + MARK
    assert sum("fwmark 0x2 lookup 201" in line for line in state) == 1, state
    assert sum(line.startswith("default via") for line in state) == 1, state

    assert "Removed (FWMARK=2, TABLE=201)." in out and "remove=0" in out, out
    assert "RESULT: NOT OK (see MISSING above)" in out and out.index("status=1") > out.index("remove=0"), out
    assert after(out, "===") == ["-P PREROUTING ACCEPT", "0", "0"], out


def test_status_reports_missing_ip_forward(client_image: None) -> None:
    out = on_gateway(PROXY + 'LAN_IF=eth0 PROXY_IP="$proxy" /route.sh; echo "rc=$?"', forward=False)
    assert "MISSING: net.ipv4.ip_forward=1" in out and "RESULT: NOT OK (see MISSING above)" in out, out
    assert out[-1] == "rc=1", out


VALID = ["LAN_IF=eth0", "PROXY_IP=192.168.10.20"]


@pytest.mark.parametrize(
    ("env", "args", "message"),
    [
        ([], "", "LAN_IF is required"),
        (["LAN_IF=nosuch0", "PROXY_IP=192.168.10.20"], "", "LAN_IF=nosuch0: no such interface"),
        (["LAN_IF=eth0"], "", "PROXY_IP is required"),
        (["LAN_IF=eth0", "PROXY_IP=squid"], "", "PROXY_IP=squid: not an IPv4 address"),
        (["LAN_IF=eth0", "PROXY_IP=192.168.10.256"], "", "PROXY_IP=192.168.10.256: not an IPv4 address"),
        (["LAN_IF=eth0", "PROXY_IP=192.168.10.20/24"], "", "not an IPv4 address"),
        ([*VALID, "BYPASS_DST=10.0.0.0/8 192.168.0.0"], "", "'192.168.0.0' is not an IPv4 CIDR"),
        ([*VALID, "BYPASS_DST=10.0.0.0/33"], "", "'10.0.0.0/33' is not an IPv4 CIDR"),
        ([*VALID, "FWMARK=0x2"], "", "FWMARK=0x2: not a positive number"),
        ([*VALID, "TABLE=main"], "", "TABLE=main: not a positive number"),
        (VALID, "", "PROXY_IP=192.168.10.20: not in a subnet of this host's interfaces"),
        (VALID, "start", "unknown action 'start'"),
    ],
    ids=[
        "no-variables", "unknown-interface", "no-proxy-ip", "proxy-ip-name", "proxy-ip-octet",
        "proxy-ip-cidr", "bypass-without-prefix", "bypass-prefix-33", "fwmark-hex", "table-name",
        "proxy-not-on-link", "unknown-action",
    ],
)  # fmt: skip
def test_invalid_values_stop_before_any_rule(client_image: None, env: list[str], args: str, message: str) -> None:
    # Checked up front: nothing is added, and the message shows how to pass the values.
    out = on_gateway(f'/route.sh {args}; echo "rc=$?"; echo ===; iptables -t mangle -S PREROUTING; ip rule | grep -c fwmark', env)
    assert any(message in line for line in out), out
    assert any("usage: LAN_IF=eth1 PROXY_IP=192.168.10.20" in line for line in out), out
    assert "rc=1" in out and after(out, "===") == ["-P PREROUTING ACCEPT", "0"], out
