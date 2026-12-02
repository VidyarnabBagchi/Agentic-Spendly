"""Tests for Step 6: date filter on the profile page.

Covers the filtered query helpers, the app.py date helpers and GET /profile
with start_date / end_date. `app` is never imported at module level.
"""
import html as html_lib
import re
from datetime import date, timedelta
from urllib.parse import parse_qs, urlparse

import pytest

import database.db as db
from database import queries

ERR_MSG = "Start date must be on or before end date."
EMPTY_TX_FILTERED = "No transactions in this date range."
EMPTY_CAT_FILTERED = "No spending in this date range."
EMPTY_TX_ALL = "No transactions yet."
EMPTY_CAT_ALL = "No spending to break down yet."


# ------------------------------------------------------------------ #
# Helpers / fixtures                                                  #
# ------------------------------------------------------------------ #

@pytest.fixture
def dated(demo_user, add_expense):
    """Demo user with expenses around the November 2026 boundaries."""
    add_expense(demo_user, 100.0, "Bills", "2026-10-31", "desc-oct31")
    add_expense(demo_user, 10.0, "Food", "2026-11-01", "desc-nov01")
    add_expense(demo_user, 40.0, "Transport", "2026-11-15", "desc-nov15")
    add_expense(demo_user, 20.0, "Food", "2026-11-30", "desc-nov30")
    add_expense(demo_user, 500.0, "Bills", "2026-12-01", "desc-dec01")
    return demo_user


def _page(client, **params):
    resp = client.get("/profile", query_string=params)
    assert resp.status_code == 200
    return resp.get_data(as_text=True)


def _input_value(page, name):
    """Return the value attribute of <input name=...>, or None if absent."""
    for tag in re.findall(r"<input[^>]*>", page):
        if re.search(r'name="%s"' % name, tag):
            m = re.search(r'value="([^"]*)"', tag)
            return html_lib.unescape(m.group(1)) if m else ""
    raise AssertionError("input %s not found" % name)


def _presets(page):
    """Return {label: (classes, href_query_dict)} for preset links."""
    out = {}
    for m in re.finditer(r"<a\b([^>]*)>(.*?)</a>", page, re.S):
        attrs, label = m.group(1), re.sub(r"<[^>]+>", "", m.group(2)).strip()
        cls = re.search(r'class="([^"]*)"', attrs)
        if not cls or "preset-link" not in cls.group(1).split():
            continue
        href = html_lib.unescape(re.search(r'href="([^"]*)"', attrs).group(1))
        out[label] = (cls.group(1).split(), parse_qs(urlparse(href).query))
    return out


# ------------------------------------------------------------------ #
# Query helpers                                                       #
# ------------------------------------------------------------------ #

class TestQueryHelpers:
    def test_transactions_both_bounds_inclusive(self, dated):
        rows = queries.get_recent_transactions(
            dated, start_date="2026-11-01", end_date="2026-11-30")
        assert sorted(r["date"] for r in rows) == [
            "2026-11-01", "2026-11-15", "2026-11-30"]

    def test_transactions_start_only(self, dated):
        rows = queries.get_recent_transactions(dated, start_date="2026-11-30")
        assert sorted(r["date"] for r in rows) == ["2026-11-30", "2026-12-01"]

    def test_transactions_end_only(self, dated):
        rows = queries.get_recent_transactions(dated, end_date="2026-11-01")
        assert sorted(r["date"] for r in rows) == ["2026-10-31", "2026-11-01"]

    def test_transactions_no_bounds_returns_all(self, dated):
        assert len(queries.get_recent_transactions(dated)) == 5

    def test_transactions_limit_applies_within_range(self, dated):
        rows = queries.get_recent_transactions(
            dated, limit=2, start_date="2026-11-01", end_date="2026-11-30")
        assert len(rows) == 2
        assert all("2026-11-01" <= r["date"] <= "2026-11-30" for r in rows)

    def test_stats_within_range(self, dated):
        stats = queries.get_summary_stats(
            dated, start_date="2026-11-01", end_date="2026-11-30")
        assert stats["total_spent"] == pytest.approx(70.0)
        assert stats["transaction_count"] == 3
        # Bills (600 all-time) is outside the range; top is computed inside it.
        assert stats["top_category"] == "Transport"

    def test_stats_empty_range(self, dated):
        stats = queries.get_summary_stats(
            dated, start_date="2027-01-01", end_date="2027-01-31")
        assert stats == {
            "total_spent": 0.0, "transaction_count": 0, "top_category": "—"}

    def test_categories_within_range_sum_to_100(self, dated):
        cats = queries.get_category_breakdown(
            dated, start_date="2026-11-01", end_date="2026-11-30")
        assert {c["name"] for c in cats} == {"Food", "Transport"}
        assert sum(c["pct"] for c in cats) == 100

    def test_categories_empty_range(self, dated):
        assert queries.get_category_breakdown(
            dated, start_date="2027-01-01", end_date="2027-01-31") == []

    def test_helpers_isolate_users(self, dated, add_expense):
        other = db.create_user("Other", "other@example.com", "pw123456")
        add_expense(other, 999.0, "Shopping", "2026-11-10", "other-desc")
        stats = queries.get_summary_stats(
            dated, start_date="2026-11-01", end_date="2026-11-30")
        assert stats["total_spent"] == pytest.approx(70.0)


# ------------------------------------------------------------------ #
# app.py helpers                                                      #
# ------------------------------------------------------------------ #

class TestParseDateArg:
    @pytest.mark.parametrize("value, expected", [
        ("2026-11-05", "2026-11-05"),
        ("2026-1-5", "2026-01-05"),
        ("garbage", None),
        ("2026-13-45", None),
        ("2026-02-30", None),
        ("", None),
        (None, None),
    ])
    def test_parse_date_arg(self, app, value, expected):
        from app import _parse_date_arg
        assert _parse_date_arg(value) == expected


class TestDatePresets:
    def test_presets_labels_and_ranges(self, app):
        from app import _date_presets
        today = date(2026, 11, 20)
        presets = {p["label"]: (p["start"], p["end"])
                   for p in _date_presets(today)}
        assert presets["This month"] == ("2026-11-01", "2026-11-20")
        assert presets["Last 30 days"] == ("2026-10-22", "2026-11-20")
        assert presets["All time"] == (None, None)

    def test_presets_have_expected_keys(self, app):
        from app import _date_presets
        for p in _date_presets(date(2026, 11, 20)):
            assert {"label", "start", "end"} <= set(p)


# ------------------------------------------------------------------ #
# GET /profile                                                        #
# ------------------------------------------------------------------ #

class TestProfileFiltering:
    def test_logged_out_with_params_redirects_to_login(self, client):
        resp = client.get("/profile?start_date=2026-11-01")
        assert resp.status_code == 302
        assert "/login" in resp.headers["Location"]

    def test_full_range_filters_all_sections(self, logged_in, dated):
        page = _page(logged_in, start_date="2026-11-01", end_date="2026-11-30")
        for d in ("desc-nov01", "desc-nov15", "desc-nov30"):
            assert d in page, "%s should be in range" % d
        for d in ("desc-oct31", "desc-dec01"):
            assert d not in page, "%s should be out of range" % d
        assert "₹70.00" in page, "stats should total the range only"
        assert "Transport" in page
        assert "Bills" not in page, "out-of-range category must not show"

    def test_start_only_filters_one_side(self, logged_in, dated):
        page = _page(logged_in, start_date="2026-11-30")
        assert "desc-nov30" in page and "desc-dec01" in page
        assert "desc-nov15" not in page

    def test_end_only_filters_one_side(self, logged_in, dated):
        page = _page(logged_in, end_date="2026-11-01")
        assert "desc-oct31" in page and "desc-nov01" in page
        assert "desc-nov15" not in page

    def test_boundary_dates_inclusive(self, logged_in, dated):
        page = _page(logged_in, start_date="2026-11-15", end_date="2026-11-15")
        assert "desc-nov15" in page
        assert "desc-nov01" not in page and "desc-nov30" not in page

    def test_other_users_expenses_never_appear(
            self, logged_in, dated, add_expense):
        other = db.create_user("Other", "other@example.com", "pw123456")
        add_expense(other, 777.0, "Shopping", "2026-11-10", "other-user-desc")
        page = _page(logged_in, start_date="2026-11-01", end_date="2026-11-30")
        assert "other-user-desc" not in page
        assert "Shopping" not in page
        assert "₹70.00" in page

    def test_stat_cards_count_unchanged(self, logged_in, dated):
        page = _page(logged_in, start_date="2026-11-01", end_date="2026-11-30")
        assert page.count('class="stat-card"') == 3


class TestFilterForm:
    def test_form_structure(self, logged_in, dated):
        page = _page(logged_in)
        assert re.search(r'<form[^>]*method="get"', page, re.I)
        assert _input_value(page, "start_date") == ""
        assert _input_value(page, "end_date") == ""
        assert "Apply" in page
        assert "Clear" in page

    def test_inputs_prefilled_with_range(self, logged_in, dated):
        page = _page(logged_in, start_date="2026-11-01", end_date="2026-11-30")
        assert _input_value(page, "start_date") == "2026-11-01"
        assert _input_value(page, "end_date") == "2026-11-30"

    def test_clear_link_points_to_bare_profile(self, logged_in, dated):
        page = _page(logged_in, start_date="2026-11-01")
        m = re.search(r'<a[^>]*href="([^"]*)"[^>]*>\s*Clear\s*</a>', page)
        assert m, "Clear link not found"
        href = urlparse(html_lib.unescape(m.group(1)))
        assert href.path == "/profile" and href.query == ""

    def test_all_three_presets_rendered(self, logged_in, dated):
        presets = _presets(_page(logged_in))
        assert {"This month", "Last 30 days", "All time"} <= set(presets)

    def test_preset_hrefs_carry_expected_ranges(self, logged_in, dated):
        today = date.today()
        presets = _presets(_page(logged_in))
        _, month_q = presets["This month"]
        assert month_q["start_date"] == [today.replace(day=1).isoformat()]
        assert month_q["end_date"] == [today.isoformat()]
        _, last_q = presets["Last 30 days"]
        assert last_q["start_date"] == [(today - timedelta(days=29)).isoformat()]
        assert last_q["end_date"] == [today.isoformat()]

    def test_all_time_preset_active_without_params(self, logged_in, dated):
        presets = _presets(_page(logged_in))
        assert "is-active" in presets["All time"][0]
        assert "is-active" not in presets["This month"][0]

    def test_this_month_preset_active_on_matching_range(self, logged_in, dated):
        today = date.today()
        presets = _presets(_page(
            logged_in, start_date=today.replace(day=1).isoformat(),
            end_date=today.isoformat()))
        assert "is-active" in presets["This month"][0]
        assert "is-active" not in presets["All time"][0]

    def test_last_30_days_preset_active_on_matching_range(
            self, logged_in, dated):
        today = date.today()
        presets = _presets(_page(
            logged_in, start_date=(today - timedelta(days=29)).isoformat(),
            end_date=today.isoformat()))
        assert "is-active" in presets["Last 30 days"][0]


class TestRangeLabel:
    @pytest.mark.parametrize("params, expected", [
        ({"start_date": "2026-11-01", "end_date": "2026-11-30"},
         "Showing 2026-11-01 to 2026-11-30"),
        ({"start_date": "2026-11-01"}, "Showing from 2026-11-01"),
        ({"end_date": "2026-11-30"}, "Showing until 2026-11-30"),
        ({}, "Showing all time"),
    ])
    def test_range_label(self, logged_in, dated, params, expected):
        assert expected in _page(logged_in, **params)


class TestInvalidInput:
    def test_start_after_end_shows_error_and_all_time(self, logged_in, dated):
        page = _page(logged_in, start_date="2026-12-01", end_date="2026-11-01")
        assert ERR_MSG in page
        for d in ("desc-oct31", "desc-nov15", "desc-dec01"):
            assert d in page, "all-time data expected, missing %s" % d
        assert "Showing all time" in page
        assert _input_value(page, "start_date") == "2026-12-01"
        assert _input_value(page, "end_date") == "2026-11-01"
        assert "is-active" in _presets(page)["All time"][0]

    def test_valid_range_has_no_error(self, logged_in, dated):
        page = _page(logged_in, start_date="2026-11-01", end_date="2026-11-30")
        assert ERR_MSG not in page

    def test_invalid_values_are_ignored(self, logged_in, dated):
        page = _page(logged_in, start_date="garbage", end_date="2026-13-45")
        assert ERR_MSG not in page
        assert _input_value(page, "start_date") == ""
        assert _input_value(page, "end_date") == ""
        assert "Showing all time" in page
        assert "desc-oct31" in page and "desc-dec01" in page

    def test_sql_injection_value_is_ignored(self, logged_in, dated):
        page = _page(logged_in, start_date="2026-11-01' OR '1'='1")
        assert "Showing all time" in page
        assert "desc-nov15" in page


class TestEmptyStates:
    def test_filtered_empty_range_messages(self, logged_in, dated):
        page = _page(logged_in, start_date="2027-01-01", end_date="2027-01-31")
        assert EMPTY_TX_FILTERED in page
        assert EMPTY_CAT_FILTERED in page
        assert "₹0.00" in page
        assert EMPTY_TX_ALL not in page
        assert EMPTY_CAT_ALL not in page

    def test_unfiltered_empty_account_keeps_original_messages(self, logged_in):
        page = _page(logged_in)
        assert EMPTY_TX_ALL in page
        assert EMPTY_CAT_ALL in page
        assert EMPTY_TX_FILTERED not in page
        assert EMPTY_CAT_FILTERED not in page
