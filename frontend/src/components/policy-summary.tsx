"use client";
import { CheckCircle2, Circle } from "lucide-react";
import { policyLines } from "@/lib/domain";
import type { Condition, Policy } from "@/lib/types";

export function PolicySummary({
  policy,
  approverCount,
  status,
}: {
  policy: Policy;
  approverCount: number;
  status?: Partial<Record<Condition, boolean>>;
}) {
  const lines = policyLines(policy, approverCount);
  return (
    <div className="space-y-4">
      <p className="text-sm font-medium">
        {!lines.length
          ? "No release conditions selected."
          : lines.length === 1
            ? "This capsule opens when:"
            : `This capsule opens when ${policy.operator === "ANY" ? "any one" : "all"} of these conditions ${policy.operator === "ANY" ? "is" : "are"} met:`}
      </p>
      <ul className="space-y-4">
        {lines.map((line, i) => {
          const satisfied = status?.[policy.conditions[i]];
          return (
            <li key={line} className="flex gap-3 text-sm leading-7">
              {satisfied ? (
                <CheckCircle2 className="mt-1 size-4 text-primary" />
              ) : (
                <Circle className="mt-1 size-4 text-muted-foreground/60" />
              )}
              <span>
                {line}
                {status && (
                  <span className="mt-1 block text-xs font-medium text-muted-foreground">
                    {satisfied ? "Satisfied" : "Pending"}
                  </span>
                )}
              </span>
            </li>
          );
        })}
      </ul>
      {policy.operator === "ANY" && lines.length > 1 && (
        <p className="warning-box">
          Any one condition can release this capsule. Other pending conditions,
          including an inactivity grace period, will not hold it back.
        </p>
      )}
    </div>
  );
}
