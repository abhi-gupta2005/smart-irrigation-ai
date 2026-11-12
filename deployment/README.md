# Deployment

| File | Purpose |
|---|---|
| `docker-compose.yml` | PostgreSQL, backend, web app; Mosquitto with `--profile mqtt` |
| `.env.example` | Settings for the compose stack (copy to `.env`) |
| `scripts/setup.ps1`, `start.ps1`, `run-server.ps1`, `run-tests.ps1` | Windows: install (including Python / Node.js through winget), start, test — launched by `setup.bat` / `start.bat` in the repository root |
| `scripts/push-to-github.ps1` | Publish the folder to GitHub (`push_to_github.bat` in the repository root) |
| `../install.ps1` | One-line installer that downloads the repository from GitHub and runs setup and start |
| `scripts/setup.sh`, `start.sh`, `run-tests.sh` | Linux / macOS / WSL equivalents |

What was and was not exercised:

- The bash scripts were run on a fresh copy of the repository: install, all test suites,
  start, and the browser test against the result.
- The PowerShell scripts were executed with PowerShell 7 on Linux: setup, tests and start in a
  folder whose name contains spaces; the one-line installer against a local copy of the
  archive; the GitHub push against a local stand-in for GitHub. They have **not** been run on
  Windows, so winget installs, the `.bat` launchers, separate server windows, the desktop
  shortcut and the real GitHub sign-in are unproven.
- `docker compose config` validates the compose file; the images were **not** built.

For a deployment beyond a lab demo you additionally need: HTTPS in front of the web app and
API (reverse proxy or hosting platform), `ENVIRONMENT=production`, strong secrets, database
backups, broker certificates from a recognised CA, and `SIMULATOR_ENABLED=false`.

Step-by-step instructions: `docs/INSTALLATION.md`.
