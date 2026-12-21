"""Read-only query helpers for the profile and expense pages.

Pure data access: no Flask imports. Every helper opens its own connection
via get_db() and closes it before returning.
"""
from datetime import datetime

from database.db import get_db

# Fixed, fully parameterised optional date range. Bind with
# _date_range_params(); a None bound leaves that side open.
_DATE_RANGE_CLAUSE = " AND (? IS NULL OR date >= ?) AND (? IS NULL OR date <= ?)"


def _date_range_params(start_date, end_date):
    """Bind values for _DATE_RANGE_CLAUSE (inclusive bounds; None = open)."""
    return (start_date, start_date, end_date, end_date)


def get_user_by_id(user_id):
    """Return {id, name, email, member_since} for user_id, or None."""
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT id, name, email, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    member_since = datetime.strptime(
        row["created_at"][:10], "%Y-%m-%d"
    ).strftime("%B %Y")
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "member_since": member_since,
    }


def get_expense_by_id(expense_id, user_id):
    """Return {id, amount, category, date, description}, or None.

    None covers both "no such expense" and "belongs to another user", so
    callers cannot tell them apart.
    """
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT id, amount, category, date, description FROM expenses "
            "WHERE id = ? AND user_id = ?",
            (expense_id, user_id),
        ).fetchone()
    except OverflowError:
        # The id exceeds SQLite's 64-bit integers, so no row can have it.
        return None
    finally:
        conn.close()
    return dict(row) if row is not None else None


# ==== BEGIN SECTION: TRANSACTIONS (subagent 1) ====
def get_recent_transactions(user_id, limit=10, start_date=None, end_date=None):
    """Return up to `limit` of the user's expenses, newest first.

    Optional inclusive start_date/end_date (validated YYYY-MM-DD or None)
    limit rows to that range.

    Each item is {id, date, description, category, amount}; same-date rows
    are ordered by insertion (higher id first). Returns [] if there are none.
    """
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT id, date, description, category, amount FROM expenses "
            "WHERE user_id = ?" + _DATE_RANGE_CLAUSE +
            " ORDER BY date DESC, id DESC LIMIT ?",
            (user_id, *_date_range_params(start_date, end_date), limit),
        ).fetchall()
    finally:
        conn.close()
    return [
        {
            "id": row["id"],
            "date": row["date"],
            "description": row["description"],
            "category": row["category"],
            "amount": round(row["amount"], 2),
        }
        for row in rows
    ]
# ==== END SECTION: TRANSACTIONS ====


# ==== BEGIN SECTION: STATS (subagent 2) ====
def get_summary_stats(user_id, start_date=None, end_date=None):
    """Return total spent, transaction count and top category.

    Optional inclusive start_date/end_date (validated YYYY-MM-DD or None)
    limit rows to that range.

    Returns {"total_spent": float (2dp), "transaction_count": int,
    "top_category": str}. A user with no expenses gets zeros and "—".
    Top-category ties break alphabetically (SUM DESC, category ASC),
    matching get_category_breakdown()'s ordering.
    """
    params = (user_id, *_date_range_params(start_date, end_date))
    conn = get_db()
    try:
        totals = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS n "
            "FROM expenses WHERE user_id = ?" + _DATE_RANGE_CLAUSE,
            params,
        ).fetchone()
        top = conn.execute(
            "SELECT category FROM expenses WHERE user_id = ?" +
            _DATE_RANGE_CLAUSE +
            " GROUP BY category "
            "ORDER BY SUM(amount) DESC, category ASC LIMIT 1",
            params,
        ).fetchone()
    finally:
        conn.close()
    return {
        "total_spent": round(float(totals["total"]), 2),
        "transaction_count": int(totals["n"]),
        "top_category": top["category"] if top is not None else "—",
    }
# ==== END SECTION: STATS ====


# ==== BEGIN SECTION: CATEGORIES (subagent 3) ====
def get_category_breakdown(user_id, start_date=None, end_date=None):
    """Return per-category totals, largest first.

    Optional inclusive start_date/end_date (validated YYYY-MM-DD or None)
    limit rows to that range.

    Each item is {name, slug, amount, pct}. Rows are ordered by amount DESC,
    then category name ASC (same tie-break as the top-category stat). pct is
    an int share of the grand total; the largest row absorbs any rounding
    remainder so the pcts always sum to exactly 100. A user with no
    expenses gets [].
    """
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT category, SUM(amount) AS total FROM expenses "
            "WHERE user_id = ?" + _DATE_RANGE_CLAUSE +
            " GROUP BY category "
            "ORDER BY total DESC, category ASC",
            (user_id, *_date_range_params(start_date, end_date)),
        ).fetchall()
    finally:
        conn.close()

    categories = [
        {
            "name": row["category"],
            "slug": row["category"].lower(),
            "amount": round(row["total"], 2),
            "pct": 0,
        }
        for row in rows
    ]
    grand_total = sum(c["amount"] for c in categories)
    if not categories or grand_total <= 0:
        return categories

    for c in categories:
        c["pct"] = round(100 * c["amount"] / grand_total)
    categories[0]["pct"] += 100 - sum(c["pct"] for c in categories)
    return categories
# ==== END SECTION: CATEGORIES ====
