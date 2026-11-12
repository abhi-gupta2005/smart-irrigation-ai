# Web application (Next.js)

Next.js 14 (App Router), React 18, TypeScript, Tailwind CSS, Recharts, Leaflet.
Node.js 20 LTS or newer.

```
src/app/(auth)/   login, register, forgot-password, reset-password, verify-email
src/app/(app)/    dashboard, farms, devices, sensors, irrigation, predictions,
                  crop-analysis, analytics, notifications, settings
src/components/   UI kit, charts, map, camera capture, forms, navigation shell
src/lib/          API client (token refresh), hooks (polling), formatting, types
```

## Run

```bash
cp .env.example .env.local        # NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1
npm install
npm run dev                       # development with hot reload, http://localhost:3000
npm run build && npm start        # production build
npm run typecheck && npm run lint
```

`NEXT_PUBLIC_API_URL` is compiled into the browser bundle: it must be the address at which the
user's browser reaches the backend, and changing it requires a rebuild.

## Conventions

- Every figure on screen comes from the API. Simulated values carry a SIMULATED badge.
- Live pages poll every 5 seconds (`useApi(path, refreshMs)`).
- Charts: one measure and one y-axis per chart, fixed series colours separate from status
  colours, tooltip on hover (`src/components/charts.tsx`).
- The camera uses `getUserMedia` and falls back to file upload; browsers allow camera access
  only on HTTPS or `localhost`.
- The session (access and refresh token) is kept in the browser's local storage and refreshed
  automatically.

## Browser test

With the backend (simulator enabled) and this app running:

```bash
node ../tests/e2e/ui_smoke.mjs ./e2e-output path/to/a-leaf-photo.jpg
```

Requires Playwright with Chromium (`npm i -D playwright && npx playwright install chromium`).
