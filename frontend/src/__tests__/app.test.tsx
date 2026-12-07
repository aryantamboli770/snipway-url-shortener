import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { TOKEN_STORAGE_KEY } from "../lib/api";

function jsonResponse(body: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

describe("Snipway Frontend", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.sessionStorage.clear();
    window.history.pushState({}, "", "/");
    vi.restoreAllMocks();
  });

  it("redirects logged-out user from Landing Shorten to Login and keeps typed URL into Dashboard", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === "/api/config") {
        return jsonResponse({
          app_name: "Snipway",
          public_base_url: "https://go.snipway.test",
        });
      }
      if (url === "/api/auth/login" && init?.method === "POST") {
        return jsonResponse({ access_token: "jwt-token-123", token_type: "bearer" });
      }
      if (url === "/api/auth/me") {
        return jsonResponse({
          id: "u-1",
          email: "student@example.com",
          is_admin: false,
          created_at: "2026-12-04T00:00:00Z",
        });
      }
      if (url.startsWith("/api/links?")) {
        return jsonResponse({
          items: [],
          total: 0,
          page: 1,
          page_size: 10,
          total_pages: 0,
        });
      }
      return jsonResponse({ error: { code: "NOT_FOUND", message: "Not found" } }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    expect(screen.getByRole("heading", { name: "Short links. Clear insights." })).toBeInTheDocument();
    await user.type(screen.getByLabelText("Destination URL"), "https://example.com/saved-path");
    await user.click(screen.getByRole("button", { name: "Shorten" }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Sign in to Snipway" })).toBeInTheDocument();
    });
    expect(
      screen.getByText("Continue to shorten your saved destination URL.")
    ).toBeInTheDocument();

    // Test show/hide password toggle
    const pwInput = screen.getByLabelText("Password");
    expect(pwInput).toHaveAttribute("type", "password");
    await user.click(screen.getByRole("button", { name: "Show password" }));
    expect(pwInput).toHaveAttribute("type", "text");

    await user.type(screen.getByLabelText("Email"), "student@example.com");
    await user.type(pwInput, "strongpassword123");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    });
    expect(screen.getByLabelText("Destination URL")).toHaveValue(
      "https://example.com/saved-path"
    );
  });

  it("supports creating, checking alias, toggling, deleting links and shows 429 retry-after", async () => {
    const user = userEvent.setup();
    window.localStorage.setItem(TOKEN_STORAGE_KEY, "valid-token");
    window.history.pushState({}, "", "/dashboard");

    let links = [
      {
        id: "l-1",
        user_id: "u-1",
        code: "docs-1",
        destination_url: "https://example.com/docs",
        is_custom: true,
        is_active: true,
        expires_at: null,
        deleted_at: null,
        created_at: "2026-12-04T00:00:00Z",
        updated_at: "2026-12-04T00:00:00Z",
      },
    ];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === "/api/config") {
        return jsonResponse({
          app_name: "Snipway",
          public_base_url: "http://localhost:8080",
        });
      }
      if (url === "/api/auth/me") {
        return jsonResponse({
          id: "u-1",
          email: "student@example.com",
          is_admin: false,
          created_at: "2026-12-04T00:00:00Z",
        });
      }
      if (url.startsWith("/api/links?")) {
        return jsonResponse({
          items: links,
          total: links.length,
          page: 1,
          page_size: 10,
          total_pages: 1,
        });
      }
      if (url === "/api/aliases/launch26/available") {
        return jsonResponse({ available: true, alias: "launch26" });
      }
      if (url === "/api/links" && init?.method === "POST") {
        return jsonResponse(
          {
            error: {
              code: "RATE_LIMITED",
              message: "Rate limit exceeded. Please try again later.",
            },
          },
          429,
          { "Retry-After": "42" }
        );
      }
      if (url === "/api/links/l-1" && init?.method === "PATCH") {
        links = [{ ...links[0], is_active: false }];
        return jsonResponse(links[0]);
      }
      if (url === "/api/links/l-1" && init?.method === "DELETE") {
        links = [];
        return new Response(null, { status: 204 });
      }
      return jsonResponse({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("/docs-1")).toBeInTheDocument();
    });
    expect(screen.getByRole("link", { name: "/docs-1" })).toHaveAttribute(
      "href",
      "http://localhost:8080/docs-1"
    );

    // Live alias check
    await user.type(screen.getByLabelText("Custom alias (optional)"), "launch26");
    await waitFor(() => {
      expect(screen.getByText("Alias is available.")).toBeInTheDocument();
    });

    // Trigger 429 on create
    await user.type(screen.getByLabelText("Destination URL"), "https://example.com/new");
    await user.click(screen.getByRole("button", { name: "Create link" }));
    await waitFor(() => {
      expect(screen.getByText("Too many requests (429)")).toBeInTheDocument();
    });
    expect(screen.getByText(/Try again in 42s/)).toBeInTheDocument();

    // Disable link
    await user.click(screen.getByRole("button", { name: "Disable" }));
    await waitFor(() => {
      expect(screen.getByText("Disabled")).toBeInTheDocument();
    });

    // Delete with confirmation modal
    await user.click(screen.getByRole("button", { name: "Delete link docs-1" }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Delete link" }));
    await waitFor(() => {
      expect(screen.getByText("No short links yet")).toBeInTheDocument();
    });
  });

  it("renders UTC analytics and handles central 401 logout", async () => {
    const user = userEvent.setup();
    window.localStorage.setItem(TOKEN_STORAGE_KEY, "valid-token");
    window.history.pushState({}, "", "/links/l-1/analytics");

    let return401 = false;
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/config") {
        return jsonResponse({ app_name: "Snipway", public_base_url: "http://localhost:8080" });
      }
      if (url === "/api/auth/me") {
        return jsonResponse({
          id: "u-1",
          email: "student@example.com",
          is_admin: false,
          created_at: "2026-12-04T00:00:00Z",
        });
      }
      if (url.startsWith("/api/links/l-1/analytics")) {
        if (return401) {
          return jsonResponse(
            { error: { code: "INVALID_TOKEN", message: "Invalid or expired token" } },
            401
          );
        }
        return jsonResponse({
          link_id: "l-1",
          code: "docs-1",
          start_date: null,
          end_date: null,
          total_clicks: 12,
          bot_clicks: 2,
          sum_of_daily_unique_visitors: 7,
          clicks_by_day: [
            { date: "2026-12-01", total_clicks: 5, unique_visitors: 3 },
            { date: "2026-12-02", total_clicks: 7, unique_visitors: 4 },
          ],
          top_referrers: [{ referrer_domain: "github.com", count: 8 }],
          devices: [{ device_category: "desktop", count: 10 }],
        });
      }
      return jsonResponse({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Analytics /docs-1")).toBeInTheDocument();
    });
    expect(screen.getByText("Sum of daily unique visitors")).toBeInTheDocument();
    expect(screen.getByText("2026-12-01 (UTC)")).toBeInTheDocument();
    expect(screen.getByText("github.com")).toBeInTheDocument();

    // Simulate expired token -> central 401 handler redirects to /login
    return401 = true;
    await user.click(screen.getByRole("button", { name: "Apply" }));
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Sign in to Snipway" })).toBeInTheDocument();
    });
    expect(window.localStorage.getItem(TOKEN_STORAGE_KEY)).toBeNull();
  });

  it("renders 404 page and theme toggle works", async () => {
    const user = userEvent.setup();
    window.history.pushState({}, "", "/nonexistent/nested/route");
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse({ app_name: "Snipway", public_base_url: "http://localhost:8000" })
      )
    );

    render(<App />);
    expect(screen.getByRole("heading", { name: "Page not found" })).toBeInTheDocument();

    const toggle = screen.getByRole("button", { name: /Switch to (dark|light) theme/ });
    await user.click(toggle);
    expect(document.documentElement.classList.contains("dark")).toBe(true);
  });

  it("creates a link on Dashboard, updates list, and copies short URL", async () => {
    const user = userEvent.setup();
    window.localStorage.setItem(TOKEN_STORAGE_KEY, "valid-token");
    window.history.pushState({}, "", "/dashboard");

    const writeText = vi.fn(async () => undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });

    let links: Array<Record<string, unknown>> = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === "/api/config") {
        return jsonResponse({
          app_name: "Snipway",
          public_base_url: "http://localhost:8080",
        });
      }
      if (url === "/api/auth/me") {
        return jsonResponse({
          id: "u-1",
          email: "student@example.com",
          is_admin: false,
          created_at: "2026-12-04T00:00:00Z",
        });
      }
      if (url === "/api/aliases/spring-26/available") {
        return jsonResponse({ available: true, alias: "spring-26" });
      }
      if (url === "/api/links" && init?.method === "POST") {
        const created = {
          id: "l-new",
          user_id: "u-1",
          code: "spring-26",
          destination_url: "https://example.com/spring",
          is_custom: true,
          is_active: true,
          expires_at: null,
          deleted_at: null,
          created_at: "2026-12-04T00:00:00Z",
          updated_at: "2026-12-04T00:00:00Z",
        };
        links = [created];
        return jsonResponse(created, 201);
      }
      if (url.startsWith("/api/links?")) {
        return jsonResponse({
          items: links,
          total: links.length,
          page: 1,
          page_size: 10,
          total_pages: links.length ? 1 : 0,
        });
      }
      return jsonResponse({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);
    await waitFor(() => {
      expect(screen.getByText("No short links yet")).toBeInTheDocument();
    });

    await user.type(
      screen.getByLabelText("Destination URL"),
      "https://example.com/spring"
    );
    await user.type(screen.getByLabelText("Custom alias (optional)"), "spring-26");
    await waitFor(() => {
      expect(screen.getByText("Alias is available.")).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: "Create link" }));
    await waitFor(() => {
      expect(
        screen.getByText("Created http://localhost:8080/spring-26")
      ).toBeInTheDocument();
    });
    expect(screen.getByText("/spring-26")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Copy" }));
    expect(writeText).toHaveBeenCalledWith("http://localhost:8080/spring-26");
    expect(screen.getByText("Copied")).toBeInTheDocument();
  });

  it("toggles disable and re-enable on a link and supports canceling or confirming delete", async () => {
    const user = userEvent.setup();
    window.localStorage.setItem(TOKEN_STORAGE_KEY, "valid-token");
    window.history.pushState({}, "", "/dashboard");

    let links = [
      {
        id: "l-2",
        user_id: "u-1",
        code: "toggle-me",
        destination_url: "https://example.com/toggle",
        is_custom: true,
        is_active: true,
        expires_at: null,
        deleted_at: null,
        created_at: "2026-12-04T00:00:00Z",
        updated_at: "2026-12-04T00:00:00Z",
      },
    ];
    let deleteCalls = 0;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === "/api/config") {
        return jsonResponse({
          app_name: "Snipway",
          public_base_url: "http://localhost:8080",
        });
      }
      if (url === "/api/auth/me") {
        return jsonResponse({
          id: "u-1",
          email: "student@example.com",
          is_admin: false,
          created_at: "2026-12-04T00:00:00Z",
        });
      }
      if (url.startsWith("/api/links?")) {
        return jsonResponse({
          items: links,
          total: links.length,
          page: 1,
          page_size: 10,
          total_pages: links.length ? 1 : 0,
        });
      }
      if (url === "/api/links/l-2" && init?.method === "PATCH") {
        const body = JSON.parse(String(init.body)) as { is_active: boolean };
        links = [{ ...links[0], is_active: body.is_active }];
        return jsonResponse(links[0]);
      }
      if (url === "/api/links/l-2" && init?.method === "DELETE") {
        deleteCalls += 1;
        links = [];
        return new Response(null, { status: 204 });
      }
      return jsonResponse({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);
    await waitFor(() => {
      expect(screen.getByText("Active")).toBeInTheDocument();
    });

    // Disable
    await user.click(screen.getByRole("button", { name: "Disable" }));
    await waitFor(() => {
      expect(screen.getByText("Disabled")).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: "Enable" })).toBeInTheDocument();

    // Re-enable
    await user.click(screen.getByRole("button", { name: "Enable" }));
    await waitFor(() => {
      expect(screen.getByText("Active")).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: "Disable" })).toBeInTheDocument();

    // Open delete modal and Cancel -> link preserved
    await user.click(screen.getByRole("button", { name: "Delete link toggle-me" }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(deleteCalls).toBe(0);
    expect(screen.getByText("/toggle-me")).toBeInTheDocument();

    // Open delete modal and Confirm -> link deleted
    await user.click(screen.getByRole("button", { name: "Delete link toggle-me" }));
    await user.click(screen.getByRole("button", { name: "Delete link" }));
    await waitFor(() => {
      expect(screen.getByText("No short links yet")).toBeInTheDocument();
    });
    expect(deleteCalls).toBe(1);
  });

  it("renders 429 rate-limit banner on auth and singular vs plural click labels in analytics", async () => {
    const user = userEvent.setup();
    window.history.pushState({}, "", "/login");

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === "/api/config") {
        return jsonResponse({
          app_name: "Snipway",
          public_base_url: "http://localhost:8080",
        });
      }
      if (url === "/api/auth/login" && init?.method === "POST") {
        return jsonResponse(
          {
            error: {
              code: "RATE_LIMITED",
              message: "Rate limit exceeded. Please try again later.",
            },
          },
          429,
          { "Retry-After": "19" }
        );
      }
      if (url === "/api/auth/me") {
        return jsonResponse({
          id: "u-1",
          email: "student@example.com",
          is_admin: false,
          created_at: "2026-12-04T00:00:00Z",
        });
      }
      if (url.startsWith("/api/links/l-plural/analytics")) {
        return jsonResponse({
          link_id: "l-plural",
          code: "plural-check",
          start_date: null,
          end_date: null,
          total_clicks: 3,
          bot_clicks: 0,
          sum_of_daily_unique_visitors: 2,
          clicks_by_day: [
            { date: "2026-12-01", total_clicks: 1, unique_visitors: 1 },
            { date: "2026-12-02", total_clicks: 2, unique_visitors: 1 },
          ],
          top_referrers: [{ referrer_domain: "direct", count: 3 }],
          devices: [{ device_category: "desktop", count: 3 }],
        });
      }
      return jsonResponse({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const { unmount } = render(<App />);
    await user.type(screen.getByLabelText("Email"), "student@example.com");
    await user.type(screen.getByLabelText("Password"), "strongpassword123");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() => {
      expect(screen.getByText("Too many requests (429)")).toBeInTheDocument();
    });
    expect(screen.getByText(/Try again in 19s/)).toBeInTheDocument();
    unmount();

    // Render Analytics with 1 click on Dec 1 and 2 clicks on Dec 2
    window.localStorage.setItem(TOKEN_STORAGE_KEY, "valid-token");
    window.history.pushState({}, "", "/links/l-plural/analytics");
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Analytics /plural-check")).toBeInTheDocument();
    });
    expect(screen.getByText("1 click · 1 unique")).toBeInTheDocument();
    expect(screen.getByText("2 clicks · 1 unique")).toBeInTheDocument();
  });
});
