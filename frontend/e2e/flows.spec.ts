import { expect, test, type Page } from "@playwright/test";
import { email, password } from "./setup";

async function signIn(page: Page, role: string, next = "/capsules") {
  await page.goto(`/login?next=${encodeURIComponent(next)}`);
  await page.getByLabel("Email address").fill(email(role));
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(new RegExp(next.replaceAll("/", "\\/")));
}
async function noOverflow(page: Page) {
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
}
test("public page and authentication layouts fit the required widths", async ({
  page,
  browser,
}, testInfo) => {
  console.log(`${testInfo.project.name}: ${browser.version()}`);
  for (const width of [360, 768, 1440]) {
    await page.setViewportSize({ width, height: 1000 });
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await noOverflow(page);
    await page.screenshot({
      path: `test-results/landing-${testInfo.project.name}-${width}.png`,
      fullPage: true,
    });
    await page.goto("/register");
    await noOverflow(page);
    await page.getByLabel("Email address").focus();
    await expect(page.getByLabel("Email address")).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(page.getByLabel("Password", { exact: true })).toBeFocused();
  }
});

test("guided authoring, locked recipient, approval, reading, check-in, and admin", async ({
  browser,
  page,
}, testInfo) => {
  const title = `A future moment · ${testInfo.project.name} · ${Date.now()}`;
  const message =
    "Dear tomorrow,\nKeep this 💌 safe. <script>window.capsuleExecuted=true</script>";
  await signIn(page, "owner");
  await page.getByRole("link", { name: "New capsule" }).click();
  await page.getByLabel(/Capsule title/).fill(title);
  await page.getByLabel("Your message").fill(message);
  for (const width of [360, 768, 1440]) {
    await page.setViewportSize({ width, height: 1000 });
    await noOverflow(page);
    await page.screenshot({
      path: `test-results/editor-${testInfo.project.name}-${width}.png`,
      fullPage: true,
    });
  }
  await page.getByRole("button", { name: "Save and continue" }).click();
  await expect(
    page.getByRole("heading", { name: "Who is this for?" }),
  ).toBeVisible();
  await page.getByLabel("Recipient email addresses").fill(email("recipient"));
  await page.getByRole("button", { name: "Save and continue" }).click();
  await page
    .getByRole("checkbox", { name: /Approval from trusted people/ })
    .check();
  await page
    .getByLabel("Trusted approver email addresses")
    .fill(email("approver"));
  await page.getByRole("button", { name: "Save and continue" }).click();
  await page.getByRole("button", { name: "Review activation" }).click();
  await page.getByRole("button", { name: "Confirm activation" }).click();
  await expect(
    page.getByRole("heading", { name: title, exact: true }),
  ).toBeVisible();
  const capsuleId = page.url().split("/").pop()!;
  const recipientContext = await browser.newContext();
  const recipient = await recipientContext.newPage();
  await signIn(recipient, "recipient", `/received/${capsuleId}`);
  await expect(
    recipient.getByRole("heading", { name: "This moment hasn’t arrived yet." }),
  ).toBeVisible();
  await expect(recipient.getByText(message)).toHaveCount(0);
  await page.getByRole("link", { name: "Edit capsule", exact: true }).click();
  await page.getByLabel("Your message").fill(message + "\nA considered edit.");
  await page.getByRole("button", { name: "Save draft", exact: true }).click();
  await expect(page.getByRole("dialog")).toContainText(
    "Save changes and pause?",
  );
  await page.getByRole("button", { name: "Save and pause" }).click();
  await page.getByRole("button", { name: "4 Review", exact: true }).click();
  await page.getByRole("button", { name: "Review activation" }).click();
  await page.getByRole("button", { name: "Confirm activation" }).click();
  await expect(
    page.getByRole("heading", { name: title, exact: true }),
  ).toBeVisible();
  const approverContext = await browser.newContext();
  const approver = await approverContext.newPage();
  await signIn(approver, "approver", "/approvals");
  await expect(
    approver.getByText(/All 1 designated trusted person approves/).first(),
  ).toBeVisible();
  await expect(approver.getByText(title, { exact: true })).toHaveCount(0);
  const approve = approver
    .locator(`[data-capsule-id="${capsuleId}"]`)
    .getByRole("button", {
      name: "Approve release",
      exact: true,
    });
  await approve.click();
  await approver
    .getByRole("dialog")
    .getByRole("button", { name: "Approve release", exact: true })
    .click();
  await expect(approver.getByRole("dialog")).toHaveCount(0);
  await recipient.reload();
  await expect(
    recipient.getByRole("heading", { name: title, exact: true }),
  ).toBeVisible({ timeout: 45_000 });
  await expect(
    recipient.getByText(message + "\nA considered edit.", { exact: true }),
  ).toBeVisible();
  expect(
    await recipient.evaluate(
      () =>
        (window as unknown as { capsuleExecuted?: boolean }).capsuleExecuted,
    ),
  ).toBeUndefined();
  const headersResponse = recipient.waitForResponse(
    (response) =>
      response.url().endsWith(`/api/v1/received/${capsuleId}/content`) &&
      response.status() === 200,
  );
  await recipient.reload();
  expect((await headersResponse).headers()["cache-control"]).toContain(
    "no-store",
  );
  for (const width of [360, 768, 1440]) {
    await recipient.setViewportSize({ width, height: 1000 });
    await noOverflow(recipient);
    await recipient.screenshot({
      path: `test-results/reader-${testInfo.project.name}-${width}.png`,
      fullPage: true,
    });
  }
  await recipient
    .getByRole("button", { name: "Remove my access", exact: true })
    .click();
  await recipient
    .getByRole("dialog")
    .getByRole("button", { name: "Remove my access", exact: true })
    .click();
  await expect(
    recipient.getByRole("heading", { name: "Access removed", exact: true }),
  ).toBeVisible();
  await expect(
    recipient.getByText(message + "\nA considered edit.", { exact: true }),
  ).toHaveCount(0);
  await page.goto("/check-in");
  await page
    .getByRole("button", { name: "I’m here — check in", exact: true })
    .click();
  await expect(page.getByRole("status")).toContainText("Server confirmed");
  await page.goto("/admin");
  await expect(
    page.getByRole("heading", { name: "Administrator access required." }),
  ).toBeVisible();
  const adminContext = await browser.newContext();
  const admin = await adminContext.newPage();
  await signIn(admin, "admin", "/admin");
  await expect(
    admin.getByRole("heading", { name: "Administration", exact: true }),
  ).toBeVisible();
  await expect(admin.getByText(message)).toHaveCount(0);
  await admin.getByLabel("Account status").selectOption("ACTIVE");
  const approverRow = admin
    .getByRole("row")
    .filter({ hasText: email("approver") });
  while (
    !(await approverRow.count()) &&
    (await admin
      .getByRole("button", { name: "Load more", exact: true })
      .isVisible())
  ) {
    await admin.getByRole("button", { name: "Load more", exact: true }).click();
  }
  await approverRow
    .getByRole("button", { name: "Suspend", exact: true })
    .click();
  await admin.getByLabel("Reason").fill("Local browser integration check");
  await admin
    .getByRole("button", { name: "Confirm suspension", exact: true })
    .click();
  await approver.reload();
  await expect(approver).toHaveURL(/\/login/);
  await admin.getByLabel("Account status").selectOption("SUSPENDED");
  const suspendedRow = admin
    .getByRole("row")
    .filter({ hasText: email("approver") });
  await suspendedRow
    .getByRole("button", { name: "Restore", exact: true })
    .click();
  await admin
    .getByRole("dialog")
    .getByRole("button", { name: "Restore", exact: true })
    .click();
  await expect(suspendedRow).toHaveCount(0);
  await admin
    .getByRole("button", { name: "Failed emails", exact: true })
    .click();
  await expect(admin.getByText(/Retry starts a new bounded/)).toBeVisible();
  await adminContext.close();
  await approverContext.close();
  await recipientContext.close();
});

test("reload, concurrent tabs, unsaved navigation, failed saves, and stale ETags", async ({
  page,
  context,
}) => {
  await signIn(page, "owner");
  const tab = await context.newPage();
  await Promise.all([page.reload(), tab.goto("/capsules")]);
  await expect(
    page.getByRole("heading", { name: "My capsules", exact: true }),
  ).toBeVisible();
  await expect(
    tab.getByRole("heading", { name: "My capsules", exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "New capsule" }).click();
  await page.getByLabel("Your message").fill("Retain my unsaved message 💌");
  await page
    .getByRole("link", { name: "Back to capsules", exact: true })
    .click();
  await expect(page.getByRole("dialog")).toContainText(
    "Leave unsaved changes?",
  );
  await page.getByRole("button", { name: "Keep editing", exact: true }).click();
  await page.goBack();
  await expect(page.getByRole("dialog")).toContainText(
    "Leave unsaved changes?",
  );
  await page.getByRole("button", { name: "Keep editing", exact: true }).click();
  await page.route("**/api/v1/capsules", (route) =>
    route.request().method() === "POST" ? route.abort() : route.continue(),
  );
  await page.getByRole("button", { name: "Save draft", exact: true }).click();
  await expect(
    page.getByRole("alert").filter({ hasText: "Check your connection" }),
  ).toContainText("Check your connection");
  await expect(page.getByLabel("Your message")).toHaveValue(
    "Retain my unsaved message 💌",
  );
  await page.unroute("**/api/v1/capsules");
  await page.getByRole("button", { name: "Save draft", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Draft saved");
  await page.getByLabel("Your message").fill("Keep this local change");
  await page.route("**/api/v1/capsules/*", (route) =>
    route.request().method() === "PATCH"
      ? route.fulfill({
          status: 412,
          contentType: "application/problem+json",
          body: JSON.stringify({
            title: "Version mismatch",
            status: 412,
            code: "VERSION_MISMATCH",
          }),
        })
      : route.continue(),
  );
  await page.getByRole("button", { name: "Save draft", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Review the current server version" }),
  ).toBeVisible();
  await expect(page.getByLabel("Your message")).toHaveValue(
    "Keep this local change",
  );
  expect(
    await page.evaluate(() => [localStorage.length, sessionStorage.length]),
  ).toEqual([0, 0]);
  await tab.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page).toHaveURL(/\/login/);
  await expect(tab).toHaveURL(/\/login/);
});
