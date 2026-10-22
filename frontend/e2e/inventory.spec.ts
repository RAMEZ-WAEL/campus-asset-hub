import { expect, test } from "@playwright/test";

import { login, unique } from "./helpers";

test("search, filter and open an asset", async ({ page }) => {
  await login(page, "it.staff");
  await page.getByRole("link", { name: "Inventory" }).click();
  await page.getByLabel("Search", { exact: true }).fill("ThinkPad");
  await expect(page.getByText(/^4 assets$/)).toBeVisible();
  await page.getByLabel("Availability").selectOption("true");
  await expect(page).toHaveURL(/available=true/);
  await page.getByRole("link", { name: /ThinkPad/ }).first().click();
  await expect(page.getByRole("heading", { name: "Lenovo ThinkPad T14 Gen 4" })).toBeVisible();
  await expect(page.getByText("Serial number")).toBeVisible();
});

test("create asset shows field errors, then succeeds", async ({ page }) => {
  await login(page, "it.staff");
  await page.goto("/assets/new");
  await page.getByRole("button", { name: "Add asset" }).click();
  await expect(page.getByText("This field may not be blank.").first()).toBeVisible();

  const tag = unique("IT-E2E");
  await page.getByLabel("Inventory tag").fill(tag);
  await page.getByRole("textbox", { name: "Name", exact: true }).fill("Logitech Rally Bar");
  await page.getByLabel("Category").selectOption({ label: "Audio" });
  await page.getByLabel("Serial number").fill(`${tag}-SN`);
  await page.getByLabel("Purchase cost (USD)").fill("2999");
  await page.getByRole("button", { name: "Add asset" }).click();
  await expect(page.getByRole("heading", { name: "Logitech Rally Bar" })).toBeVisible();
  await expect(page.getByText(tag, { exact: true }).first()).toBeVisible(); // breadcrumb + header

  // duplicate tag is rejected by the server with a field error
  await page.goto("/assets/new");
  await page.getByLabel("Inventory tag").fill(tag.toLowerCase());
  await page.getByRole("textbox", { name: "Name", exact: true }).fill("Duplicate");
  await page.getByLabel("Category").selectOption({ label: "Audio" });
  await page.getByRole("button", { name: "Add asset" }).click();
  await expect(page.getByText("An asset with this inventory tag already exists.")).toBeVisible();
});
