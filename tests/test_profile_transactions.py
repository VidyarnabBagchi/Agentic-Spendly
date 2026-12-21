"""Tests for the profile page's recent-transactions table (Step 5)."""
import re

import database.db as db
from database.queries import get_recent_transactions

TXN_DATE_RE = re.compile(r'<td class="txn-date">\s*(.*?)\s*</td>')


# ------------------------------------------------------------------ #
# Unit: get_recent_transactions()                                     #
# ------------------------------------------------------------------ #

def test_returns_newest_first(demo_user, add_expense):
    add_expense(demo_user, 10.00, "Food", "2026-01-05", "Middle")
    add_expense(demo_user, 20.00, "Bills", "2026-01-20", "Newest")
    add_expense(demo_user, 30.00, "Other", "2026-01-01", "Oldest")

    txns = get_recent_transactions(demo_user)

    assert [t["description"] for t in txns] == ["Newest", "Middle", "Oldest"]
    assert [t["date"] for t in txns] == [
        "2026-01-20", "2026-01-05", "2026-01-01",
    ]


def test_same_date_tie_broken_by_higher_id_first(demo_user, add_expense):
    first_id = add_expense(demo_user, 5.00, "Food", "2026-02-10", "First")
    second_id = add_expense(demo_user, 6.00, "Food", "2026-02-10", "Second")
    assert second_id > first_id

    txns = get_recent_transactions(demo_user)

    assert [t["description"] for t in txns] == ["Second", "First"]


def test_limit_is_respected(demo_user, add_expense):
    for day in range(1, 16):
        add_expense(demo_user, float(day), "Food", f"2026-03-{day:02d}")

    assert len(get_recent_transactions(demo_user)) == 10  # default limit
    limited = get_recent_transactions(demo_user, limit=3)
    assert [t["date"] for t in limited] == [
        "2026-03-15", "2026-03-14", "2026-03-13",
    ]


def test_other_users_rows_excluded(demo_user, add_expense):
    other_id = db.create_user("Other User", "other@spendly.com", "password123")
    add_expense(demo_user, 10.00, "Food", "2026-04-01", "Mine")
    add_expense(other_id, 99.00, "Bills", "2026-04-02", "Theirs")

    txns = get_recent_transactions(demo_user)

    assert [t["description"] for t in txns] == ["Mine"]
    assert [t["description"] for t in get_recent_transactions(other_id)] == [
        "Theirs",
    ]


def test_empty_user_returns_empty_list(demo_user):
    assert get_recent_transactions(demo_user) == []


def test_amount_rounded_to_two_decimals(demo_user, add_expense):
    add_expense(demo_user, 12.3456, "Shopping", "2026-05-01", "Odd amount")

    (txn,) = get_recent_transactions(demo_user)

    assert isinstance(txn["amount"], float)
    assert txn["amount"] == 12.35


def test_none_description_preserved(demo_user, add_expense):
    expense_id = add_expense(demo_user, 9.99, "Other", "2026-06-01")

    (txn,) = get_recent_transactions(demo_user)

    assert txn == {
        "id": expense_id,
        "date": "2026-06-01",
        "description": None,
        "category": "Other",
        "amount": 9.99,
    }


# ------------------------------------------------------------------ #
# Route: GET /profile transactions table                              #
# ------------------------------------------------------------------ #

def test_seed_user_shows_eight_rows(seed_client):
    html = seed_client.get("/profile").get_data(as_text=True)

    assert html.count('class="txn-row"') == 8


def test_table_dates_non_increasing(seed_client):
    html = seed_client.get("/profile").get_data(as_text=True)

    dates = TXN_DATE_RE.findall(html)
    assert len(dates) == 8
    assert dates == sorted(dates, reverse=True)


def test_none_description_renders_dash(seed_client):
    html = seed_client.get("/profile").get_data(as_text=True)

    assert "<td>—</td>" in html


def test_category_badge_class(seed_client):
    html = seed_client.get("/profile").get_data(as_text=True)

    assert 'class="cat-badge cat-food"' in html


def test_route_orders_added_expenses_newest_first(logged_in, demo_user,
                                                  add_expense):
    add_expense(demo_user, 1.00, "Food", "2026-07-01", "Old lunch")
    add_expense(demo_user, 2.00, "Transport", "2026-07-15", "New taxi")

    html = logged_in.get("/profile").get_data(as_text=True)

    assert TXN_DATE_RE.findall(html) == ["2026-07-15", "2026-07-01"]
    assert html.index("New taxi") < html.index("Old lunch")


def test_empty_user_shows_empty_state(logged_in):
    resp = logged_in.get("/profile")
    html = resp.get_data(as_text=True)

    assert resp.status_code == 200
    assert "No transactions yet." in html
    assert 'class="txn-row"' not in html
