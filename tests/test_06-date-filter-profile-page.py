"""Tests for Step 6: date-range filter on GET /profile.

Written from .claude/specs/06-date-filter-profile-page.md.
`app` is never imported at module level (see conftest.py).
"""
import html
import re
from datetime import date, timedelta

import pytest

import database.db as db

ERROR_TEXT = "Start date must be on or before end date."


# ------------------------------------------------------------------ #
# Helpers                                                              #
# ------------------------------------------------------------------ #

def _page(client, **params):
    resp = client.get("/profile", query_string=params)
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}"
    return resp.get_data(as_text=True)


def _anchor(page, label):
    """Return the opening-tag + text of the <a> whose text is `label`."""
    m = re.search(
        r"<a\b([^>]*)>\s*" + re.escape(label) + r"\s*</a>", page, re.S
    )
    assert m, f"Expected a link labelled {label!r}"
    return m.group(1)


def _href(attrs):
    m = re.search(r'href="([^"]*)"', attrs)
    assert m, "Expected link to have an href"
    return html.unescape(m.group(1))


def _input_tag(page, name):
    m = re.search(r"<input\b[^>]*name=\"%s\"[^>]*>" % name, page, re.S)
    assert m, f"Expected an <input name={name!r}>"
    return m.group(0)


def _expense_rows(user_id=None):
    conn = db.get_db()
    try:
        return conn.execute(
            "SELECT id, user_id, amount, category, date, description "
            "FROM expenses ORDER BY id"
        ).fetchall()
    finally:
        conn.close()


@pytest.fixture
def nov_data(demo_user, add_expense):
    """Expenses around November 2026 with unique descriptions."""
    add_expense(demo_user, 10.0, "Food", "2026-10-31", "DESC-OCT31")
    add_expense(demo_user, 20.0, "Food", "2026-11-01", "DESC-NOV01")
    add_expense(demo_user, 30.0, "Transport", "2026-11-15", "DESC-NOV15")
    add_expense(demo_user, 40.0, "Bills", "2026-11-30", "DESC-NOV30")
    add_expense(demo_user, 50.0, "Bills", "2026-12-01", "DESC-DEC01")
    return demo_user


ALL_DESCS = ["DESC-OCT31", "DESC-NOV01", "DESC-NOV15", "DESC-NOV30", "DESC-DEC01"]


def _assert_only(page, expected):
    for d in ALL_DESCS:
        if d in expected:
            assert d in page, f"Expected {d} in page"
        else:
            assert d not in page, f"Did not expect {d} in page"


# ------------------------------------------------------------------ #
# Auth guard                                                           #
# ------------------------------------------------------------------ #

class TestAuthGuard:
    def test_filtered_profile_logged_out_redirects_to_login(self, client):
        resp = client.get("/profile?start_date=2026-11-01")
        assert resp.status_code == 302
        assert "/login" in resp.headers["Location"]

    def test_filtered_profile_logged_out_with_both_params_redirects(self, client):
        resp = client.get("/profile?start_date=2026-11-01&end_date=2026-11-30")
        assert resp.status_code == 302
        assert "/login" in resp.headers["Location"]


# ------------------------------------------------------------------ #
# Unfiltered behaviour                                                 #
# ------------------------------------------------------------------ #

class TestNoFilter:
    def test_no_params_shows_all_data_and_all_time_label(self, logged_in, nov_data):
        page = _page(logged_in)
        _assert_only(page, ALL_DESCS)
        assert "Showing all time" in page

    def test_empty_params_treated_as_open_range(self, logged_in, nov_data):
        page = _page(logged_in, start_date="", end_date="")
        _assert_only(page, ALL_DESCS)
        assert "Showing all time" in page

    def test_no_expenses_no_filter_keeps_all_time_empty_message(self, logged_in):
        page = _page(logged_in)
        assert "in this date range" not in page


# ------------------------------------------------------------------ #
# Range filtering                                                      #
# ------------------------------------------------------------------ #

class TestRangeFilter:
    def test_both_bounds_filter_inclusive(self, logged_in, nov_data):
        page = _page(logged_in, start_date="2026-11-01", end_date="2026-11-30")
        _assert_only(page, ["DESC-NOV01", "DESC-NOV15", "DESC-NOV30"])

    def test_start_date_bound_is_inclusive(self, logged_in, nov_data):
        page = _page(logged_in, start_date="2026-11-15", end_date="2026-11-15")
        _assert_only(page, ["DESC-NOV15"])

    def test_only_start_date_filters_lower_side_only(self, logged_in, nov_data):
        page = _page(logged_in, start_date="2026-11-15")
        _assert_only(page, ["DESC-NOV15", "DESC-NOV30", "DESC-DEC01"])

    def test_only_end_date_filters_upper_side_only(self, logged_in, nov_data):
        page = _page(logged_in, end_date="2026-11-15")
        _assert_only(page, ["DESC-OCT31", "DESC-NOV01", "DESC-NOV15"])

    def test_end_date_exact_match_included_and_next_day_excluded(
        self, logged_in, nov_data
    ):
        page = _page(logged_in, start_date="2026-11-01", end_date="2026-11-30")
        assert "DESC-NOV30" in page
        assert "DESC-DEC01" not in page

    def test_stats_reflect_filtered_range(self, logged_in, nov_data):
        # 20 + 30 + 40 = 90 in November; all-time would be 150.
        page = _page(logged_in, start_date="2026-11-01", end_date="2026-11-30")
        assert "₹90.00" in page, "Expected filtered total of ₹90.00"
        assert "₹150.00" not in page, "All-time total must not appear"

    def test_category_breakdown_excludes_out_of_range_categories(
        self, logged_in, demo_user, add_expense
    ):
        add_expense(demo_user, 10.0, "Food", "2026-11-10", "DESC-IN")
        add_expense(demo_user, 99.0, "Shopping", "2026-12-20", "DESC-OUT")
        page = _page(logged_in, start_date="2026-11-01", end_date="2026-11-30")
        assert "Food" in page
        assert "Shopping" not in page, "Out-of-range category must not be listed"

    def test_inputs_prefilled_with_active_range(self, logged_in, nov_data):
        page = _page(logged_in, start_date="2026-11-01", end_date="2026-11-30")
        assert 'value="2026-11-01"' in _input_tag(page, "start_date")
        assert 'value="2026-11-30"' in _input_tag(page, "end_date")

    def test_range_label_with_both_bounds(self, logged_in, nov_data):
        page = _page(logged_in, start_date="2026-11-01", end_date="2026-11-30")
        assert "Showing 2026-11-01 to 2026-11-30" in page

    def test_range_label_with_only_start(self, logged_in, nov_data):
        page = _page(logged_in, start_date="2026-11-01")
        assert "Showing from 2026-11-01" in page
        assert "Showing all time" not in page

    def test_filter_form_elements_present(self, logged_in, nov_data):
        page = _page(logged_in)
        assert re.search(r'<form\b[^>]*method="get"', page, re.I), "GET form expected"
        assert 'type="date"' in _input_tag(page, "start_date")
        assert 'type="date"' in _input_tag(page, "end_date")
        assert "Apply" in page
        assert "From" in page and "To" in page
        for label in ("This month", "Last 30 days", "All time", "Clear"):
            _anchor(page, label)

    def test_clear_link_has_no_parameters(self, logged_in, nov_data):
        page = _page(logged_in, start_date="2026-11-01", end_date="2026-11-30")
        href = _href(_anchor(page, "Clear"))
        assert "?" not in href, f"Clear link should have no params: {href}"
        assert href.rstrip("/").endswith("/profile")

    def test_clear_link_returns_all_time_data(self, logged_in, nov_data):
        page = _page(logged_in, start_date="2026-11-01", end_date="2026-11-30")
        href = _href(_anchor(page, "Clear"))
        resp = logged_in.get(href)
        assert resp.status_code == 200
        _assert_only(resp.get_data(as_text=True), ALL_DESCS)


# ------------------------------------------------------------------ #
# Empty ranges                                                         #
# ------------------------------------------------------------------ #

class TestEmptyRange:
    def test_range_without_expenses_shows_empty_states(self, logged_in, nov_data):
        page = _page(logged_in, start_date="2027-01-01", end_date="2027-01-31")
        assert "No transactions in this date range." in page
        assert "No spending in this date range." in page
        assert "₹0.00" in page
        assert "—" in page, "Expected em dash for top category"
        _assert_only(page, [])

    def test_empty_range_helpers_return_zero(self, app, demo_user, add_expense):
        from database.queries import (
            get_category_breakdown,
            get_recent_transactions,
            get_summary_stats,
        )
        add_expense(demo_user, 10.0, "Food", "2026-11-10", "x")
        assert len(get_recent_transactions(demo_user, start_date="2027-01-01")) == 0
        assert len(get_category_breakdown(demo_user, start_date="2027-01-01")) == 0
        assert get_summary_stats(demo_user, start_date="2027-01-01")["total_spent"] == 0


# ------------------------------------------------------------------ #
# Validation                                                           #
# ------------------------------------------------------------------ #

class TestValidation:
    def test_start_after_end_shows_error_and_all_time_data(self, logged_in, nov_data):
        page = _page(logged_in, start_date="2026-12-10", end_date="2026-12-01")
        assert ERROR_TEXT in page
        _assert_only(page, ALL_DESCS)

    def test_start_after_end_does_not_prefill_as_filter(self, logged_in, nov_data):
        page = _page(logged_in, start_date="2026-12-10", end_date="2026-12-01")
        assert "Showing all time" in page

    def test_equal_start_and_end_is_valid(self, logged_in, nov_data):
        page = _page(logged_in, start_date="2026-11-15", end_date="2026-11-15")
        assert ERROR_TEXT not in page
        _assert_only(page, ["DESC-NOV15"])

    def test_valid_range_has_no_error(self, logged_in, nov_data):
        page = _page(logged_in, start_date="2026-11-01", end_date="2026-11-30")
        assert ERROR_TEXT not in page

    @pytest.mark.parametrize("start,end", [
        ("garbage", "2026-13-45"),
        ("2026-13-01", "2026-02-30"),
        ("2026/11/01", "11-30-2026"),
        ("", "not-a-date"),
        ("2026-11-1", "20261130"),
        ("' OR 1=1 --", "'; DROP TABLE expenses; --"),
        ("<script>alert(1)</script>", "2026-11-30"),
        ("9" * 500, "x" * 500),
    ])
    def test_invalid_dates_do_not_error(self, logged_in, nov_data, start, end):
        resp = logged_in.get("/profile", query_string={
            "start_date": start, "end_date": end})
        assert resp.status_code == 200, "Invalid dates must never cause an error"
        assert ERROR_TEXT not in resp.get_data(as_text=True)

    def test_both_invalid_treated_as_missing_shows_all_data(self, logged_in, nov_data):
        page = _page(logged_in, start_date="garbage", end_date="2026-13-45")
        _assert_only(page, ALL_DESCS)
        assert "Showing all time" in page

    def test_invalid_start_valid_end_filters_on_end_only(self, logged_in, nov_data):
        page = _page(logged_in, start_date="garbage", end_date="2026-11-15")
        _assert_only(page, ["DESC-OCT31", "DESC-NOV01", "DESC-NOV15"])

    def test_valid_start_invalid_end_filters_on_start_only(self, logged_in, nov_data):
        page = _page(logged_in, start_date="2026-11-15", end_date="2026-02-30")
        _assert_only(page, ["DESC-NOV15", "DESC-NOV30", "DESC-DEC01"])

    def test_sql_injection_does_not_alter_expenses_table(self, logged_in, nov_data):
        before = _expense_rows()
        _page(logged_in, start_date="'; DROP TABLE expenses; --")
        assert _expense_rows() == before, "Expenses table must be untouched"


# ------------------------------------------------------------------ #
# Presets                                                              #
# ------------------------------------------------------------------ #

class TestPresets:
    @pytest.fixture
    def preset_data(self, demo_user, add_expense):
        today = date.today()
        first = today.replace(day=1)
        add_expense(demo_user, 11.0, "Food", today.isoformat(), "DESC-TODAY")
        add_expense(demo_user, 12.0, "Food", (today - timedelta(days=10)).isoformat(),
                    "DESC-10DAYS")
        add_expense(demo_user, 13.0, "Food", (first - timedelta(days=1)).isoformat(),
                    "DESC-PREVMONTH")
        add_expense(demo_user, 14.0, "Food", (today - timedelta(days=120)).isoformat(),
                    "DESC-OLD")
        return demo_user

    def _follow(self, client, label):
        page = _page(client)
        href = _href(_anchor(page, label))
        resp = client.get(href)
        assert resp.status_code == 200
        return resp.get_data(as_text=True)

    def test_this_month_preset_filters_to_current_month(self, logged_in, preset_data):
        page = self._follow(logged_in, "This month")
        assert "DESC-TODAY" in page
        assert "DESC-PREVMONTH" not in page
        assert "DESC-OLD" not in page

    def test_last_30_days_preset_filters_window(self, logged_in, preset_data):
        page = self._follow(logged_in, "Last 30 days")
        assert "DESC-TODAY" in page
        assert "DESC-10DAYS" in page
        assert "DESC-OLD" not in page

    def test_all_time_preset_shows_everything(self, logged_in, preset_data):
        page = self._follow(logged_in, "All time")
        for d in ("DESC-TODAY", "DESC-10DAYS", "DESC-PREVMONTH", "DESC-OLD"):
            assert d in page
        assert "Showing all time" in page

    @pytest.mark.parametrize("label", ["This month", "Last 30 days"])
    def test_active_preset_is_highlighted(self, logged_in, preset_data, label):
        page = self._follow(logged_in, label)
        assert "is-active" in _anchor(page, label)
        others = {"This month", "Last 30 days", "All time"} - {label}
        for other in others:
            assert "is-active" not in _anchor(page, other)

    def test_all_time_preset_active_without_filter(self, logged_in, preset_data):
        page = _page(logged_in)
        assert "is-active" in _anchor(page, "All time")
        assert "is-active" not in _anchor(page, "This month")
        assert "is-active" not in _anchor(page, "Last 30 days")

    def test_no_preset_active_for_custom_range(self, logged_in, nov_data):
        page = _page(logged_in, start_date="2026-11-01", end_date="2026-11-15")
        for label in ("This month", "Last 30 days", "All time"):
            assert "is-active" not in _anchor(page, label)


# ------------------------------------------------------------------ #
# Consistency & isolation                                              #
# ------------------------------------------------------------------ #

class TestConsistencyAndIsolation:
    def test_other_users_expenses_never_shown(self, logged_in, nov_data, add_expense):
        other = db.create_user("Other", "other@example.com", "pw123456")
        add_expense(other, 777.0, "Shopping", "2026-11-10", "DESC-OTHER-USER")
        for params in ({}, {"start_date": "2026-11-01", "end_date": "2026-11-30"},
                       {"start_date": "2026-11-01"}, {"end_date": "2026-11-30"}):
            page = _page(logged_in, **params)
            assert "DESC-OTHER-USER" not in page, f"Leak with params {params}"
            assert "₹777.00" not in page

    def test_other_users_expenses_excluded_from_helpers(self, app, demo_user, add_expense):
        from database.queries import get_summary_stats
        other = db.create_user("Other", "other@example.com", "pw123456")
        add_expense(demo_user, 10.0, "Food", "2026-11-10", "mine")
        add_expense(other, 500.0, "Food", "2026-11-10", "theirs")
        stats = get_summary_stats(demo_user, "2026-11-01", "2026-11-30")
        assert stats["total_spent"] == 10.0

    def test_category_pct_sums_to_100_in_filtered_range(
        self, app, demo_user, add_expense
    ):
        from database.queries import get_category_breakdown
        add_expense(demo_user, 10.0, "Food", "2026-11-02", "a")
        add_expense(demo_user, 20.0, "Transport", "2026-11-05", "b")
        add_expense(demo_user, 33.0, "Bills", "2026-11-09", "c")
        add_expense(demo_user, 999.0, "Shopping", "2026-12-09", "out of range")
        rows = get_category_breakdown(demo_user, "2026-11-01", "2026-11-30")
        assert len(rows) == 3
        assert sum(r["pct"] for r in rows) == 100

    def test_helpers_filter_inclusive(self, app, demo_user, add_expense):
        from database.queries import get_recent_transactions, get_summary_stats
        add_expense(demo_user, 1.0, "Food", "2026-11-01", "s")
        add_expense(demo_user, 2.0, "Food", "2026-11-30", "e")
        add_expense(demo_user, 4.0, "Food", "2026-12-01", "after")
        add_expense(demo_user, 8.0, "Food", "2026-10-31", "before")
        txs = get_recent_transactions(demo_user, start_date="2026-11-01",
                                      end_date="2026-11-30")
        assert len(txs) == 2
        stats = get_summary_stats(demo_user, "2026-11-01", "2026-11-30")
        assert stats["total_spent"] == 3.0

    def test_helpers_defaults_unfiltered(self, app, demo_user, add_expense):
        from database.queries import get_summary_stats
        add_expense(demo_user, 1.0, "Food", "2020-01-01", "a")
        add_expense(demo_user, 2.0, "Food", "2030-01-01", "b")
        assert get_summary_stats(demo_user)["total_spent"] == 3.0

    def test_seeded_data_unfiltered_matches_all_time(self, seed_client, seeded):
        page = _page(seed_client)
        assert "Showing all time" in page
        assert ERROR_TEXT not in page

    def test_seeded_data_future_range_is_empty(self, seed_client, seeded):
        page = _page(seed_client, start_date="2099-01-01", end_date="2099-12-31")
        assert "No transactions in this date range." in page


# ------------------------------------------------------------------ #
# DB side effects                                                      #
# ------------------------------------------------------------------ #

class TestNoSideEffects:
    @pytest.mark.parametrize("params", [
        {},
        {"start_date": "2026-11-01", "end_date": "2026-11-30"},
        {"start_date": "2026-12-10", "end_date": "2026-12-01"},
        {"start_date": "garbage", "end_date": "2026-13-45"},
        {"start_date": "2026-11-15"},
    ])
    def test_get_with_filter_params_does_not_modify_expenses(
        self, logged_in, nov_data, params
    ):
        before = _expense_rows()
        assert len(before) == 5
        _page(logged_in, **params)
        assert _expense_rows() == before, "GET must not change expenses table"
