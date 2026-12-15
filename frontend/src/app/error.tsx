"use client";
import { Button } from "@/components/ui/button";
export default function ErrorPage({ reset }: { reset: () => void }) {
  return (
    <main className="auth-page">
      <div className="card stack">
        <h1>We couldn’t open this page.</h1>
        <p className="muted">
          Please try again. Your last action has not been confirmed.
        </p>
        <Button onClick={reset}>Try again</Button>
      </div>
    </main>
  );
}
