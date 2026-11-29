"""Unit and integration tests for database/queries.py (Step 5)."""
import database.db as db
from database.queries import get_user_by_id


def test_get_user_by_id_returns_profile_fields(app):
    user_id = db.create_user("Unit User", "unit@example.com", "password123")

    user = get_user_by_id(user_id)

    assert user["id"] == user_id
    assert user["name"] == "Unit User"
    assert user["email"] == "unit@example.com"
    assert "password_hash" not in user
    # member_since is "Month YYYY", e.g. "November 2026"
    month, year = user["member_since"].split()
    assert len(year) == 4 and year.isdigit()
    assert month.isalpha()


def test_get_user_by_id_missing_returns_none(app):
    assert get_user_by_id(9999) is None


def test_seed_profile_end_to_end(seed_client, seeded):
    """All four profile sections render the seed user's live data together."""
    import re

    from database.queries import get_category_breakdown

    html = seed_client.get("/profile").data.decode()

    # user card
    assert "Demo User" in html
    assert "demo@spendly.com" in html
    # summary stats
    assert "₹334.13" in html
    assert re.search(r'class="stat-value">\s*8\s*<', html)
    assert re.search(r'class="stat-value">\s*Bills\s*<', html)
    # transactions: 8 rows, newest first
    dates = re.findall(r'<td class="txn-date">([\d-]+)</td>', html)
    assert len(dates) == 8
    assert dates == sorted(dates, reverse=True)
    # category breakdown: 7 rows, bars sized against the stats total
    assert html.count('class="cat-row"') == 7
    assert '<progress class="cat-bar cat-bills" value="120.0" max="334.13"' in html
    assert sum(c["pct"] for c in get_category_breakdown(seeded)) == 100
    # currency
    assert "₹" in html
    assert "£" not in html and "$" not in html
