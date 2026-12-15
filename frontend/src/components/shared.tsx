"use client";
import Link from "next/link";
import { useState, type ReactNode } from "react";
import {
  AlertCircle,
  ArrowRight,
  LoaderCircle,
  PackageOpen,
} from "lucide-react";
import { ApiError } from "@/lib/api";
import { Button } from "./ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from "./ui/dialog";

export function PageHeading({
  eyebrow,
  title,
  children,
  action,
}: {
  eyebrow?: string;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <header className="page-heading">
      <div>
        {eyebrow && <p className="eyebrow">{eyebrow}</p>}
        <h1>{title}</h1>
        {children && <p className="muted mt-2 max-w-2xl">{children}</p>}
      </div>
      {action}
    </header>
  );
}
export function ErrorMessage({ error }: { error: unknown }) {
  if (!error) return null;
  const apiError = error instanceof ApiError ? error : null;
  return (
    <div className="error-box" role="alert">
      <AlertCircle className="mt-0.5 size-4 shrink-0" />
      <div>
        <p>
          {error instanceof Error
            ? error.message
            : "Something went wrong. Please try again."}
        </p>
        {apiError?.problem.errors?.length ? (
          <ul className="mt-2 list-disc pl-4">
            {apiError.problem.errors.map((e, i) => (
              <li key={i}>{e.message}</li>
            ))}
          </ul>
        ) : null}
        {apiError?.retryAfter !== null &&
          apiError?.retryAfter !== undefined && (
            <p className="mt-1">
              Wait at least {apiError.retryAfter} seconds before trying again.
            </p>
          )}
        {apiError?.problem.traceId && (
          <p className="mt-2 break-all text-xs opacity-75">
            Support reference: {apiError.problem.traceId}
          </p>
        )}
      </div>
    </div>
  );
}
export function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <div
      role="status"
      className="flex items-center gap-2 py-8 text-muted-foreground"
    >
      <LoaderCircle className="size-4 animate-spin" />
      {label}
    </div>
  );
}
export function Empty({
  title,
  children,
  href,
  action,
}: {
  title: string;
  children: ReactNode;
  href?: string;
  action?: string;
}) {
  return (
    <div className="empty">
      <PackageOpen className="mb-4 size-9 text-primary/60" />
      <h2>{title}</h2>
      <p className="muted mt-2 max-w-sm">{children}</p>
      {href && (
        <Button asChild className="mt-5">
          <Link href={href}>
            {action}
            <ArrowRight />
          </Link>
        </Button>
      )}
    </div>
  );
}
export function Badge({ value }: { value: string }) {
  return (
    <span className={`badge badge-${value.toLowerCase()}`}>
      {humanize(value)}
    </span>
  );
}
export function humanize(value: string) {
  return value
    .toLowerCase()
    .replaceAll("_", " ")
    .replace(/^./, (c) => c.toUpperCase());
}
export function FieldError({ value, id }: { value?: string; id?: string }) {
  return value ? (
    <p id={id} className="field-error">
      {value}
    </p>
  ) : null;
}
export function useAction() {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  async function run<T>(action: () => Promise<T>): Promise<T | undefined> {
    setPending(true);
    setError(null);
    try {
      return await action();
    } catch (e) {
      setError(e);
      return undefined;
    } finally {
      setPending(false);
    }
  }
  return { pending, error, run, setError };
}
export function ConfirmAction({
  label,
  title,
  description,
  action,
  destructive = false,
  disabled = false,
}: {
  label: string;
  title: string;
  description: string;
  action: () => Promise<unknown>;
  destructive?: boolean;
  disabled?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const task = useAction();
  return (
    <>
      <Button
        variant={destructive ? "destructive" : "outline"}
        disabled={disabled}
        onClick={() => setOpen(true)}
      >
        {label}
      </Button>
      <Dialog
        open={open}
        onOpenChange={(value) => {
          if (!task.pending) setOpen(value);
        }}
      >
        <DialogContent
          onInteractOutside={(e) => {
            if (task.pending) e.preventDefault();
          }}
          onEscapeKeyDown={(e) => {
            if (task.pending) e.preventDefault();
          }}
        >
          <DialogTitle className="pr-6 text-xl font-semibold">
            {title}
          </DialogTitle>
          <DialogDescription className="muted">{description}</DialogDescription>
          <ErrorMessage error={task.error} />
          <div className="flex flex-wrap justify-end gap-2">
            <Button
              variant="outline"
              disabled={task.pending}
              onClick={() => setOpen(false)}
            >
              Cancel
            </Button>
            <Button
              variant={destructive ? "destructive" : "default"}
              disabled={task.pending}
              onClick={() =>
                void task.run(async () => {
                  await action();
                  setOpen(false);
                })
              }
            >
              {task.pending ? "Working…" : label}
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}
