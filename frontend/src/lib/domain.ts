import { Temporal } from "@js-temporal/polyfill";
import type { CapsuleWrite, Policy } from "./types";

export const emptyCapsule = (): CapsuleWrite => ({
  title: "",
  message: "",
  recipients: [],
  approvers: [],
  policy: {
    operator: "ALL",
    conditions: [],
    releaseAt: null,
    inactivityDays: null,
  },
});
export const codePoints = (value: string) => Array.from(value).length;
export const emails = (value: string) => [
  ...new Set(
    value
      .split(/[\n,;]+/)
      .map((v) => v.trim().toLowerCase())
      .filter(Boolean),
  ),
];
export const emailValid = (value: string) =>
  /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value) && value.length <= 254;
export function localToInstant(value: string, zone: string) {
  return Temporal.PlainDateTime.from(value)
    .toZonedDateTime(zone, { disambiguation: "reject" })
    .toInstant()
    .toString();
}
export function instantToLocal(value: string | null, zone: string) {
  return value
    ? Temporal.Instant.from(value)
        .toZonedDateTimeISO(zone)
        .toPlainDateTime()
        .toString({ smallestUnit: "minute" })
    : "";
}
export function dateTime(value: string | null | undefined) {
  if (!value) return "Not yet";
  return new Intl.DateTimeFormat("en", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}
export function zonedDate(value: string) {
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const zoned = Temporal.Instant.from(value).toZonedDateTimeISO(zone);
  return `${dateTime(value)} · ${zone} (UTC${zoned.offset})`;
}
export function policyLines(policy: Policy, approverCount: number) {
  return policy.conditions.map((condition) => {
    if (condition === "DATE")
      return policy.releaseAt
        ? `The date arrives: ${zonedDate(policy.releaseAt)}.`
        : "Choose a release date.";
    if (condition === "APPROVAL")
      return `All ${approverCount} designated trusted ${approverCount === 1 ? "person approves" : "people approve"}. Approval alone does not grant message access.`;
    return `No explicit check-in for ${policy.inactivityDays ?? "…"} days, then seven full days after an in-app warning. Login and browsing do not count as check-in.`;
  });
}
export function activationErrors(value: CapsuleWrite, ownerEmail: string) {
  const errors: Record<string, string> = {};
  if (!value.message.trim())
    errors["/message"] = "Write a message before activating.";
  if (codePoints(value.message) > 20_000)
    errors["/message"] = "Use at most 20,000 characters.";
  if (codePoints(value.title) > 120)
    errors["/title"] = "Use at most 120 characters.";
  if (
    !value.recipients.length ||
    value.recipients.length > 10 ||
    value.recipients.some((e) => !emailValid(e))
  )
    errors["/recipients"] = "Add 1–10 distinct valid recipient emails.";
  if (!value.policy.conditions.length)
    errors["/policy/conditions"] = "Select at least one release condition.";
  if (
    value.policy.conditions.includes("DATE") &&
    (!value.policy.releaseAt ||
      new Date(value.policy.releaseAt).getTime() <= Date.now())
  )
    errors["/policy/releaseAt"] =
      "Choose a future date; the server checks the five-year limit.";
  if (
    value.policy.conditions.includes("INACTIVITY") &&
    (!Number.isInteger(value.policy.inactivityDays) ||
      value.policy.inactivityDays! < 1 ||
      value.policy.inactivityDays! > 365)
  )
    errors["/policy/inactivityDays"] = "Enter a whole number from 1 to 365.";
  if (value.policy.conditions.includes("APPROVAL")) {
    if (
      !value.approvers.length ||
      value.approvers.length > 10 ||
      value.approvers.some((e) => !emailValid(e))
    )
      errors["/approvers"] = "Add 1–10 distinct valid approver emails.";
    else if (value.approvers.includes(ownerEmail.toLowerCase()))
      errors["/approvers"] = "You cannot approve your own capsule.";
  }
  return errors;
}
export function safeReturn(value: string | null) {
  if (
    !value ||
    !value.startsWith("/") ||
    value.startsWith("//") ||
    /[\\\x00-\x20]/.test(value)
  )
    return "/capsules";
  const url = new URL(value, "https://deaddrop.invalid");
  if (
    url.origin !== "https://deaddrop.invalid" ||
    ["/login", "/register", "/verify-email", "/reset-password"].includes(
      url.pathname,
    )
  )
    return "/capsules";
  return `${url.pathname}${url.search}${url.hash}`;
}
export function noticeHref(kind: string, capsuleId: string | null) {
  if (kind === "APPROVAL_REQUEST") return "/approvals";
  if (kind === "INACTIVITY_WARNING") return "/check-in";
  return capsuleId ? `/received/${capsuleId}` : "/account";
}
