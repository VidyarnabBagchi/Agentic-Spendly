import math
import os
import sqlite3
from datetime import date, datetime, timedelta

from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from database.db import (
    CATEGORIES,
    create_user,
    delete_expense as db_delete_expense,
    get_user_by_email,
    init_db,
    insert_expense,
    seed_db,
    update_expense,
    verify_user,
)
from database.queries import (
    get_category_breakdown,
    get_expense_by_id,
    get_recent_transactions,
    get_summary_stats,
    get_user_by_id,
)

app = Flask(__name__)
# Dev fallback only — set SECRET_KEY in the environment for real deployments.
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-key-change-me")
# Explicit SameSite=Lax: cross-site POSTs (e.g. a forged add-expense form)
# won't carry the session cookie. Partial CSRF defence until tokens exist.
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

with app.app_context():
    init_db()
    seed_db()


DUPLICATE_EMAIL_MSG = "An account with that email already exists."
INVALID_LOGIN_MSG = "Invalid email or password."
FILTER_ORDER_ERROR = "Start date must be on or before end date."
AMOUNT_MAX = 10_000_000
EXPENSE_AMOUNT_ERROR = (
    f"Please enter an amount greater than 0 and at most ₹{AMOUNT_MAX:,}."
)
EXPENSE_CATEGORY_ERROR = "Please choose a valid category."
EXPENSE_DATE_ERROR = "Please enter a valid date (YYYY-MM-DD)."
DESCRIPTION_MAX = 200
EXPENSE_DESC_ERROR = (
    f"Description must be {DESCRIPTION_MAX} characters or fewer."
)


# ------------------------------------------------------------------ #
# Helpers                                                             #
# ------------------------------------------------------------------ #

def _validate_registration(name, email, password):
    """Return the first validation error message, or None if valid.

    Expects name/email already stripped and email lowercased.
    """
    if not name or not email or not password.strip():
        return "All fields are required."
    _, at, domain = email.partition("@")
    if not at or "." not in domain:
        return "Please enter a valid email address."
    if len(password) < 8:
        return "Password must be at least 8 characters."
    if get_user_by_email(email) is not None:
        return DUPLICATE_EMAIL_MSG
    return None


def _render_register_error(error, name, email):
    """Re-render the register form with an error (password never echoed)."""
    return render_template(
        "register.html", error=error, name=name, email=email
    ), 400


def _render_login_error(email):
    """Re-render the login form with a generic error (password never echoed)."""
    return render_template(
        "login.html", error=INVALID_LOGIN_MSG, email=email
    ), 401


def _start_session(user):
    """Start a fresh session for user, storing only id and name."""
    session.clear()  # drop any pre-login session data (anti-fixation)
    session["user_id"] = user["id"]
    session["user_name"] = user["name"]


def _logged_in_user():
    """Return the session user's row, or None if logged out.

    If the session points at a user that no longer exists (account removed
    mid-session), the session is cleared so the caller can redirect.
    """
    user_id = session.get("user_id")
    if not user_id:
        return None
    user = get_user_by_id(user_id)
    if user is None:
        session.clear()
    return user


def _initials(name):
    """Return up to two uppercase initials from name."""
    return "".join(word[0] for word in name.split()[:2]).upper()


def _parse_date_arg(value):
    """Return value as a normalised YYYY-MM-DD string, or None if invalid.

    Normalising (e.g. 2026-1-5 -> 2026-01-05) keeps SQLite's text
    comparison of dates correct.
    """
    try:
        return datetime.strptime(value, "%Y-%m-%d").date().isoformat()
    except (ValueError, TypeError):
        return None


def _date_presets(today):
    """Return quick-range presets as [{label, start, end}] relative to today."""
    return [
        {
            "label": "This month",
            "start": today.replace(day=1).isoformat(),
            "end": today.isoformat(),
        },
        {
            "label": "Last 30 days",
            "start": (today - timedelta(days=29)).isoformat(),
            "end": today.isoformat(),
        },
        {"label": "All time", "start": None, "end": None},
    ]


def _resolve_date_filter(args):
    """Parse start_date/end_date from query args.

    Returns (start, end, form_start, form_end, error). start/end are the
    range to apply (both None when start > end); form_start/form_end are
    the parsed values to pre-fill the inputs with.
    """
    form_start = _parse_date_arg(args.get("start_date"))
    form_end = _parse_date_arg(args.get("end_date"))
    if form_start and form_end and form_start > form_end:
        return None, None, form_start, form_end, FILTER_ORDER_ERROR
    return form_start, form_end, form_start, form_end, None


def _parse_amount(raw):
    """Return raw as a float rounded to 2dp, or None if invalid.

    Rejects missing, non-numeric, non-finite (nan/inf) and non-positive
    values, and values above AMOUNT_MAX. The > 0 check runs after
    rounding so 0.001 is rejected.
    """
    try:
        value = float(raw)
    except (ValueError, TypeError):
        return None
    if not math.isfinite(value):
        return None
    value = round(value, 2)
    return value if 0 < value <= AMOUNT_MAX else None


def _validate_expense(form):
    """Validate the add/edit expense form.

    Returns (clean, error): clean is a dict of normalised values when
    valid (error None), otherwise clean is None and error is the first
    problem found, in field order.
    """
    amount = _parse_amount(form.get("amount", "").strip())
    if amount is None:
        return None, EXPENSE_AMOUNT_ERROR

    category = form.get("category", "")
    if category not in CATEGORIES:
        return None, EXPENSE_CATEGORY_ERROR

    expense_date = _parse_date_arg(form.get("date", "").strip())
    if expense_date is None:
        return None, EXPENSE_DATE_ERROR

    description = form.get("description", "").strip() or None
    if description and len(description) > DESCRIPTION_MAX:
        return None, EXPENSE_DESC_ERROR

    return {
        "amount": amount,
        "category": category,
        "date": expense_date,
        "description": description,
    }, None


def _render_expense_form(template, values, error=None, **context):
    """Render an expense form with sticky values and optional error."""
    return render_template(
        template,
        categories=CATEGORIES,
        description_max=DESCRIPTION_MAX,
        values=values,
        error=error,
        **context,
    )


# ==== BEGIN SECTION: TRANSACTIONS (subagent 1) ====
def _profile_transactions(user_id, start_date=None, end_date=None):
    """Recent transactions for the profile table."""
    return get_recent_transactions(
        user_id, start_date=start_date, end_date=end_date
    )
# ==== END SECTION: TRANSACTIONS ====


# ==== BEGIN SECTION: STATS (subagent 2) ====
def _profile_stats(user_id, start_date=None, end_date=None):
    """Summary stats for the profile stat cards."""
    return get_summary_stats(
        user_id, start_date=start_date, end_date=end_date
    )
# ==== END SECTION: STATS ====


# ==== BEGIN SECTION: CATEGORIES (subagent 3) ====
def _profile_categories(user_id, start_date=None, end_date=None):
    """Per-category totals for the profile breakdown."""
    return get_category_breakdown(
        user_id, start_date=start_date, end_date=end_date
    )
# ==== END SECTION: CATEGORIES ====


# ------------------------------------------------------------------ #
# Routes                                                            #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id"):
        return redirect(url_for("profile"))

    if request.method == "GET":
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    # User-input errors re-render the form (400) instead of abort(),
    # so the user gets their entered values back.
    error = _validate_registration(name, email, password)
    if error:
        return _render_register_error(error, name, email)

    try:
        create_user(name, email, password)
    except sqlite3.IntegrityError:
        return _render_register_error(DUPLICATE_EMAIL_MSG, name, email)

    flash("Account created. Please sign in.", "success")
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("profile"))

    if request.method == "GET":
        return render_template("login.html")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    # Bad credentials re-render the form (401) instead of abort(), so the
    # user keeps their email. Unknown email and wrong password share one
    # message so the form never reveals which emails are registered.
    user = verify_user(email, password)
    if user is None:
        return _render_login_error(email)

    _start_session(user)
    return redirect(url_for("profile"))


@app.route("/logout")
def logout():
    session.clear()
    # Flash after clear(): flashed messages are stored in the session.
    flash("You have been signed out.", "success")
    return redirect(url_for("landing"))


@app.route("/profile")
def profile():
    user = _logged_in_user()
    if user is None:
        return redirect(url_for("login"))

    user_id = user["id"]
    user["initials"] = _initials(user["name"])
    # Bad filter input is a user error: re-render (200) rather than abort().
    start_date, end_date, form_start, form_end, filter_error = (
        _resolve_date_filter(request.args)
    )
    return render_template(
        "profile.html",
        user=user,
        stats=_profile_stats(user_id, start_date, end_date),
        transactions=_profile_transactions(user_id, start_date, end_date),
        categories=_profile_categories(user_id, start_date, end_date),
        start_date=start_date,
        end_date=end_date,
        form_start=form_start,
        form_end=form_end,
        filter_error=filter_error,
        presets=_date_presets(date.today()),
    )


@app.route("/analytics")
def analytics():
    if not session.get("user_id"):
        return redirect(url_for("login"))
    return render_template("analytics.html")


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


@app.route("/expenses/add", methods=["GET", "POST"])
def add_expense():
    user = _logged_in_user()
    if user is None:
        return redirect(url_for("login"))

    if request.method == "GET":
        return _render_expense_form(
            "add_expense.html", {"date": date.today().isoformat()}
        )

    # Bad input re-renders the form (200, per spec) instead of abort(),
    # so the user keeps what they typed.
    clean, error = _validate_expense(request.form)
    if error:
        # Plain dict of the raw submitted strings, for sticky fields.
        return _render_expense_form(
            "add_expense.html", request.form.to_dict(), error
        )

    insert_expense(
        user["id"],
        clean["amount"],
        clean["category"],
        clean["date"],
        clean["description"],
    )
    flash("Expense added.", "success")
    return redirect(url_for("profile"))


@app.route("/expenses/<int:id>/edit", methods=["GET", "POST"])
def edit_expense(id):
    user = _logged_in_user()
    if user is None:
        return redirect(url_for("login"))

    # 404 (not 403) for other users' expenses: never reveal that an id exists.
    expense = get_expense_by_id(id, user["id"])
    if expense is None:
        abort(404)

    if request.method == "GET":
        values = {**expense, "amount": f"{expense['amount']:.2f}"}
        return _render_expense_form(
            "edit_expense.html", values, expense_id=id
        )

    clean, error = _validate_expense(request.form)
    if error:
        return _render_expense_form(
            "edit_expense.html", request.form.to_dict(), error, expense_id=id
        )

    updated = update_expense(
        id,
        user["id"],
        clean["amount"],
        clean["category"],
        clean["date"],
        clean["description"],
    )
    if not updated:  # removed between the lookup and the update
        abort(404)
    flash("Expense updated.", "success")
    return redirect(url_for("profile"))


# POST only: a GET must never delete (prefetchers, crawlers, <img> tags).
@app.route("/expenses/<int:id>/delete", methods=["POST"])
def delete_expense(id):
    user = _logged_in_user()
    if user is None:
        return redirect(url_for("login"))

    # 404 (not 403) for other users' expenses: never reveal that an id exists.
    if get_expense_by_id(id, user["id"]) is None:
        abort(404)

    if not db_delete_expense(id, user["id"]):  # removed in the meantime
        abort(404)
    flash("Expense deleted.", "success")
    return redirect(url_for("profile"))


if __name__ == "__main__":
    app.run(debug=True, port=5001)
