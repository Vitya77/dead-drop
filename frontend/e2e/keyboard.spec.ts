import { expect, test, type Locator, type Page } from "@playwright/test";
import { email, password } from "./setup";

async function enter(page: Page, control: Locator) {
  await expect(control).toBeVisible();
  await expect(control).toBeEnabled();
  await control.focus();
  await page.keyboard.press("Enter");
}
async function login(page: Page, role: string, path: string) {
  await page.goto(`/login?next=${encodeURIComponent(path)}`);
  await page.getByLabel("Email address").focus();
  await page.keyboard.type(email(role));
  await page.keyboard.press("Tab");
  await page.keyboard.type(password);
  await enter(page, page.getByRole("button", { name: "Sign in", exact: true }));
  await expect(page).toHaveURL(new RegExp(path));
}

test("keyboard authoring, activation, approval, reading, check-in, and deletion", async ({
  page,
  browser,
}) => {
  const title = `Keyboard capsule ${Date.now()}`;
  await login(page, "owner", "/capsules");
  await enter(page, page.getByRole("link", { name: "New capsule" }));
  await page.getByLabel(/Capsule title/).focus();
  await page.keyboard.type(title);
  await page.keyboard.press("Tab");
  await page.keyboard.type("A message prepared using the keyboard.");
  await enter(page, page.getByRole("button", { name: "Save and continue" }));
  await page.getByLabel("Recipient email addresses").focus();
  await page.keyboard.type(email("owner"));
  await enter(page, page.getByRole("button", { name: "Save and continue" }));
  await page
    .getByRole("checkbox", { name: /Approval from trusted people/ })
    .focus();
  await page.keyboard.press("Space");
  await page.getByLabel("Trusted approver email addresses").focus();
  await page.keyboard.type(email("approver"));
  await enter(page, page.getByRole("button", { name: "Save and continue" }));
  await enter(page, page.getByRole("button", { name: "Review activation" }));
  await enter(page, page.getByRole("button", { name: "Confirm activation" }));
  await expect(
    page.getByRole("heading", { name: title, exact: true }),
  ).toBeVisible();
  const id = page.url().split("/").pop()!;
  const context = await browser.newContext();
  const approver = await context.newPage();
  await login(approver, "approver", "/approvals");
  await enter(
    approver,
    approver
      .locator(`[data-capsule-id="${id}"]`)
      .getByRole("button", { name: "Approve release", exact: true }),
  );
  await enter(
    approver,
    approver
      .getByRole("dialog")
      .getByRole("button", { name: "Approve release", exact: true }),
  );
  await expect(approver.getByRole("dialog")).toHaveCount(0);
  await enter(page, page.getByRole("link", { name: "Received", exact: true }));
  await enter(page, page.locator(`a[href="/received/${id}"]`));
  await expect(
    page.getByRole("heading", { name: title, exact: true }),
  ).toBeVisible({ timeout: 45_000 });
  await expect(
    page.getByText("A message prepared using the keyboard.", { exact: true }),
  ).toBeVisible();
  await page.keyboard.press("PageDown");
  await enter(page, page.getByRole("link", { name: "Check-in", exact: true }));
  await enter(
    page,
    page.getByRole("button", { name: "I’m here — check in", exact: true }),
  );
  await expect(
    page.getByRole("status").filter({ hasText: "Server confirmed" }),
  ).toBeVisible();
  await enter(
    page,
    page.getByRole("link", { name: "My capsules", exact: true }),
  );
  await enter(page, page.locator(`a[href="/capsules/${id}"]`));
  await enter(
    page,
    page.getByRole("button", { name: "Delete capsule", exact: true }),
  );
  await enter(
    page,
    page
      .getByRole("dialog")
      .getByRole("button", { name: "Delete capsule", exact: true }),
  );
  await expect(page).toHaveURL("/capsules");
  await context.close();
});
