"use client";
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { dateTime } from "@/lib/domain";
import { usePages } from "@/lib/queries";
import type { AdminAccount, FailedEmail } from "@/lib/types";
import { useAuth } from "./providers";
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
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from "./ui/dialog";

export function Administration() {
  const { account } = useAuth();
  if (!account?.isAdmin)
    return (
      <div className="card stack">
        <h1>Administrator access required.</h1>
        <p className="muted">
          This account does not have operational administrator permissions.
        </p>
      </div>
    );
  return <AdminContent />;
}
function AdminContent() {
  const [tab, setTab] = useState("accounts");
  return (
    <>
      <PageHeading eyebrow="Restricted operations" title="Administration">
        Account and delivery metadata. Administrator privileges do not grant
        message access.
      </PageHeading>
      <div className="filters" aria-label="Administration views">
        <button
          className="filter"
          aria-pressed={tab === "accounts"}
          onClick={() => setTab("accounts")}
        >
          Accounts
        </button>
        <button
          className="filter"
          aria-pressed={tab === "email"}
          onClick={() => setTab("email")}
        >
          Failed emails
        </button>
      </div>
      {tab === "accounts" ? <Accounts /> : <FailedEmails />}
    </>
  );
}
function Accounts() {
  const [status, setStatus] = useState("");
  const query = usePages<AdminAccount>(
    `/admin/accounts${status ? `?status=${status}` : ""}`,
  );
  const client = useQueryClient();
  const [target, setTarget] = useState<AdminAccount | null>(null);
  const [reason, setReason] = useState("");
  const task = useAction();
  const items = query.data?.pages.flatMap((p) => p.items) || [];
  return (
    <div className="stack">
      <div className="field max-w-xs">
        <label htmlFor="account-status">Account status</label>
        <select
          id="account-status"
          value={status}
          onChange={(e) => setStatus(e.target.value)}
        >
          <option value="">All accounts</option>
          {["UNVERIFIED", "ACTIVE", "SUSPENDED"].map((value) => (
            <option value={value} key={value}>
              {humanize(value)}
            </option>
          ))}
        </select>
      </div>
      <ErrorMessage error={query.error} />
      {query.isPending ? (
        <Loading />
      ) : !query.data ? (
        <Button onClick={() => void query.refetch()}>Try again</Button>
      ) : !items.length ? (
        <Empty title="No matching accounts">Try another status filter.</Empty>
      ) : (
        <div className="table-wrap rounded-xl border border-border bg-white">
          <table>
            <thead>
              <tr>
                <th>Account</th>
                <th>Status</th>
                <th>Created</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={item.id}>
                  <td>
                    <p className="font-medium">
                      {item.displayName || "Unnamed account"}
                    </p>
                    <p className="muted break-all">{item.email}</p>
                    {item.isAdmin && <p className="hint">Administrator</p>}
                  </td>
                  <td>
                    <Badge value={item.status} />
                  </td>
                  <td>{dateTime(item.createdAt)}</td>
                  <td>
                    {item.status === "SUSPENDED" ? (
                      <ConfirmAction
                        label="Restore"
                        title="Restore this account?"
                        description="Restoration permits participation again. Previously paused owned capsules stay paused until the owner explicitly reactivates them."
                        action={async () => {
                          await api(`/admin/accounts/${item.id}/suspension`, {
                            method: "DELETE",
                          });
                          await client.invalidateQueries();
                        }}
                      />
                    ) : (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => {
                          setTarget(item);
                          setReason("");
                          task.setError(null);
                        }}
                      >
                        Suspend
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {query.hasNextPage && (
        <Button
          variant="outline"
          disabled={query.isFetchingNextPage}
          onClick={() => void query.fetchNextPage()}
        >
          Load more
        </Button>
      )}
      <Dialog
        open={!!target}
        onOpenChange={(value) => {
          if (!value && !task.pending) setTarget(null);
        }}
      >
        <DialogContent>
          <DialogTitle className="text-xl font-semibold">
            Suspend this account?
          </DialogTitle>
          <DialogDescription className="muted">
            Suspending {target?.email} revokes sessions, blocks participation,
            and pauses the owner’s unreleased active capsules. Restoration will
            not automatically reactivate them.
          </DialogDescription>
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              void task.run(async () => {
                await api(`/admin/accounts/${target!.id}/suspension`, {
                  method: "PUT",
                  body: { reason },
                });
                setTarget(null);
                await client.invalidateQueries();
              });
            }}
          >
            <div className="field">
              <label htmlFor="suspension-reason">Reason</label>
              <textarea
                id="suspension-reason"
                required
                minLength={3}
                maxLength={500}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                disabled={task.pending}
              />
            </div>
            <ErrorMessage error={task.error} />
            <div className="flex justify-end gap-2">
              <Button
                variant="outline"
                disabled={task.pending}
                onClick={() => setTarget(null)}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                variant="destructive"
                disabled={task.pending}
              >
                {task.pending ? "Suspending…" : "Confirm suspension"}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
function FailedEmails() {
  const query = usePages<FailedEmail>("/admin/notifications/failed");
  const client = useQueryClient();
  const [message, setMessage] = useState("");
  const items = query.data?.pages.flatMap((p) => p.items) || [];
  return (
    <div className="stack">
      <p className="info-box">
        Retry starts a new bounded email-delivery cycle. It does not release a
        capsule or prove inbox delivery.
      </p>
      {message && (
        <p className="success-box" role="status">
          {message}
        </p>
      )}
      <ErrorMessage error={query.error} />
      {query.isPending ? (
        <Loading />
      ) : !query.data ? (
        <Button onClick={() => void query.refetch()}>Try again</Button>
      ) : !items.length ? (
        <Empty title="No failed emails">
          Delivery failures that need attention will appear here.
        </Empty>
      ) : (
        <div className="stack">
          {items.map((item) => (
            <article key={item.id} className="card">
              <div className="flex flex-wrap items-center justify-between gap-5">
                <div>
                  <h2 className="text-base">{humanize(item.kind)}</h2>
                  <p className="muted mt-1 break-all text-sm">
                    {item.recipientEmail}
                  </p>
                  <p className="hint mt-3">
                    {item.attempts} attempts · Cycle {item.retryCycle} · Failed{" "}
                    {dateTime(item.failedAt)}
                  </p>
                  <p className="hint">
                    Reason: {item.errorCode || "Unknown delivery error"}
                  </p>
                </div>
                <ConfirmAction
                  label="Retry email"
                  title="Start another delivery cycle?"
                  description="The backend will deduplicate against an in-flight attempt. The retry does not change message-access rules."
                  action={async () => {
                    const result = await api<{ started: boolean }>(
                      `/admin/notifications/${item.id}/retry`,
                      { method: "POST" },
                    );
                    setMessage(
                      result.data.started
                        ? "A new delivery cycle was started."
                        : "No new cycle started; the backend reports no additional retry was needed.",
                    );
                    await client.invalidateQueries();
                  }}
                />
              </div>
            </article>
          ))}
        </div>
      )}
      {query.hasNextPage && (
        <Button
          variant="outline"
          disabled={query.isFetchingNextPage}
          onClick={() => void query.fetchNextPage()}
        >
          Load more
        </Button>
      )}
    </div>
  );
}
