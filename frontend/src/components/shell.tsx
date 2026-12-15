"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";
import {
  Archive,
  ArrowUpRight,
  Bell,
  CheckCheck,
  CircleUserRound,
  Inbox,
  LogOut,
  Menu,
  ShieldCheck,
  Sprout,
} from "lucide-react";
import { useAuth } from "./providers";
import { Button } from "./ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogTitle,
  DialogTrigger,
} from "./ui/dialog";
import { ErrorMessage, Loading, useAction } from "./shared";
import { cn } from "@/lib/utils";

const navigation = [
  { href: "/capsules", label: "My capsules", icon: Archive },
  { href: "/received", label: "Received", icon: Inbox },
  { href: "/approvals", label: "Approvals", icon: ShieldCheck },
  { href: "/notifications", label: "Notifications", icon: Bell },
  { href: "/check-in", label: "Check-in", icon: CheckCheck },
  { href: "/account", label: "Account", icon: CircleUserRound },
];
export function Brand() {
  return (
    <Link href="/" className="brand">
      <span className="brand-icon">
        <Sprout className="size-5" />
      </span>
      <span>
        dead drop<span className="text-primary">.</span>
      </span>
    </Link>
  );
}
function Navigation({ mobile = false }: { mobile?: boolean }) {
  const { account } = useAuth();
  const pathname = usePathname();
  const items = account?.isAdmin
    ? [
        ...navigation,
        { href: "/admin", label: "Administration", icon: ShieldCheck },
      ]
    : navigation;
  return (
    <nav aria-label="Main navigation" className="space-y-1">
      {items.map(({ href, label, icon: Icon }) => {
        const link = (
          <Link
            href={href}
            aria-current={
              pathname === href || pathname.startsWith(`${href}/`)
                ? "page"
                : undefined
            }
            className={cn(
              "nav-link",
              (pathname === href || pathname.startsWith(`${href}/`)) &&
                "active",
            )}
          >
            <Icon className="size-[18px]" />
            {label}
          </Link>
        );
        return mobile ? (
          <DialogClose asChild key={href}>
            {link}
          </DialogClose>
        ) : (
          <div key={href}>{link}</div>
        );
      })}
    </nav>
  );
}
export function AppShell({ children }: { children: ReactNode }) {
  const auth = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const task = useAction();
  useEffect(() => {
    if (!auth.loading && !auth.account && !auth.error)
      router.replace(
        auth.exitDestination ||
          `/login?next=${encodeURIComponent(pathname + window.location.search)}`,
      );
  }, [
    auth.loading,
    auth.account,
    auth.error,
    auth.exitDestination,
    pathname,
    router,
  ]);
  if (auth.loading)
    return (
      <main className="auth-page">
        <Loading label="Restoring your session…" />
      </main>
    );
  if (auth.error)
    return (
      <main className="auth-page">
        <div className="card stack">
          <Brand />
          <ErrorMessage error={auth.error} />
          <Button onClick={() => void auth.restore()}>Try again</Button>
          <Button asChild variant="outline">
            <Link href="/login">Sign in</Link>
          </Button>
        </div>
      </main>
    );
  if (!auth.account)
    return (
      <main className="auth-page">
        <Loading label="Opening sign in…" />
      </main>
    );
  if (auth.account.status !== "ACTIVE")
    return (
      <main className="auth-page">
        <div className="card stack">
          <Brand />
          <h1>Verify your email</h1>
          <p className="muted">
            Confirm {auth.account.email} before using your capsules. Your email
            link opens the verification page.
          </p>
          <Button asChild>
            <Link href={`/verify-email?next=${encodeURIComponent(pathname)}`}>
              Verification and resend
            </Link>
          </Button>
          <ErrorMessage error={task.error} />
          <Button
            variant="outline"
            disabled={task.pending}
            onClick={() => void task.run(auth.signOut)}
          >
            Sign out
          </Button>
        </div>
      </main>
    );
  return (
    <div className="app-shell">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <aside className="sidebar">
        <Brand />
        <p className="eyebrow mb-3 mt-12 px-3">Your space</p>
        <Navigation />
        <div className="sidebar-note">
          <Sprout className="mb-3 size-5" />
          <p className="font-medium">A little care, for later.</p>
          <p className="mt-2 text-xs leading-relaxed">
            Prepare today. Let the right moment do the rest.
          </p>
          <Link
            href="/check-in"
            className="mt-4 inline-flex items-center gap-1 text-xs font-semibold"
          >
            I’m here — check in <ArrowUpRight className="size-3" />
          </Link>
        </div>
        <div className="mt-auto border-t border-border pt-5">
          <p className="truncate text-sm font-medium">
            {auth.account.displayName || "Your account"}
          </p>
          <p className="mt-1 truncate text-xs text-muted-foreground">
            {auth.account.email}
          </p>
          <Button
            variant="ghost"
            className="mt-3 w-full justify-start px-0"
            disabled={task.pending}
            onClick={() => void task.run(auth.signOut)}
          >
            <LogOut />
            {task.pending ? "Signing out…" : "Sign out"}
          </Button>
          <ErrorMessage error={task.error} />
        </div>
      </aside>
      <div className="app-content">
        <header className="mobile-header">
          <Brand />
          <Dialog>
            <DialogTrigger asChild>
              <Button
                variant="outline"
                size="icon"
                aria-label="Open navigation"
              >
                <Menu />
              </Button>
            </DialogTrigger>
            <DialogContent drawer>
              <DialogTitle className="text-xl font-semibold">
                Your space
              </DialogTitle>
              <DialogDescription className="sr-only">
                Navigate your Dead Drop account.
              </DialogDescription>
              <Navigation mobile />
              <Button
                variant="outline"
                disabled={task.pending}
                onClick={() => void task.run(auth.signOut)}
              >
                <LogOut />
                Sign out
              </Button>
              <ErrorMessage error={task.error} />
            </DialogContent>
          </Dialog>
        </header>
        <div className="desktop-topbar">
          <span>Thoughtfully kept. Carefully shared.</span>
          <Button asChild size="sm" variant="outline">
            <Link href="/check-in">
              <CheckCheck />
              Check in
            </Link>
          </Button>
        </div>
        <main id="main" className="main-content">
          {children}
        </main>
        <footer className="app-footer">
          Dead Drop · Made for a future moment.
        </footer>
      </div>
    </div>
  );
}
