# Spec: Date Filter for Profile Page

## Overview
Step 6 adds a date-range filter to the profile page. At the moment `/profile`
always shows all-time figures: the summary stats, the recent transactions
table and the category breakdown each cover every expense the user has ever
logged. This step adds a small filter bar above the stat cards with "From" and
"To" date inputs, quick-range presets ("This month", "Last 30 days", "All
time") and a Clear link. All three data sections then reflect only the
expenses inside the chosen range. The filter is a plain GET form, so the range
lives in the URL (`/profile?start_date=2026-11-01&end_date=2026-11-30`). That
makes filtered views bookmarkable and needs no JavaScript. It sits after
Step 5, which wired the profile page to live data, and before the
expense CRUD steps (7–9). Once users can add expenses, they will need a way to
narrow down a growing history.

## Depends on
- Step 1: Database setup (`expenses.date` stored as `YYYY-MM-DD` text)
- Step 3: Login / Logout (`session["user_id"]` identifies the user)
- Step 4: Profile page design (template, `profile.css`)
- Step 5: Backend routes for profile page (`database/queries.py` helpers
  `get_recent_transactions()`, `get_summary_stats()`, `get_category_breakdown()`)

## Routes
No new routes. The existing `GET /profile` route is modified:
- `GET /profile` — logged-in. Now accepts the optional query-string parameters
  `start_date` and `end_date` (each `YYYY-MM-DD`) and passes them to all three
  data helpers.

Parameter handling:
- Missing or empty parameters mean no bound on that side (open range).
- A value that is not a valid `YYYY-MM-DD` calendar date is ignored and
  treated as missing. Invalid dates must never cause a 500.
- If both are valid and `start_date > end_date`, no filter is applied and the
  page shows an inline error: "Start date must be on or before end date." The
  page still renders with status 200 and all-time data.
- Both bounds are inclusive.
- The logged-out redirect and missing-user handling from Step 5 stay exactly
  as they are.

## Database changes
No database changes. `expenses.date` is already `TEXT NOT NULL` in ISO
`YYYY-MM-DD` format, so lexicographic comparison (`date >= ?`, `date <= ?`)
gives correct date ordering.

## Templates
- **Create:** none
- **Modify:** `templates/profile.html`
  - Add a filter bar (`<form method="get" action="{{ url_for('profile') }}">`)
    between the profile card and the stat cards, containing:
    - `<input type="date" name="start_date">` labelled "From", pre-filled with
      the active start date
    - `<input type="date" name="end_date">` labelled "To", pre-filled with the
      active end date
    - An "Apply" submit button
    - A "Clear" link to `url_for('profile')` with no parameters
    - Preset links "This month", "Last 30 days", "All time", each built with
      `url_for('profile', start_date=..., end_date=...)`. The active preset
      gets an `is-active` class.
  - Show the active range under the filter bar (e.g. "Showing 2026-11-01 to
    2026-11-30", "Showing from 2026-11-01", "Showing all time").
  - Show the start-after-end validation error inline in the filter bar when
    present.
  - Empty states change when a filter is active: "No transactions in this date
    range." / "No spending in this date range." The existing all-time empty
    messages stay unchanged when no filter is active.

## Files to change
- `app.py`
  - Add a helper `_parse_date_arg(value)` that returns a valid `YYYY-MM-DD`
    string or `None`, using `datetime.strptime`.
  - Add a helper `_date_presets(today)` that returns the preset ranges (label,
    start, end) for the template.
  - Update `profile()` to read `request.args`, validate the range, pass
    `start_date` / `end_date` to the three section helpers, and pass
    `start_date`, `end_date`, `filter_error` and `presets` to the template.
  - Update `_profile_transactions`, `_profile_stats` and `_profile_categories`
    to accept and forward `start_date=None, end_date=None`.
- `database/queries.py`
  - `get_recent_transactions(user_id, limit=10, start_date=None, end_date=None)`
  - `get_summary_stats(user_id, start_date=None, end_date=None)`
  - `get_category_breakdown(user_id, start_date=None, end_date=None)`
  - Keep the existing defaults so all current callers and tests behave
    identically.
- `templates/profile.html` — filter bar, range label, filtered empty states
  (see Templates)
- `static/css/profile.css` — styles for the filter bar, date inputs, preset
  links (including `.is-active`) and the inline error
- `CLAUDE.md` — update the `GET /profile` row in the routes table to mention
  the date filter

## Files to create
- `tests/test_profile_date_filter.py` — tests for the filtered profile page
  and the filtered query helpers (written by the test-writer subagent)

## New dependencies
No new dependencies. Use only `datetime` from the standard library.

## Rules for implementation
- No SQLAlchemy or ORMs. Use raw `sqlite3` via `get_db()` only.
- Parameterised queries only. Never build SQL with f-strings or string
  concatenation of values. Handle optional bounds with a fixed, parameterised
  clause such as `AND (? IS NULL OR date >= ?) AND (? IS NULL OR date <= ?)`
  rather than assembling SQL dynamically.
- Passwords are hashed with werkzeug (unchanged by this step; don't touch
  auth code).
- Use CSS variables. Never hardcode hex values.
- All templates extend `base.html`.
- No inline `<style>` tags or `style=""` attributes. Styles go in
  `static/css/profile.css`.
- No JavaScript is needed. The filter must work as a plain GET form.
- Every internal link uses `url_for()`, including preset and Clear links.
- Date parsing and validation live in `app.py` helpers. Query helpers in
  `database/queries.py` receive already-validated strings or `None` and keep
  no Flask imports.
- All three sections (stats, transactions, categories) must use the same
  range so their numbers always agree.
- Category `pct` values must still sum to 100 within the filtered range, and
  `<progress max>` must still use the filtered `stats.total_spent`.
- Currency displays as ₹ only.
- Do not implement any of the Step 7–9 stub routes.

## Definition of done
- [ ] Logged in as `demo@spendly.com`, visiting `/profile` with no parameters
      shows the same all-time numbers as before this step, with "Showing all
      time".
- [ ] The filter bar shows From/To date inputs, an Apply button, a Clear link
      and the three presets, all styled consistently with the page in both
      themes.
- [ ] Choosing a From and To date and clicking Apply reloads
      `/profile?start_date=...&end_date=...`. The stats, transaction table and
      category breakdown then include only expenses dated within that
      inclusive range.
- [ ] After applying, the date inputs stay pre-filled with the chosen range
      and the range label reflects it.
- [ ] Supplying only `start_date` (or only `end_date`) filters on that side
      only.
- [ ] Expenses dated exactly on `start_date` or `end_date` are included.
- [ ] "This month", "Last 30 days" and "All time" each filter correctly, and
      the active preset is highlighted.
- [ ] Clicking Clear returns to `/profile` with no parameters and all-time
      data.
- [ ] `/profile?start_date=2026-12-10&end_date=2026-12-01` renders with status
      200, shows "Start date must be on or before end date." and displays
      all-time data.
- [ ] `/profile?start_date=garbage&end_date=2026-13-45` renders with status
      200 and no error page. Invalid values are ignored.
- [ ] A range with no expenses shows ₹0.00 total, 0 transactions, "—" top
      category, and the "in this date range" empty states.
- [ ] The category percentages within a filtered range sum to 100.
- [ ] Visiting `/profile?start_date=2026-11-01` while logged out still
      redirects to `/login`.
- [ ] Another user's expenses never appear in any filtered view.
- [ ] `pytest` passes, including the existing profile tests and the new
      `tests/test_profile_date_filter.py`.
