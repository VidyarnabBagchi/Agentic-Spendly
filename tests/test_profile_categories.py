"""Tests for the profile page category breakdown (Step 5, categories)."""
import database.db as db
from database.queries import get_category_breakdown


# ------------------------------------------------------------------ #
# Unit: get_category_breakdown()                                      #
# ------------------------------------------------------------------ #

def test_empty_user_returns_empty_list(demo_user):
    assert get_category_breakdown(demo_user) == []


def test_ordered_by_amount_desc(demo_user, add_expense):
    add_expense(demo_user, 10.00, "Food", "2026-11-01")
    add_expense(demo_user, 50.00, "Bills", "2026-11-02")
    add_expense(demo_user, 25.00, "Transport", "2026-11-03")

    result = get_category_breakdown(demo_user)

    assert [c["name"] for c in result] == ["Bills", "Transport", "Food"]
    assert [c["amount"] for c in result] == [50.00, 25.00, 10.00]


def test_tie_ordered_alphabetically(demo_user, add_expense):
    add_expense(demo_user, 20.00, "Shopping", "2026-11-01")
    add_expense(demo_user, 20.00, "Food", "2026-11-02")
    add_expense(demo_user, 20.00, "Health", "2026-11-03")
    add_expense(demo_user, 5.00, "Bills", "2026-11-04")

    result = get_category_breakdown(demo_user)

    assert [c["name"] for c in result] == ["Food", "Health", "Shopping", "Bills"]


def test_slugs_are_lowercase(demo_user, add_expense):
    add_expense(demo_user, 10.00, "Entertainment", "2026-11-01")
    add_expense(demo_user, 5.00, "Food", "2026-11-02")

    result = get_category_breakdown(demo_user)

    assert [(c["name"], c["slug"]) for c in result] == [
        ("Entertainment", "entertainment"),
        ("Food", "food"),
    ]


def test_same_category_summed_and_rounded(demo_user, add_expense):
    add_expense(demo_user, 10.10, "Food", "2026-11-01")
    add_expense(demo_user, 20.20, "Food", "2026-11-02")
    add_expense(demo_user, 5.333, "Food", "2026-11-03")
    add_expense(demo_user, 1.00, "Other", "2026-11-04")

    result = get_category_breakdown(demo_user)

    assert len(result) == 2
    food = result[0]
    assert food["name"] == "Food"
    assert isinstance(food["amount"], float)
    # 10.10 + 20.20 + 5.333 = 35.633 (with float noise) -> 35.63
    assert food["amount"] == 35.63
    assert result[1]["amount"] == 1.00


def test_pcts_are_ints_summing_to_100(demo_user, add_expense):
    add_expense(demo_user, 70.00, "Bills", "2026-11-01")
    add_expense(demo_user, 20.00, "Food", "2026-11-02")
    add_expense(demo_user, 10.00, "Other", "2026-11-03")

    result = get_category_breakdown(demo_user)

    assert all(isinstance(c["pct"], int) for c in result)
    assert [c["pct"] for c in result] == [70, 20, 10]
    assert sum(c["pct"] for c in result) == 100


def test_pct_remainder_absorbed_by_first_row(demo_user, add_expense):
    # Three equal thirds round to 33/33/33 = 99; first row takes the +1.
    add_expense(demo_user, 10.00, "Food", "2026-11-01")
    add_expense(demo_user, 10.00, "Bills", "2026-11-02")
    add_expense(demo_user, 10.00, "Health", "2026-11-03")

    result = get_category_breakdown(demo_user)

    assert [c["name"] for c in result] == ["Bills", "Food", "Health"]
    assert [c["pct"] for c in result] == [34, 33, 33]
    assert all(isinstance(c["pct"], int) for c in result)


def test_zero_grand_total_does_not_divide_by_zero(demo_user, add_expense):
    add_expense(demo_user, 0.00, "Food", "2026-11-01")
    add_expense(demo_user, 0.00, "Bills", "2026-11-02")

    result = get_category_breakdown(demo_user)

    assert [c["name"] for c in result] == ["Bills", "Food"]
    assert [c["pct"] for c in result] == [0, 0]


def test_other_users_rows_excluded(demo_user, add_expense):
    other_id = db.create_user("Other User", "other@spendly.com", "secret123")
    add_expense(demo_user, 15.00, "Food", "2026-11-01")
    add_expense(other_id, 999.00, "Bills", "2026-11-02")
    add_expense(other_id, 40.00, "Food", "2026-11-03")

    result = get_category_breakdown(demo_user)

    assert result == [
        {"name": "Food", "slug": "food", "amount": 15.00, "pct": 100}
    ]


def test_seeded_user_breakdown(seeded):
    result = get_category_breakdown(seeded)

    assert len(result) == 7
    assert [c["name"] for c in result] == [
        "Bills", "Shopping", "Food", "Health",
        "Entertainment", "Transport", "Other",
    ]
    assert [c["amount"] for c in result] == [
        120.00, 75.25, 67.90, 30.00, 18.99, 12.00, 9.99,
    ]
    assert result[0]["slug"] == "bills"
    assert sum(c["pct"] for c in result) == 100


# ------------------------------------------------------------------ #
# Route: GET /profile                                                 #
# ------------------------------------------------------------------ #

def test_profile_renders_seven_category_rows(seed_client):
    resp = seed_client.get("/profile")
    html = resp.get_data(as_text=True)

    assert resp.status_code == 200
    assert html.count('class="cat-row"') == 7
    assert 'class="cat-bar cat-bills"' in html
    assert "No spending to break down yet." not in html


def test_profile_empty_breakdown_message(logged_in):
    resp = logged_in.get("/profile")
    html = resp.get_data(as_text=True)

    assert resp.status_code == 200
    assert "No spending to break down yet." in html
    assert 'class="cat-row"' not in html
