# CLAUDE.md

## Project overview

Spendly is a lightweight personal expense tracker built with Flask and SQLite.

---

## Architecture
```
spendly/
├── app.py              # All routes — single file, no blueprints
├── database/
│   ├── db.py           # Connection, schema, seed, auth helpers
│   └── queries.py      # Read-only query helpers for pages (no Flask imports)
├── templates/
│   ├── base.html       # Shared layout — all templates must extend this
│   ├── _expense_fields.html # Partial: form fields shared by add/edit expense
│   └── *.html          # One template per page
├── static/
│   ├── css/
│   │   ├── style.css       # Global styles
│   │   ├── landing.css     # Landing-page-only styles
│   │   ├── add_expense.css # Add/edit-expense-page styles
│   │   └── profile.css     # Profile-page-only styles
│   └── js/
│       └── main.js         # Vanilla JS only
└── requirements.txt
```

**Where things belong:**
- New routes → `app.py` only, no blueprints
- DB logic → `database/db.py` (connection, schema, seed, writes) or `database/queries.py` (read-only page queries), never inline in routes
- New pages → new `.html` file extending `base.html`
- Page-specific styles → new `.css` file, not inline `<style>` tags

---

## Code style

- Python: PEP 8, snake_case for all variables and functions
- Templates: Jinja2 with `url_for()` for every internal link — never hardcode URLs
- Route functions: one responsibility only — fetch data, render template, done
- DB queries: always use parameterized queries (`?` placeholders) — never f-strings in SQL
- Error handling: use `abort()` for HTTP errors, not bare `return "error string"`

---

## Tech constraints

- **Flask only** — no FastAPI, no Django, no other web frameworks
- **SQLite only** — no PostgreSQL, no SQLAlchemy ORM, no external DB
- **Vanilla JS only** — no React, no jQuery, no npm packages
- **No new pip packages** — work within `requirements.txt` as-is unless explicitly told otherwise
- Python 3.10+ assumed — f-strings and `match` statements are fine

---

## Subagent Policy
- Always use a builtin explore subagent for codebase exploration 
  before implementing any new feature
- Always use a subagent to verify test results 
  after any implementation
- When asked to plan, delegate codebase research 
  to a subagent before presenting the plan
- always use a builtin plan subagent in plan mode

---

## Commands
```bash
# Setup
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt

# Run dev server (port 5001)
python app.py

# Run all tests
pytest

# Run a specific test file
pytest tests/test_foo.py

# Run a specific test by name
pytest -k "test_name"

# Run tests with output visible
pytest -s
```

---

## Implemented vs stub routes

| Route | Status |
|---|---|
| `GET /` | Implemented — renders `landing.html` |
| `GET /register` | Implemented — renders `register.html`; redirects to `/profile` if already logged in |
| `POST /register` | Implemented — creates user, redirects to login with flash |
| `GET /login` | Implemented — renders `login.html`; redirects to `/profile` if already logged in |
| `POST /login` | Implemented — verifies via `verify_user()`, sets `session` (`user_id`, `user_name`), redirects to `/profile`; 401 on bad credentials |
| `GET /logout` | Implemented — clears session, flashes, redirects to `/` |
| `GET /profile` | Implemented — renders `profile.html` with the session user's live DB data; optional `?start_date=&end_date=` (YYYY-MM-DD, inclusive) filters stats, transactions and categories (invalid values ignored; start > end shows an inline error and all-time data); redirects to `/login` if logged out, or clears the session and redirects if the user no longer exists |
| `GET /analytics` | Implemented — renders `analytics.html` (coming-soon page; "Notify me" form is client-side only); redirects to `/login` if logged out |
| `GET /expenses/add` | Implemented — renders `add_expense.html` (date defaults to today); redirects to `/login` if logged out, or clears the session and redirects if the user no longer exists |
| `POST /expenses/add` | Implemented — validates amount (finite, > 0, rounded to 2dp), category (in `CATEGORIES`), date (YYYY-MM-DD), description (optional, ≤ 200 chars); inserts via `insert_expense()` for the session user, flashes "Expense added.", redirects to `/profile`; validation errors re-render the form (200) with values kept |
| `GET /expenses/<id>/edit` | Implemented — renders `edit_expense.html` pre-filled with the session user's expense; 404 if it doesn't exist or belongs to another user; redirects to `/login` if logged out, or clears the session and redirects if the user no longer exists |
| `POST /expenses/<id>/edit` | Implemented — same access rules as GET (checked before validation) and same validation as add; updates via `update_expense()`, flashes "Expense updated.", redirects to `/profile`; validation errors re-render the form (200) with submitted values kept |
| `POST /expenses/<id>/delete` | Implemented — POST only (GET → 405); redirects to `/login` if logged out; 404 if the expense doesn't exist or belongs to another user; deletes via `delete_expense()` (imported as `db_delete_expense`), flashes "Expense deleted.", redirects to `/profile`. Triggered by a per-row Delete form on the profile page, guarded by a `data-confirm` dialog in `main.js` |

**Do not implement a stub route unless the active task explicitly targets that step.**

---

## Warnings and things to avoid

- **Never use raw string returns for stub routes** once a step is implemented — always render a template
- **Never hardcode URLs** in templates — always use `url_for()`
- **Never put DB logic in route functions** — it belongs in `database/db.py`
- **Never install new packages** mid-feature without flagging it — keep `requirements.txt` in sync
- **Never use JS frameworks** — the frontend is intentionally vanilla
- **`database/db.py` helpers so far:** `get_db()`, `init_db()`, `seed_db()`, `get_user_by_email()`, `create_user()`, `verify_user()`, `insert_expense()`, `update_expense()`, `delete_expense()`
- **`database/queries.py` helpers so far:** `get_user_by_id()`, `get_expense_by_id()`, `get_recent_transactions()`, `get_summary_stats()`, `get_category_breakdown()` — do not assume others exist until the step that implements them
- **Auth state lives in `session`** — `session["user_id"]` and `session["user_name"]` only; check `session.get("user_id")` for logged-in status
- **FK enforcement is manual** — SQLite foreign keys are off by default; `get_db()` must run `PRAGMA foreign_keys = ON` on every connection
- The app runs on **port 5001**, not the Flask default 5000 — don't change this