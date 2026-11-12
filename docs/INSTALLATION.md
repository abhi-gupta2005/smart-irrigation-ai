# Installation

Four ways to run the platform, from simplest to most complete:

| | What you get | Needs |
|---|---|---|
| **A. Quick start** | Whole web platform with simulated controllers, on one laptop | Python, Node.js |
| **B. PostgreSQL** | The same, on the target database | + PostgreSQL 16 |
| **C. Docker Compose** | Database, backend, web app (and broker) in containers | Docker Desktop |
| **D. Real hardware** | An ESP32 controller talking to the platform over MQTT/TLS | + Mosquitto, OpenSSL, PlatformIO, the circuit |

Paths below assume the project is in `D:\SMART_IRRIGATION_AI`.

---

## A. Quick start (Windows)

### A1. One line, straight from GitHub

Open PowerShell (Start menu → type *PowerShell* → Enter), paste and press Enter:

```powershell
powershell -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/abhi-gupta2005/smart-irrigation-ai/main/install.ps1 | iex"
```

What it does, in order:

1. Downloads the current version of the repository as a zip and unpacks it into
   `C:\Users\<you>\SMART_IRRIGATION_AI` (change the folder first with
   `$env:SMART_IRRIGATION_DIR = "D:\SmartIrrigation"`).
2. Runs the setup described in A2: finds Python 3.11+ and Node.js 18+, and offers to install
   whatever is missing with **winget**, the package manager built into Windows 10 and 11.
3. Adds a *Smart Irrigation* shortcut to the desktop and starts the application.

Run the same line again to update. `backend\.env`, the database, uploaded photos and the
installed packages are kept. Close the two server windows before updating.

The line only works while the repository is **public**, because it downloads from GitHub
without signing in.

### A2. From a copy of the folder

**Prerequisites** — installed for you by `setup.bat` when winget is available, otherwise
install them yourself:

- Python 3.11 or newer (developed and tested on 3.13) — tick *Add python.exe to PATH*.
- Node.js 18 or newer (LTS recommended; tested with 22).

**Steps**

1. Double-click `setup.bat` (or run
   `powershell -ExecutionPolicy Bypass -File deployment\scripts\setup.ps1`).
2. Double-click `start.bat`.
3. The browser opens `http://localhost:3000`. API documentation: `http://localhost:8000/docs`.

`setup.bat` creates `.venv\`, installs the packages, writes `backend\.env` with a random
`JWT_SECRET`, a SQLite database and the device simulator enabled, then installs and builds the
web app. `start.bat -Dev` starts both servers with hot reload instead. Each server runs in
its own window; close a window to stop that server.

> The PowerShell scripts behind these files were executed with PowerShell 7 on Linux, not on
> Windows. The parts that exist only on Windows — winget, the separate console windows, the
> desktop shortcut — are therefore unproven. If a script stops with an error, do the same
> steps by hand:

```powershell
cd D:\SMART_IRRIGATION_AI
python -m venv .venv
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install -r backend\requirements.txt

copy backend\.env.example backend\.env
notepad backend\.env
#   DATABASE_URL=sqlite:///./smart_irrigation_dev.db
#   JWT_SECRET=<output of the next command>
.\.venv\Scripts\python -c "import secrets; print(secrets.token_urlsafe(48))"

cd backend
..\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second PowerShell window:

```powershell
cd D:\SMART_IRRIGATION_AI\frontend
copy .env.example .env.local
npm install
npm run build
npm start
```

**Linux / macOS / WSL:** `deployment/scripts/setup.sh`, then `deployment/scripts/start.sh`.

**First use:** register an account → *Farms* → New farm (set the location on the map for
weather) → Add field → Add crop → Add zone → *Devices* → Register device → tick
**Simulated device (mock mode)**. Readings appear within a few seconds.

---

## Publishing the project to your GitHub account

The project was first published to <https://github.com/abhi-gupta2005/smart-irrigation-ai> on
12 November 2026, and `D:\SMART_IRRIGATION_AI` is a Git working copy of it. To publish later
changes, double-click `push_to_github.bat` in the project folder. The script

1. installs Git and the GitHub command-line tool (`gh`) with winget if they are missing;
2. signs you in: `gh` prints a one-time code and opens github.com, where you paste the code
   and approve *GitHub CLI* — sign in as `abhi-gupta2005`;
3. turns the folder into a Git repository and commits it. If Git does not know your name and
   e-mail address yet, it uses your GitHub name and GitHub's private `noreply` address, so no
   personal e-mail address is published;
4. pushes to `abhi-gupta2005/smart-irrigation-ai`. If that repository did not exist it would
   first ask whether to create it as public (needed for the one-line installer) or private.

Run it again to publish later changes. To use another repository name:
`powershell -ExecutionPolicy Bypass -File deployment\scripts\push-to-github.ps1 -Repo my-name`
(then also change the name near the top of `install.ps1` and in the installer line).

What is never published: `backend\.env`, `frontend\.env.local`, `firmware\include\secrets.h`,
`mqtt\certs\`, `mqtt\config\passwd`, the SQLite database, `backend\storage\` (uploaded crop
photos), `.venv\` and `node_modules\`. The script checks this again before every commit and
stops if a private file is staged, or if a `.gitignore` rule hides project source code.

By hand, the equivalent is:

```powershell
cd D:\SMART_IRRIGATION_AI
git init
git add -A
git commit -m "Initial commit"
git branch -M main
git remote add origin https://github.com/abhi-gupta2005/smart-irrigation-ai.git   # create the empty repository on github.com first
git push -u origin main
```

---

## B. PostgreSQL instead of SQLite

1. Install PostgreSQL 16 and create a database and user:

   ```sql
   CREATE USER smartirrigation WITH PASSWORD 'choose-a-password';
   CREATE DATABASE smartirrigation OWNER smartirrigation;
   ```

2. In `backend\.env`:

   ```
   DATABASE_URL=postgresql://smartirrigation:choose-a-password@localhost:5432/smartirrigation
   AUTO_CREATE_TABLES=false
   ```

3. Create the tables with the migration:

   ```powershell
   cd D:\SMART_IRRIGATION_AI\backend
   ..\.venv\Scripts\python -m alembic upgrade head
   ```

4. Start the backend as before. The crop catalogue (14 crops) is seeded on first start.

`database/schema.sql` is the same schema as plain SQL if you prefer `psql -f`. To host the
database on Supabase, use the project's connection string as `DATABASE_URL`.

---

## C. Docker Compose

```powershell
cd D:\SMART_IRRIGATION_AI\deployment
copy .env.example .env
notepad .env          # set POSTGRES_PASSWORD and JWT_SECRET
docker compose up -d --build
```

Web app on `http://localhost:3000`, API on `http://localhost:8000`. The backend container runs
the database migration on start. Add `--profile mqtt` to start the broker as well (do section D
steps 1–2 first, otherwise Mosquitto has no certificate and exits).

> `docker compose config` validates this file, but the images were **not built** during
> development (no Docker daemon was available). The command each image runs was exercised
> directly: `alembic upgrade head && uvicorn …` on PostgreSQL, and the Next.js production server.

---

## D. Real hardware

### 1. Certificates and broker users

Needs `openssl` and `bash` (on Windows: Git Bash, installed with Git for Windows).

```bash
cd /d/SMART_IRRIGATION_AI
# the names / IP addresses the ESP32 and the backend will use to reach the broker
mqtt/scripts/generate_certs.sh 192.168.1.10 localhost mosquitto

# broker user for the backend (you are asked for a password)
python mqtt/scripts/manage_devices.py add backend
```

This creates `mqtt/certs/ca.crt`, `server.crt`, `server.key` and `mqtt/config/passwd`.
Replace `192.168.1.10` with the LAN address of the computer that runs the broker.

### 2. Start Mosquitto

- With Docker: `docker compose --profile mqtt up -d` in `deployment/`.
- Native install: copy `mqtt/config/mosquitto.conf`, adjust the four file paths at the top to
  your folders, and run `mosquitto -c mosquitto.conf`. Open TCP port 8883 in the firewall.

### 3. Connect the backend

In `backend\.env` (or `deployment\.env` for Docker):

```
MQTT_ENABLED=true
MQTT_HOST=localhost
MQTT_PORT=8883
MQTT_TLS=true
MQTT_CA_CERT=../mqtt/certs/ca.crt
MQTT_USERNAME=backend
MQTT_PASSWORD=<the password from step 1>
MQTT_PASSWD_FILE=../mqtt/config/passwd
SIMULATOR_ENABLED=false
```

`MQTT_PASSWD_FILE` lets the backend add each newly registered device to the broker's password
file. Mosquitto reads that file only at start-up or on a reload signal, so after registering a
device run `docker compose kill -s HUP mosquitto` (or restart a native broker). Without
`MQTT_PASSWD_FILE`, add devices yourself: `python mqtt/scripts/manage_devices.py add esp32-xxxxxxxx`.

Restart the backend. *Settings → System status* (and `GET /api/v1/system/status`) must show
MQTT **connected**.

### 4. Register the controller

*Devices → Register device*, leave "Simulated" unticked. The page shows, **once**, a
ready-to-paste block for `secrets.h` with the device ID, the device secret, the farm and zone
IDs and the broker address. Copy it now; if it is lost, use *Rotate secret* on the device page.

### 5. Build and flash the firmware

1. Install Visual Studio Code and the PlatformIO IDE extension.
2. Open the `firmware` folder.
3. Copy `include/secrets.example.h` to `include/secrets.h`. Fill in the Wi-Fi name and
   password, paste the block from step 4 (`MQTT_HOST` must match a name or IP in the
   certificate), and paste the contents of `mqtt/certs/ca.crt` into `MQTT_CA_CERT`.
4. Check `include/config.h` against your wiring (`docs/hardware/PIN_MAPPING.md`).
5. Build and upload: PlatformIO toolbar → *Upload*, or `pio run -t upload`.
6. Open the serial monitor at 115200 baud. Type `status` to see sensor values and `help` for
   the calibration commands.

> The firmware has not been compiled with the ESP32 toolchain yet (see `docs/TESTING.md`).
> Treat the first build as part of the work: compile errors at this stage are expected to be
> small (include paths, library API differences) but they are yours to resolve.

Then follow `docs/hardware/HARDWARE_TESTING.md` before connecting the pump.

---

## Optional services

### Supabase Authentication

```
AUTH_PROVIDER=supabase
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_ANON_KEY=<anon key>
SUPABASE_JWT_SECRET=<JWT secret>     # optional, lets the backend verify tokens locally
```

In the Supabase dashboard set the *Site URL* to your `FRONTEND_URL`. Supabase then sends the
verification and recovery e-mails itself. Status: written against the documented Supabase REST
API and tested with mocked HTTP responses only — **not** against a live project.

### Supabase Storage for crop photographs

Create a **private** bucket named `crop-images`, then:

```
STORAGE_PROVIDER=supabase
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_SERVICE_ROLE_KEY=<service role key>
```

Same status as above: mocked tests only. If the database is on Supabase too, you may apply
`database/rls_policies.sql` so that direct access with Supabase client libraries is limited to
each user's own rows (the API does not need it).

### E-mail (verification, password reset, notifications)

```
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USERNAME=...
SMTP_PASSWORD=...
SMTP_FROM=Smart Irrigation <no-reply@example.com>
REQUIRE_EMAIL_VERIFICATION=true
```

Without `SMTP_HOST`, and only in development, verification and reset links are shown on the
page and written to the backend log instead of being sent. E-mail notifications additionally
need the switch in *Settings → Notifications*. Sending through a real SMTP server has not been
tested.

### Crop-identification model

No trained model is shipped. To activate the feature:

```powershell
# one folder per crop:  ai_engine\data\crop_images\wheat\*.jpg, ...\tomato\*.jpg, ...
.\.venv\Scripts\python -m pip install -r ai_engine\requirements-vision.txt
.\.venv\Scripts\python -m ai_engine.training.train_crop_classifier --arch mobilenet_v3_small --pretrained --epochs 15
```

Restart the backend; *Crop analysis* then shows predictions with the validation accuracy that
the training run measured.

### Weather

No key is needed: the backend calls Open-Meteo for each farm that has coordinates. If your
network blocks it the app keeps working and says that no forecast is available.

---

## Running the tests

```powershell
powershell -ExecutionPolicy Bypass -File deployment\scripts\run-tests.ps1
```

runs the backend and AI-engine suites. The firmware host tests and the real-broker integration
tests need `g++`, `mosquitto` and `openssl`; run `deployment/scripts/run-tests.sh` under WSL or
Linux for the complete set. See `docs/TESTING.md`.

---

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| `setup.bat`: "running scripts is disabled" | Start it through the `.bat` file, or pass `-ExecutionPolicy Bypass` as shown above |
| Setup says Python or Node.js was not found although you just installed it | Close the window and run `setup.bat` again so that it sees the new PATH. If winget is missing, install "App Installer" from the Microsoft Store or install Python and Node.js from their websites |
| The installer line fails with "could not be downloaded" | The GitHub repository is private or does not exist yet (publish it first), or there is no internet connection |
| `push_to_github.bat`: "The push was rejected" | The GitHub repository already contains different commits. Use another name (`-Repo`) or run `git pull --rebase origin main` first |
| `pip install` fails on `xgboost` or `scikit-learn` | Python older than 3.11, or a 32-bit Python. Install a current 64-bit Python |
| Backend exits with `JWT_SECRET must be set in production` | `ENVIRONMENT=production` needs a real `JWT_SECRET` in `backend\.env` |
| Web app shows "Cannot reach the server" | The backend is not running on port 8000, or `NEXT_PUBLIC_API_URL` in `frontend\.env.local` points elsewhere (rebuild after changing it) |
| Signed out after every backend restart | `JWT_SECRET` is empty, so a temporary one is generated at each start |
| *Settings → System status* shows "ET baseline only" for the water model | Installed `scikit-learn` / `xgboost` versions differ from the pinned ones, so the stored model cannot be loaded. Run `python -m ai_engine.training.train_water_model` once |
| ESP32 never connects to MQTT | Clock not synchronised yet (TLS needs the time — check NTP access), `MQTT_HOST` not in the certificate, wrong CA pasted, or the device was not added to the broker password file / broker not reloaded |
| Device stays "offline" in the app | Backend not connected to the broker (`MQTT_ENABLED`, password), or the device publishes under a different ID than the one registered |
| Camera does not open | Browsers allow camera access only on `https://` or `http://localhost`. Use the upload button, or serve the app over HTTPS |
| Map tiles missing | No internet access to OpenStreetMap; coordinates can still be typed in |
