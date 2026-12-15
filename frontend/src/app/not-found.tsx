import Link from "next/link";
import { Button } from "@/components/ui/button";
export default function NotFound() {
  return (
    <main className="auth-page">
      <div className="card stack">
        <p className="eyebrow">404 · A different moment</p>
        <h1>Page not found.</h1>
        <p className="muted">Check the link or return to your capsules.</p>
        <Button asChild>
          <Link href="/capsules">My capsules</Link>
        </Button>
      </div>
    </main>
  );
}
