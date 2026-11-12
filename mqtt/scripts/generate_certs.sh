#!/usr/bin/env bash
# Creates a private certificate authority and a broker certificate for development / lab use.
#
#   mqtt/scripts/generate_certs.sh <broker-host-or-ip> [more-names-or-ips ...]
#
# Example:  mqtt/scripts/generate_certs.sh 192.168.1.10 localhost mosquitto
# The names must be the ones clients use to reach the broker (the ESP32 uses MQTT_HOST from
# secrets.h). Output: mqtt/certs/ca.crt (give to devices + backend), server.crt, server.key.
# For a public deployment use certificates from a real CA (e.g. Let's Encrypt) instead.
set -euo pipefail
if [ $# -lt 1 ]; then echo "usage: $0 <broker-host-or-ip> [alt-names...]" >&2; exit 2; fi
OUT="$(cd "$(dirname "$0")/.." && pwd)/certs"
mkdir -p "$OUT"
cd "$OUT"

SAN=""
for name in "$@"; do
    if [[ "$name" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then SAN="${SAN}IP:${name},"; else SAN="${SAN}DNS:${name},"; fi
done
SAN="${SAN%,}"

# Extensions follow RFC 5280 (key identifiers, critical basicConstraints / keyUsage). Python 3.13+
# verifies certificates in strict mode by default and rejects CA or server certificates without them.
if [ ! -f ca.key ]; then
    openssl genrsa -out ca.key 4096 2>/dev/null
    openssl req -x509 -new -key ca.key -sha256 -days 3650 -subj "/CN=Smart Irrigation Dev CA" -out ca.crt \
        -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
        -addext "keyUsage=critical,keyCertSign,cRLSign" \
        -addext "subjectKeyIdentifier=hash"
    echo "created CA: $OUT/ca.crt"
fi
openssl genrsa -out server.key 2048 2>/dev/null
openssl req -new -key server.key -subj "/CN=$1" -out server.csr
cat > server.ext <<EXT
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=${SAN}
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid,issuer
EXT
openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial -days 825 -sha256 \
    -extfile server.ext -out server.crt 2>/dev/null
rm -f server.csr server.ext
chmod 600 ca.key
chmod 644 server.key   # readable by the mosquitto user inside the container; keep the folder private
echo "created broker certificate for: $SAN"
echo "CA certificate for devices and the backend: $OUT/ca.crt"
