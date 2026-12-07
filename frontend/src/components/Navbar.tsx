import { LogOut, Moon, Sun } from "lucide-react";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";

export function Navbar() {
  const { user, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const location = useLocation();
  const navigate = useNavigate();

  const handleLogout = () => {
    logout();
    navigate("/");
  };

  return (
    <header className="sticky top-0 z-40 border-b border-[var(--border)] bg-[var(--nav-bg)] backdrop-blur-xl">
      <nav
        aria-label="Primary navigation"
        className="mx-auto flex h-16 max-w-5xl items-center justify-between gap-4 px-4 sm:px-6"
      >
        <Link
          to="/"
          className="flex items-center gap-2.5 rounded-full py-1 pr-2 font-semibold tracking-tight text-[var(--text)]"
        >
          <span
            aria-hidden="true"
            className="flex h-8 w-8 items-center justify-center rounded-xl bg-[var(--accent-bg)] text-white shadow-sm"
          >
            <svg width="16" height="16" viewBox="0 0 16 16" fill="none">
              <path
                d="M6.5 9.5L9.5 6.5M5.2 10.8L3.9 9.5a2.4 2.4 0 010-3.4l2.2-2.2a2.4 2.4 0 013.4 0l1.3 1.3M10.8 5.2l1.3 1.3a2.4 2.4 0 010 3.4l-2.2 2.2a2.4 2.4 0 01-3.4 0l-1.3-1.3"
                stroke="currentColor"
                strokeWidth="1.75"
                strokeLinecap="round"
              />
            </svg>
          </span>
          <span className="text-lg">Snipway</span>
        </Link>

        <div className="flex items-center gap-2 sm:gap-3">
          <button
            type="button"
            onClick={toggleTheme}
            aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
            className="inline-flex h-9 w-9 items-center justify-center rounded-full border border-[var(--border)] bg-[var(--card)] text-[var(--text)] hover:opacity-80"
          >
            {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>

          {user ? (
            <>
              <Link
                to="/dashboard"
                className={`rounded-full px-3.5 py-2 text-sm font-medium ${
                  location.pathname.startsWith("/dashboard") ||
                  location.pathname.startsWith("/links")
                    ? "bg-[var(--card)] text-[var(--text)] border border-[var(--border)]"
                    : "text-[var(--muted)] hover:text-[var(--text)]"
                }`}
              >
                Dashboard
              </Link>
              <button
                type="button"
                onClick={handleLogout}
                className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--card)] px-3.5 py-2 text-sm font-medium text-[var(--text)] hover:opacity-80"
              >
                <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Sign out</span>
              </button>
            </>
          ) : (
            <>
              <Link
                to="/login"
                className="rounded-full px-3.5 py-2 text-sm font-medium text-[var(--muted)] hover:text-[var(--text)]"
              >
                Sign in
              </Link>
              <Link
                to="/register"
                className="rounded-full bg-[var(--accent-bg)] px-4 py-2 text-sm font-semibold text-white hover:bg-[var(--accent-bg-hover)]"
              >
                Get started
              </Link>
            </>
          )}
        </div>
      </nav>
    </header>
  );
}
