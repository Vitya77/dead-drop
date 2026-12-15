import { expect, test, type Page } from "@playwright/test";

async function emailLink(
  page: Page,
  email: string,
  kind: "verify-email" | "reset-password",
) {
  let link = "";
  await expect(async () => {
    const list = await page.request.get(
      `http://localhost:8025/api/v1/search?query=${encodeURIComponent(`to:${email}`)}`,
    );
    for (const message of (await list.json()).messages || []) {
      const detail = await page.request.get(
        `http://localhost:8025/api/v1/message/${message.ID}`,
      );
      const text = (await detail.json()).Text || "";
      const match = text.match(
        new RegExp(`http://localhost:3000/${kind}\\?token=[A-Za-z0-9_-]+`),
      );
      if (match) {
        link = match[0];
        break;
      }
    }
    expect(link).not.toBe("");
  }).toPass({ timeout: 45_000, intervals: [500, 1000, 2000] });
  return link;
}

test("register, verify by email, recover password, and delete account", async ({
  page,
}, testInfo) => {
  const email = `journey-${testInfo.project.name}-${Date.now()}@example.test`;
  const password = "a thoughtful original passphrase";
  const newPassword = "a fresh thoughtful passphrase";
  await page.goto("/register");
  await page.getByLabel(/Your name/).fill("A local test participant");
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page
    .getByRole("button", { name: "Create account", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Check your inbox" }),
  ).toBeVisible();
  await page.goto("/login");
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Verify your email", exact: true }),
  ).toBeVisible();
  await page.goto(await emailLink(page, email, "verify-email"));
  await page.getByRole("button", { name: "Verify email", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Email verified", exact: true }),
  ).toBeVisible();
  expect(page.url()).not.toContain("token=");
  await page.getByRole("link", { name: "Continue", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "My capsules", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await page.getByRole("link", { name: "Forgot your password?" }).click();
  await expect(
    page.getByRole("heading", { name: "Find your way back." }),
  ).toBeVisible();
  await page.getByLabel("Email address").fill(email);
  await page
    .getByRole("button", { name: "Send reset link", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Check your inbox" }),
  ).toBeVisible();
  await page.goto(await emailLink(page, email, "reset-password"));
  await page.getByLabel("New password").fill(newPassword);
  await page
    .getByRole("button", { name: "Reset password", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Password changed" }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Continue", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Welcome back." }),
  ).toBeVisible();
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(newPassword);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "My capsules", exact: true }),
  ).toBeVisible();
  await page.goto("/account");
  await page
    .getByRole("button", { name: "Delete my account", exact: true })
    .click();
  await page.getByLabel("Confirm your password").fill(newPassword);
  await page
    .getByRole("button", { name: "Permanently delete account", exact: true })
    .click();
  await expect(page).toHaveURL("/");
});
