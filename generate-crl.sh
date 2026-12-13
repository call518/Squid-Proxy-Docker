#!/bin/bash
# Generate or renew the CRL (certificate revocation list) of the local CA,
# without touching the CA itself. generate-ca.sh runs it after creating a CA.
#
# Why: Squid's per-host certificates carry no CRL or OCSP location, so a
# client that requires a revocation check (Windows Schannel, e.g. curl.exe:
# CRYPT_E_NO_REVOCATION_CHECK) fails. Installing this CRL on the client
# (Windows: certutil -addstore -f CA squid-ca.crl) lets that check succeed.
#
# Input (in ./certs): squid-ca.crt and squid-ca.key (never modified).
# Output (in ./certs):
#   squid-ca.crl  CRL (DER), signed by squid-ca.key. Public: copy it to the
#                 clients, and install it there again after every renewal.
#   index.txt     openssl ca database: revocation records of this CA.
#   crlnumber     Number of the next CRL (hex).
#   ca.sha256     SHA-256 fingerprint of the CA these files belong to; a run
#                 with another squid-ca.crt is refused.
#   index.txt, crlnumber and ca.sha256 are created on the first run, then kept
#   and never reset: each run only increments crlnumber. If index.txt and
#   crlnumber exist without ca.sha256 (made by hand or by an older version),
#   ca.sha256 is added once the existing squid-ca.crl verifies against the CA.
#
# Usage: ./generate-crl.sh [days]
#   days  CRL validity in days. Default: until the CA expires (nextUpdate is
#         set 60 seconds before the CA's notAfter), so a CRL made with the CA
#         needs no renewal during the CA's lifetime.
# Renew (run again) before the CRL's nextUpdate date.
set -euo pipefail

cd "$(dirname "$0")"

CERT_DIR="./certs"
CA_CERT="${CERT_DIR}/squid-ca.crt"
CA_KEY="${CERT_DIR}/squid-ca.key"
CRL="${CERT_DIR}/squid-ca.crl"
INDEX="${CERT_DIR}/index.txt"
CRLNUMBER="${CERT_DIR}/crlnumber"
CA_FINGERPRINT="${CERT_DIR}/ca.sha256"
DAYS="${1:-}"
# Margin before the CA's notAfter: openssl adds the validity to its own
# signing time, which is a moment after this script reads the clock.
MARGIN_SECONDS=60

if [[ -n "${DAYS}" && ! "${DAYS}" =~ ^[1-9][0-9]{0,4}$ ]]; then
    echo "ERROR: days must be a number 1-99999 (got '${DAYS}')." >&2
    exit 1
fi

for f in "${CA_CERT}" "${CA_KEY}"; do
    if [[ ! -r "${f}" ]]; then
        echo "ERROR: ${f} not found. Run ./generate-ca.sh first." >&2
        exit 1
    fi
done

if ! openssl x509 -in "${CA_CERT}" -noout -checkend $((MARGIN_SECONDS + 1)) >/dev/null; then
    echo "ERROR: ${CA_CERT} has expired or expires within a minute. Replace the CA (see README)." >&2
    exit 1
fi
ca_end="$(openssl x509 -in "${CA_CERT}" -noout -enddate | cut -d= -f2)"
if [[ -n "${DAYS}" ]]; then
    validity=(-crldays "${DAYS}")
else
    validity=(-crlsec "$(( $(date -d "${ca_end}" +%s) - $(date +%s) - MARGIN_SECONDS ))")
fi
if ! openssl x509 -in "${CA_CERT}" -noout -ext keyUsage | grep -q "CRL Sign"; then
    echo "ERROR: ${CA_CERT} has no cRLSign key usage, so clients would reject its CRL." >&2
    exit 1
fi

# Colon-separated hex only: the label before "=" differs between OpenSSL
# versions ("SHA256 Fingerprint" / "sha256 Fingerprint").
fingerprint="$(openssl x509 -in "${CA_CERT}" -noout -fingerprint -sha256 | cut -d= -f2)"

umask 077

# Initialize the database only when none of its files exists. A partial
# database is never repaired here: a new crlnumber would reuse CRL numbers,
# and a new index.txt would drop revocation records.
if [[ ! -e "${INDEX}" && ! -e "${CRLNUMBER}" && ! -e "${CA_FINGERPRINT}" ]]; then
    : > "${INDEX}"
    echo 01 > "${CRLNUMBER}"
    echo "${fingerprint}" > "${CA_FINGERPRINT}"
    echo "Created ${INDEX}, ${CRLNUMBER} and ${CA_FINGERPRINT} (CRL database of this CA)."
elif [[ ! -f "${INDEX}" || ! -f "${CRLNUMBER}" ]]; then
    echo "ERROR: ${INDEX} or ${CRLNUMBER} is missing, so the CRL database is incomplete." \
         "Restore it from a backup; do not recreate it." >&2
    exit 1
elif [[ ! -e "${CA_FINGERPRINT}" ]]; then
    # An existing database without a fingerprint: adopt it only if its
    # current CRL proves that it belongs to this CA.
    if [[ ! -f "${CRL}" ]] || ! openssl crl -inform DER -in "${CRL}" -CAfile "${CA_CERT}" -noout 2>&1 \
            | grep -qx "verify OK"; then
        echo "ERROR: ${INDEX} and ${CRLNUMBER} exist without ${CA_FINGERPRINT}, and no ${CRL}" \
             "signed by ${CA_CERT} shows that they belong to this CA." >&2
        exit 1
    fi
    echo "${fingerprint}" > "${CA_FINGERPRINT}"
    echo "Created ${CA_FINGERPRINT}: the existing ${CRL} verifies against ${CA_CERT}."
fi
if [[ "$(cat "${CA_FINGERPRINT}")" != "${fingerprint}" ]]; then
    echo "ERROR: the CRL database in ${CERT_DIR} belongs to another CA" \
         "(${CA_FINGERPRINT} does not match ${CA_CERT}); nothing was changed." >&2
    exit 1
fi

# Work files (PEM CRL) live in a private directory removed on exit; the
# openssl config is passed through a pipe and never written to disk.
tmp="$(mktemp -d "${CERT_DIR}/.crl.XXXXXX")"
trap 'rm -rf "${tmp}"' EXIT

number="$(cat "${CRLNUMBER}")"

# Self-contained config, as in generate-ca.sh: only what -gencrl needs.
openssl ca -gencrl \
    -config <(cat <<EOF
[ca]
default_ca = squid_ca

[squid_ca]
database = ${INDEX}
crlnumber = ${CRLNUMBER}
certificate = ${CA_CERT}
private_key = ${CA_KEY}
default_md = sha256
crl_extensions = crl_ext

[crl_ext]
authorityKeyIdentifier = keyid:always
EOF
) \
    "${validity[@]}" \
    -out "${tmp}/crl.pem"

# openssl ca keeps the previous crlnumber as crlnumber.old; crlnumber is the
# only record that counts.
rm -f "${CRLNUMBER}.old"

# Check the result before it replaces the current CRL: signed by this CA,
# carrying the expected CRL number.
if ! openssl crl -in "${tmp}/crl.pem" -CAfile "${CA_CERT}" -noout 2>&1 | grep -qx "verify OK"; then
    echo "ERROR: the new CRL does not verify against ${CA_CERT}; ${CRL} is unchanged." >&2
    exit 1
fi
# Hex in both; OpenSSL 3 prints a 0x prefix, OpenSSL 1.1 does not.
crl_number="$(openssl crl -in "${tmp}/crl.pem" -noout -crlnumber | cut -d= -f2)"
crl_number="${crl_number#0x}"
if [[ ! "${crl_number}" =~ ^[0-9A-Fa-f]+$ ]] || (( 16#${crl_number} != 16#${number} )); then
    echo "ERROR: the new CRL does not carry CRL number ${number}; ${CRL} is unchanged." >&2
    exit 1
fi

openssl crl -in "${tmp}/crl.pem" -outform DER -out "${tmp}/crl.der"
chmod 644 "${tmp}/crl.der"
mv -f "${tmp}/crl.der" "${CRL}"

next_update="$(openssl crl -inform DER -in "${CRL}" -noout -nextupdate | cut -d= -f2)"

echo
openssl crl -inform DER -in "${CRL}" -noout -issuer -lastupdate -nextupdate
echo "CRL number: ${number}"
echo "Revoked entries: $(grep -c '^R' "${INDEX}" || true)"
if [[ "$(date -d "${next_update}" +%s)" -gt "$(date -d "${ca_end}" +%s)" ]]; then
    echo "WARNING: the CRL is valid until ${next_update}, after the CA expires (${ca_end})." >&2
    echo "         The CA itself must be replaced before that." >&2
fi
echo
echo "Created ${CRL}. Renew it before ${next_update} with ./generate-crl.sh."
echo "Install it on each Windows client (administrator), next to the CA in Root:"
echo "  certutil -addstore -f CA squid-ca.crl"
