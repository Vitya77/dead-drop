import Link from "next/link";
import {
  ArrowRight,
  CalendarDays,
  CheckCheck,
  HeartHandshake,
  LockKeyhole,
  MoveUpRight,
  Sprout,
} from "lucide-react";
import { Brand } from "@/components/shell";
import { Button } from "@/components/ui/button";

export default function Landing() {
  return (
    <div className="landing">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header className="landing-nav">
        <Brand />
        <nav aria-label="Public navigation" className="flex items-center gap-3">
          <Button asChild variant="ghost">
            <Link href="/login">Sign in</Link>
          </Button>
          <Button asChild>
            <Link href="/register">
              Get started
              <ArrowRight />
            </Link>
          </Button>
        </nav>
      </header>
      <main id="main">
        <section className="hero">
          <div>
            <p className="eyebrow flex items-center gap-2">
              <span className="size-1.5 rounded-full bg-primary" />A little care
              for the future
            </p>
            <h1>
              For the words
              <br />
              that need
              <br />
              <em>their own time.</em>
            </h1>
            <p className="hero-description">
              Some messages belong to a moment that hasn’t arrived yet. Keep
              yours in a capsule, and choose when it opens.
            </p>
            <div className="mt-8 flex flex-wrap items-center gap-5">
              <Button asChild className="min-h-12 px-6">
                <Link href="/register">
                  Create your first capsule
                  <ArrowRight />
                </Link>
              </Button>
              <a
                href="#how-it-works"
                className="text-sm font-medium text-primary"
              >
                See how it works ↓
              </a>
            </div>
            <p className="mt-5 text-xs text-muted-foreground">
              Your words. Your people. Your timing.
            </p>
          </div>
          <div className="hero-art" aria-hidden="true">
            <div className="orbit orbit-one" />
            <div className="orbit orbit-two" />
            <span className="art-caption">A moment, safely kept.</span>
            <div className="letter-card">
              <div className="flex items-center justify-between">
                <span className="letter-tag">
                  <LockKeyhole className="size-3" />
                  Sealed for later
                </span>
                <Sprout className="size-5 text-primary" />
              </div>
              <div className="letter-address">
                To someone
                <br />
                <em>who matters.</em>
              </div>
              <div className="letter-line" />
              <div className="letter-line w-4/5" />
              <div className="letter-line w-3/5" />
              <div className="letter-bottom">
                <CalendarDays className="size-4" />
                When the moment is right
              </div>
            </div>
            <span className="art-seal">
              <Sprout className="size-7" />
            </span>
            <span className="art-note">
              From today,
              <br />
              with tomorrow in mind.
            </span>
          </div>
        </section>
        <section id="how-it-works" className="landing-section">
          <div className="flex flex-wrap items-end justify-between gap-6">
            <div>
              <p className="eyebrow">You choose the moment</p>
              <h2 className="section-title">
                One capsule. A meaningful condition.
              </h2>
            </div>
            <p className="muted max-w-sm text-sm">
              Pick one condition, or combine them. We’ll show you exactly what
              needs to happen before your words are shared.
            </p>
          </div>
          <div className="condition-cards">
            {[
              {
                icon: CalendarDays,
                number: "01",
                title: "A date to remember",
                text: "A future birthday, an anniversary, or a day you’ve been looking forward to. Choose the date and time.",
              },
              {
                icon: HeartHandshake,
                number: "02",
                title: "People you trust",
                text: "Ask trusted people to approve release. Everyone you designate must approve; approval does not let them read your message.",
              },
              {
                icon: CheckCheck,
                number: "03",
                title: "A little peace of mind",
                text: "Choose a period without an explicit check-in. A warning gives you seven more days before this condition can be met.",
              },
            ].map(({ icon: Icon, number, title, text }) => (
              <article className="condition-card" key={number}>
                <div className="flex items-center justify-between">
                  <span className="condition-icon">
                    <Icon className="size-5" />
                  </span>
                  <span className="text-xs text-muted-foreground">
                    {number}
                  </span>
                </div>
                <h3 className="mt-7 text-lg font-semibold">{title}</h3>
                <p className="muted mt-3 text-sm leading-7">{text}</p>
              </article>
            ))}
          </div>
        </section>
        <section className="landing-cta">
          <Sprout className="mx-auto mb-5 size-7 text-primary" />
          <p className="eyebrow">Begin with a few words</p>
          <h2 className="section-title mt-4">
            Leave something thoughtful
            <br />
            for a future moment.
          </h2>
          <Button asChild className="mt-7">
            <Link href="/register">
              Make a capsule
              <MoveUpRight />
            </Link>
          </Button>
          <p className="mx-auto mt-7 max-w-lg text-xs leading-6 text-muted-foreground">
            Dead Drop stores plain-text messages with server-managed security,
            not end-to-end encryption. It does not certify a person’s status,
            provide legal inheritance services, or guarantee emergency delivery
            or indefinite preservation.
          </p>
        </section>
      </main>
      <footer className="landing-footer">
        <Brand />
        <span>A little care, for later.</span>
        <Link href="/login">Your space ↗</Link>
      </footer>
    </div>
  );
}
