import { expect, test } from "@playwright/test";

import { login, logout } from "./helpers";

test("wrong password shows a generic error", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Username").fill("it.staff");
  await page.getByLabel("Password").fill("not-the-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toHaveText("Invalid username or password.");
});

test("unauthenticated visit redirects to login and back", async ({ page }) => {
  await page.goto("/loans");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await page.getByLabel("Username").fill("it.staff");
  await page.getByLabel("Password").fill(process.env.CAH_SEED_PASSWORD ?? "CampusDemo-2026!");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Loans" })).toBeVisible();
});

test("staff dashboard shows live metrics and logout works", async ({ page }) => {
  await login(page, "it.staff");
  await expect(page.getByRole("heading", { name: /Welcome back, Lina/ })).toBeVisible();
  await expect(page.getByRole("link", { name: /Active loans/ })).toContainText("2");
  await logout(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
});
