// End-to-end UI test (Playwright): drives the real web app against a running backend with the
// built-in device simulator and saves screenshots.
//
//   Prerequisites:  backend on :8000 with SIMULATOR_ENABLED=true, frontend on :3000 (see docs/TESTING.md)
//   Run:            node tests/e2e/ui_smoke.mjs [output-dir] [path-to-a-leaf-photo.jpg]
//
// Exits with code 1 if a step fails or the app logs an unexpected console / network error.
import { createRequire } from "module";
import fs from "fs";
import path from "path";

const require = createRequire(import.meta.url);
const { chromium, devices } = require("playwright");

const BASE = process.env.APP_URL || "http://localhost:3000";
const OUT = process.argv[2] || "./e2e-output";
const PHOTO = process.argv[3] || null;
fs.mkdirSync(OUT, { recursive: true });

const problems = [];
const steps = [];
const email = `e2e-${Date.now()}@example.com`;
const password = "Str0ng-Passw0rd!";

function watch(page) {
  page.on("console", (msg) => {
    const text = msg.text();
    if (msg.type() === "error" && !/openstreetmap|ERR_|Failed to load resource/.test(text)) problems.push(`console: ${text}`);
  });
  page.on("pageerror", (err) => problems.push(`pageerror: ${err.message}`));
  page.on("response", (res) => {
    const url = res.url();
    // 409 = a deliberately blocked irrigation request (safety check) – expected in this test.
    if (url.includes("/api/v1/") && res.status() >= 400 && ![401, 409].includes(res.status())) problems.push(`http ${res.status()}: ${res.request().method()} ${url}`);
    // The web app's own pages, scripts and styles must always load.
    if (url.startsWith(BASE) && res.status() >= 400) problems.push(`http ${res.status()}: ${url}`);
  });
}

async function step(name, fn) {
  const started = Date.now();
  try {
    await fn();
    steps.push({ name, ok: true, ms: Date.now() - started });
    console.log(`  ok   ${name} (${Date.now() - started} ms)`);
  } catch (err) {
    steps.push({ name, ok: false, error: String(err).split("\n")[0] });
    console.log(`  FAIL ${name}: ${String(err).split("\n")[0]}`);
    throw err;
  }
}

// Open a page and give React time to hydrate before the test types or clicks (a cold server can
// deliver the HTML well before the scripts). Pages that poll never go fully idle, so this is capped.
async function open(page, route) {
  await page.goto(`${BASE}${route}`);
  await page.waitForLoadState("networkidle", { timeout: 8000 }).catch(() => {});
}

const shot = (page, name) => page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: true });
const field = (page, label) => page.locator("label", { hasText: label }).locator("input, select, textarea").first();

const browser = await chromium.launch();
const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
const page = await context.newPage();
watch(page);

try {
  await step("register an account", async () => {
    await open(page, `/register`);
    await field(page, "Full name").fill("Demo Farmer");
    await field(page, "E-mail").fill(email);
    await field(page, /^Password/).fill(password);
    await field(page, "Confirm password").fill(password);
    await shot(page, "01-register");
    await page.getByRole("button", { name: "Create account" }).click();
    await page.waitForURL("**/dashboard");
    await page.getByText("Set up your first farm").waitFor();
    await shot(page, "02-dashboard-empty");
  });

  await step("create a farm with a location", async () => {
    await open(page, `/farms`);
    await page.getByRole("button", { name: "New farm" }).first().click();
    await field(page, "Farm name").fill("Green Acres Demo Farm");
    await field(page, "Place / village").fill("Lucknow, Uttar Pradesh");
    await field(page, "Total area").fill("2.5");
    await field(page, "Latitude").fill("26.8467");
    await field(page, "Longitude").fill("80.9462");
    await page.waitForTimeout(600);
    await shot(page, "03-farm-form");
    await page.getByRole("button", { name: "Create farm" }).click();
    await page.waitForURL("**/farms/*");
    await page.getByRole("heading", { name: "Green Acres Demo Farm" }).waitFor();
  });

  await step("add a field, a crop and an irrigation zone", async () => {
    await page.getByRole("button", { name: "Add field" }).click();
    await field(page, "Field name").fill("North plot");
    await field(page, "Area (m²)").fill("400");
    await field(page, "Soil type").selectOption("loam");
    await page.getByRole("dialog").getByRole("button", { name: "Add field" }).click();
    await page.getByRole("heading", { name: "North plot" }).waitFor();

    await page.getByRole("button", { name: "Add crop" }).click();
    await field(page, "Crop").selectOption({ label: "Wheat (cereal)" });
    const planted = new Date(Date.now() - 50 * 86400000).toISOString().slice(0, 10);
    await field(page, "Planting date").fill(planted);
    await page.getByRole("dialog").getByRole("button", { name: "Add crop" }).click();
    await page.getByText("day 50").waitFor();

    await page.getByRole("button", { name: "Add zone" }).click();
    await field(page, "Zone name").fill("Zone A – drip line");
    await field(page, "Irrigated area").fill("40");
    await page.getByRole("button", { name: "Suggest" }).click();
    await page.getByText("readily available water").waitFor();
    await field(page, "Maximum run time").fill("300");
    await field(page, "Maximum volume per run").fill("40");
    await field(page, "Minimum pause between AI runs").fill("0");
    await shot(page, "04-zone-form");
    await page.getByRole("button", { name: "Create zone" }).click();
    await page.getByRole("link", { name: "Zone A – drip line" }).waitFor();
    await shot(page, "05-farm-detail");
  });

  await step("register a simulated controller", async () => {
    await open(page, `/devices`);
    await page.getByRole("button", { name: "Register device" }).first().click();
    await field(page, "Device name").fill("Pump house controller");
    await field(page, "Irrigation zone").selectOption({ index: 1 });
    await page.getByText("Simulated device (mock mode)").click();
    await page.getByRole("dialog").getByRole("button", { name: "Register device" }).click();
    await page.getByText("Copy the device secret now").waitFor();
    await shot(page, "06-device-registered");
    await page.getByRole("button", { name: "Done" }).click();
    await page.getByText("Online").first().waitFor({ timeout: 15000 });
    await shot(page, "07-devices");
  });

  await step("dashboard shows live simulated readings", async () => {
    await open(page, `/dashboard`);
    await page.getByRole("heading", { name: "Zone A – drip line" }).waitFor();
    await page.getByText("This dashboard includes simulated data").waitFor();
    await page.getByText(/Reading (just now|\d+ s ago)/).waitFor({ timeout: 15000 });
    await shot(page, "08-dashboard-live");
  });

  await step("live sensor page shows readings and history charts", async () => {
    await open(page, `/sensors`);
    await page.getByText("Soil moisture").first().waitFor();
    await page.getByRole("button", { name: "Last hour" }).click();
    // history refreshes every 10 s on the short ranges; wait until at least two readings form a line
    await page.waitForFunction(() => Array.from(document.querySelectorAll(".recharts-line-curve"))
      .some((el) => (el.getAttribute("d") || "").length > 30), null, { timeout: 45000 });
    await shot(page, "09-sensors");
  });

  await step("manual irrigation: start, acknowledgement, completion", async () => {
    await open(page, `/irrigation`);
    await page.getByText("Zone status").waitFor();
    await field(page, "Run time (minutes)").fill("0.2");
    await page.getByRole("button", { name: "Start irrigation" }).click();
    await page.getByText("Approved").waitFor();
    await page.getByText("Command acknowledgement").waitFor();
    await page.getByText("Irrigation in progress").waitFor({ timeout: 15000 });
    await shot(page, "10-irrigation-running");
    await page.getByText(/Delivered \d+(\.\d+)? L in \d+ s/).waitFor({ timeout: 40000 });
    await shot(page, "11-irrigation-completed");
  });

  await step("safety interlock: empty tank blocks irrigation", async () => {
    await open(page, `/devices`);
    await page.getByRole("link", { name: "Pump house controller" }).click();
    await page.getByRole("button", { name: "Empty tank (6 %)" }).click();
    await page.waitForTimeout(5000);
    await open(page, `/irrigation`);
    await page.getByText("Zone status").waitFor();
    await field(page, "Run time (minutes)").fill("1");
    await page.getByRole("button", { name: "Start irrigation" }).click();
    await page.getByText("Blocked by safety checks").first().waitFor();
    await page.getByText(/Tank level 6 %/).first().waitFor();
    await shot(page, "12-irrigation-blocked");
    await open(page, `/devices`);
    await page.getByRole("link", { name: "Pump house controller" }).click();
    await page.getByRole("button", { name: "Refill tank" }).click();
    await page.getByRole("button", { name: "Dry soil (18 %)" }).click();
    await page.waitForTimeout(5000);
    await shot(page, "13-device-detail");
  });

  await step("water prediction with explanation and model comparison", async () => {
    await open(page, `/predictions`);
    await page.getByRole("button", { name: "Run prediction now" }).click();
    await page.getByText("Is irrigation required?").waitFor({ timeout: 30000 });
    await page.getByText("What influenced this prediction").waitFor();
    await page.getByText("ET baseline (FAO-56)").first().waitFor();
    await shot(page, "14-prediction");
  });

  await step("AI-assisted cycle is validated by the safety engine", async () => {
    await open(page, `/irrigation`);
    await page.getByText("Zone status").waitFor();
    await page.getByRole("button", { name: "Evaluate now (no action)" }).click();
    await page.getByText("Model output:").waitFor({ timeout: 30000 });
    await page.getByText("Evaluation only").waitFor();
    await shot(page, "15-ai-evaluation");
  });

  if (PHOTO) {
    await step("crop photo upload and analysis report", async () => {
      await open(page, `/crop-analysis`);
      await page.getByText("New analysis").waitFor();
      await page.locator('input[type="file"]').setInputFiles(PHOTO);
      await page.getByRole("button", { name: "Analyse this photo" }).click();
      await page.getByRole("heading", { name: "Crop health screening" }).waitFor({ timeout: 30000 });
      await page.getByText("Crop identification is not active").waitFor();
      await page.getByText("Recommended next inspection steps").waitFor();
      await shot(page, "16-crop-analysis");
    });
  }

  await step("analytics, exports, notifications and settings", async () => {
    await open(page, `/analytics`);
    await page.getByText("Water applied").first().waitFor();
    await page.locator(".recharts-bar-rectangle").first().waitFor({ state: "attached", timeout: 20000 });
    const [csv] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: /Irrigation events \(CSV\)/ }).click()]);
    const csvPath = path.join(OUT, "irrigation_events.csv");
    await csv.saveAs(csvPath);
    if (!fs.readFileSync(csvPath, "utf8").startsWith("requested_at_utc")) throw new Error("CSV export has unexpected content");
    const [pdf] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "PDF report" }).click()]);
    const pdfPath = path.join(OUT, "irrigation_report.pdf");
    await pdf.saveAs(pdfPath);
    if (!fs.readFileSync(pdfPath).subarray(0, 4).equals(Buffer.from("%PDF"))) throw new Error("PDF export is not a PDF");
    await shot(page, "17-analytics");

    await open(page, `/notifications`);
    await page.getByText(/Irrigation (completed|started)/).first().waitFor();
    await shot(page, "18-notifications");

    await open(page, `/settings`);
    await page.getByText("System status").waitFor();
    await page.getByText("Not trained").waitFor();
    await shot(page, "19-settings");
  });

  await step("sign out and sign in again", async () => {
    await page.getByRole("button", { name: "Sign out" }).click();
    await page.waitForURL("**/login");
    await field(page, "E-mail").fill(email);
    await field(page, "Password").fill(password);
    await shot(page, "20-login");
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.waitForURL("**/dashboard");
  });

  await step("mobile layout", async () => {
    const mobile = await browser.newContext({ ...devices["Pixel 7"] });
    const mpage = await mobile.newPage();
    watch(mpage);
    await open(mpage, `/login`);
    await field(mpage, "E-mail").fill(email);
    await field(mpage, "Password").fill(password);
    await mpage.getByRole("button", { name: "Sign in" }).click();
    await mpage.waitForURL("**/dashboard");
    await mpage.getByRole("heading", { name: "Zone A – drip line" }).waitFor();
    await mpage.screenshot({ path: path.join(OUT, "21-mobile-dashboard.png"), fullPage: true });
    const overflow = await mpage.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    if (overflow > 1) throw new Error(`mobile dashboard scrolls horizontally by ${overflow}px`);
    await mpage.getByRole("button", { name: "Open menu" }).click();
    await mpage.getByRole("dialog", { name: "Menu" }).getByRole("navigation").getByRole("link", { name: "Irrigation", exact: true }).click();
    await mpage.getByText("Zone status").waitFor();
    await mpage.screenshot({ path: path.join(OUT, "22-mobile-irrigation.png"), fullPage: true });
    const overflow2 = await mpage.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    if (overflow2 > 1) throw new Error(`mobile irrigation page scrolls horizontally by ${overflow2}px`);
    await mobile.close();
  });
} catch (err) {
  await shot(page, "zz-failure").catch(() => undefined);
} finally {
  await browser.close();
}

const failed = steps.filter((s) => !s.ok);
fs.writeFileSync(path.join(OUT, "result.json"), JSON.stringify({ steps, problems }, null, 2));
console.log(`\n${steps.length - failed.length}/${steps.length} steps passed, ${problems.length} unexpected console/network problems`);
problems.slice(0, 15).forEach((p) => console.log("  ! " + p));
process.exit(failed.length || problems.length ? 1 : 0);
