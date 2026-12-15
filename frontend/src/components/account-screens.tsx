"use client";
import Link from "next/link";
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { CheckCheck, Clock3, Sprout } from "lucide-react";
import { api, clearSession } from "@/lib/api";
import { dateTime } from "@/lib/domain";
import { useResource } from "@/lib/queries";
import type {
  Account as AccountType,
  Capsule,
  CapsuleSummary,
  Page,
} from "@/lib/types";
import { useAuth } from "./providers";
import { Badge, ErrorMessage, Loading, PageHeading, useAction } from "./shared";
import { Button } from "./ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from "./ui/dialog";

function InactivityWarning({ id }: { id: string }) {
  const query = useResource<Capsule>(`/capsules/${id}`);
  const item = query.data?.data;
  if (query.error) return <ErrorMessage error={query.error} />;
  if (!item?.inactivity || item.state !== "ACTIVE") return null;
  return (
    <div
      className={item.inactivity.warningStartedAt ? "warning-box" : "info-box"}
    >
      <Link href={`/capsules/${id}`} className="font-semibold underline">
        {item.title || "Untitled capsule"}
      </Link>
      <p className="mt-1">
        {item.inactivity.warningStartedAt
          ? `A warning was recorded ${dateTime(item.inactivity.warningStartedAt)}. Grace ends ${dateTime(item.inactivity.graceEndsAt)}.`
          : `Inactivity interval ends ${dateTime(item.inactivity.expiresAt)}. A recorded warning would then start seven days of grace.`}
      </p>
    </div>
  );
}
export function CheckIn() {
  const { reloadAccount } = useAuth();
  const client = useQueryClient();
  const profile = useResource<AccountType>("/me");
  // The active limit is 20, so one page covers every possible warning without a new aggregate API.
  const active = useResource<Page<CapsuleSummary>>(
    "/capsules?state=ACTIVE&limit=20",
  );
  const [result, setResult] = useState<{
    checkedInAt: string;
    affectedCapsules: number;
  } | null>(null);
  const task = useAction();
  return (
    <>
      <PageHeading
        eyebrow="A small action, a little peace of mind"
        title="I’m here."
      >
        One explicit check-in resets inactivity and warning progress across your
        unreleased capsules.
      </PageHeading>
      <div className="card mx-auto mb-6 max-w-2xl text-center">
        <span className="mx-auto mb-5 grid size-16 place-items-center rounded-full bg-[#edf2e5]">
          <Sprout className="size-7 text-primary" />
        </span>
        <h2 className="text-2xl">Keep your future plans on your terms.</h2>
        <p className="muted mx-auto mt-3 max-w-md text-sm leading-7">
          Check-in preserves your chosen dates and current approvals. It cannot
          relock a released capsule, and another condition under ANY can still
          release it.
        </p>
        <div className="mt-6 flex items-center justify-center gap-2 text-xs text-muted-foreground">
          <Clock3 className="size-4" />
          Last check-in: {dateTime(profile.data?.data.lastCheckInAt)}
        </div>
        <Button
          className="my-6 min-h-12 px-7"
          disabled={task.pending}
          onClick={() =>
            void task.run(async () => {
              const response = await api<{
                checkedInAt: string;
                affectedCapsules: number;
              }>("/me/check-in", { method: "POST" });
              setResult(response.data);
              await client.invalidateQueries();
              await reloadAccount();
            })
          }
        >
          <CheckCheck />
          {task.pending ? "Checking in…" : "I’m here — check in"}
        </Button>
        <ErrorMessage error={task.error || profile.error} />
        {result && (
          <p role="status" className="success-box">
            Checked in {dateTime(result.checkedInAt)}. Server confirmed{" "}
            {result.affectedCapsules} affected capsules.
          </p>
        )}
        <p className="hint mt-3">
          Signing in, browsing, and password recovery do not count as check-in.
        </p>
      </div>
      <section className="mx-auto max-w-2xl stack">
        <h2>Active inactivity conditions</h2>
        <ErrorMessage error={active.error} />
        {active.isPending ? (
          <Loading />
        ) : active.data?.data.items.length ? (
          active.data.data.items.map((item) => (
            <InactivityWarning key={item.id} id={item.id} />
          ))
        ) : (
          active.data && (
            <p className="muted text-sm">
              No active capsules. There’s still no harm in checking in.
            </p>
          )
        )}
        <p className="hint">
          Only capsules with inactivity selected are shown. Deadlines are
          reported by the server and do not confirm release.
        </p>
      </section>
    </>
  );
}

export function Account() {
  const { account } = useAuth();
  const task = useAction();
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  return (
    <>
      <PageHeading eyebrow="Your details" title="Account">
        The verified email that connects your capsules and invitations.
      </PageHeading>
      <div className="max-w-2xl stack">
        <section className="card">
          <h2 className="mb-5">Your profile</h2>
          <dl>
            <div className="meta-row">
              <dt>Name</dt>
              <dd>{account?.displayName || "Not provided"}</dd>
            </div>
            <div className="meta-row">
              <dt>Verified email</dt>
              <dd>{account?.email}</dd>
            </div>
            <div className="meta-row">
              <dt>Status</dt>
              <dd>
                <Badge value={account!.status} />
              </dd>
            </div>
          </dl>
          <p className="hint mt-4">
            Email changes are outside this MVP. Use password recovery if you
            need to set a new password.
          </p>
        </section>
        <section className="card stack">
          <h2>About your messages</h2>
          <p className="muted text-sm">
            Messages are protected by server-managed access rules. The backend
            can process message text; Dead Drop does not provide end-to-end
            encryption, legal inheritance processing, emergency guarantees, or
            indefinite preservation.
          </p>
        </section>
        <section className="card stack border-[#edd6d1]">
          <h2 className="text-destructive">Delete account</h2>
          <p className="muted text-sm">
            Deletion revokes your sessions, removes access to owned capsules,
            and removes your recipient and approver participation. Other people
            may already have read or copied released messages.
          </p>
          <div>
            <Button variant="destructive" onClick={() => setOpen(true)}>
              Delete my account
            </Button>
          </div>
        </section>
      </div>
      <Dialog
        open={open}
        onOpenChange={(value) => {
          if (!task.pending) {
            setOpen(value);
            if (!value) setPassword("");
          }
        }}
      >
        <DialogContent>
          <DialogTitle className="text-xl font-semibold">
            Delete your account permanently?
          </DialogTitle>
          <DialogDescription className="muted">
            Access ends immediately. Primary message content is purged within 30
            days; encrypted backup remnants can persist under the documented
            retention policy. This action cannot be undone.
          </DialogDescription>
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              void task.run(async () => {
                await api("/me", { method: "DELETE", body: { password } });
                clearSession(true, "/");
              });
            }}
          >
            <div className="field">
              <label htmlFor="delete-password">Confirm your password</label>
              <input
                id="delete-password"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                disabled={task.pending}
              />
            </div>
            <ErrorMessage error={task.error} />
            <div className="flex justify-end gap-2">
              <Button
                variant="outline"
                disabled={task.pending}
                onClick={() => setOpen(false)}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                variant="destructive"
                disabled={task.pending}
              >
                {task.pending ? "Deleting…" : "Permanently delete account"}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}
