import React from "react";
import { render, screen, cleanup } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { PolicySummary } from "./policy-summary";
afterEach(cleanup);
it("visibly explains ANY bypass and reports only server condition flags", () => {
  render(
    <PolicySummary
      policy={{
        operator: "ANY",
        conditions: ["APPROVAL", "INACTIVITY"],
        releaseAt: null,
        inactivityDays: 30,
      }}
      approverCount={2}
      status={{ APPROVAL: true, INACTIVITY: false }}
    />,
  );
  expect(screen.getByText(/Other pending conditions/)).toBeTruthy();
  expect(screen.getByText("Satisfied")).toBeTruthy();
  expect(screen.getByText("Pending")).toBeTruthy();
});
