"""Tests for Step 8: Edit Expense (helpers + /expenses/<id>/edit)."""
import re

import pytest

import database.db as db
from database.queries import get_expense_by_id, get_recent_transactions

VALID = {
    "amount": "99.50",
    "category": "Bills",
    "date": "2026-04-15",
    "description": "Dinner",
}
TOO_BIG_ID = 2**63  # one past SQLite's largest integer


# ------------------------------------------------------------------ #
# Helpers                                                             #
# ------------------------------------------------------------------ #

def _row(expense_id):
    conn = db.get_db()
    try:
        row = conn.execute(
            "SELECT * FROM expenses WHERE id = ?", (expense_id,)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def _url(expense_id):
    return f"/expenses/{expense_id}/edit"


def _form(**overrides):
    """Valid form data with overrides; a None override drops the field."""
    data = {**VALID, **overrides}
    return {k: v for k, v in data.items() if v is not None}


def _input_value(html, name):
    tag = re.search(r'<input[^>]*name="%s"[^>]*>' % name, html, re.S).group(0)
    return re.search(r'value="([^"]*)"', tag).group(1)


def _selected_category(html):
    select = re.search(r"<select.*?</select>", html, re.S).group(0)
    return re.findall(r'<option value="([^"]*)"[^>]* selected', select)


@pytest.fixture
def expense(demo_user, add_expense):
    return add_expense(demo_user, 120.0, "Food", "2026-03-20", "Lunch")


@pytest.fixture
def other_expense(app, add_expense):
    other = db.create_user("Other User", "other@example.com", "password1")
    return add_expense(other, 10.0, "Health", "2026-03-01", "Private")


# ------------------------------------------------------------------ #
# Data helpers                                                        #
# ------------------------------------------------------------------ #

class TestGetExpenseById:
    def test_returns_own_expense(self, demo_user, expense):
        assert get_expense_by_id(expense, demo_user) == {
            "id": expense,
            "amount": 120.0,
            "category": "Food",
            "date": "2026-03-20",
            "description": "Lunch",
        }

    def test_wrong_user_returns_none(self, demo_user, other_expense):
        assert get_expense_by_id(other_expense, demo_user) is None

    @pytest.mark.parametrize("missing", [999999, TOO_BIG_ID])
    def test_missing_id_returns_none(self, demo_user, missing):
        assert get_expense_by_id(missing, demo_user) is None


class TestUpdateExpense:
    def test_updates_only_editable_columns(self, demo_user, expense):
        before = _row(expense)
        assert db.update_expense(
            expense, demo_user, 99.0, "Bills", "2026-04-01", None
        ) is True
        assert _row(expense) == {
            **before,
            "amount": 99.0,
            "category": "Bills",
            "date": "2026-04-01",
            "description": None,
        }

    def test_wrong_user_changes_nothing(self, demo_user, other_expense):
        before = _row(other_expense)
        assert db.update_expense(
            other_expense, demo_user, 99.0, "Bills", "2026-04-01"
        ) is False
        assert _row(other_expense) == before

    def test_leaves_users_other_expenses_alone(
            self, demo_user, expense, add_expense):
        sibling = add_expense(demo_user, 5.0, "Other", "2026-01-01")
        before = _row(sibling)
        db.update_expense(expense, demo_user, 99.0, "Bills", "2026-04-01")
        assert _row(sibling) == before


# ------------------------------------------------------------------ #
# Access control                                                      #
# ------------------------------------------------------------------ #

class TestAccess:
    @pytest.mark.parametrize("method", ["get", "post"])
    def test_logged_out_redirects_to_login(self, client, expense, method):
        before = _row(expense)
        kwargs = {"data": _form()} if method == "post" else {}
        resp = getattr(client, method)(_url(expense), **kwargs)
        assert resp.status_code == 302
        assert resp.headers["Location"].endswith("/login")
        assert _row(expense) == before

    @pytest.mark.parametrize("missing", [999999, TOO_BIG_ID])
    def test_missing_expense_404(self, logged_in, missing):
        assert logged_in.get(_url(missing)).status_code == 404
        assert logged_in.post(_url(missing), data=_form()).status_code == 404

    def test_other_users_expense_404(self, logged_in, other_expense):
        before = _row(other_expense)
        assert logged_in.get(_url(other_expense)).status_code == 404
        # Invalid input must not turn the 404 into a rendered form.
        for data in (_form(), _form(amount="abc")):
            resp = logged_in.post(_url(other_expense), data=data)
            assert resp.status_code == 404
        assert _row(other_expense) == before

    def test_deleted_user_is_redirected(self, logged_in, demo_user, expense):
        conn = db.get_db()
        conn.execute("DELETE FROM users WHERE id = ?", (demo_user,))
        conn.commit()
        conn.close()
        resp = logged_in.get(_url(expense))
        assert resp.status_code == 302
        assert resp.headers["Location"].endswith("/login")

    def test_row_removed_before_update_404(
            self, logged_in, expense, monkeypatch):
        import app as app_module
        monkeypatch.setattr(app_module, "update_expense", lambda *a: False)
        assert logged_in.post(_url(expense), data=_form()).status_code == 404


# ------------------------------------------------------------------ #
# GET                                                                 #
# ------------------------------------------------------------------ #

class TestForm:
    def test_prefilled_with_stored_values(self, logged_in, expense):
        resp = logged_in.get(_url(expense))
        html = resp.get_data(as_text=True)
        assert resp.status_code == 200
        assert re.search(
            r'<form method="POST" action="%s">' % _url(expense), html)
        assert _input_value(html, "amount") == "120.00"
        assert _selected_category(html) == ["Food"]
        assert _input_value(html, "date") == "2026-03-20"
        assert _input_value(html, "description") == "Lunch"

    def test_null_description_is_blank(
            self, logged_in, demo_user, add_expense):
        expense_id = add_expense(demo_user, 5.0, "Other", "2026-01-01")
        html = logged_in.get(_url(expense_id)).get_data(as_text=True)
        assert _input_value(html, "description") == ""

    def test_description_is_escaped(self, logged_in, demo_user, add_expense):
        expense_id = add_expense(
            demo_user, 5.0, "Other", "2026-01-01", '"><script>x</script>')
        for url in (_url(expense_id), "/profile"):
            html = logged_in.get(url).get_data(as_text=True)
            assert "<script>x" not in html


# ------------------------------------------------------------------ #
# POST                                                                #
# ------------------------------------------------------------------ #

class TestSave:
    def test_valid_edit_updates_row_and_redirects(self, logged_in, expense):
        before = _row(expense)
        resp = logged_in.post(_url(expense), data=_form())
        assert resp.status_code == 302
        assert resp.headers["Location"].endswith("/profile")
        assert _row(expense) == {
            **before,
            "amount": 99.5,
            "category": "Bills",
            "date": "2026-04-15",
            "description": "Dinner",
        }

    def test_profile_shows_edit_and_flash(
            self, logged_in, demo_user, expense):
        html = logged_in.post(
            _url(expense), data=_form(), follow_redirects=True
        ).get_data(as_text=True)
        assert "Expense updated." in html
        assert "Dinner" in html and "₹99.50" in html
        assert "Lunch" not in html and "₹120.00" not in html
        assert len(get_recent_transactions(demo_user)) == 1

    @pytest.mark.parametrize("description", [None, "", "   "])
    def test_blank_description_stored_as_null(
            self, logged_in, expense, description):
        resp = logged_in.post(
            _url(expense), data=_form(description=description))
        assert resp.status_code == 302
        assert _row(expense)["description"] is None

    def test_saving_unchanged_values_succeeds(self, logged_in, expense):
        before = _row(expense)
        resp = logged_in.post(_url(expense), data={
            "amount": "120.00", "category": "Food",
            "date": "2026-03-20", "description": "Lunch",
        })
        assert resp.status_code == 302
        assert _row(expense) == before

    def test_ids_in_form_body_are_ignored(
            self, logged_in, demo_user, expense, other_expense):
        other_before = _row(other_expense)
        logged_in.post(_url(expense), data=_form(
            id=str(other_expense), user_id="999"))
        assert _row(expense)["user_id"] == demo_user
        assert _row(expense)["amount"] == 99.5
        assert _row(other_expense) == other_before


class TestValidation:
    @pytest.mark.parametrize("overrides", [
        {"amount": None},
        {"amount": "0"},
        {"amount": "-5"},
        {"amount": "abc"},
        {"amount": "nan"},
        {"category": None},
        {"category": "Nope"},
        {"date": None},
        {"date": "2026-02-30"},
        {"date": "not-a-date"},
        {"description": "x" * 201},
    ])
    def test_invalid_input_rerenders_and_keeps_row(
            self, logged_in, expense, overrides):
        before = _row(expense)
        resp = logged_in.post(_url(expense), data=_form(**overrides))
        html = resp.get_data(as_text=True)
        assert resp.status_code == 200
        assert 'class="auth-error"' in html
        assert 'action="%s"' % _url(expense) in html
        assert _row(expense) == before

    def test_submitted_values_are_kept(self, logged_in, expense):
        html = logged_in.post(
            _url(expense), data=_form(amount="abc")
        ).get_data(as_text=True)
        assert _input_value(html, "amount") == "abc"
        assert _selected_category(html) == ["Bills"]
        assert _input_value(html, "date") == "2026-04-15"
        assert _input_value(html, "description") == "Dinner"


# ------------------------------------------------------------------ #
# Profile links                                                       #
# ------------------------------------------------------------------ #

def test_each_profile_row_links_to_its_own_edit_page(
        logged_in, demo_user, expense, add_expense):
    second = add_expense(demo_user, 5.0, "Other", "2026-01-01")
    html = logged_in.get("/profile").get_data(as_text=True)
    rows = re.findall(r'<tr class="txn-row">.*?</tr>', html, re.S)
    assert len(rows) == 2
    assert "2026-03-20" in rows[0] and f'href="{_url(expense)}"' in rows[0]
    assert "2026-01-01" in rows[1] and f'href="{_url(second)}"' in rows[1]
