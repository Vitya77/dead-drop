"use client";
import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowUpRight,
  CheckCircle2,
  Inbox,
  LockKeyhole,
  Mail,
  ShieldCheck,
} from "lucide-react";
import { api } from "@/lib/api";
import { dateTime, noticeHref } from "@/lib/domain";
import { usePages, useResource } from "@/lib/queries";
import type {
  ApprovalRequest,
  Notice,
  Page,
  Received,
  ReleasedContent,
} from "@/lib/types";
import {
  Badge,
  ConfirmAction,
  Empty,
  ErrorMessage,
  humanize,
  Loading,
  PageHeading,
  useAction,
} from "./shared";
import { Button } from "./ui/button";
import { PolicySummary } from "./policy-summary";

export function ReceivedList() {
  const query = usePages<Received>("/received");
  const items = query.data?.pages.flatMap((p) => p.items) || [];
  return (
    <>
      <PageHeading eyebrow="Shared with you" title="Received">
        Invitations and messages from people who chose you.
      </PageHeading>
      <ErrorMessage error={query.error} />
      {query.isPending ? (
        <Loading />
      ) : !query.data ? (
        <Button onClick={() => void query.refetch()}>Try again</Button>
      ) : !items.length ? (
        <Empty title="A quiet inbox">
          When someone invites your verified email to a capsule, you’ll find it
          here.
        </Empty>
      ) : (
        <div className="capsule-grid">
          {items.map((item) => (
            <Link
              key={item.capsuleId}
              href={`/received/${item.capsuleId}`}
              className="capsule-card"
            >
              <div className="flex items-center justify-between">
                <span className="condition-icon">
                  {item.status === "AVAILABLE" ? (
                    <Mail className="size-4" />
                  ) : (
                    <LockKeyhole className="size-4" />
                  )}
                </span>
                <Badge value={item.status} />
              </div>
              <h2 className="mt-5 text-base">From {item.ownerDisplayName}</h2>
              <p className="muted mt-2 text-xs">
                {item.status === "AVAILABLE"
                  ? "A message is ready for you."
                  : item.status === "LOCKED"
                    ? "Waiting for its release conditions."
                    : "You removed access to this capsule."}
              </p>
              <div className="mt-auto flex justify-between gap-3 pt-6 text-[11px] text-muted-foreground">
                <span>Invited {dateTime(item.invitedAt)}</span>
                <ArrowUpRight className="size-4" />
              </div>
            </Link>
          ))}
        </div>
      )}
      {query.hasNextPage && (
        <Button
          variant="outline"
          className="mt-6"
          disabled={query.isFetchingNextPage}
          onClick={() => void query.fetchNextPage()}
        >
          {query.isFetchingNextPage ? "Loading…" : "Load more"}
        </Button>
      )}
    </>
  );
}

export function ReceivedDetail({ id }: { id: string }) {
  const query = useResource<Received>(`/received/${id}`);
  const item = query.data?.data;
  const content = useResource<ReleasedContent>(
    `/received/${id}/content`,
    true,
    item?.status === "AVAILABLE",
  );
  const client = useQueryClient();
  const afterAction = async (endpoint: string) => {
    await api(`/received/${id}/${endpoint}`, { method: "POST" });
    client.removeQueries({ queryKey: [`/received/${id}/content`] });
    await client.invalidateQueries();
  };
  return (
    <>
      <Link
        href="/received"
        className="mb-6 inline-flex items-center gap-2 text-xs text-muted-foreground"
      >
        <ArrowLeft className="size-3" />
        Received capsules
      </Link>
      <ErrorMessage error={query.error} />
      {query.isPending ? (
        <Loading />
      ) : !item ? (
        <div className="mt-4">
          <Button variant="outline" onClick={() => void query.refetch()}>
            Try again
          </Button>
        </div>
      ) : (
        <>
          <PageHeading
            eyebrow="Shared with you"
            title={`From ${item.ownerDisplayName}`}
            action={<Badge value={item.status} />}
          >
            Invited {dateTime(item.invitedAt)}
          </PageHeading>
          {item.status === "LOCKED" ? (
            <div className="card flex flex-col items-center py-14 text-center">
              <LockKeyhole className="mb-5 size-8 text-primary" />
              <h2>This moment hasn’t arrived yet.</h2>
              <p className="muted mt-3 max-w-md">
                The owner’s release conditions have not been met. Being invited
                does not grant early access, and a browser countdown cannot open
                the message.
              </p>
              <p className="hint mt-4">
                This page checks the server every 30 seconds while visible.
              </p>
            </div>
          ) : item.status === "ACCESS_REMOVED" ? (
            <div className="card stack">
              <h2>Access removed</h2>
              <p className="muted">
                You dismissed this invitation or removed your access. Opening an
                old link cannot restore it.
              </p>
            </div>
          ) : (
            <section className="card stack">
              <ErrorMessage error={content.error} />
              {content.isPending ? (
                <Loading label="Opening your message…" />
              ) : content.data && !content.error ? (
                <>
                  <div className="flex items-center gap-2 text-xs text-primary">
                    <Mail className="size-4" />
                    Released {dateTime(content.data.data.releasedAt)}
                  </div>
                  <h2 className="text-2xl">
                    {content.data.data.title || "A message for you"}
                  </h2>
                  <p className="message-text">{content.data.data.message}</p>
                </>
              ) : (
                <Button
                  variant="outline"
                  onClick={() => void content.refetch()}
                >
                  Retry message
                </Button>
              )}
            </section>
          )}
          {item.status !== "ACCESS_REMOVED" && (
            <div className="mt-6">
              <ConfirmAction
                destructive
                label={
                  item.status === "LOCKED"
                    ? "Dismiss invitation"
                    : "Remove my access"
                }
                title={
                  item.status === "LOCKED"
                    ? "Dismiss this invitation?"
                    : "Remove your access?"
                }
                description="You will lose access to this capsule and stop receiving its notifications. Old links cannot restore access. This does not change another recipient’s access or your separate approval role."
                action={() =>
                  afterAction(
                    item.status === "LOCKED" ? "dismiss" : "remove-access",
                  )
                }
              />
            </div>
          )}
        </>
      )}
    </>
  );
}

export function Approvals() {
  const query = useResource<Page<ApprovalRequest>>("/approvals");
  const client = useQueryClient();
  const items = query.data?.data.items;
  return (
    <>
      <PageHeading eyebrow="A matter of trust" title="Approvals">
        People have trusted you to help decide when a capsule can open.
      </PageHeading>
      <p className="info-box mb-6">
        Approval applies to the owner’s current activation. It cannot be
        withdrawn and does not grant access to the message. You may leave a
        request unanswered; there is no veto action.
      </p>
      <ErrorMessage error={query.error} />
      {query.isPending ? (
        <Loading />
      ) : !items ? (
        <Button onClick={() => void query.refetch()}>Try again</Button>
      ) : !items.length ? (
        <Empty title="Nothing needs your approval">
          Current requests will appear here when someone designates your
          verified email as an approver.
        </Empty>
      ) : (
        <div className="stack">
          {items.map((item) => (
            <article
              key={item.approvalId}
              data-capsule-id={item.capsuleId}
              className="card stack"
            >
              <div className="flex flex-wrap items-center justify-between gap-4">
                <h2 className="flex items-center gap-2">
                  <ShieldCheck className="size-5 text-primary" />
                  From {item.ownerDisplayName}
                </h2>
                {item.approved && (
                  <span className="flex items-center gap-2 text-sm text-primary">
                    <CheckCircle2 className="size-4" />
                    Approved for this activation
                  </span>
                )}
              </div>
              <PolicySummary
                policy={item.policy}
                approverCount={item.approverCount}
              />
              {!item.approved && (
                <div>
                  <ConfirmAction
                    label="Approve release"
                    title="Give your approval?"
                    description="This approval cannot be withdrawn. It counts toward the current activation only, may satisfy a release condition immediately, and does not let you read the message. If the owner edits the capsule, fresh approval will be required."
                    action={async () => {
                      try {
                        await api(`/approvals/${item.approvalId}`, {
                          method: "POST",
                          body: { activationId: item.activationId },
                        });
                      } finally {
                        await client.invalidateQueries();
                      }
                    }}
                  />
                </div>
              )}
            </article>
          ))}
        </div>
      )}
    </>
  );
}

export function Notifications() {
  const query = usePages<Notice>("/notifications");
  const client = useQueryClient();
  const task = useAction();
  const items = query.data?.pages.flatMap((p) => p.items) || [];
  return (
    <>
      <PageHeading eyebrow="Your updates" title="Notifications">
        Invitations, important moments, and reminders to check in.
      </PageHeading>
      <ErrorMessage error={query.error || task.error} />
      {query.isPending ? (
        <Loading />
      ) : !query.data ? (
        <Button onClick={() => void query.refetch()}>Try again</Button>
      ) : !items.length ? (
        <Empty title="You’re all caught up">
          New invitations, approval requests, and release notices will appear
          here.
        </Empty>
      ) : (
        <div className="overflow-hidden rounded-xl border border-border bg-white">
          {items.map((item) => (
            <article
              className={`flex flex-wrap items-center justify-between gap-4 border-b border-border p-5 last:border-0 ${item.read ? "" : "bg-[#f3f6ee]"}`}
              key={item.id}
            >
              <div className="flex min-w-0 items-start gap-4">
                <Inbox className="mt-1 size-5 text-primary" />
                <div>
                  <Link
                    href={noticeHref(item.kind, item.capsuleId)}
                    className="text-sm font-semibold hover:underline"
                  >
                    {humanize(item.kind)}
                  </Link>
                  <p className="muted mt-1 text-xs">
                    {dateTime(item.createdAt)} · {item.read ? "Read" : "Unread"}
                  </p>
                </div>
              </div>
              <div className="flex gap-2">
                {!item.read && (
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={task.pending}
                    onClick={() =>
                      void task.run(async () => {
                        await api(`/notifications/${item.id}/read`, {
                          method: "POST",
                        });
                        await client.invalidateQueries({
                          queryKey: ["/notifications"],
                        });
                      })
                    }
                  >
                    Mark read
                  </Button>
                )}
                <Button asChild variant="ghost" size="sm">
                  <Link href={noticeHref(item.kind, item.capsuleId)}>
                    Open
                    <ArrowUpRight />
                  </Link>
                </Button>
              </div>
            </article>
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
