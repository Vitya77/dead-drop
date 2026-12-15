"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { ArrowLeft, ArrowRight, CheckCircle2, Leaf } from "lucide-react";
import { api, ApiError, clearSession } from "@/lib/api";
import { safeReturn } from "@/lib/domain";
import { useAuth } from "./providers";
import { Brand } from "./shell";
import { ErrorMessage, FieldError, useAction } from "./shared";
import { Button } from "./ui/button";

type Mode =
  "login" | "register" | "verify-email" | "forgot-password" | "reset-password";
const content: Record<Mode, { title: string; intro: string; action: string }> =
  {
    login: {
      title: "Welcome back.",
      intro: "Your thoughts for the future are right where you left them.",
      action: "Sign in",
    },
    register: {
      title: "Something worth keeping.",
      intro:
        "Create a home for the words you want to share, when the time is right.",
      action: "Create account",
    },
    "verify-email": {
      title: "Make it yours.",
      intro:
        "Verify your email to keep your capsules and invitations connected to you.",
      action: "Verify email",
    },
    "forgot-password": {
      title: "Find your way back.",
      intro: "We’ll send a link to help you set a new password.",
      action: "Send reset link",
    },
    "reset-password": {
      title: "A fresh start.",
      intro: "Choose a new password. Existing sessions will be signed out.",
      action: "Reset password",
    },
  };
export function AuthScreen({ mode }: { mode: Mode }) {
  const auth = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const [token] = useState(() => params.get("token") || "");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [done, setDone] = useState(false);
  const task = useAction();
  const next = safeReturn(params.get("next"));
  const withNext = (href: string) => `${href}?next=${encodeURIComponent(next)}`;
  useEffect(() => {
    if (params.has("token")) {
      const url = new URL(window.location.href);
      url.searchParams.delete("token");
      window.history.replaceState(null, "", url.pathname + url.search);
    }
  }, [params]);
  const fieldError = (field: string) =>
    task.error instanceof ApiError
      ? task.error.problem.errors
          ?.filter((e) => e.field === `/${field}`)
          .map((e) => e.message)
          .join(" ")
      : undefined;
  async function submit(event: FormEvent) {
    event.preventDefault();
    await task.run(async () => {
      if (mode === "login") {
        await auth.signIn(email, password);
        router.replace(next);
        return;
      }
      if (mode === "register")
        await api("/auth/register", {
          method: "POST",
          public: true,
          body: { email, password, displayName },
        });
      if (mode === "forgot-password")
        await api("/auth/password-reset", {
          method: "POST",
          public: true,
          body: { email },
        });
      if (mode === "reset-password") {
        await api("/auth/password-reset/confirm", {
          method: "POST",
          public: true,
          body: { token, password },
        });
        clearSession();
        setPassword("");
      }
      if (mode === "verify-email") {
        if (token) {
          await api("/auth/verify-email", {
            method: "POST",
            public: true,
            body: { token },
          });
          if (auth.account) await auth.reloadAccount();
        } else
          await api("/auth/resend-verification", {
            method: "POST",
            public: true,
            body: { email },
          });
      }
      setDone(true);
    });
  }
  const needsEmail =
    ["login", "register", "forgot-password"].includes(mode) ||
    (mode === "verify-email" && !token);
  const needsPassword = ["login", "register", "reset-password"].includes(mode);
  return (
    <main className="auth-layout">
      <section className="auth-aside">
        <Brand />
        <div>
          <span className="eyebrow">Words for a future moment</span>
          <h2 className="mt-5 max-w-sm text-5xl leading-tight">
            Some things are worth
            <br />
            <em>waiting for.</em>
          </h2>
          <p className="mt-6 max-w-xs text-sm leading-7 text-primary/80">
            A birthday letter. A story to pass on. Instructions for someone you
            trust. Give your words the time they deserve.
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs text-primary/80">
          <Leaf className="size-4" />
          Thoughtfully kept. Carefully shared.
        </div>
      </section>
      <section className="auth-form-wrap">
        <Link
          href="/"
          className="mb-10 inline-flex items-center gap-2 text-sm text-muted-foreground"
        >
          <ArrowLeft className="size-4" />
          Back to Dead Drop
        </Link>
        <div className="mb-8 lg:hidden">
          <Brand />
        </div>
        <div className="max-w-md">
          <p className="eyebrow">Your future, in good hands</p>
          <h1 className="mt-3">{content[mode].title}</h1>
          <p className="muted mb-8 mt-3">{content[mode].intro}</p>
          {done ? (
            <div className="card stack" role="status">
              <CheckCircle2 className="size-7 text-primary" />
              <h2>
                {mode === "reset-password"
                  ? "Password changed"
                  : mode === "verify-email" && token
                    ? "Email verified"
                    : "Check your inbox"}
              </h2>
              <p className="muted">
                {mode === "verify-email" && token
                  ? "Your email is verified. You can continue to your capsules."
                  : mode === "reset-password"
                    ? "Sign in with your new password to continue."
                    : "If this address is eligible, a link will arrive shortly. Check your spam folder too."}
              </p>
              <Button asChild>
                <Link
                  href={
                    auth.account?.status === "ACTIVE"
                      ? next
                      : withNext("/login")
                  }
                >
                  Continue
                  <ArrowRight />
                </Link>
              </Button>
              {mode === "register" && (
                <Link
                  href={withNext("/verify-email")}
                  className="text-sm text-primary underline"
                >
                  Need another verification email?
                </Link>
              )}
            </div>
          ) : mode === "reset-password" && !token ? (
            <div className="stack">
              <p className="error-box">
                This reset link is missing its token. Request a new link to
                continue.
              </p>
              <Button asChild>
                <Link href={withNext("/forgot-password")}>
                  Request a new reset link
                </Link>
              </Button>
            </div>
          ) : (
            <form onSubmit={submit} className="stack">
              <ErrorMessage error={task.error} />
              {mode === "register" && (
                <div className="field">
                  <label htmlFor="displayName">
                    Your name{" "}
                    <span className="muted font-normal">(optional)</span>
                  </label>
                  <input
                    id="displayName"
                    autoComplete="name"
                    maxLength={80}
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                  />
                  <p className="hint">Shown to people you invite.</p>
                  <FieldError value={fieldError("displayName")} />
                </div>
              )}
              {needsEmail && (
                <div className="field">
                  <label htmlFor="email">Email address</label>
                  <input
                    id="email"
                    type="email"
                    autoComplete="email"
                    required
                    maxLength={254}
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    aria-invalid={!!fieldError("email")}
                    aria-describedby="email-error"
                    placeholder="you@example.com"
                  />
                  <FieldError id="email-error" value={fieldError("email")} />
                </div>
              )}
              {needsPassword && (
                <div className="field">
                  <label htmlFor="password">
                    {mode === "reset-password" ? "New password" : "Password"}
                  </label>
                  <input
                    id="password"
                    type="password"
                    required
                    minLength={mode === "login" ? undefined : 12}
                    maxLength={128}
                    autoComplete={
                      mode === "login" ? "current-password" : "new-password"
                    }
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    aria-invalid={!!fieldError("password")}
                    aria-describedby="password-error password-hint"
                  />
                  <FieldError
                    id="password-error"
                    value={fieldError("password")}
                  />
                  <p id="password-hint" className="hint">
                    {mode === "login"
                      ? ""
                      : "Use 12–128 characters. A memorable passphrase works well."}
                  </p>
                </div>
              )}
              {mode === "verify-email" && token && (
                <p className="info-box">
                  Confirm that this email belongs to you. This verification link
                  can be used once.
                </p>
              )}
              <Button
                type="submit"
                disabled={
                  task.pending ||
                  ((mode === "login" || (mode === "verify-email" && !!token)) &&
                    auth.loading)
                }
              >
                {task.pending
                  ? "Please wait…"
                  : mode === "verify-email" && !token
                    ? "Resend verification link"
                    : content[mode].action}
                <ArrowRight />
              </Button>
              {task.error instanceof ApiError &&
                mode === "verify-email" &&
                token && (
                  <Link
                    className="text-sm text-primary underline"
                    href={withNext("/verify-email")}
                  >
                    Request a new verification link
                  </Link>
                )}
            </form>
          )}
          {mode === "login" && (
            <div className="mt-6 space-y-5 text-sm">
              <Link
                href={withNext("/forgot-password")}
                className="text-primary underline underline-offset-4"
              >
                Forgot your password?
              </Link>
              <p className="muted">
                New here?{" "}
                <Link
                  href={withNext("/register")}
                  className="font-medium text-primary underline underline-offset-4"
                >
                  Create an account
                </Link>
              </p>
            </div>
          )}
          {mode === "register" && (
            <p className="muted mt-6 text-sm">
              Already have an account?{" "}
              <Link
                href={withNext("/login")}
                className="text-primary underline"
              >
                Sign in
              </Link>
            </p>
          )}
          <p className="mt-10 text-xs leading-5 text-muted-foreground">
            Messages stay private until their release conditions are met. Dead
            Drop uses server-managed security; it is not end-to-end encrypted.
          </p>
        </div>
      </section>
    </main>
  );
}
