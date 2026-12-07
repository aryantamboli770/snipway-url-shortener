import { useState, type FormEvent } from "react";
import { Eye, EyeOff } from "lucide-react";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { AlertBanner } from "../components/Feedback";
import { useAuth } from "../context/AuthContext";

export function AuthPage({ mode }: { mode: "login" | "register" }) {
  const { login, register, peekPendingUrl } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const statePending =
    (location.state as { pendingUrl?: string } | null)?.pendingUrl || "";
  const hasPendingUrl = Boolean(statePending || peekPendingUrl());

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [inlineError, setInlineError] = useState<string | null>(null);
  const [apiError, setApiError] = useState<unknown>(null);
  const [submitting, setSubmitting] = useState(false);

  const isRegister = mode === "register";

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setInlineError(null);
    setApiError(null);

    const trimmedEmail = email.trim();
    if (!trimmedEmail || !trimmedEmail.includes("@")) {
      setInlineError("Enter a valid email address.");
      return;
    }

    if (isRegister && (password.length < 8 || password.length > 128)) {
      setInlineError("Password must be between 8 and 128 characters.");
      return;
    }

    if (!isRegister && !password) {
      setInlineError("Enter your password.");
      return;
    }

    setSubmitting(true);
    try {
      if (isRegister) {
        await register(trimmedEmail, password);
      } else {
        await login(trimmedEmail, password);
      }
      navigate("/dashboard", { replace: true });
    } catch (err) {
      setApiError(err);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className="mx-auto flex min-h-[calc(100vh-4rem)] max-w-md items-center px-4 py-12">
      <div className="w-full rounded-[24px] border border-[var(--border)] bg-[var(--card)] p-6 shadow-sm sm:p-8">
        <h1 className="text-2xl font-bold tracking-tight text-[var(--text)]">
          {isRegister ? "Create your account" : "Sign in to Snipway"}
        </h1>
        <p className="mt-2 text-sm text-[var(--muted)]">
          {hasPendingUrl
            ? "Continue to shorten your saved destination URL."
            : isRegister
              ? "Start creating short links and tracking UTC click insights."
              : "Manage your short links and view analytics."}
        </p>

        <form onSubmit={handleSubmit} noValidate className="mt-6 space-y-4">
          <div>
            <label
              htmlFor="auth-email"
              className="block text-sm font-medium text-[var(--text)]"
            >
              Email
            </label>
            <input
              id="auth-email"
              type="email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
              className="mt-1.5 w-full rounded-2xl border border-[var(--border)] bg-[var(--bg)] px-4 py-3 text-sm text-[var(--text)] placeholder:text-[var(--muted)]"
            />
          </div>

          <div>
            <label
              htmlFor="auth-password"
              className="block text-sm font-medium text-[var(--text)]"
            >
              Password
            </label>
            <div className="relative mt-1.5">
              <input
                id="auth-password"
                type={showPassword ? "text" : "password"}
                autoComplete={isRegister ? "new-password" : "current-password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={isRegister ? "At least 8 characters" : "Your password"}
                className="w-full rounded-2xl border border-[var(--border)] bg-[var(--bg)] py-3 pl-4 pr-12 text-sm text-[var(--text)] placeholder:text-[var(--muted)]"
              />
              <button
                type="button"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label={showPassword ? "Hide password" : "Show password"}
                className="absolute right-2 top-1/2 -translate-y-1/2 rounded-full p-2 text-[var(--muted)] hover:text-[var(--text)]"
              >
                {showPassword ? (
                  <EyeOff className="h-4 w-4" aria-hidden="true" />
                ) : (
                  <Eye className="h-4 w-4" aria-hidden="true" />
                )}
              </button>
            </div>
          </div>

          {inlineError && (
            <p role="alert" className="text-sm text-[var(--danger-text)]">
              {inlineError}
            </p>
          )}

          {Boolean(apiError) && <AlertBanner error={apiError} />}

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-full bg-[var(--accent-bg)] px-5 py-3 text-sm font-semibold text-white hover:bg-[var(--accent-bg-hover)] disabled:opacity-60"
          >
            {submitting
              ? isRegister
                ? "Creating account..."
                : "Signing in..."
              : isRegister
                ? "Create account"
                : "Sign in"}
          </button>
        </form>

        <p className="mt-6 text-center text-sm text-[var(--muted)]">
          {isRegister ? (
            <>
              Already have an account?{" "}
              <Link
                to="/login"
                className="font-medium text-[var(--accent-text)] hover:underline"
              >
                Sign in
              </Link>
            </>
          ) : (
            <>
              New to Snipway?{" "}
              <Link
                to="/register"
                className="font-medium text-[var(--accent-text)] hover:underline"
              >
                Create an account
              </Link>
            </>
          )}
        </p>
      </div>
    </main>
  );
}
