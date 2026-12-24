import { expect, test } from "@playwright/test";

import { login, selectByText, unique } from "./helpers";

/** Each test reproduces a defect found by using the finished screens carelessly on purpose. */

test("changing two filters at once keeps both changes", async ({ page }) => {
  await login(page, "it.manager");
  await page.goto("/loans?overdue=true");
  await page.getByLabel("Show").selectOption("returned");
  await expect(page).toHaveURL(/state=returned/);
  await expect(page).not.toHaveURL(/overdue=true/);
  await page.goto("/maintenance?status=resolved");
  await page.getByLabel("Show").selectOption("all");
  await expect(page).toHaveURL(/is_open=all/);
  await expect(page).not.toHaveURL(/status=resolved/);
});

test("searching from a later page starts again at page one", async ({ page }) => {
  await login(page, "admin");
  await page.goto("/loans?state=all&page=2");
  await page.getByRole("searchbox", { name: "Search" }).fill("IT-");
  await expect(page).not.toHaveURL(/page=2/);
  await expect(page.getByText("We couldn't find that")).toHaveCount(0);
});

test("the inventory link clears an earlier search, in the box as well as in the list", async ({ page }) => {
  await login(page, "admin");
  await page.goto("/assets");
  const box = page.getByRole("searchbox", { name: "Search" });
  await box.fill("laptop");
  await expect(page).toHaveURL(/search=laptop/);
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Inventory" }).click();
  await expect(page).toHaveURL(/\/assets$/);
  await expect(box).toHaveValue("");
});

test("a page past the end falls back to one that exists", async ({ page }) => {
  await login(page, "admin");
  await page.goto("/assets?page=99");
  await expect(page.getByRole("table", { name: "Assets" })).toBeVisible();
  await expect(page).toHaveURL(/\/assets(\?page=\d)?$/);
});

test("opening a ticket does not move the list to page one", async ({ page }) => {
  await login(page, "admin");
  await page.route("**/api/v1/maintenance/?*", async (route) => {
    // Pretend there are many tickets so the second page exists.
    const url = new URL(route.request().url());
    url.searchParams.set("page", "1");
    const response = await route.fetch({ url: url.toString() });
    await route.fulfill({ response, json: { ...(await response.json()), count: 45 } });
  });
  await page.goto("/maintenance?page=2");
  await page.getByRole("table").getByRole("button").first().click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await expect(page).toHaveURL(/page=2/);
});

test("a picker never submits a choice the person can no longer see", async ({ page }) => {
  await login(page, "admin");
  await page.goto("/loans?new=1");
  const dialog = page.getByRole("dialog");
  const select = dialog.getByRole("combobox", { name: "Asset" });
  await expect(select.locator("option").nth(1)).toBeAttached();
  await select.selectOption({ index: 1 });
  const chosen = await select.locator("option:checked").textContent();
  await dialog.getByRole("searchbox", { name: "Search asset" }).fill("nothing matches this");
  await expect(select.locator("option:checked")).toHaveText(chosen!);
});

test("a system administrator without memberships can choose a department", async ({ page }) => {
  await login(page, "admin");
  await page.goto("/transfers");
  await selectByText(page.getByRole("combobox", { name: "Department" }), "I");
  await page.goto("/audit");
  await expect(page.getByRole("combobox", { name: "Department" }).locator("option").nth(1)).toBeAttached();
});

test("an empty date gives a clear message", async ({ page }) => {
  await login(page, "student.ali");
  await page.goto("/reservations");
  await page.getByRole("button", { name: "Request a reservation" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Starts").fill("");
  await dialog.getByRole("button", { name: "Request reservation" }).click();
  await expect(dialog.getByText("Something went wrong")).toHaveCount(0);
  await expect(dialog.getByText("This field is required.").first()).toBeVisible();
});

test("an error from one confirmation is not shown in the next", async ({ page }) => {
  await login(page, "it.staff");
  await page.goto("/reservations?view=review&status=pending");
  const reject = page.getByRole("button", { name: "Reject" });
  await reject.first().click();
  await page.getByRole("dialog").getByRole("button", { name: "Reject" }).click();
  await expect(page.getByRole("dialog").getByRole("alert")).toBeVisible();
  await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).click();
  await reject.first().click();
  await expect(page.getByRole("dialog").getByRole("alert")).toHaveCount(0);
});

test("borrowers are not offered staff-only choices when they report a problem", async ({ page }) => {
  await login(page, "student.ali");
  await page.goto("/maintenance");
  await page.getByRole("button", { name: /New ticket|Report a problem/ }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("combobox", { name: "Asset" })).toBeVisible();
  await expect(dialog.getByLabel(/out of service/)).toHaveCount(0);
  await expect(dialog.getByLabel("Assignee")).toHaveCount(0);
});

test("deactivating a department asks first", async ({ page }) => {
  await login(page, "admin");
  await page.goto("/admin");
  await page.getByRole("tab", { name: "Departments & categories" }).click();
  await page.getByRole("button", { name: "Deactivate" }).first().click();
  await expect(page.getByRole("dialog", { name: /Deactivate/ })).toBeVisible();
  await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("button", { name: "Activate", exact: true })).toHaveCount(0);
});

test("two people editing different fields of one asset do not undo each other", async ({ page, browser }) => {
  await login(page, "it.manager");
  await page.goto("/assets");
  await page.getByRole("table").getByRole("link").first().click();
  await page.getByRole("link", { name: "Edit" }).click();
  await expect(page.getByLabel("Name *")).not.toHaveValue("");
  const other = await (await browser.newContext()).newPage();
  await login(other, "it.staff");
  await other.goto(page.url());
  await expect(other.getByLabel("Name *")).not.toHaveValue("");

  const room = unique("R");
  await other.getByLabel("Room").fill(room);
  await other.getByRole("button", { name: "Save changes" }).click();
  await expect(other.getByText("Asset updated.")).toBeVisible();
  const building = unique("B");
  await page.getByLabel("Building").fill(building);
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText(`${building}, ${room}`)).toBeVisible();
});

test("tabs work with the arrow keys", async ({ page }) => {
  await login(page, "it.staff");
  await page.goto("/reservations");
  await page.getByRole("tab", { name: "My reservations" }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: "Department queue" })).toBeFocused();
  await expect(page.getByRole("tab", { name: "Department queue" })).toHaveAttribute("aria-selected", "true");
});

test("the browser tab says which page is open", async ({ page }) => {
  await login(page, "it.staff");
  await page.goto("/loans");
  await expect(page).toHaveTitle("Loans · Campus Asset Hub");
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("the closed menu cannot be reached with the keyboard, and Escape closes it", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Username").fill("it.staff");
    await page.getByLabel("Password").fill(process.env.CAH_SEED_PASSWORD ?? "CampusDemo-2026!");
    await page.getByRole("button", { name: "Sign in" }).click();
    const menu = page.getByRole("button", { name: "Open navigation" });
    await expect(menu).toBeVisible();
    await expect(page.getByRole("link", { name: "Inventory" })).toBeHidden();
    await menu.click();
    await expect(page.getByRole("link", { name: "Inventory" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("link", { name: "Inventory" })).toBeHidden();
  });

  test("no page scrolls sideways", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Username").fill("admin");
    await page.getByLabel("Password").fill(process.env.CAH_SEED_PASSWORD ?? "CampusDemo-2026!");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    for (const path of ["/", "/assets", "/assets/1", "/assets/1/edit", "/reservations?view=review", "/loans", "/maintenance", "/audit", "/transfers", "/admin", "/account"]) {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await page.waitForLoadState("networkidle"); // the rows, not only the frame
      const overflow = await page.evaluate<number>("document.documentElement.scrollWidth - document.documentElement.clientWidth");
      expect(overflow, path).toBeLessThanOrEqual(0);
    }
  });
});

test("the administration page survives a reload", async ({ page }) => {
  await login(page, "admin");
  await page.goto("/admin?tab=users");
  await page.reload();
  await expect(page.getByRole("heading", { name: "Administration" })).toBeVisible();
  await expect(page.getByRole("tab", { name: "User accounts" })).toHaveAttribute("aria-selected", "true");
});
