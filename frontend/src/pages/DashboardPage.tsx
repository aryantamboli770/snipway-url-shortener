import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  BarChart2,
  Check,
  Copy,
  ExternalLink,
  Plus,
  Power,
  Trash2,
} from "lucide-react";
import { Link, Navigate } from "react-router-dom";

import {
  AlertBanner,
  ConfirmModal,
  LinkListSkeleton,
  StatusBadge,
} from "../components/Feedback";
import { useAuth } from "../context/AuthContext";
import { apiClient, buildShortUrl } from "../lib/api";
import type { LinkItem } from "../types/api";

const ALIAS_PATTERN = /^[A-Za-z0-9_-]{3,32}$/;

export function DashboardPage() {
  const { user, loading: authLoading, publicBaseUrl, peekPendingUrl, consumePendingUrl } = useAuth();

  const [destinationUrl, setDestinationUrl] = useState(() => peekPendingUrl());
  const [customAlias, setCustomAlias] = useState("");
  const [expiresAt, setExpiresAt] = useState("");

  const [aliasStatus, setAliasStatus] = useState<
    "idle" | "checking" | "available" | "unavailable" | "invalid"
  >("idle");

  const [createError, setCreateError] = useState<unknown>(null);
  const [createInlineError, setCreateInlineError] = useState<string | null>(null);
  const [createSuccess, setCreateSuccess] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  const [links, setLinks] = useState<LinkItem[]>([]);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(0);
  const [totalLinks, setTotalLinks] = useState(0);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState<unknown>(null);

  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [busyLinkId, setBusyLinkId] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<LinkItem | null>(null);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    consumePendingUrl();
  }, [consumePendingUrl]);

  const loadLinks = useCallback(async (targetPage: number) => {
    setListLoading(true);
    setListError(null);
    try {
      const data = await apiClient.listLinks(targetPage, 10);
      setLinks(data.items);
      setTotalPages(data.total_pages);
      setTotalLinks(data.total);
      setPage(data.page);
    } catch (err) {
      setListError(err);
    } finally {
      setListLoading(false);
    }
  }, []);

  useEffect(() => {
    if (user) {
      loadLinks(page);
    }
  }, [user, page, loadLinks]);

  useEffect(() => {
    const trimmed = customAlias.trim();
    if (!trimmed) {
      setAliasStatus("idle");
      return;
    }
    if (!ALIAS_PATTERN.test(trimmed)) {
      setAliasStatus("invalid");
      return;
    }

    setAliasStatus("checking");
    let active = true;
    const timer = window.setTimeout(() => {
      apiClient
        .checkAlias(trimmed)
        .then((res) => {
          if (active) {
            setAliasStatus(res.available ? "available" : "unavailable");
          }
        })
        .catch(() => {
          if (active) setAliasStatus("idle");
        });
    }, 300);

    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [customAlias]);

  if (authLoading) {
    return (
      <main className="mx-auto max-w-5xl px-4 py-10 sm:px-6">
        <LinkListSkeleton />
      </main>
    );
  }

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    setCreateError(null);
    setCreateInlineError(null);
    setCreateSuccess(null);

    const trimmedUrl = destinationUrl.trim();
    if (!trimmedUrl) {
      setCreateInlineError("Destination URL is required.");
      return;
    }

    const trimmedAlias = customAlias.trim();
    if (trimmedAlias && !ALIAS_PATTERN.test(trimmedAlias)) {
      setCreateInlineError(
        "Custom alias must be 3–32 characters using letters, digits, hyphens, or underscores."
      );
      return;
    }

    const payload: {
      destination_url: string;
      custom_alias?: string;
      expires_at?: string;
    } = { destination_url: trimmedUrl };

    if (trimmedAlias) payload.custom_alias = trimmedAlias;
    if (expiresAt) {
      const parsed = new Date(expiresAt);
      if (Number.isNaN(parsed.getTime())) {
        setCreateInlineError("Enter a valid expiry date and time.");
        return;
      }
      payload.expires_at = parsed.toISOString();
    }

    setCreating(true);
    try {
      const created = await apiClient.createLink(payload);
      setDestinationUrl("");
      setCustomAlias("");
      setExpiresAt("");
      setAliasStatus("idle");
      setCreateSuccess(
        `Created ${buildShortUrl(publicBaseUrl, created.code)}`
      );
      if (page === 1) {
        await loadLinks(1);
      } else {
        setPage(1);
      }
    } catch (err) {
      setCreateError(err);
    } finally {
      setCreating(false);
    }
  };

  const handleCopy = async (link: LinkItem) => {
    if (!navigator.clipboard) return;
    try {
      await navigator.clipboard.writeText(buildShortUrl(publicBaseUrl, link.code));
      setCopiedId(link.id);
      window.setTimeout(() => setCopiedId(null), 2000);
    } catch {
      // Ignore clipboard failure
    }
  };

  const handleToggleActive = async (link: LinkItem) => {
    setBusyLinkId(link.id);
    setListError(null);
    try {
      const updated = await apiClient.updateLink(link.id, {
        is_active: !link.is_active,
      });
      setLinks((prev) => prev.map((item) => (item.id === link.id ? updated : item)));
    } catch (err) {
      setListError(err);
    } finally {
      setBusyLinkId(null);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    setListError(null);
    try {
      await apiClient.deleteLink(deleteTarget.id);
      setDeleteTarget(null);
      const nextPage = links.length === 1 && page > 1 ? page - 1 : page;
      await loadLinks(nextPage);
    } catch (err) {
      setListError(err);
    } finally {
      setDeleting(false);
    }
  };

  return (
    <main className="mx-auto max-w-5xl space-y-8 px-4 py-8 sm:px-6 sm:py-12">
      <section className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-3xl font-bold tracking-tight text-[var(--text)]">
            Dashboard
          </h1>
          <p className="mt-1 text-sm text-[var(--muted)]">
            Signed in as <span className="font-medium text-[var(--text)]">{user.email}</span>
          </p>
        </div>
        <p className="text-sm text-[var(--muted)]">
          {totalLinks} {totalLinks === 1 ? "link" : "links"}
        </p>
      </section>

      <section
        aria-label="Create short link"
        className="rounded-[22px] border border-[var(--border)] bg-[var(--card)] p-6 shadow-sm"
      >
        <h2 className="text-lg font-semibold tracking-tight text-[var(--text)]">
          Create a short link
        </h2>
        <form onSubmit={handleCreate} noValidate className="mt-4 space-y-4">
          <div>
            <label
              htmlFor="create-destination"
              className="block text-sm font-medium text-[var(--text)]"
            >
              Destination URL
            </label>
            <input
              id="create-destination"
              type="url"
              value={destinationUrl}
              onChange={(e) => setDestinationUrl(e.target.value)}
              placeholder="https://example.com/article"
              className="mt-1.5 w-full rounded-2xl border border-[var(--border)] bg-[var(--bg)] px-4 py-3 text-sm text-[var(--text)] placeholder:text-[var(--muted)]"
            />
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label
                htmlFor="create-alias"
                className="block text-sm font-medium text-[var(--text)]"
              >
                Custom alias (optional)
              </label>
              <input
                id="create-alias"
                type="text"
                value={customAlias}
                onChange={(e) => setCustomAlias(e.target.value)}
                placeholder="spring-release"
                aria-describedby="alias-status-hint"
                className="mt-1.5 w-full rounded-2xl border border-[var(--border)] bg-[var(--bg)] px-4 py-3 text-sm text-[var(--text)] placeholder:text-[var(--muted)]"
              />
              <p
                id="alias-status-hint"
                aria-live="polite"
                className={`mt-1.5 text-xs ${
                  aliasStatus === "available"
                    ? "text-[var(--success-text)]"
                    : aliasStatus === "unavailable" || aliasStatus === "invalid"
                      ? "text-[var(--danger-text)]"
                      : "text-[var(--muted)]"
                }`}
              >
                {aliasStatus === "checking" && "Checking availability..."}
                {aliasStatus === "available" && "Alias is available."}
                {aliasStatus === "unavailable" && "Alias is taken or reserved."}
                {aliasStatus === "invalid" &&
                  "Use 3–32 characters: letters, digits, hyphens, or underscores."}
                {aliasStatus === "idle" &&
                  "Leave blank to generate a random 7-character code."}
              </p>
            </div>

            <div>
              <label
                htmlFor="create-expiry"
                className="block text-sm font-medium text-[var(--text)]"
              >
                Expiry (optional, converted to UTC)
              </label>
              <input
                id="create-expiry"
                type="datetime-local"
                value={expiresAt}
                onChange={(e) => setExpiresAt(e.target.value)}
                className="mt-1.5 w-full rounded-2xl border border-[var(--border)] bg-[var(--bg)] px-4 py-3 text-sm text-[var(--text)]"
              />
            </div>
          </div>

          {createInlineError && (
            <p role="alert" className="text-sm text-[var(--danger-text)]">
              {createInlineError}
            </p>
          )}

          {Boolean(createError) && <AlertBanner error={createError} />}
          {createSuccess && <AlertBanner successMessage={createSuccess} />}

          <button
            type="submit"
            disabled={creating}
            className="inline-flex items-center gap-2 rounded-full bg-[var(--accent-bg)] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[var(--accent-bg-hover)] disabled:opacity-60"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            <span>{creating ? "Creating..." : "Create link"}</span>
          </button>
        </form>
      </section>

      <section aria-label="Your links" className="space-y-4">
        <h2 className="text-lg font-semibold tracking-tight text-[var(--text)]">
          Your links
        </h2>

        {Boolean(listError) && <AlertBanner error={listError} />}

        {listLoading ? (
          <LinkListSkeleton />
        ) : links.length === 0 ? (
          <div className="rounded-[22px] border border-[var(--border)] bg-[var(--card)] p-10 text-center">
            <p className="text-base font-semibold text-[var(--text)]">
              No short links yet
            </p>
            <p className="mt-1 text-sm text-[var(--muted)]">
              Create your first short link above to start tracking clicks.
            </p>
          </div>
        ) : (
          <>
            <ul className="space-y-4">
              {links.map((link) => {
                const shortUrl = buildShortUrl(publicBaseUrl, link.code);
                const isBusy = busyLinkId === link.id;
                return (
                  <li
                    key={link.id}
                    className="rounded-[20px] border border-[var(--border)] bg-[var(--card)] p-5 shadow-sm"
                  >
                    <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2.5">
                          <a
                            href={shortUrl}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-base font-semibold text-[var(--accent-text)] hover:underline"
                          >
                            <span>/{link.code}</span>
                            <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                          </a>
                          <StatusBadge link={link} />
                          {link.is_custom && (
                            <span className="rounded-full border border-[var(--border)] px-2.5 py-0.5 text-xs text-[var(--muted)]">
                              Custom
                            </span>
                          )}
                        </div>
                        <p className="mt-1.5 truncate text-sm text-[var(--muted)]">
                          {link.destination_url}
                        </p>
                        {link.expires_at && (
                          <p className="mt-1 text-xs text-[var(--muted)]">
                            Expires (UTC): {new Date(link.expires_at).toISOString()}
                          </p>
                        )}
                      </div>

                      <div className="flex flex-wrap items-center gap-2">
                        <button
                          type="button"
                          onClick={() => handleCopy(link)}
                          className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--bg)] px-3.5 py-1.5 text-xs font-medium text-[var(--text)] hover:opacity-80"
                        >
                          {copiedId === link.id ? (
                            <Check className="h-3.5 w-3.5" aria-hidden="true" />
                          ) : (
                            <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                          )}
                          <span>{copiedId === link.id ? "Copied" : "Copy"}</span>
                        </button>

                        <Link
                          to={`/links/${link.id}/analytics`}
                          className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--bg)] px-3.5 py-1.5 text-xs font-medium text-[var(--text)] hover:opacity-80"
                        >
                          <BarChart2 className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Analytics</span>
                        </Link>

                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleToggleActive(link)}
                          className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--bg)] px-3.5 py-1.5 text-xs font-medium text-[var(--text)] hover:opacity-80 disabled:opacity-50"
                        >
                          <Power className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>{link.is_active ? "Disable" : "Enable"}</span>
                        </button>

                        <button
                          type="button"
                          onClick={() => setDeleteTarget(link)}
                          aria-label={`Delete link ${link.code}`}
                          className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--danger-bg)] px-3.5 py-1.5 text-xs font-medium text-[var(--danger-text)] hover:opacity-80"
                        >
                          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Delete</span>
                        </button>
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>

            {totalPages > 1 && (
              <nav
                aria-label="Links pagination"
                className="flex items-center justify-between pt-2"
              >
                <button
                  type="button"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className="rounded-full border border-[var(--border)] bg-[var(--card)] px-4 py-2 text-sm font-medium text-[var(--text)] disabled:opacity-40"
                >
                  Previous
                </button>
                <span className="text-sm text-[var(--muted)]">
                  Page {page} of {totalPages}
                </span>
                <button
                  type="button"
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                  className="rounded-full border border-[var(--border)] bg-[var(--card)] px-4 py-2 text-sm font-medium text-[var(--text)] disabled:opacity-40"
                >
                  Next
                </button>
              </nav>
            )}
          </>
        )}
      </section>

      <ConfirmModal
        open={Boolean(deleteTarget)}
        title="Delete short link?"
        description={
          deleteTarget
            ? `Deleting /${deleteTarget.code} stops redirects permanently. The code remains reserved and cannot be reused.`
            : ""
        }
        confirmLabel="Delete link"
        busy={deleting}
        onCancel={() => setDeleteTarget(null)}
        onConfirm={handleConfirmDelete}
      />
    </main>
  );
}
