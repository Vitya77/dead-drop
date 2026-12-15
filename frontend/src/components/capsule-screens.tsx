"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowUpRight,
  Archive,
  CalendarDays,
  Plus,
} from "lucide-react";
import { api } from "@/lib/api";
import { dateTime } from "@/lib/domain";
import { usePages, useResource } from "@/lib/queries";
import type {
  Capsule,
  CapsuleSummary,
  CapsuleState,
  History,
} from "@/lib/types";
import {
  Badge,
  ConfirmAction,
  Empty,
  ErrorMessage,
  humanize,
  Loading,
  PageHeading,
} from "./shared";
import { Button } from "./ui/button";
import { PolicySummary } from "./policy-summary";

export function CapsuleList() {
  const [state, setState] = useState<CapsuleState | "">("");
  const query = usePages<CapsuleSummary>(
    `/capsules${state ? `?state=${state}` : ""}`,
  );
  const capsules = query.data?.pages.flatMap((p) => p.items) || [];
  return (
    <>
      <PageHeading
        eyebrow="A little care, for later"
        title="My capsules"
        action={
          <Button asChild>
            <Link href="/capsules/new">
              <Plus />
              New capsule
            </Link>
          </Button>
        }
      >
        Words you’ve kept for the people and moments that matter.
      </PageHeading>
      <div className="info-box mb-7 flex items-center gap-3">
        <Archive className="size-5" />
        <p>
          Your messages stay private until the conditions you choose are met.
          Start with a draft; there’s no rush.
        </p>
      </div>
      <div className="filters" aria-label="Filter capsules by state">
        {(["", "DRAFT", "ACTIVE", "PAUSED", "RELEASED"] as const).map(
          (value) => (
            <button
              key={value}
              className="filter"
              aria-pressed={state === value}
              onClick={() => setState(value)}
            >
              {value ? humanize(value) : "All capsules"}
            </button>
          ),
        )}
      </div>
      <ErrorMessage error={query.error} />
      {query.isPending ? (
        <Loading />
      ) : !query.data ? (
        <Button
          className="mt-4"
          variant="outline"
          onClick={() => void query.refetch()}
        >
          Try again
        </Button>
      ) : !capsules.length ? (
        <Empty
          title={
            state
              ? `No ${state.toLowerCase()} capsules`
              : "Your first capsule starts here"
          }
          href="/capsules/new"
          action="Create a capsule"
        >
          A few thoughtful words can mean a lot, even long after today.
        </Empty>
      ) : (
        <div className="capsule-grid">
          {capsules.map((capsule) => (
            <Link
              href={`/capsules/${capsule.id}`}
              key={capsule.id}
              className="capsule-card"
            >
              <div className="flex items-center justify-between">
                <span className="condition-icon">
                  <Archive className="size-4" />
                </span>
                <Badge value={capsule.state} />
              </div>
              <h2 className="mt-5 break-words text-base">
                {capsule.title || "Untitled capsule"}
              </h2>
              <div className="mt-auto flex items-center justify-between gap-3 pt-6 text-[11px] text-muted-foreground">
                <span className="flex items-center gap-1.5">
                  <CalendarDays className="size-3" />
                  Updated {dateTime(capsule.updatedAt)}
                </span>
                <ArrowUpRight className="size-4" />
              </div>
            </Link>
          ))}
        </div>
      )}
      {query.hasNextPage && (
        <Button
          className="mt-6"
          variant="outline"
          disabled={query.isFetchingNextPage}
          onClick={() => void query.fetchNextPage()}
        >
          {query.isFetchingNextPage ? "Loading…" : "Load more"}
        </Button>
      )}
    </>
  );
}

export function CapsuleDetail({ id }: { id: string }) {
  const query = useResource<Capsule>(`/capsules/${id}`);
  const history = useResource<History>(`/capsules/${id}/history`);
  const client = useQueryClient();
  const router = useRouter();
  const capsule = query.data?.data;
  async function pause() {
    try {
      await api(`/capsules/${id}/pause`, { method: "POST" });
    } finally {
      await client.invalidateQueries();
    }
  }
  return (
    <>
      <Link
        href="/capsules"
        className="mb-6 inline-flex items-center gap-2 text-xs text-muted-foreground"
      >
        <ArrowLeft className="size-3" />
        All capsules
      </Link>
      <ErrorMessage error={query.error} />
      {query.isPending ? (
        <Loading />
      ) : !capsule ? (
        <Button variant="outline" onClick={() => void query.refetch()}>
          Try again
        </Button>
      ) : (
        <>
          <PageHeading
            eyebrow="Your capsule"
            title={capsule.title || "Untitled capsule"}
            action={<Badge value={capsule.state} />}
          >
            Last updated {dateTime(capsule.updatedAt)}
          </PageHeading>
          {capsule.inactivity?.warningStartedAt &&
            capsule.state === "ACTIVE" && (
              <div className="warning-box mb-6">
                <strong>A check-in is due.</strong> The inactivity warning was
                recorded {dateTime(capsule.inactivity.warningStartedAt)}. Grace
                ends {dateTime(capsule.inactivity.graceEndsAt)}.
                <Link className="ml-2 font-semibold underline" href="/check-in">
                  Check in now
                </Link>
              </div>
            )}
          <div className="mb-7 flex flex-wrap gap-2">
            {capsule.state !== "RELEASED" && (
              <Button asChild>
                <Link href={`/capsules/${id}/edit`}>
                  {capsule.state === "ACTIVE"
                    ? "Edit capsule"
                    : "Continue editing"}
                </Link>
              </Button>
            )}
            {["DRAFT", "PAUSED"].includes(capsule.state) && (
              <Button asChild variant="outline">
                <Link href={`/capsules/${id}/edit?step=review`}>
                  Review and activate
                </Link>
              </Button>
            )}
            {capsule.state === "ACTIVE" && (
              <ConfirmAction
                label="Pause"
                title="Pause this capsule?"
                description="Evaluation stops. Current approvals and inactivity warning progress will be cleared. Reactivation starts fresh and requires your confirmation."
                action={pause}
              />
            )}
            <ConfirmAction
              label="Delete capsule"
              title="Delete this capsule?"
              description="Access ends immediately for you and all recipients. This cannot recall copies already read. Primary message content is purged within 30 days; encrypted backups can retain remnants longer under the retention policy."
              destructive
              action={async () => {
                await api(`/capsules/${id}`, { method: "DELETE" });
                await client.invalidateQueries();
                router.push("/capsules");
              }}
            />
          </div>
          <div className="detail-grid">
            <div className="stack">
              <section className="card">
                <p className="eyebrow mb-5">Your message</p>
                {capsule.message ? (
                  <p className="message-text">{capsule.message}</p>
                ) : (
                  <p className="muted">Your draft has no message yet.</p>
                )}
              </section>
              <section className="card stack">
                <h2>People</h2>
                <div>
                  <p className="field-label mb-2">Recipients</p>
                  {capsule.recipients.length ? (
                    <ul className="space-y-1 text-sm">
                      {capsule.recipients.map((email) => (
                        <li className="break-all" key={email}>
                          {email}
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="muted text-sm">No recipients yet.</p>
                  )}
                </div>
                {capsule.policy.conditions.includes("APPROVAL") && (
                  <div>
                    <p className="field-label mb-2">Trusted approvers</p>
                    <ul className="space-y-1 text-sm">
                      {capsule.approvers.map((email) => (
                        <li className="break-all" key={email}>
                          {email}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </section>
            </div>
            <section className="card stack">
              <h2>Release conditions</h2>
              <PolicySummary
                policy={capsule.policy}
                approverCount={capsule.approvers.length}
                status={
                  capsule.state === "ACTIVE"
                    ? capsule.conditionStatus
                    : undefined
                }
              />
              <dl>
                <div className="meta-row">
                  <dt>Activated</dt>
                  <dd>{dateTime(capsule.activatedAt)}</dd>
                </div>
                <div className="meta-row">
                  <dt>Released</dt>
                  <dd>{dateTime(capsule.releasedAt)}</dd>
                </div>
                {capsule.inactivity && (
                  <>
                    <div className="meta-row">
                      <dt>Inactivity baseline</dt>
                      <dd>{dateTime(capsule.inactivity.baselineAt)}</dd>
                    </div>
                    <div className="meta-row">
                      <dt>Interval ends</dt>
                      <dd>{dateTime(capsule.inactivity.expiresAt)}</dd>
                    </div>
                    <div className="meta-row">
                      <dt>Grace ends</dt>
                      <dd>{dateTime(capsule.inactivity.graceEndsAt)}</dd>
                    </div>
                  </>
                )}
              </dl>
              <p className="hint">
                Status comes from the server and refreshes every 30 seconds
                while this view is visible. Reaching a deadline does not by
                itself confirm release.
              </p>
            </section>
          </div>
          <section className="card mt-6 stack">
            <h2>Activity and email delivery</h2>
            <ErrorMessage error={history.error} />
            {history.isPending ? (
              <Loading />
            ) : history.data ? (
              <>
                <div className="space-y-3">
                  {history.data.data.events.length ? (
                    history.data.data.events.map((event, i) => (
                      <div
                        key={i}
                        className="flex flex-wrap justify-between gap-2 border-b border-border pb-3 text-sm"
                      >
                        <span>
                          {humanize(event.type)}{" "}
                          <span className="muted text-xs">
                            · {event.outcome}
                          </span>
                        </span>
                        <time className="muted text-xs">
                          {dateTime(event.at)}
                        </time>
                      </div>
                    ))
                  ) : (
                    <p className="muted text-sm">No activity recorded yet.</p>
                  )}
                </div>
                <h3 className="text-sm font-semibold">Email delivery</h3>
                {history.data.data.emails.length ? (
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>Notice</th>
                          <th>Recipient</th>
                          <th>Status</th>
                        </tr>
                      </thead>
                      <tbody>
                        {history.data.data.emails.map((email, i) => (
                          <tr key={i}>
                            <td>{humanize(email.kind)}</td>
                            <td className="break-all">{email.recipient}</td>
                            <td>
                              <Badge value={email.status} />
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <p className="muted text-sm">No email notices yet.</p>
                )}
                <p className="hint">
                  Email acceptance does not prove inbox delivery or reading.
                  Release is independent of email delivery.
                </p>
              </>
            ) : (
              <Button variant="outline" onClick={() => void history.refetch()}>
                Retry history
              </Button>
            )}
          </section>
        </>
      )}
    </>
  );
}
