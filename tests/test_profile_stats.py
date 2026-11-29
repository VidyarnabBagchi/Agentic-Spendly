"""Tests for the profile summary stats (Step 5, subagent 2).

Covers database.queries.get_summary_stats() directly and the three stat
cards rendered on GET /profile.
"""
import re

import database.db as db
from database.queries import get_summary_stats

EMPTY_STATS = {"total_spent": 0.0, "transaction_count": 0, "top_category": "—"}


# ------------------------------------------------------------------ #
# Unit: get_summary_stats()                                           #
# ------------------------------------------------------------------ #

def test_stats_total_count_and_top_category(demo_user, add_expense):
    add_expense(demo_user, 50.00, "Food", "2026-11-01", "Groceries")
    add_expense(demo_user, 25.50, "Food", "2026-11-02", "Lunch")
    add_expense(demo_user, 60.00, "Bills", "2026-11-03", "Internet")
    add_expense(demo_user, 10.00, "Transport", "2026-11-04")

    stats = get_summary_stats(demo_user)

    assert stats == {
        "total_spent": 145.50,
        "transaction_count": 4,
        "top_category": "Food",  # 75.50 beats Bills at 60.00
    }


def test_stats_rounds_float_noise(demo_user, add_expense):
    add_expense(demo_user, 0.1, "Food", "2026-11-01")
    add_expense(demo_user, 0.2, "Food", "2026-11-02")

    stats = get_summary_stats(demo_user)

    assert stats["total_spent"] == 0.3
    assert isinstance(stats["total_spent"], float)


def test_stats_top_category_tie_breaks_alphabetically(demo_user, add_expense):
    add_expense(demo_user, 40.00, "Shopping", "2026-11-01")
    add_expense(demo_user, 40.00, "Health", "2026-11-02")
    add_expense(demo_user, 40.00, "Food", "2026-11-03")
    add_expense(demo_user, 5.00, "Bills", "2026-11-04")

    assert get_summary_stats(demo_user)["top_category"] == "Food"


def test_stats_exclude_other_users_expenses(demo_user, add_expense):
    other_id = db.create_user("Other User", "other@spendly.com", "password123")
    add_expense(demo_user, 20.00, "Food", "2026-11-01")
    add_expense(other_id, 500.00, "Shopping", "2026-11-01")
    add_expense(other_id, 300.00, "Bills", "2026-11-02")

    assert get_summary_stats(demo_user) == {
        "total_spent": 20.00,
        "transaction_count": 1,
        "top_category": "Food",
    }
    assert get_summary_stats(other_id) == {
        "total_spent": 800.00,
        "transaction_count": 2,
        "top_category": "Shopping",
    }


def test_stats_empty_user_returns_zero_dict(demo_user):
    stats = get_summary_stats(demo_user)

    assert stats == EMPTY_STATS
    assert isinstance(stats["total_spent"], float)
    assert isinstance(stats["transaction_count"], int)


def test_stats_unknown_user_returns_zero_dict(app):
    assert get_summary_stats(99999) == EMPTY_STATS


def test_stats_seeded_user(seeded):
    assert get_summary_stats(seeded) == {
        "total_spent": 334.13,
        "transaction_count": 8,
        "top_category": "Bills",
    }


# ------------------------------------------------------------------ #
# Route: GET /profile stat cards                                       #
# ------------------------------------------------------------------ #

def _stat_values(html):
    """Return the stripped text of every stat-value span on the page."""
    return [
        v.strip()
        for v in re.findall(r'class="stat-value">(.*?)<', html, re.DOTALL)
    ]


def test_profile_shows_seeded_stats(seed_client):
    resp = seed_client.get("/profile")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert "₹334.13" in html
    assert re.search(r'class="stat-value">\s*8\s*<', html)
    assert "Bills" in html
    assert _stat_values(html) == ["₹334.13", "8", "Bills"]


def test_profile_shows_zero_stats_for_user_without_expenses(logged_in):
    resp = logged_in.get("/profile")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert "₹0.00" in html
    assert re.search(r'class="stat-value">\s*—\s*<', html)
    assert _stat_values(html) == ["₹0.00", "0", "—"]
