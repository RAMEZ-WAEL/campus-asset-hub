import { expect, test, type Page } from "@playwright/test";

import { localDateTime, login, logout, selectByText } from "./helpers";

async function openAsset(page: Page, tag: string) {
  await page.goto(`/assets?search=${tag}`);
  await page.getByRole("link", { name: new RegExp(tag) }).click();
  await expect(page.getByText(tag).first()).toBeVisible();
}

test("borrower requests, staff approves, overlap is refused", async ({ page }) => {
  await login(page, "student.ali");
  await openAsset(page, "IT-LAP-003");
  await page.getByRole("button", { name: "Reserve" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Starts").fill(localDateTime(6, 9));
  await dialog.getByLabel("Ends").fill(localDateTime(6, 11));
  await dialog.getByLabel("Purpose").fill("Capstone demo rehearsal");
  await dialog.getByRole("button", { name: "Request reservation" }).click();
  await expect(page.getByText("Reservation requested")).toBeVisible();
  await logout(page);

  // another borrower cannot take an overlapping slot
  await login(page, "student.maya");
  await openAsset(page, "IT-LAP-003");
  await page.getByRole("button", { name: "Reserve" }).click();
  await dialog.getByLabel("Starts").fill(localDateTime(6, 10));
  await dialog.getByLabel("Ends").fill(localDateTime(6, 12));
  await dialog.getByLabel("Purpose").fill("Overlapping request");
  await dialog.getByRole("button", { name: "Request reservation" }).click();
  await expect(dialog.getByText("This asset is already reserved during the requested period.")).toBeVisible();
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await logout(page);

  await login(page, "it.staff");
  await page.goto("/reservations?view=review&status=pending");
  const row = page.getByRole("row", { name: /Capstone demo rehearsal/ });
  await row.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByText(/Approved IT-LAP-003/)).toBeVisible();
  await page.getByLabel("Status").selectOption("approved");
  await expect(page.getByRole("row", { name: /Capstone demo rehearsal/ })).toContainText("Approved");
});

test("staff rejects a reservation with a reason", async ({ page }) => {
  await login(page, "it.staff");
  await page.goto("/reservations?view=review&status=pending");
  const row = page.getByRole("row", { name: /Field data collection/ });
  await row.getByRole("button", { name: "Reject" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Reject" }).click();
  await expect(dialog.getByText("A rejection reason is required.")).toBeVisible();
  await dialog.getByLabel(/Reason/).fill("Needed for exam proctoring that day");
  await dialog.getByRole("button", { name: "Reject" }).click();
  await expect(page.getByText("Reservation rejected.")).toBeVisible();
});

test("issue a loan and check it back in", async ({ page }) => {
  await login(page, "it.staff");
  await page.goto("/loans");
  await page.getByRole("button", { name: "Issue a loan" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Search asset").fill("IT-LAP-004");
  await selectByText(dialog.getByRole("combobox", { name: "Asset", exact: true }), "IT-LAP-004");
  await dialog.getByLabel("Search borrower").fill("ali");
  await selectByText(dialog.getByRole("combobox", { name: "Borrower", exact: true }), "Ali Hassan");
  await dialog.getByLabel("Due back").fill(localDateTime(3, 17));
  await dialog.getByRole("button", { name: "Issue loan" }).click();
  await expect(page.getByText("IT-LAP-004 issued to Ali Hassan.")).toBeVisible();

  const row = page.getByRole("row", { name: /IT-LAP-004/ });
  await row.getByRole("button", { name: "Check in" }).click();
  await page.getByRole("dialog").getByLabel("Condition on return").selectOption("good");
  await page.getByRole("dialog").getByRole("button", { name: "Confirm return" }).click();
  await expect(page.getByText("IT-LAP-004 checked in.")).toBeVisible();
  await expect(page.getByRole("row", { name: /IT-LAP-004/ })).toHaveCount(0);
});

test("overdue loans are flagged", async ({ page }) => {
  await login(page, "phys.staff");
  await page.goto("/loans?overdue=true");
  await expect(page.getByRole("row", { name: /PHYS-LAB-001/ })).toContainText("Overdue");
});

test("maintenance ticket takes asset offline until resolved", async ({ page }) => {
  await login(page, "it.staff");
  await openAsset(page, "IT-MON-009");
  await page.getByRole("button", { name: "New ticket" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Title").fill("Dead pixels top left");
  await dialog.getByLabel("Priority").selectOption("high");
  await dialog.getByRole("button", { name: "Open ticket" }).click();
  await expect(page.getByText(/Ticket MT-\d+ opened/)).toBeVisible();
  await expect(page.getByText("In maintenance").first()).toBeVisible();

  await page.goto("/maintenance");
  await page.getByRole("button", { name: /Dead pixels top left/ }).click();
  const ticket = page.getByRole("dialog");
  await ticket.getByLabel("Move to").selectOption("resolved");
  await ticket.getByRole("button", { name: "Update ticket" }).click();
  await expect(ticket.getByText("Describe the resolution before closing the ticket.")).toBeVisible();
  await ticket.getByLabel("Resolution").fill("Panel replaced under warranty");
  await ticket.getByRole("button", { name: "Update ticket" }).click();
  await expect(page.getByText(/is now resolved/)).toBeVisible();
  await ticket.getByRole("button", { name: "Close dialog" }).click();

  await openAsset(page, "IT-MON-009");
  await expect(page.getByText("In service").first()).toBeVisible();
});
