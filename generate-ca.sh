#!/bin/bash
# Generate a local CA used by Squid SSL-Bump to sign per-host certificates.
#
# Output (in ./certs):
#   squid-ca.crt  CA certificate (PEM). Install this on every client that
#                 uses bumped HTTPS through the proxy.
#   squid-ca.key  CA private key (PEM). Keep it secret: anyone holding it can
#                 impersonate any HTTPS site to clients that trust the CA.
#   squid-ca.crl  CRL of the CA (DER), with its database index.txt,
#                 crlnumber and ca.sha256, created by generate-crl.sh. Valid
#                 until the CA expires (generate-crl.sh default). Needed by
#                 Windows clients.
#
# Usage: ./generate-ca.sh [days]   (default validity: 3653 days, >= 10 years)
set -euo pipefail

cd "$(dirname "$0")"

CERT_DIR="./certs"
CA_CERT="${CERT_DIR}/squid-ca.crt"
CA_KEY="${CERT_DIR}/squid-ca.key"
CRL="${CERT_DIR}/squid-ca.crl"
INDEX="${CERT_DIR}/index.txt"
CRLNUMBER="${CERT_DIR}/crlnumber"
CA_FINGERPRINT="${CERT_DIR}/ca.sha256"
DAYS="${1:-3653}"

if [[ -e "${CA_CERT}" || -e "${CA_KEY}" ]]; then
    echo "ERROR: ${CA_CERT} or ${CA_KEY} already exists." >&2
    echo "Remove both files first if you really want a new CA" \
         "(every client must then trust the new CA)." >&2
    exit 1
fi
# The CRL and its database belong to the previous CA: keep its revocation
# records instead of mixing them into the new CA's CRL.
if [[ -e "${CRL}" || -e "${INDEX}" || -e "${CRLNUMBER}" || -e "${CA_FINGERPRINT}" ]]; then
    echo "ERROR: ${CRL}, ${INDEX}, ${CRLNUMBER} or ${CA_FINGERPRINT} already exists (from a previous CA)." >&2
    echo "Move them away first (keep ${INDEX} as a record), then run this again." >&2
    exit 1
fi

mkdir -p "${CERT_DIR}"
umask 077

# Use a self-contained config: the system openssl.cnf may already add CA
# extensions, and duplicating them (e.g. via -addext) yields an invalid cert.
openssl req -x509 -new -nodes \
    -config <(cat <<'EOF'
[req]
distinguished_name = dn
x509_extensions = v3_ca
prompt = no

[dn]
CN = Squid Proxy Local CA

[v3_ca]
basicConstraints = critical,CA:TRUE
keyUsage = critical,keyCertSign,cRLSign
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid:always
EOF
) \
    -newkey rsa:4096 \
    -sha256 \
    -days "${DAYS}" \
    -keyout "${CA_KEY}" \
    -out "${CA_CERT}"

chmod 600 "${CA_KEY}"
chmod 644 "${CA_CERT}"

echo
openssl x509 -in "${CA_CERT}" -noout -subject -enddate -fingerprint -sha256
echo
echo "Created ${CA_CERT} and ${CA_KEY}."
echo "Install ${CA_CERT} as a trusted root CA on each client, e.g. Ubuntu:"
echo "  sudo cp squid-ca.crt /usr/local/share/ca-certificates/ && sudo update-ca-certificates"

echo
if ! ./generate-crl.sh; then
    echo "ERROR: the CA was created, but its CRL was not." \
         "Fix the error above, then run ./generate-crl.sh." >&2
    exit 1
fi
