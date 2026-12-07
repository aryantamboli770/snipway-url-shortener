import { Link } from "react-router-dom";

export function NotFoundPage() {
  return (
    <main className="mx-auto flex min-h-[calc(100vh-4rem)] max-w-md items-center px-4 py-12">
      <div className="w-full rounded-[24px] border border-[var(--border)] bg-[var(--card)] p-8 text-center shadow-sm">
        <p className="text-xs font-semibold uppercase tracking-widest text-[var(--muted)]">
          404
        </p>
        <h1 className="mt-2 text-3xl font-bold tracking-tight text-[var(--text)]">
          Page not found
        </h1>
        <p className="mt-2 text-sm text-[var(--muted)]">
          The Snipway page or short link you requested could not be found.
        </p>
        <div className="mt-6 flex justify-center gap-3">
          <Link
            to="/"
            className="rounded-full bg-[var(--accent-bg)] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[var(--accent-bg-hover)]"
          >
            Go home
          </Link>
          <Link
            to="/dashboard"
            className="rounded-full border border-[var(--border)] px-5 py-2.5 text-sm font-medium text-[var(--text)] hover:opacity-80"
          >
            Dashboard
          </Link>
        </div>
      </div>
    </main>
  );
}
