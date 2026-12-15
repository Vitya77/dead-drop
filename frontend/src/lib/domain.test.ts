import { describe, expect, it } from "vitest";
import {
  activationErrors,
  codePoints,
  emails,
  emptyCapsule,
  localToInstant,
  noticeHref,
  policyLines,
  safeReturn,
} from "./domain";

describe("capsule boundaries", () => {
  it("counts Unicode code points and keeps the 20,000-character boundary", () => {
    expect(codePoints("💌".repeat(20_000))).toBe(20_000);
    const value = emptyCapsule();
    value.message = "💌".repeat(20_000);
    value.recipients = ["friend@example.com"];
    value.policy = {
      operator: "ALL",
      conditions: ["APPROVAL"],
      releaseAt: null,
      inactivityDays: null,
    };
    value.approvers = ["trusted@example.com"];
    expect(activationErrors(value, "owner@example.com")).toEqual({});
    value.message += "a";
    expect(
      activationErrors(value, "owner@example.com")["/message"],
    ).toBeTruthy();
    value.message = " \n ";
    expect(
      activationErrors(value, "owner@example.com")["/message"],
    ).toBeTruthy();
  });
  it("canonicalizes distinct participant identities without guessing aliases", () => {
    expect(
      emails(
        " Friend@EXAMPLE.com,friend@example.com; other+tag@example.com\nother@example.com ",
      ),
    ).toEqual([
      "friend@example.com",
      "other+tag@example.com",
      "other@example.com",
    ]);
    const value = emptyCapsule();
    value.policy.conditions = ["APPROVAL", "INACTIVITY"];
    value.approvers = ["owner@example.com"];
    value.policy.inactivityDays = 1.5;
    const errors = activationErrors(value, "OWNER@example.com");
    expect(errors["/approvers"]).toBeTruthy();
    expect(errors["/policy/inactivityDays"]).toBeTruthy();
  });
});
describe("release dates", () => {
  it("rejects nonexistent and ambiguous DST local times", () => {
    expect(() => localToInstant("2027-03-28T03:30", "Europe/Kyiv")).toThrow();
    expect(() => localToInstant("2027-10-31T03:30", "Europe/Kyiv")).toThrow();
    expect(localToInstant("2027-06-01T12:00", "Europe/Kyiv")).toBe(
      "2027-06-01T09:00:00Z",
    );
  });
  it("does not preselect release conditions and describes unanimous approval and grace", () => {
    const policy = emptyCapsule().policy;
    expect(policy.conditions).toEqual([]);
    expect(policy.operator).toBe("ALL");
    policy.conditions = ["APPROVAL", "INACTIVITY"];
    policy.inactivityDays = 30;
    expect(policyLines(policy, 2).join(" ")).toContain(
      "All 2 designated trusted people approve",
    );
    expect(policyLines(policy, 2).join(" ")).toContain("seven full days");
  });
});
describe("navigation boundaries", () => {
  it.each([
    "https://evil.test",
    "//evil.test",
    "/\\evil.test",
    "/\nevil.test",
    "/login",
  ])("rejects unsafe or looping return target %s", (value) =>
    expect(safeReturn(value)).toBe("/capsules"),
  );
  it("preserves internal deep links and routes notice kinds without leaking messages", () => {
    expect(safeReturn("/received/capsule-id?view=locked")).toBe(
      "/received/capsule-id?view=locked",
    );
    expect(noticeHref("INACTIVITY_WARNING", "id")).toBe("/check-in");
    expect(noticeHref("APPROVAL_REQUEST", "id")).toBe("/approvals");
  });
});
