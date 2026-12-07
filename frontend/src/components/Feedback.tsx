import { useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, Clock } from "lucide-react";

import { ApiError } from "../lib/api";
import type { LinkItem } from "../types/api";

export function AlertBanner({
  error,
  successMessage,
}: {
  error?: unknown;
  successMessage?: string | null;
}) {
  const apiErr = error instanceof ApiError ? error : null;
  const isRateLimit = apiErr?.status === 429;
  const initialRetry = apiErr?.retryAfter ?? 0;
  const [secondsLeft, setSecondsLeft] = useState(initialRetry);

  useEffect(() => {
    setSecondsLeft(initialRetry);
    if (!isRateLimit || initialRetry <= 0) return;

    const timer = window.setInterval(() => {
      setSecondsLeft((prev) => (prev > 1 ? prev - 1 : 0));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [isRateLimit, initialRetry, error]);

  if (successMessage) {
    return (
      <div
        role="status"
        className="flex items-start gap-3 rounded-2xl border border-[var(--border)] bg-[var(--success-bg)] px-4 py-3 text-sm text-[var(--success-text)]"
      >
        <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
        <span>{successMessage}</span>
      </div>
    );
  }

  if (!error) return null;

  const message =
    error instanceof Error ? error.message : "Something went wrong. Please try again.";

  if (isRateLimit) {
    return (
      <div
        role="alert"
        className="flex items-start gap-3 rounded-2xl border border-[var(--border)] bg-[var(--warn-bg)] px-4 py-3 text-sm text-[var(--warn-text)]"
      >
        <Clock className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
        <div>
          <p className="font-semibold">Too many requests (429)</p>
          <p className="mt-0.5">
            {message}{" "}
            {secondsLeft > 0
              ? `Try again in ${secondsLeft}s.`
              : apiErr?.retryAfter
                ? `Retry after ${apiErr.retryAfter}s.`
                : "Please wait a moment before retrying."}
          </p>
        </div>
      </div>
    );
  }

  return (
    <div
      role="alert"
      className="flex items-start gap-3 rounded-2xl border border-[var(--border)] bg-[var(--danger-bg)] px-4 py-3 text-sm text-[var(--danger-text)]"
    >
      <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
      <span>{message}</span>
    </div>
  );
}

export function StatusBadge({ link }: { link: LinkItem }) {
  const isExpired =
    link.expires_at !== null && new Date(link.expires_at).getTime() <= Date.now();

  if (isExpired) {
    return (
      <span className="inline-flex items-center rounded-full bg-[var(--warn-bg)] px-2.5 py-0.5 text-xs font-medium text-[var(--warn-text)]">
        Expired
      </span>
    );
  }

  if (!link.is_active) {
    return (
      <span className="inline-flex items-center rounded-full bg-[var(--danger-bg)] px-2.5 py-0.5 text-xs font-medium text-[var(--danger-text)]">
        Disabled
      </span>
    );
  }

  return (
    <span className="inline-flex items-center rounded-full bg-[var(--success-bg)] px-2.5 py-0.5 text-xs font-medium text-[var(--success-text)]">
      Active
    </span>
  );
}

export function LinkListSkeleton() {
  return (
    <div aria-label="Loading links" aria-busy="true" className="space-y-4">
      {[0, 1, 2].map((idx) => (
        <div
          key={idx}
          className="animate-pulse rounded-[20px] border border-[var(--border)] bg-[var(--card)] p-6"
        >
          <div className="h-5 w-40 rounded-lg bg-[var(--border)]" />
          <div className="mt-3 h-4 w-3/4 rounded-lg bg-[var(--border)]" />
          <div className="mt-4 flex gap-2">
            <div className="h-8 w-20 rounded-full bg-[var(--border)]" />
            <div className="h-8 w-24 rounded-full bg-[var(--border)]" />
          </div>
        </div>
      ))}
    </div>
  );
}

export function AnalyticsSkeleton() {
  return (
    <div aria-label="Loading analytics" aria-busy="true" className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-3">
        {[0, 1, 2].map((idx) => (
          <div
            key={idx}
            className="animate-pulse rounded-[20px] border border-[var(--border)] bg-[var(--card)] p-6"
          >
            <div className="h-4 w-24 rounded bg-[var(--border)]" />
            <div className="mt-3 h-8 w-16 rounded bg-[var(--border)]" />
          </div>
        ))}
      </div>
      <div className="h-64 animate-pulse rounded-[20px] border border-[var(--border)] bg-[var(--card)] p-6" />
    </div>
  );
}

export function ConfirmModal({
  open,
  title,
  description,
  confirmLabel,
  busy,
  onCancel,
  onConfirm,
}: {
  open: boolean;
  title: string;
  description: string;
  confirmLabel: string;
  busy: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !busy) onCancel();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, busy, onCancel]);

  if (!open) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="confirm-modal-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 backdrop-blur-sm"
    >
      <div className="w-full max-w-md rounded-[22px] border border-[var(--border)] bg-[var(--card)] p-6 shadow-xl">
        <h2 id="confirm-modal-title" className="text-lg font-semibold text-[var(--text)]">
          {title}
        </h2>
        <p className="mt-2 text-sm text-[var(--muted)]">{description}</p>
        <div className="mt-6 flex justify-end gap-3">
          <button
            type="button"
            disabled={busy}
            onClick={onCancel}
            className="rounded-full border border-[var(--border)] px-4 py-2 text-sm font-medium text-[var(--text)] hover:opacity-80 disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={onConfirm}
            className="rounded-full bg-[#c92a2a] px-4 py-2 text-sm font-semibold text-white hover:opacity-90 disabled:opacity-50"
          >
            {busy ? "Deleting..." : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
