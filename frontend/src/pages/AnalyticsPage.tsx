import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ArrowLeft } from "lucide-react";
import { Link, Navigate, useParams } from "react-router-dom";

import { AlertBanner, AnalyticsSkeleton } from "../components/Feedback";
import { useAuth } from "../context/AuthContext";
import { apiClient } from "../lib/api";
import type { LinkAnalytics } from "../types/api";

export function AnalyticsPage() {
  const { id } = useParams<{ id: string }>();
  const { user, loading: authLoading } = useAuth();

  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [analytics, setAnalytics] = useState<LinkAnalytics | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);

  const loadAnalytics = useCallback(
    async (start?: string, end?: string) => {
      if (!id) return;
      setLoading(true);
      setError(null);
      try {
        const data = await apiClient.getAnalytics(id, start || undefined, end || undefined);
        setAnalytics(data);
      } catch (err) {
        setError(err);
      } finally {
        setLoading(false);
      }
    },
    [id]
  );

  useEffect(() => {
    if (user && id) {
      loadAnalytics(startDate, endDate);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user, id]);

  if (authLoading) {
    return (
      <main className="mx-auto max-w-5xl px-4 py-10 sm:px-6">
        <AnalyticsSkeleton />
      </main>
    );
  }

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  const handleApplyRange = (e: FormEvent) => {
    e.preventDefault();
    loadAnalytics(startDate, endDate);
  };

  const handleClearRange = () => {
    setStartDate("");
    setEndDate("");
    loadAnalytics("", "");
  };

  const maxDayClicks = analytics
    ? Math.max(1, ...analytics.clicks_by_day.map((d) => d.total_clicks))
    : 1;

  return (
    <main className="mx-auto max-w-5xl space-y-8 px-4 py-8 sm:px-6 sm:py-12">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <Link
            to="/dashboard"
            className="inline-flex items-center gap-1.5 text-sm font-medium text-[var(--accent-text)] hover:underline"
          >
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            <span>Back to dashboard</span>
          </Link>
          <h1 className="mt-2 text-3xl font-bold tracking-tight text-[var(--text)]">
            Analytics {analytics ? `/${analytics.code}` : ""}
          </h1>
          <p className="mt-1 text-sm text-[var(--muted)]">
            All dates and daily rollups are computed in UTC (end date is inclusive).
          </p>
        </div>
      </div>

      <form
        onSubmit={handleApplyRange}
        className="flex flex-col gap-4 rounded-[22px] border border-[var(--border)] bg-[var(--card)] p-5 shadow-sm sm:flex-row sm:items-end"
      >
        <div className="flex-1">
          <label
            htmlFor="analytics-start-date"
            className="block text-sm font-medium text-[var(--text)]"
          >
            Start date (UTC)
          </label>
          <input
            id="analytics-start-date"
            type="date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            className="mt-1.5 w-full rounded-2xl border border-[var(--border)] bg-[var(--bg)] px-4 py-2.5 text-sm text-[var(--text)]"
          />
        </div>

        <div className="flex-1">
          <label
            htmlFor="analytics-end-date"
            className="block text-sm font-medium text-[var(--text)]"
          >
            End date (UTC, inclusive)
          </label>
          <input
            id="analytics-end-date"
            type="date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            className="mt-1.5 w-full rounded-2xl border border-[var(--border)] bg-[var(--bg)] px-4 py-2.5 text-sm text-[var(--text)]"
          />
        </div>

        <div className="flex gap-2">
          <button
            type="submit"
            className="rounded-full bg-[var(--accent-bg)] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[var(--accent-bg-hover)]"
          >
            Apply
          </button>
          <button
            type="button"
            onClick={handleClearRange}
            className="rounded-full border border-[var(--border)] px-4 py-2.5 text-sm font-medium text-[var(--text)] hover:opacity-80"
          >
            Reset
          </button>
        </div>
      </form>

      {Boolean(error) && <AlertBanner error={error} />}

      {loading ? (
        <AnalyticsSkeleton />
      ) : analytics ? (
        <>
          <section
            aria-label="Summary metrics"
            className="grid gap-4 sm:grid-cols-3"
          >
            <div className="rounded-[20px] border border-[var(--border)] bg-[var(--card)] p-6 shadow-sm">
              <p className="text-sm font-medium text-[var(--muted)]">Total clicks</p>
              <p className="mt-2 text-3xl font-bold tracking-tight text-[var(--text)]">
                {analytics.total_clicks}
              </p>
            </div>

            <div className="rounded-[20px] border border-[var(--border)] bg-[var(--card)] p-6 shadow-sm">
              <p className="text-sm font-medium text-[var(--muted)]">
                Sum of daily unique visitors
              </p>
              <p className="mt-2 text-3xl font-bold tracking-tight text-[var(--text)]">
                {analytics.sum_of_daily_unique_visitors}
              </p>
              <p className="mt-1 text-xs text-[var(--muted)]">
                Keyed IP hashes rotate daily at 00:00 UTC.
              </p>
            </div>

            <div className="rounded-[20px] border border-[var(--border)] bg-[var(--card)] p-6 shadow-sm">
              <p className="text-sm font-medium text-[var(--muted)]">Bot clicks</p>
              <p className="mt-2 text-3xl font-bold tracking-tight text-[var(--text)]">
                {analytics.bot_clicks}
              </p>
            </div>
          </section>

          {analytics.total_clicks === 0 ? (
            <div className="rounded-[22px] border border-[var(--border)] bg-[var(--card)] p-10 text-center">
              <p className="text-base font-semibold text-[var(--text)]">
                No clicks recorded yet
              </p>
              <p className="mt-1 text-sm text-[var(--muted)]">
                Share this link or adjust your UTC date range to inspect traffic.
              </p>
            </div>
          ) : (
            <>
              <section
                aria-label="Clicks by UTC day"
                className="rounded-[22px] border border-[var(--border)] bg-[var(--card)] p-6 shadow-sm"
              >
                <h2 className="text-lg font-semibold tracking-tight text-[var(--text)]">
                  Clicks by day (UTC)
                </h2>
                <div className="mt-6 space-y-3">
                  {analytics.clicks_by_day.map((day) => {
                    const widthPct = Math.max(
                      4,
                      Math.round((day.total_clicks / maxDayClicks) * 100)
                    );
                    return (
                      <div key={day.date} className="space-y-1">
                        <div className="flex items-center justify-between text-xs text-[var(--muted)]">
                          <span className="font-medium text-[var(--text)]">
                            {day.date} (UTC)
                          </span>
                          <span>
                            {day.total_clicks} {day.total_clicks === 1 ? "click" : "clicks"} ·{" "}
                            {day.unique_visitors} unique
                          </span>
                        </div>
                        <div className="h-3 w-full overflow-hidden rounded-full bg-[var(--bg)]">
                          <div
                            className="h-full rounded-full bg-[var(--accent-bg)]"
                            style={{ width: `${widthPct}%` }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              </section>

              <div className="grid gap-6 sm:grid-cols-2">
                <section
                  aria-label="Top referrers"
                  className="rounded-[22px] border border-[var(--border)] bg-[var(--card)] p-6 shadow-sm"
                >
                  <h2 className="text-lg font-semibold tracking-tight text-[var(--text)]">
                    Top referrers
                  </h2>
                  <ul className="mt-4 divide-y divide-[var(--border)]">
                    {analytics.top_referrers.map((item) => (
                      <li
                        key={item.referrer_domain}
                        className="flex items-center justify-between py-2.5 text-sm"
                      >
                        <span className="truncate font-medium text-[var(--text)]">
                          {item.referrer_domain}
                        </span>
                        <span className="text-[var(--muted)]">{item.count}</span>
                      </li>
                    ))}
                  </ul>
                </section>

                <section
                  aria-label="Devices"
                  className="rounded-[22px] border border-[var(--border)] bg-[var(--card)] p-6 shadow-sm"
                >
                  <h2 className="text-lg font-semibold tracking-tight text-[var(--text)]">
                    Devices
                  </h2>
                  <ul className="mt-4 divide-y divide-[var(--border)]">
                    {analytics.devices.map((item) => (
                      <li
                        key={item.device_category}
                        className="flex items-center justify-between py-2.5 text-sm"
                      >
                        <span className="capitalize font-medium text-[var(--text)]">
                          {item.device_category}
                        </span>
                        <span className="text-[var(--muted)]">{item.count}</span>
                      </li>
                    ))}
                  </ul>
                </section>
              </div>
            </>
          )}
        </>
      ) : null}
    </main>
  );
}
