# Snipway Screenshot & Visual QA Checklist

Use this checklist to capture portfolio / product pack screenshots across desktop (`1280x800`) and mobile (`390x844`) in both Light and Dark themes.

1. **Landing Page (Light & Dark)**
   - Headline `"Short links. Clear insights."` centered above the URL input and pill `"Shorten"` button.
   - 3 capability cards aligned cleanly with no fake stats or testimonials.
   - Translucent blurred sticky navbar with Snipway mark, theme toggle, `"Sign in"`, `"Get started"`.
2. **Auth Pages (`/login` and `/register`)**
   - Centered rounded card with email/password inputs, show/hide password toggle active, and inline validation error visible.
   - Logged-out URL handoff banner `"Continue to shorten your saved destination URL."` visible on `/login`.
3. **Dashboard (`/dashboard`)**
   - Empty state (`No short links yet`) before creating the first link.
   - Create link form showing live `"Alias is available."` feedback and UTC expiry field.
   - Populated link list showing `Active`, `Disabled`, and `Expired` status badges, Copy (`Copied`) state, and pagination controls.
   - Delete confirmation modal open with visible focus ring.
4. **Analytics (`/links/:id/analytics`)**
   - Summary cards (`Total clicks`, `Sum of daily unique visitors`, `Bot clicks`) with UTC note.
   - Clicks-by-day bar chart, Top referrers list, and Devices breakdown.
   - Empty analytics state (`No clicks recorded yet`) for a freshly created link.
5. **Error & Rate-Limit States**
   - 429 rate-limit banner showing `"Too many requests (429)"` and `Retry-After` countdown.
   - Friendly HTTP 404 page (`/404.html` on unknown short code through Nginx, and React 404 page on unmatched routes).
   - Friendly HTTP 410 page (`/410.html` on disabled or expired short link through Nginx).
6. **Responsive Mobile (`360px` / `390px`)**
   - Navbar, Landing form, Dashboard link cards, and Analytics date picker stack without horizontal overflow.
