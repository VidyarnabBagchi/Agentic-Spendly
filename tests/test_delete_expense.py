"""Tests for Step 9 - Delete Expense.

Uses fixtures from conftest.py. Never import `app` at module level.
"""
import re
from pathlib import Path

import pytest

import database.db as db

MAIN_JS = Path(__file__).resolve().parent.parent / "static" / "js" / "main.js"


# ------------------------------------------------------------------ #
# Helpers                                                              #
# ------------------------------------------------------------------ #

def _row(expense_id):
    conn = db.get_db()
    try:
        return conn.execute(
            "SELECT * FROM expenses WHERE id = ?", (expense_id,)
        ).fetchone()
    finally:
        conn.close()


def _count_rows():
    conn = db.get_db()
    try:
        return conn.execute("SELECT COUNT(*) FROM expenses").fetchone()[0]
    finally:
        conn.close()


def _delete_url(expense_id):
    return f"/expenses/{expense_id}/delete"


@pytest.fixture
def other_user(app):
    return db.create_user("Other User", "other@example.com", "otherpass1")


@pytest.fixture
def own_expense(demo_user, add_expense):
    return add_expense(demo_user, 123.45, "Food", "2026-03-10", "Lunch")


@pytest.fixture
def other_expense(other_user, add_expense):
    return add_expense(other_user, 77.00, "Bills", "2026-03-11", "Theirs")


# ------------------------------------------------------------------ #
# DB helper                                                            #
# ------------------------------------------------------------------ #

class TestDeleteExpenseHelper:
    def test_delete_own_expense_removes_row_and_returns_true(
        self, demo_user, own_expense
    ):
        result = db.delete_expense(own_expense, demo_user)
        assert result is True, "Expected True when a row was removed"
        assert _row(own_expense) is None, "Row should be gone"

    def test_delete_wrong_user_returns_false_and_keeps_row(
        self, other_user, own_expense
    ):
        result = db.delete_expense(own_expense, other_user)
        assert result is False, "Expected False for wrong user"
        assert _row(own_expense) is not None, "Row must remain"

    def test_delete_nonexistent_id_returns_false_without_error(
        self, demo_user, own_expense
    ):
        result = db.delete_expense(99999, demo_user)
        assert result is False
        assert _count_rows() == 1, "DB should be unchanged"

    def test_delete_leaves_other_users_rows(
        self, demo_user, other_user, own_expense, other_expense
    ):
        assert db.delete_expense(own_expense, demo_user) is True
        assert _row(other_expense) is not None, "Other user's row must remain"

    def test_delete_only_removes_target_row(
        self, demo_user, own_expense, add_expense
    ):
        second = add_expense(demo_user, 5.0, "Food", "2026-03-12", "Snack")
        db.delete_expense(own_expense, demo_user)
        assert _row(second) is not None

    def test_delete_second_time_returns_false(self, demo_user, own_expense):
        assert db.delete_expense(own_expense, demo_user) is True
        assert db.delete_expense(own_expense, demo_user) is False


# ------------------------------------------------------------------ #
# Route                                                                #
# ------------------------------------------------------------------ #

class TestDeleteRoute:
    @pytest.mark.parametrize("method", ["get", "put", "delete"])
    def test_non_post_methods_return_405_and_delete_nothing(
        self, logged_in, own_expense, method
    ):
        resp = getattr(logged_in, method)(_delete_url(own_expense))
        assert resp.status_code == 405, f"{method.upper()} should be 405"
        assert _row(own_expense) is not None

    def test_get_logged_out_is_405(self, client, own_expense):
        resp = client.get(_delete_url(own_expense))
        assert resp.status_code == 405
        assert _row(own_expense) is not None

    def test_post_logged_out_redirects_to_login_and_keeps_row(
        self, client, own_expense
    ):
        resp = client.post(_delete_url(own_expense))
        assert resp.status_code == 302
        assert "/login" in resp.headers["Location"]
        assert _row(own_expense) is not None, "Row must survive"

    def test_post_own_expense_redirects_to_profile_and_deletes(
        self, logged_in, own_expense
    ):
        resp = logged_in.post(_delete_url(own_expense))
        assert resp.status_code == 302
        assert resp.headers["Location"].split("?")[0].endswith("/profile")
        assert _row(own_expense) is None, "Row should be deleted"

    def test_post_own_expense_flashes_message_on_profile(
        self, logged_in, own_expense
    ):
        resp = logged_in.post(_delete_url(own_expense), follow_redirects=True)
        assert resp.status_code == 200
        assert b"Expense deleted." in resp.data

    def test_flash_not_shown_again_on_next_profile_load(
        self, logged_in, own_expense
    ):
        logged_in.post(_delete_url(own_expense), follow_redirects=True)
        resp = logged_in.get("/profile")
        assert b"Expense deleted." not in resp.data

    def test_post_own_expense_leaves_other_own_expenses(
        self, logged_in, demo_user, own_expense, add_expense
    ):
        keep = add_expense(demo_user, 9.0, "Transport", "2026-03-13", "Bus")
        logged_in.post(_delete_url(own_expense))
        assert _row(keep) is not None
        assert _count_rows() == 1

    def test_post_other_users_expense_returns_404_and_keeps_row(
        self, logged_in, other_expense
    ):
        resp = logged_in.post(_delete_url(other_expense))
        assert resp.status_code == 404
        assert _row(other_expense) is not None

    def test_post_nonexistent_id_returns_404(self, logged_in):
        resp = logged_in.post(_delete_url(99999))
        assert resp.status_code == 404

    def test_post_same_id_twice_second_is_404(self, logged_in, own_expense):
        first = logged_in.post(_delete_url(own_expense))
        second = logged_in.post(_delete_url(own_expense))
        assert first.status_code == 302
        assert second.status_code == 404

    def test_post_non_integer_id_returns_404(self, logged_in):
        resp = logged_in.post("/expenses/abc/delete")
        assert resp.status_code == 404


# ------------------------------------------------------------------ #
# Profile page                                                         #
# ------------------------------------------------------------------ #

class TestProfileDeleteUI:
    def test_each_row_has_post_delete_form_with_data_confirm(
        self, logged_in, demo_user, own_expense, add_expense
    ):
        second = add_expense(demo_user, 5.0, "Food", "2026-03-12", "Snack")
        html = logged_in.get("/profile").get_data(as_text=True)
        for eid in (own_expense, second):
            pattern = (
                r"<form\b[^>]*"
                rf'action="/expenses/{eid}/delete"[^>]*>'
            )
            match = re.search(pattern, html)
            assert match, f"Missing delete form for expense {eid}"
            tag = match.group(0)
            assert re.search(r'method="post"', tag, re.I), "Must POST"
            assert "data-confirm" in tag, "Form needs data-confirm"

    def test_row_has_delete_button_and_edit_link(
        self, logged_in, own_expense
    ):
        html = logged_in.get("/profile").get_data(as_text=True)
        assert re.search(
            r"<button\b[^>]*>\s*Delete\s*</button>", html
        ), "Expected a Delete button"
        assert f"/expenses/{own_expense}/edit" in html, "Edit link kept"
        assert ">Edit<" in html.replace(" ", "").replace("\n", "") or "Edit" in html

    def test_deleted_expense_disappears_from_profile_list(
        self, logged_in, demo_user, own_expense, add_expense
    ):
        add_expense(demo_user, 5.0, "Food", "2026-03-12", "Snack")
        logged_in.post(_delete_url(own_expense))
        html = logged_in.get("/profile").get_data(as_text=True)
        assert f"/expenses/{own_expense}/delete" not in html
        assert f"/expenses/{own_expense}/edit" not in html
        assert "Lunch" not in html
        assert "Snack" in html

    def test_stats_drop_after_deletion(
        self, logged_in, demo_user, own_expense, add_expense
    ):
        add_expense(demo_user, 10.00, "Food", "2026-03-12", "Snack")
        before = logged_in.get("/profile").get_data(as_text=True)
        assert "₹133.45" in before, "Total before should be 133.45"
        assert re.search(
            r"stat-value[^>]*>\s*2\s*<", before
        ), "Count before should be 2"

        logged_in.post(_delete_url(own_expense))
        after = logged_in.get("/profile").get_data(as_text=True)
        assert "₹133.45" not in after
        assert "₹10.00" in after, "Total after should be 10.00"
        assert re.search(
            r"stat-value[^>]*>\s*1\s*<", after
        ), "Count after should be 1"

    def test_seeded_profile_shows_delete_forms(self, seed_client):
        html = seed_client.get("/profile").get_data(as_text=True)
        assert len(re.findall(r'action="/expenses/\d+/delete"', html)) >= 1


# ------------------------------------------------------------------ #
# JS                                                                   #
# ------------------------------------------------------------------ #

class TestConfirmJs:
    def test_main_js_has_submit_handler_with_confirm_and_data_confirm(self):
        js = MAIN_JS.read_text(encoding="utf-8")
        assert "data-confirm" in js, "main.js must reference data-confirm"
        assert "confirm(" in js, "main.js must call confirm("
        assert "submit" in js, "main.js must handle the submit event"
