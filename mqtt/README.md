# MQTT broker (Mosquitto)

```
config/mosquitto.conf   TLS-only listener on 8883, no anonymous access, password file + ACL
config/acl.conf         backend: read device topics, write commands; devices: own topics only
scripts/generate_certs.sh   private CA + broker certificate (development / lab use)
scripts/manage_devices.py   add / remove / list broker users (PBKDF2-SHA512 password hashes)
certs/                  created by generate_certs.sh (git-ignored)
```

Quick set-up (details in `docs/INSTALLATION.md`, section D, and `docs/MQTT.md`):

```bash
mqtt/scripts/generate_certs.sh 192.168.1.10 localhost mosquitto   # names clients will use
python mqtt/scripts/manage_devices.py add backend                 # asks for a password
cd deployment && docker compose --profile mqtt up -d
```

After adding a user, make Mosquitto reload the password file:
`docker compose kill -s HUP mosquitto`.

`generate_certs.sh` needs bash and OpenSSL (Git Bash on Windows). The private keys in
`certs/` must stay private; for a public deployment use certificates from a recognised CA.

This configuration was tested with Mosquitto 2.0.18 (`tests/integration/`).
