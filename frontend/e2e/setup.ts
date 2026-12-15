import { request } from "@playwright/test";

export const password = "thoughtful future demo 2026";
export const email = (role: string) => `${role}.frontend@example.test`;

export default async function setup() {
  const api = await request.newContext({
    baseURL: process.env.E2E_BASE_URL || "http://localhost:3000",
  });
  const mailbox = await request.newContext({
    baseURL: "http://localhost:8025",
  });
  for (const role of ["owner", "recipient", "approver", "admin"]) {
    const login = await api.post("/api/v1/auth/login", {
      data: { email: email(role), password },
      headers: { Origin: "http://localhost:3000" },
    });
    if (!login.ok())
      throw new Error(
        "Run the local seed command documented in frontend/README.md before browser tests.",
      );
    const token = (await login.json()).accessToken;
    const profile = await api.get("/api/v1/me", {
      headers: { Authorization: `Bearer ${token}` },
    });
    if ((await profile.json()).status === "ACTIVE") continue;
    let verificationToken = "";
    for (let attempt = 0; attempt < 30 && !verificationToken; attempt++) {
      const search = await mailbox.get(
        `/api/v1/search?query=${encodeURIComponent(`to:${email(role)}`)}`,
      );
      const messages = (await search.json()).messages || [];
      for (const message of messages) {
        const detail = await mailbox.get(`/api/v1/message/${message.ID}`);
        const text = (await detail.json()).Text || "";
        const match = text.match(/verify-email\?token=([A-Za-z0-9_-]+)/);
        if (match) {
          verificationToken = match[1];
          break;
        }
      }
      if (!verificationToken)
        await new Promise((resolve) => setTimeout(resolve, 1000));
    }
    if (!verificationToken)
      throw new Error(
        `No Mailpit verification email found for ${role}. Check worker and Beat.`,
      );
    const verify = await api.post("/api/v1/auth/verify-email", {
      data: { token: verificationToken },
    });
    if (!verify.ok())
      throw new Error(`Could not verify the local ${role} account.`);
  }
  await api.dispose();
  await mailbox.dispose();
}
