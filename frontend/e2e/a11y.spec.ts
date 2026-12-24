import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

import { login } from "./helpers";

const PAGES = [
  "/",
  "/assets",
  "/assets/1",
  "/assets/1/edit",
  "/assets/new",
  "/reservations?view=review",
  "/loans",
  "/maintenance",
  "/audit",
  "/transfers",
  "/admin",
  "/admin?tab=users",
  "/admin?tab=departments",
  "/account",
];

test("login page has no WCAG A/AA violations", async ({ page }) => {
  await page.goto("/login");
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.nodes.length}`)).toEqual([]);
});

test("main screens have no WCAG A/AA violations", async ({ page }) => {
  test.setTimeout(90_000);
  await login(page, "admin");
  for (const path of PAGES) {
    await page.goto(path);
    // Without this the check could pass on an error page or on another application.
    await expect(page.getByRole("navigation", { name: "Main" }), path).toBeVisible();
    await expect(page.getByRole("heading", { level: 1 }), path).toBeVisible();
    await page.waitForLoadState("networkidle");
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(results.violations.map((v) => `${path} ${v.id}: ${v.nodes.map((n) => n.target.join(" ")).slice(0, 3).join(" | ")}`)).toEqual([]);
  }
});

test("asset detail and an open dialog have no WCAG A/AA violations", async ({ page }) => {
  await login(page, "it.staff");
  await page.goto("/assets?search=IT-LAP-005");
  await page.getByRole("link", { name: /IT-LAP-005/ }).click();
  await expect(page.getByRole("heading", { name: /ThinkPad/ })).toBeVisible();
  let results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect(results.violations.map((v) => v.id)).toEqual([]);
  await page.getByRole("button", { name: "Issue loan" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  results = await new AxeBuilder({ page }).include("dialog").withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect(results.violations.map((v) => v.id)).toEqual([]);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();
});
