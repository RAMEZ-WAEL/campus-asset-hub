import { expect, type Locator, type Page } from "@playwright/test";

export const PASSWORD = process.env.CAH_SEED_PASSWORD ?? "CampusDemo-2026!";

export async function login(page: Page, username: string, password = PASSWORD) {
  await page.goto("/login");
  await page.getByLabel("Username").fill(username);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
}

export async function logout(page: Page) {
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
}

export function unique(prefix: string) {
  return `${prefix}-${Date.now().toString(36).toUpperCase()}`;
}

/** Value for a datetime-local input, `days` from now at `hour`:00 local time. */
export function localDateTime(days: number, hour: number) {
  const d = new Date();
  d.setDate(d.getDate() + days);
  d.setHours(hour, 0, 0, 0);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:00`;
}

/** Select the first <option> whose text contains ``text``. */
export async function selectByText(select: Locator, text: string) {
  const option = select.locator("option", { hasText: text }).first();
  await expect(option).toHaveCount(1);
  const value = await option.getAttribute("value");
  await select.selectOption(value ?? "");
}
