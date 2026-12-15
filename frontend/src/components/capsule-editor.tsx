"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowRight,
  CalendarDays,
  CheckCheck,
  HeartHandshake,
  Save,
} from "lucide-react";
import { api, ApiError, commandKey, isUncertain } from "@/lib/api";
import {
  activationErrors,
  codePoints,
  emails,
  emailValid,
  emptyCapsule,
  instantToLocal,
  localToInstant,
} from "@/lib/domain";
import { useResource } from "@/lib/queries";
import type { Capsule, CapsuleWrite, Condition, Resource } from "@/lib/types";
import { useAuth } from "./providers";
import { ErrorMessage, FieldError, Loading, PageHeading } from "./shared";
import { PolicySummary } from "./policy-summary";
import { Button } from "./ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from "./ui/dialog";

const steps = ["Message", "Recipients", "Conditions", "Review"];
export function EditorRoute({ id }: { id?: string }) {
  const query = useResource<Capsule>(`/capsules/${id}`, false, !!id);
  if (!id) return <CapsuleEditor />;
  if (query.isPending) return <Loading />;
  if (!query.data)
    return (
      <div className="stack">
        <ErrorMessage error={query.error} />
        <Button onClick={() => void query.refetch()}>Try again</Button>
      </div>
    );
  if (query.data.data.state === "RELEASED")
    return (
      <div className="card stack">
        <h1>This capsule has been released.</h1>
        <p className="muted">
          Released content and conditions cannot be edited or relocked.
        </p>
        <Button asChild>
          <Link href={`/capsules/${id}`}>View capsule</Link>
        </Button>
      </div>
    );
  return <CapsuleEditor key={id} initial={query.data} />;
}

function CapsuleEditor({ initial }: { initial?: Resource<Capsule> }) {
  const { account } = useAuth();
  const router = useRouter();
  const client = useQueryClient();
  const params = useSearchParams();
  const [zone] = useState(
    () => Intl.DateTimeFormat().resolvedOptions().timeZone,
  );
  const [form, setForm] = useState<CapsuleWrite>(() => {
    const value = initial?.data || emptyCapsule();
    return {
      title: value.title,
      message: value.message,
      recipients: value.recipients,
      approvers: value.approvers,
      policy: { ...value.policy, operator: value.policy.operator || "ALL" },
    };
  });
  const [recipientText, setRecipientText] = useState(
    form.recipients.join("\n"),
  );
  const [approverText, setApproverText] = useState(form.approvers.join("\n"));
  const [localDate, setLocalDate] = useState(() =>
    instantToLocal(form.policy.releaseAt, zone),
  );
  const [days, setDays] = useState(
    form.policy.inactivityDays?.toString() || "",
  );
  const [resource, setResource] = useState(initial);
  const [saved, setSaved] = useState(JSON.stringify(form));
  const [savedRaw, setSavedRaw] = useState(
    JSON.stringify({ recipientText, approverText, localDate, days }),
  );
  const [step, setStep] = useState(params.get("step") === "review" ? 3 : 0);
  const [error, setError] = useState<unknown>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [pending, setPending] = useState(false);
  const [savedMessage, setSavedMessage] = useState("");
  const [confirmPause, setConfirmPause] = useState(false);
  const [confirmActivate, setConfirmActivate] = useState(false);
  const [conflict, setConflict] = useState<Resource<Capsule> | null>(null);
  const [leaveTo, setLeaveTo] = useState<string | null>(null);
  const locked = useRef(false);
  const allowLeave = useRef(false);
  const historyGuard = useRef<string | null>(null);
  const createCommand = useRef<{ signature: string; key: string } | null>(null);
  const activationCommand = useRef<{ signature: string; key: string } | null>(
    null,
  );
  const uncertainCreate = useRef(false);
  const [uncertainActivation, setUncertainActivation] = useState(false);
  const [nextAfterSave, setNextAfterSave] = useState(false);
  const dirty =
    JSON.stringify(form) !== saved ||
    JSON.stringify({ recipientText, approverText, localDate, days }) !==
      savedRaw;

  useEffect(() => {
    const editorUrl = window.location.href;
    const editorHistory = window.history.state;
    // A same-URL entry lets Back be confirmed before the router unmounts this form.
    const guard =
      historyGuard.current ||
      editorHistory?.deadDropGuard ||
      crypto.randomUUID();
    if (!historyGuard.current && editorHistory?.deadDropGuard !== guard)
      window.history.pushState(
        { ...editorHistory, deadDropGuard: guard },
        "",
        editorUrl,
      );
    historyGuard.current = guard;
    const beforeUnload = (event: BeforeUnloadEvent) => {
      if ((dirty || locked.current) && !allowLeave.current)
        event.preventDefault();
    };
    const linkClick = (event: MouseEvent) => {
      const link = (event.target as HTMLElement).closest("a[href]");
      if (
        !link ||
        !(dirty || locked.current) ||
        allowLeave.current ||
        event.defaultPrevented ||
        event.metaKey ||
        event.ctrlKey ||
        event.shiftKey ||
        event.altKey
      )
        return;
      const href = link.getAttribute("href");
      if (
        href?.startsWith("/") &&
        href !== window.location.pathname + window.location.search
      ) {
        event.preventDefault();
        event.stopPropagation();
        if (!locked.current) setLeaveTo(href);
      }
    };
    const popState = (event: PopStateEvent) => {
      if (allowLeave.current || event.state?.deadDropGuard === guard) return;
      event.stopImmediatePropagation();
      if (!(dirty || locked.current)) {
        allowLeave.current = true;
        window.history.back();
        return;
      }
      window.history.forward();
      if (!locked.current) setLeaveTo("@back");
    };
    window.addEventListener("beforeunload", beforeUnload);
    window.addEventListener("popstate", popState, true);
    document.addEventListener("click", linkClick, true);
    return () => {
      window.removeEventListener("beforeunload", beforeUnload);
      window.removeEventListener("popstate", popState, true);
      document.removeEventListener("click", linkClick, true);
    };
  }, [dirty]);

  function body(): CapsuleWrite | null {
    const errors: Record<string, string> = {};
    const value: CapsuleWrite = {
      ...form,
      recipients: emails(recipientText),
      approvers: form.policy.conditions.includes("APPROVAL")
        ? emails(approverText)
        : [],
      policy: {
        ...form.policy,
        conditions: (["DATE", "APPROVAL", "INACTIVITY"] as Condition[]).filter(
          (c) => form.policy.conditions.includes(c),
        ),
        releaseAt: null,
        inactivityDays: null,
      },
    };
    if (codePoints(value.message) > 20_000)
      errors["/message"] = "Use at most 20,000 Unicode characters.";
    if (codePoints(value.title) > 120)
      errors["/title"] = "Use at most 120 characters.";
    for (const field of ["recipients", "approvers"] as const) {
      if (value[field].length > 10 || value[field].some((e) => !emailValid(e)))
        errors[`/${field}`] =
          "Use at most 10 distinct valid emails, separated by commas or new lines.";
    }
    if (value.approvers.includes(account!.email.toLowerCase()))
      errors["/approvers"] = "You cannot approve your own capsule.";
    if (value.policy.conditions.includes("DATE") && localDate) {
      try {
        value.policy.releaseAt = localToInstant(localDate, zone);
      } catch {
        errors["/policy/releaseAt"] =
          "This local time is invalid or ambiguous in your time zone. Choose a different time.";
      }
    }
    if (value.policy.conditions.includes("INACTIVITY") && days !== "") {
      const number = Number(days);
      if (!Number.isInteger(number) || number < 1 || number > 365)
        errors["/policy/inactivityDays"] = "Use a whole number from 1 to 365.";
      else value.policy.inactivityDays = number;
    }
    setFieldErrors(errors);
    if (Object.keys(errors).length) {
      setError(
        new Error(
          "Please check the highlighted fields. Your text is still here.",
        ),
      );
      return null;
    }
    return value;
  }
  function showError(e: unknown) {
    setError(e);
    if (e instanceof ApiError)
      setFieldErrors(
        Object.fromEntries(
          (e.problem.errors || []).map((item) => [item.field, item.message]),
        ),
      );
  }
  async function save(
    advance = false,
    approvedPause = false,
  ): Promise<Resource<Capsule> | null> {
    if (locked.current || conflict) return null;
    if (resource && !dirty) {
      if (advance) setStep(Math.min(3, step + 1));
      return resource;
    }
    if (resource?.data.state === "ACTIVE" && !approvedPause) {
      setNextAfterSave(advance);
      setConfirmPause(true);
      return null;
    }
    const value = body();
    if (!value) return null;
    const signature = JSON.stringify(value);
    if (
      uncertainCreate.current &&
      createCommand.current?.signature !== signature
    ) {
      setError(
        new Error(
          "A previous create request has an unconfirmed result. Restore its original fields and retry, or check My capsules before creating another.",
        ),
      );
      return null;
    }
    locked.current = true;
    setPending(true);
    setError(null);
    setSavedMessage("");
    try {
      let result: Resource<Capsule>;
      if (resource)
        result = await api<Capsule>(`/capsules/${resource.data.id}`, {
          method: "PATCH",
          body: value,
          headers: {
            "Content-Type": "application/merge-patch+json",
            "If-Match": resource.etag!,
          },
        });
      else {
        createCommand.current = commandKey(createCommand.current, signature);
        result = await api<Capsule>("/capsules", {
          method: "POST",
          body: value,
          headers: { "Idempotency-Key": createCommand.current.key },
        });
      }
      uncertainCreate.current = false;
      setResource(result);
      setSaved(JSON.stringify(form));
      setSavedRaw(
        JSON.stringify({ recipientText, approverText, localDate, days }),
      );
      setSavedMessage("Draft saved.");
      setConfirmPause(false);
      await client.invalidateQueries();
      if (advance) setStep(Math.min(3, step + 1));
      return result;
    } catch (e) {
      if (!resource && isUncertain(e)) uncertainCreate.current = true;
      showError(e);
      if (
        resource &&
        e instanceof ApiError &&
        ["VERSION_MISMATCH", "CAPSULE_ALREADY_RELEASED"].includes(
          e.problem.code,
        )
      ) {
        try {
          setConflict(await api<Capsule>(`/capsules/${resource.data.id}`));
        } catch (readError) {
          showError(readError);
        }
      }
      return null;
    } finally {
      locked.current = false;
      setPending(false);
    }
  }
  function reviewActivation() {
    const value = body();
    if (!value) return;
    const errors = activationErrors(value, account!.email);
    setFieldErrors(errors);
    if (Object.keys(errors).length) {
      setError(
        new Error(
          "Complete your message, people, and conditions before activating.",
        ),
      );
      return;
    }
    if (resource?.data.state === "ACTIVE" && dirty) {
      setNextAfterSave(false);
      setConfirmPause(true);
      return;
    }
    setError(null);
    setConfirmActivate(true);
  }
  async function activate() {
    if (locked.current || conflict) return;
    const current = await save();
    if (!current || locked.current) return;
    const signature = `${current.data.id}:${current.etag}`;
    if (
      uncertainActivation &&
      activationCommand.current?.signature !== signature
    ) {
      setError(
        new Error(
          "Activation has an unconfirmed result. Open the capsule to check its current state before submitting again.",
        ),
      );
      return;
    }
    activationCommand.current = commandKey(
      activationCommand.current,
      signature,
    );
    locked.current = true;
    setPending(true);
    setError(null);
    try {
      await api<Capsule>(`/capsules/${current.data.id}/activate`, {
        method: "POST",
        headers: {
          "If-Match": current.etag!,
          "Idempotency-Key": activationCommand.current.key,
        },
      });
      setUncertainActivation(false);
      allowLeave.current = true;
      await client.invalidateQueries();
      router.push(`/capsules/${current.data.id}`);
    } catch (e) {
      setUncertainActivation(isUncertain(e));
      showError(e);
      if (
        e instanceof ApiError &&
        [
          "VERSION_MISMATCH",
          "CAPSULE_ALREADY_RELEASED",
          "CAPSULE_ALREADY_ACTIVE",
        ].includes(e.problem.code)
      ) {
        try {
          setConflict(await api<Capsule>(`/capsules/${current.data.id}`));
        } catch (readError) {
          showError(readError);
        }
      }
    } finally {
      locked.current = false;
      setPending(false);
    }
  }
  const fieldError = (path: string) =>
    Object.entries(fieldErrors)
      .filter(([key]) => key === path || key.startsWith(`${path}/`))
      .map(([, value]) => value)
      .join(" ");
  function toggle(condition: Condition) {
    setForm({
      ...form,
      policy: {
        ...form.policy,
        conditions: form.policy.conditions.includes(condition)
          ? form.policy.conditions.filter((c) => c !== condition)
          : [...form.policy.conditions, condition],
      },
    });
  }
  let preview = form.policy;
  try {
    preview = {
      ...form.policy,
      releaseAt:
        localDate && form.policy.conditions.includes("DATE")
          ? localToInstant(localDate, zone)
          : null,
      inactivityDays: days ? Number(days) : null,
    };
  } catch {
    /* The field error explains invalid local times on save. */
  }
  const fieldProps = (path: string) => ({
    "aria-invalid": !!fieldError(path),
    "aria-describedby": `error-${path.replaceAll("/", "-")}`,
  });
  const fieldMessage = (path: string) => (
    <FieldError
      id={`error-${path.replaceAll("/", "-")}`}
      value={fieldError(path)}
    />
  );

  return (
    <div className="mx-auto max-w-4xl">
      <Link
        href={resource ? `/capsules/${resource.data.id}` : "/capsules"}
        className="mb-6 inline-flex items-center gap-2 text-xs text-muted-foreground"
      >
        <ArrowLeft className="size-3" />
        Back to capsules
      </Link>
      <PageHeading
        eyebrow="A few words for later"
        title={initial ? "Edit your capsule" : "Create a capsule"}
      >
        Take your time. A draft stays private until you review and activate it.
      </PageHeading>
      <ol className="stepper" aria-label="Capsule creation steps">
        {steps.map((title, index) => (
          <li key={title}>
            <button
              aria-current={step === index ? "step" : undefined}
              disabled={pending}
              onClick={() => setStep(index)}
            >
              <span className="step-number">{index + 1}</span>
              {title}
            </button>
          </li>
        ))}
      </ol>
      <div className="mb-5 space-y-4">
        <ErrorMessage error={error} />
        {resource?.data.state === "ACTIVE" && (
          <p className="warning-box">
            This capsule is active. Opening this editor changes nothing. Saving
            changes will pause it, invalidate existing approvals, and clear
            inactivity warning progress.
          </p>
        )}
        {conflict && (
          <div className="warning-box space-y-4">
            <h2>Review the current server version</h2>
            <p>
              Your text has been retained. The server now reports{" "}
              <strong>{conflict.data.state.toLowerCase()}</strong>. Saved
              message:
            </p>
            <p className="whitespace-pre-wrap break-words rounded bg-white/70 p-3">
              {conflict.data.message || "(empty message)"}
            </p>
            <p>
              <strong>Title:</strong>{" "}
              {conflict.data.title || "Untitled capsule"}
            </p>
            <p className="break-words">
              <strong>Recipients:</strong>{" "}
              {conflict.data.recipients.join(", ") || "None"}
            </p>
            <p className="break-words">
              <strong>Approvers:</strong>{" "}
              {conflict.data.approvers.join(", ") || "None"}
            </p>
            <PolicySummary
              policy={conflict.data.policy}
              approverCount={conflict.data.approvers.length}
            />
            {conflict.data.state !== "RELEASED" && (
              <Button
                variant="outline"
                onClick={() => {
                  setResource(conflict);
                  setConflict(null);
                  setError(null);
                }}
              >
                I’ve reviewed it — keep my edits
              </Button>
            )}
            <Link
              href={`/capsules/${conflict.data.id}`}
              className="ml-3 underline"
            >
              Open current capsule
            </Link>
          </div>
        )}
      </div>
      <div className="card">
        <fieldset disabled={pending} className="min-w-0 space-y-6">
          {step === 0 && (
            <>
              <div>
                <h2>What would you like to say?</h2>
                <p className="muted mt-2 text-sm">
                  A letter, a memory, or something practical. Make it your own.
                </p>
              </div>
              <div className="field">
                <label htmlFor="title">
                  Capsule title{" "}
                  <span className="muted font-normal">(optional)</span>
                </label>
                <input
                  id="title"
                  value={form.title}
                  onChange={(e) => setForm({ ...form, title: e.target.value })}
                  placeholder="A little something for the future"
                  {...fieldProps("/title")}
                />
                {fieldMessage("/title")}
                <p className="hint">
                  {codePoints(form.title)} / 120 characters · Titles are hidden
                  from recipients until release.
                </p>
              </div>
              <div className="field">
                <label htmlFor="message">Your message</label>
                <textarea
                  id="message"
                  rows={12}
                  value={form.message}
                  onChange={(e) =>
                    setForm({ ...form, message: e.target.value })
                  }
                  placeholder="Dear future you…"
                  {...fieldProps("/message")}
                />
                {fieldMessage("/message")}
                <p className="hint">
                  {codePoints(form.message).toLocaleString()} / 20,000 Unicode
                  characters · Plain text only; no attachments.
                </p>
              </div>
            </>
          )}
          {step === 1 && (
            <>
              <div>
                <h2>Who is this for?</h2>
                <p className="muted mt-2 text-sm">
                  Only these verified email identities can read your message
                  after release. You can include yourself.
                </p>
              </div>
              <div className="field">
                <label htmlFor="recipients">Recipient email addresses</label>
                <textarea
                  id="recipients"
                  rows={5}
                  value={recipientText}
                  onChange={(e) => setRecipientText(e.target.value)}
                  placeholder={"someone@example.com\nanother@example.com"}
                  {...fieldProps("/recipients")}
                />
                {fieldMessage("/recipients")}
                <p className="hint">
                  {emails(recipientText).length} / 10 distinct recipients ·
                  Separate emails with commas or new lines.
                </p>
              </div>
              <p className="info-box">
                Recipients don’t need an account yet. They can register and
                verify the invited email later, including after release. Check
                each address carefully.
              </p>
            </>
          )}
          {step === 2 && (
            <>
              <div>
                <h2>Choose the right moment.</h2>
                <p className="muted mt-2 text-sm">
                  Select one or more conditions. A saved draft can be
                  incomplete.
                </p>
              </div>
              {(
                [
                  {
                    kind: "DATE",
                    title: "A specific date and time",
                    icon: CalendarDays,
                    description:
                      "Keep your message until a future moment, up to five years ahead.",
                  },
                  {
                    kind: "APPROVAL",
                    title: "Approval from trusted people",
                    icon: HeartHandshake,
                    description:
                      "Everyone you designate must approve the current activation.",
                  },
                  {
                    kind: "INACTIVITY",
                    title: "A period without checking in",
                    icon: CheckCheck,
                    description:
                      "An explicit account-wide check-in keeps this condition from being met.",
                  },
                ] as const
              ).map(({ kind, title, icon: Icon, description }) => (
                <div
                  className={`condition-option ${form.policy.conditions.includes(kind) ? "selected" : ""}`}
                  key={kind}
                >
                  <label className="flex cursor-pointer items-start gap-3">
                    <input
                      type="checkbox"
                      className="mt-1"
                      checked={form.policy.conditions.includes(kind)}
                      onChange={() => toggle(kind)}
                    />
                    <span className="flex-1">
                      <span className="flex items-center gap-2 text-sm font-semibold">
                        <Icon className="size-4" />
                        {title}
                      </span>
                      <span className="muted mt-1 block text-xs">
                        {description}
                      </span>
                    </span>
                  </label>
                  {form.policy.conditions.includes(kind) && (
                    <div className="mt-5 border-t border-border pt-5">
                      {kind === "DATE" && (
                        <div className="field">
                          <label htmlFor="releaseDate">
                            Local release date and time
                          </label>
                          <input
                            id="releaseDate"
                            type="datetime-local"
                            value={localDate}
                            onChange={(e) => setLocalDate(e.target.value)}
                            {...fieldProps("/policy/releaseAt")}
                          />
                          <p className="hint">
                            Time zone: {zone}. The review shows the offset for
                            this date. Ambiguous or nonexistent local times are
                            rejected.
                          </p>
                          {fieldMessage("/policy/releaseAt")}
                        </div>
                      )}
                      {kind === "APPROVAL" && (
                        <div className="field">
                          <label htmlFor="approvers">
                            Trusted approver email addresses
                          </label>
                          <textarea
                            id="approvers"
                            rows={4}
                            value={approverText}
                            onChange={(e) => setApproverText(e.target.value)}
                            {...fieldProps("/approvers")}
                          />
                          <p className="hint">
                            {emails(approverText).length} / 10 distinct
                            approvers · You cannot approve your own capsule.
                            Approvers can also be recipients, but these
                            permissions are separate.
                          </p>
                          {fieldMessage("/approvers")}
                        </div>
                      )}
                      {kind === "INACTIVITY" && (
                        <div className="field">
                          <label htmlFor="days">
                            Days without an explicit check-in
                          </label>
                          <input
                            id="days"
                            type="number"
                            min={1}
                            max={365}
                            step={1}
                            value={days}
                            onChange={(e) => setDays(e.target.value)}
                            {...fieldProps("/policy/inactivityDays")}
                          />
                          <p className="hint">
                            1–365 elapsed days. A recorded in-app warning then
                            starts seven full days of grace. Login and browsing
                            do not count as check-in. Email delays do not extend
                            grace.
                          </p>
                          {fieldMessage("/policy/inactivityDays")}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              ))}
              {fieldMessage("/policy/conditions")}
              {form.policy.conditions.length > 1 && (
                <fieldset className="space-y-3">
                  <legend className="mb-3 text-sm font-semibold">
                    How should these conditions work together?
                  </legend>
                  {["ALL", "ANY"].map((operator) => (
                    <label
                      className="flex items-center gap-3 text-sm"
                      key={operator}
                    >
                      <input
                        type="radio"
                        name="operator"
                        value={operator}
                        checked={form.policy.operator === operator}
                        onChange={() =>
                          setForm({
                            ...form,
                            policy: {
                              ...form.policy,
                              operator: operator as "ALL" | "ANY",
                            },
                          })
                        }
                      />
                      {operator === "ALL"
                        ? "All conditions must be met"
                        : "Any one condition can release the capsule"}
                    </label>
                  ))}
                </fieldset>
              )}
              <PolicySummary
                policy={preview}
                approverCount={emails(approverText).length}
              />
            </>
          )}
          {step === 3 && (
            <>
              <div>
                <h2>A moment to double-check.</h2>
                <p className="muted mt-2 text-sm">
                  Activation starts evaluation and sends invitations. Make sure
                  the people and conditions are right.
                </p>
              </div>
              <div className="space-y-3">
                <p className="eyebrow">
                  Message · {form.title || "Untitled capsule"}
                </p>
                <p className="message-text max-h-80 overflow-y-auto rounded-lg bg-background p-5">
                  {form.message || "No message yet."}
                </p>
                {fieldMessage("/message")}
                <p className="eyebrow pt-4">Recipients</p>
                <ul className="space-y-1 text-sm">
                  {emails(recipientText).map((email) => (
                    <li key={email} className="break-all">
                      {email}
                    </li>
                  ))}
                </ul>
                {fieldMessage("/recipients")}
                {form.policy.conditions.includes("APPROVAL") && (
                  <>
                    <p className="eyebrow pt-4">Trusted approvers</p>
                    <ul className="space-y-1 text-sm">
                      {emails(approverText).map((email) => (
                        <li key={email} className="break-all">
                          {email}
                        </li>
                      ))}
                    </ul>
                    {fieldMessage("/approvers")}
                  </>
                )}
                <div className="border-t border-border pt-5">
                  <PolicySummary
                    policy={preview}
                    approverCount={emails(approverText).length}
                  />
                  {fieldMessage("/policy/conditions")}
                  {fieldMessage("/policy/releaseAt")}
                  {fieldMessage("/policy/inactivityDays")}
                </div>
              </div>
              <p className="info-box">
                Release grants access to eligible recipients; it cannot be
                undone. Later deletion removes future access but cannot recall
                copies. Dead Drop uses server-managed security, not end-to-end
                encryption.
              </p>
            </>
          )}
        </fieldset>
      </div>
      <div className="mt-6 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <Button
            variant="outline"
            disabled={pending || !!conflict || uncertainActivation}
            onClick={() => void save()}
          >
            <Save />
            {pending ? "Working…" : "Save draft"}
          </Button>
          <span className="hint" role="status">
            {dirty
              ? "Unsaved changes"
              : savedMessage || (resource ? "Saved draft" : "Not saved yet")}
          </span>
        </div>
        <div className="flex gap-2">
          {step > 0 && (
            <Button
              variant="ghost"
              disabled={pending}
              onClick={() => setStep(step - 1)}
            >
              <ArrowLeft />
              Back
            </Button>
          )}
          {step < 3 ? (
            <Button
              disabled={pending || !!conflict || uncertainActivation}
              onClick={() => void save(true)}
            >
              Save and continue
              <ArrowRight />
            </Button>
          ) : (
            <Button
              disabled={
                pending ||
                !!conflict ||
                (resource?.data.state === "ACTIVE" && !dirty)
              }
              onClick={reviewActivation}
            >
              Review activation
              <ArrowRight />
            </Button>
          )}
        </div>
      </div>
      <p className="hint mt-5">
        Drafts are stored on the server only after saving. This browser does not
        persist your message locally.
      </p>
      <Dialog
        open={confirmPause}
        onOpenChange={(v) => {
          if (!pending) setConfirmPause(v);
        }}
      >
        <DialogContent>
          <DialogTitle className="text-xl font-semibold">
            Save changes and pause?
          </DialogTitle>
          <DialogDescription className="muted">
            Saving pauses this active capsule, invalidates approvals, and clears
            inactivity warning progress. You will need to review and reactivate
            it.
          </DialogDescription>
          <ErrorMessage error={error} />
          <div className="flex justify-end gap-2">
            <Button
              variant="outline"
              disabled={pending}
              onClick={() => setConfirmPause(false)}
            >
              Cancel
            </Button>
            <Button
              disabled={pending}
              onClick={() => void save(nextAfterSave, true)}
            >
              {pending ? "Saving…" : "Save and pause"}
            </Button>
          </div>
        </DialogContent>
      </Dialog>
      <Dialog
        open={confirmActivate}
        onOpenChange={(v) => {
          if (!pending) setConfirmActivate(v);
        }}
      >
        <DialogContent>
          <DialogTitle className="text-xl font-semibold">
            Activate this capsule?
          </DialogTitle>
          <DialogDescription className="muted">
            Confirm the policy below. Activation saves your draft, starts a
            fresh inactivity interval if selected, and requests fresh approvals.
            Release is irreversible.
          </DialogDescription>
          <PolicySummary
            policy={preview}
            approverCount={emails(approverText).length}
          />
          <ErrorMessage error={error} />
          <div className="flex flex-wrap justify-end gap-2">
            <Button
              variant="outline"
              disabled={pending}
              onClick={() => setConfirmActivate(false)}
            >
              Keep editing
            </Button>
            <Button disabled={pending} onClick={() => void activate()}>
              {pending ? "Activating…" : "Confirm activation"}
            </Button>
          </div>
        </DialogContent>
      </Dialog>
      <Dialog
        open={!!leaveTo}
        onOpenChange={(v) => {
          if (!v) setLeaveTo(null);
        }}
      >
        <DialogContent>
          <DialogTitle className="text-xl font-semibold">
            Leave unsaved changes?
          </DialogTitle>
          <DialogDescription className="muted">
            Your latest changes have not been saved to the server. Leaving
            discards them.
          </DialogDescription>
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => setLeaveTo(null)}>
              Keep editing
            </Button>
            <Button
              variant="destructive"
              onClick={() => {
                allowLeave.current = true;
                if (leaveTo === "@back") window.history.go(-2);
                else router.push(leaveTo!);
              }}
            >
              Leave without saving
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
