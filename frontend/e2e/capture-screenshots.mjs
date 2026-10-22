// Capture README screenshots from a running dev stack (seeded demo data).
// Usage: node e2e/capture-screenshots.mjs [baseURL] [outDir]
import { chromium } from "@playwright/test";

const base = process.argv[2] ?? "http://127.0.0.1:5183";
const out = process.argv[3] ?? "../docs/screenshots";
const password = process.env.CAH_SEED_PASSWORD ?? "CampusDemo-2026!";

const shots = [
  { user: "admin", path: "/", file: "dashboard.png" },
  { user: "it.staff", path: "/assets", file: "inventory.png" },
  { user: "it.staff", path: "/assets?search=IT-LAP-001", click: "IT-LAP-001", file: "asset-detail.png" },
  { user: "media.manager", path: "/reservations?view=review", file: "reservations.png" },
  { user: "it.staff", path: "/loans?state=all", file: "loans.png" },
  { user: "it.staff", path: "/maintenance?is_open=all", file: "maintenance.png" },
  { user: "admin", path: "/audit", file: "audit.png" },
  { user: "it.manager", path: "/transfers", file: "import-export.png" },
  { user: "student.ali", path: "/", file: "borrower-dashboard.png" },
  { user: null, path: "/login", file: "login.png" },
];

const browser = await chromium.launch();
// Sign in once per user (login is rate limited) and reuse the session cookies.
const sessions = new Map();
async function contextFor(user, viewport = { width: 1440, height: 900 }, deviceScaleFactor = 1) {
  const storageState = user ? sessions.get(user) : undefined;
  const context = await browser.newContext({ viewport, deviceScaleFactor, storageState });
  if (user && !storageState) {
    const page = await context.newPage();
    await page.goto(`${base}/login`);
    await page.getByLabel("Username").fill(user);
    await page.getByLabel("Password").fill(password);
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.getByRole("navigation", { name: "Main" }).waitFor();
    sessions.set(user, await context.storageState());
    await page.close();
  }
  return context;
}
for (const shot of shots) {
  const context = await contextFor(shot.user);
  const page = await context.newPage();
  await page.goto(`${base}${shot.path}`);
  if (shot.click) await page.getByRole("link", { name: new RegExp(shot.click) }).click();
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(400);
  await page.screenshot({ path: `${out}/${shot.file}`, fullPage: false });
  console.log("captured", shot.file);
  await context.close();
}
// mobile view
const mobile = await contextFor("it.staff", { width: 390, height: 844 }, 2);
const page = await mobile.newPage();
await page.goto(`${base}/assets`);
await page.waitForLoadState("networkidle");
await page.screenshot({ path: `${out}/mobile-inventory.png` });
console.log("captured mobile-inventory.png");
await browser.close();
