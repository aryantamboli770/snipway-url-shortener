import { useState, type FormEvent } from "react";
import { ArrowRight, BarChart3, Check, Copy, ShieldCheck, Zap } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";

import { AlertBanner } from "../components/Feedback";
import { useAuth } from "../context/AuthContext";
import { apiClient, buildShortUrl } from "../lib/api";
import type { LinkItem } from "../types/api";

export function LandingPage() {
  const { user, publicBaseUrl, setPendingUrl } = useAuth();
  const navigate = useNavigate();

  const [url, setUrl] = useState("");
  const [inlineError, setInlineError] = useState<string | null>(null);
  const [apiError, setApiError] = useState<unknown>(null);
  const [submitting, setSubmitting] = useState(false);
  const [createdLink, setCreatedLink] = useState<LinkItem | null>(null);
  const [copied, setCopied] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setInlineError(null);
    setApiError(null);
    setCopied(false);

    const trimmed = url.trim();
    if (!trimmed) {
      setInlineError("Enter a URL starting with http:// or https://");
      return;
    }

    if (!user) {
      setPendingUrl(trimmed);
      navigate("/login", { state: { pendingUrl: trimmed } });
      return;
    }

    setSubmitting(true);
    try {
      const created = await apiClient.createLink({ destination_url: trimmed });
      setCreatedLink(created);
      setUrl("");
    } catch (err) {
      setApiError(err);
    } finally {
      setSubmitting(false);
    }
  };

  const handleCopy = async () => {
    if (!createdLink || !navigator.clipboard) return;
    try {
      await navigator.clipboard.writeText(buildShortUrl(publicBaseUrl, createdLink.code));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      // Clipboard blocked in restricted browser contexts
    }
  };

  return (
    <main className="mx-auto max-w-5xl px-4 py-12 sm:px-6 sm:py-20">
      <section className="mx-auto max-w-3xl text-center">
        <h1 className="text-4xl font-bold tracking-tight text-[var(--text)] sm:text-6xl">
          Short links. Clear insights.
        </h1>
        <p className="mx-auto mt-4 max-w-xl text-base leading-relaxed text-[var(--muted)] sm:text-lg">
          Create clean, controllable links with cached redirects and privacy-preserving UTC analytics.
        </p>

        <form
          onSubmit={handleSubmit}
          noValidate
          className="mt-8 rounded-[22px] border border-[var(--border)] bg-[var(--card)] p-3 shadow-sm sm:p-4"
        >
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
            <label htmlFor="landing-destination-url" className="sr-only">
              Destination URL
            </label>
            <input
              id="landing-destination-url"
              type="url"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://example.com/your-long-url"
              className="w-full flex-1 rounded-full border border-[var(--border)] bg-[var(--bg)] px-5 py-3.5 text-base text-[var(--text)] placeholder:text-[var(--muted)]"
            />
            <button
              type="submit"
              disabled={submitting}
              className="inline-flex shrink-0 items-center justify-center gap-2 rounded-full bg-[var(--accent-bg)] px-6 py-3.5 text-base font-semibold text-white hover:bg-[var(--accent-bg-hover)] disabled:opacity-60"
            >
              <span>{submitting ? "Shortening..." : "Shorten"}</span>
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        </form>

        {inlineError && (
          <p role="alert" className="mt-3 text-sm text-[var(--danger-text)]">
            {inlineError}
          </p>
        )}

        {Boolean(apiError) && (
          <div className="mt-4 text-left">
            <AlertBanner error={apiError} />
          </div>
        )}

        {createdLink && (
          <div
            role="status"
            className="mt-4 flex flex-col items-start justify-between gap-4 rounded-[20px] border border-[var(--border)] bg-[var(--card)] p-5 text-left shadow-sm sm:flex-row sm:items-center"
          >
            <div className="min-w-0">
              <p className="text-xs font-medium uppercase tracking-wider text-[var(--muted)]">
                Short link ready
              </p>
              <p className="mt-1 truncate text-base font-semibold text-[var(--accent-text)]">
                {buildShortUrl(publicBaseUrl, createdLink.code)}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={handleCopy}
                className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--bg)] px-4 py-2 text-sm font-medium text-[var(--text)] hover:opacity-80"
              >
                {copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
                <span>{copied ? "Copied" : "Copy"}</span>
              </button>
              <Link
                to={`/links/${createdLink.id}/analytics`}
                className="rounded-full bg-[var(--accent-bg)] px-4 py-2 text-sm font-semibold text-white hover:bg-[var(--accent-bg-hover)]"
              >
                Analytics
              </Link>
            </div>
          </div>
        )}
      </section>

      <section
        aria-label="Key capabilities"
        className="mt-16 grid gap-6 sm:grid-cols-3"
      >
        <article className="rounded-[22px] border border-[var(--border)] bg-[var(--card)] p-6 shadow-sm">
          <div className="inline-flex h-10 w-10 items-center justify-center rounded-2xl bg-[var(--bg)] text-[var(--accent-text)]">
            <Zap className="h-5 w-5" aria-hidden="true" />
          </div>
          <h2 className="mt-4 text-lg font-semibold tracking-tight text-[var(--text)]">
            Fast 302 redirects
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-[var(--muted)]">
            Valkey caching keeps active redirects fast while respecting expiry timestamps and clearing the cache when a link is disabled.
          </p>
        </article>

        <article className="rounded-[22px] border border-[var(--border)] bg-[var(--card)] p-6 shadow-sm">
          <div className="inline-flex h-10 w-10 items-center justify-center rounded-2xl bg-[var(--bg)] text-[var(--accent-text)]">
            <BarChart3 className="h-5 w-5" aria-hidden="true" />
          </div>
          <h2 className="mt-4 text-lg font-semibold tracking-tight text-[var(--text)]">
            Privacy-first analytics
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-[var(--muted)]">
            Track daily UTC clicks, referrers, device categories, and bot traffic with keyed daily IP hashes instead of raw IPs.
          </p>
        </article>

        <article className="rounded-[22px] border border-[var(--border)] bg-[var(--card)] p-6 shadow-sm">
          <div className="inline-flex h-10 w-10 items-center justify-center rounded-2xl bg-[var(--bg)] text-[var(--accent-text)]">
            <ShieldCheck className="h-5 w-5" aria-hidden="true" />
          </div>
          <h2 className="mt-4 text-lg font-semibold tracking-tight text-[var(--text)]">
            Abuse protection
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-[var(--muted)]">
            Strict URL validation, custom alias reservations, per-user quotas, and rate limiting built directly into the API.
          </p>
        </article>
      </section>
    </main>
  );
}
