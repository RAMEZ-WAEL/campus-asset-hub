import { expect, test } from "@playwright/test";

import { login, logout } from "./helpers";

test("borrower navigation hides staff-only areas and direct URLs are refused", async ({ page }) => {
  await login(page, "student.ali");
  const nav = page.getByRole("navigation", { name: "Main" });
  await expect(nav.getByRole("link", { name: "Inventory" })).toBeVisible();
  await expect(nav.getByRole("link", { name: "Audit trail" })).toHaveCount(0);
  await expect(nav.getByRole("link", { name: "Administration" })).toHaveCount(0);
  await page.goto("/audit");
  await expect(page.getByText("You don't have access to this")).toBeVisible();
});

test("assets of another department are not reachable by URL", async ({ page }) => {
  await login(page, "phys.staff");
  await page.goto("/assets?search=PHYS-LAB-002");
  await page.getByRole("link", { name: /PHYS-LAB-002/ }).click();
  await expect(page.getByRole("heading", { name: /Tektronix/ })).toBeVisible();
  const url = page.url();
  await logout(page);

  await login(page, "student.noah"); // media borrower only
  await page.goto(url);
  await expect(page.getByText("We couldn't find that")).toBeVisible();
});

test("manager cannot grant the manager role", async ({ page }) => {
  await login(page, "it.manager");
  await page.getByRole("link", { name: "Administration" }).click();
  const role = page.getByLabel("Role", { exact: true });
  await expect(role.locator("option")).toHaveText(["Borrower", "Staff"]);
});

test("CSV import reports row errors and imports nothing", async ({ page }) => {
  await login(page, "it.manager");
  await page.goto("/transfers");
  await page.getByLabel("Department").selectOption({ label: "IT Services" });
  const csv = "inventory_tag,name,category,purchase_cost\nIT-NEW-1,Docking station,Laptop,120\nIT-LAP-001,Duplicate tag,Laptop,10\nIT-NEW-2,Mystery,Unknown cat,-5\n";
  await page.getByLabel("CSV file").setInputFiles({ name: "bad.csv", mimeType: "text/csv", buffer: Buffer.from(csv) });
  await page.getByRole("button", { name: "Validate and import" }).click();
  const alert = page.getByRole("alert").filter({ hasText: "Nothing was imported" });
  await expect(alert).toBeVisible();
  await expect(alert.getByRole("row", { name: /3 inventory_tag An asset with this tag already exists/ })).toBeVisible();
  await expect(alert.getByRole("row", { name: /4 category Unknown category/ })).toBeVisible();

  const good = "inventory_tag,name,category\nIT-NEW-1,Docking station,Laptop\nIT-NEW-2,Docking station,Laptop\n";
  await page.getByLabel("CSV file").setInputFiles({ name: "good.csv", mimeType: "text/csv", buffer: Buffer.from(good) });
  await page.getByRole("button", { name: "Validate and import" }).click();
  await expect(page.getByText("Imported 2 of 2 rows into IT Services.")).toBeVisible();
});
