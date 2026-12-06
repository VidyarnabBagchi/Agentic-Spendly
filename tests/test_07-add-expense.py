"""Tests for Spendly Step 7: Add Expense (spec: .claude/specs/07-add-expense.md).

Fixtures (app, client, demo_user, logged_in, seeded, seed_client, add_expense)
come from tests/conftest.py. database.db is imported inside functions only.
"""
import re

import pytest

CATEGORIES = [
    "Food", "Transport", "Bills", "Health",
    "Entertainment", "Shopping", "Other",
]
ERROR_MARKER = b'role="alert"'

VALID = {
    "amount": "50.0",
    "category": "Food",
    "date": "2026-03-20",
    "description": "Lunch",
}


def _form(**overrides):
    data = dict(VALID)
    data.update(overrides)
    return {k: v for k, v in data.items() if v is not None}


def _rows(user_id=None):
    import database.db as db
    conn = db.get_db()
    try:
        if user_id is None:
            return conn.execute("SELECT * FROM expenses").fetchall()
        return conn.execute(
            "SELECT * FROM expenses WHERE user_id = ?", (user_id,)
        ).fetchall()
    finally:
        conn.close()


def _selectable_options(html):
    select = re.search(r"<select[^>]*>(.*?)</select>", html, re.S)
    assert select, "Expected a <select> element"
    options = re.findall(
        r"<option([^>]*)>(.*?)</option>", select.group(1), re.S
    )
    return [
        text.strip() for attrs, text in options
        if "disabled" not in attrs
    ]


# ------------------------------------------------------------------ #
# insert_expense unit tests                                           #
# ------------------------------------------------------------------ #

class TestInsertExpense:
    def test_insert_expense_valid_data_inserts_row(self, app, demo_user):
        import database.db as db
        db.insert_expense(demo_user, 50.0, "Food", "2026-03-20", "Lunch")
        rows = _rows(demo_user)
        assert len(rows) == 1, "Expected exactly one inserted row"
        row = rows[0]
        assert row["amount"] == 50.0
        assert row["category"] == "Food"
        assert row["date"] == "2026-03-20"
        assert row["description"] == "Lunch"

    def test_insert_expense_description_none_stores_null(self, app, demo_user):
        import database.db as db
        db.insert_expense(demo_user, 12.5, "Bills", "2026-03-21", None)
        rows = _rows(demo_user)
        assert len(rows) == 1
        assert rows[0]["description"] is None, "Expected NULL description"

    def test_insert_expense_description_omitted_stores_null(
        self, app, demo_user
    ):
        import database.db as db
        db.insert_expense(demo_user, 12.5, "Bills", "2026-03-21")
        assert _rows(demo_user)[0]["description"] is None

    def test_insert_expense_sets_user_id(self, app, demo_user):
        import database.db as db
        db.insert_expense(demo_user, 5, "Other", "2026-01-01", "x")
        assert _rows(demo_user)[0]["user_id"] == demo_user

    def test_insert_expense_sql_injection_description_stored_literally(
        self, app, demo_user
    ):
        import database.db as db
        evil = "x'); DROP TABLE expenses;--"
        db.insert_expense(demo_user, 5, "Other", "2026-01-01", evil)
        rows = _rows(demo_user)
        assert len(rows) == 1
        assert rows[0]["description"] == evil


# ------------------------------------------------------------------ #
# Auth guards                                                         #
# ------------------------------------------------------------------ #

class TestAuthGuard:
    def test_get_add_expense_logged_out_redirects_to_login(self, client):
        resp = client.get("/expenses/add")
        assert resp.status_code == 302
        assert "/login" in resp.headers["Location"]

    def test_post_add_expense_logged_out_redirects_to_login(self, client):
        resp = client.post("/expenses/add", data=_form())
        assert resp.status_code == 302
        assert "/login" in resp.headers["Location"]

    def test_post_add_expense_logged_out_inserts_nothing(self, client, app):
        client.post("/expenses/add", data=_form())
        assert _rows() == [], "Logged-out POST must not create an expense"


# ------------------------------------------------------------------ #
# GET form                                                            #
# ------------------------------------------------------------------ #

class TestGetForm:
    def test_get_add_expense_logged_in_returns_200(self, logged_in):
        resp = logged_in.get("/expenses/add")
        assert resp.status_code == 200

    def test_get_form_has_post_method_form(self, logged_in):
        html = logged_in.get("/expenses/add").get_data(as_text=True)
        form = re.search(r"<form[^>]*>", html, re.I)
        assert form, "Expected a <form> element"
        assert re.search(r'method\s*=\s*["\']post["\']', form.group(0), re.I)

    def test_get_form_action_targets_expenses_add(self, logged_in):
        html = logged_in.get("/expenses/add").get_data(as_text=True)
        form = re.search(r"<form[^>]*>", html, re.I).group(0)
        assert "/expenses/add" in form

    @pytest.mark.parametrize(
        "field", ["amount", "category", "date", "description"]
    )
    def test_get_form_has_field(self, logged_in, field):
        html = logged_in.get("/expenses/add").get_data(as_text=True)
        assert re.search(rf'name\s*=\s*["\']{field}["\']', html), (
            f"Expected a form field named {field}"
        )

    def test_get_form_category_options_are_exactly_the_seven(self, logged_in):
        html = logged_in.get("/expenses/add").get_data(as_text=True)
        assert _selectable_options(html) == CATEGORIES

    def test_get_form_amount_input_constraints(self, logged_in):
        html = logged_in.get("/expenses/add").get_data(as_text=True)
        tag = re.search(r"<input[^>]*name=[\"']amount[\"'][^>]*>", html, re.S)
        assert tag, "Expected amount input"
        tag = tag.group(0)
        assert 'type="number"' in tag
        assert 'step="0.01"' in tag
        assert 'min="0.01"' in tag
        assert "required" in tag

    def test_get_form_date_input_is_date_type_and_defaults_to_today(
        self, logged_in
    ):
        from datetime import date
        html = logged_in.get("/expenses/add").get_data(as_text=True)
        tag = re.search(r"<input[^>]*name=[\"']date[\"'][^>]*>", html, re.S)
        assert tag, "Expected date input"
        assert 'type="date"' in tag.group(0)
        assert date.today().isoformat() in tag.group(0), (
            "Date should default to today"
        )

    def test_get_form_description_maxlength_200(self, logged_in):
        html = logged_in.get("/expenses/add").get_data(as_text=True)
        tag = re.search(
            r"<input[^>]*name=[\"']description[\"'][^>]*>", html, re.S
        )
        assert tag and 'maxlength="200"' in tag.group(0)

    def test_get_form_has_save_button_and_cancel_link_to_profile(
        self, logged_in
    ):
        html = logged_in.get("/expenses/add").get_data(as_text=True)
        assert "Save Expense" in html
        assert re.search(r'<a[^>]*href="/profile"[^>]*>', html), (
            "Expected cancel link to /profile"
        )

    def test_get_form_shows_no_error_initially(self, logged_in):
        resp = logged_in.get("/expenses/add")
        assert ERROR_MARKER not in resp.data

    def test_get_form_currency_never_dollar_or_pound(self, logged_in):
        html = logged_in.get("/expenses/add").get_data(as_text=True)
        assert "$" not in html and "£" not in html


# ------------------------------------------------------------------ #
# POST valid                                                          #
# ------------------------------------------------------------------ #

class TestPostValid:
    def test_post_valid_redirects_to_profile(self, logged_in):
        resp = logged_in.post("/expenses/add", data=_form())
        assert resp.status_code == 302
        assert resp.headers["Location"].endswith("/profile")

    def test_post_valid_inserts_row_for_user(self, logged_in, demo_user):
        logged_in.post("/expenses/add", data=_form())
        rows = _rows(demo_user)
        assert len(rows) == 1
        row = rows[0]
        assert row["amount"] == 50.0
        assert row["category"] == "Food"
        assert row["date"] == "2026-03-20"
        assert row["description"] == "Lunch"

    def test_post_valid_expense_appears_on_profile(self, logged_in):
        logged_in.post(
            "/expenses/add", data=_form(description="UniqueLunchMarker")
        )
        resp = logged_in.get("/profile")
        assert b"UniqueLunchMarker" in resp.data

    def test_post_valid_follow_redirect_shows_profile_not_form(
        self, logged_in
    ):
        resp = logged_in.post(
            "/expenses/add", data=_form(), follow_redirects=True
        )
        assert resp.status_code == 200
        assert b"Save Expense" not in resp.data

    def test_post_valid_decimal_amount_stored(self, logged_in, demo_user):
        logged_in.post("/expenses/add", data=_form(amount="12.34"))
        assert _rows(demo_user)[0]["amount"] == pytest.approx(12.34)

    def test_post_valid_minimum_amount_accepted(self, logged_in, demo_user):
        resp = logged_in.post("/expenses/add", data=_form(amount="0.01"))
        assert resp.status_code == 302
        assert _rows(demo_user)[0]["amount"] == pytest.approx(0.01)

    @pytest.mark.parametrize("category", CATEGORIES)
    def test_post_each_category_accepted(self, logged_in, demo_user, category):
        resp = logged_in.post("/expenses/add", data=_form(category=category))
        assert resp.status_code == 302
        assert _rows(demo_user)[0]["category"] == category

    def test_post_expense_belongs_to_logged_in_user_only(
        self, logged_in, demo_user, app
    ):
        import database.db as db
        other = db.create_user("Other", "other@example.com", "pw123456")
        logged_in.post("/expenses/add", data=_form())
        assert len(_rows(demo_user)) == 1
        assert _rows(other) == []

    def test_post_ignores_user_id_in_form(self, logged_in, demo_user, app):
        import database.db as db
        other = db.create_user("Other", "other@example.com", "pw123456")
        logged_in.post("/expenses/add", data=_form(user_id=str(other)))
        assert len(_rows(demo_user)) == 1
        assert _rows(other) == []

    def test_post_valid_adds_to_existing_expenses(self, seed_client, seeded):
        before = len(_rows(seeded))
        seed_client.post("/expenses/add", data=_form())
        assert len(_rows(seeded)) == before + 1


# ------------------------------------------------------------------ #
# Description handling                                                #
# ------------------------------------------------------------------ #

class TestDescription:
    def test_post_missing_description_redirects_and_stores_null(
        self, logged_in, demo_user
    ):
        resp = logged_in.post("/expenses/add", data=_form(description=None))
        assert resp.status_code == 302
        assert resp.headers["Location"].endswith("/profile")
        assert _rows(demo_user)[0]["description"] is None

    @pytest.mark.parametrize("blank", ["", "   ", "\t "])
    def test_post_blank_description_stores_null(
        self, logged_in, demo_user, blank
    ):
        resp = logged_in.post("/expenses/add", data=_form(description=blank))
        assert resp.status_code == 302
        assert _rows(demo_user)[0]["description"] is None

    def test_post_description_whitespace_is_stripped(
        self, logged_in, demo_user
    ):
        logged_in.post("/expenses/add", data=_form(description="  Lunch  "))
        assert _rows(demo_user)[0]["description"] == "Lunch"

    def test_post_sql_injection_description_stored_literally(
        self, logged_in, demo_user
    ):
        evil = "x'); DROP TABLE expenses;--"
        resp = logged_in.post("/expenses/add", data=_form(description=evil))
        assert resp.status_code == 302
        rows = _rows(demo_user)
        assert len(rows) == 1 and rows[0]["description"] == evil


# ------------------------------------------------------------------ #
# POST validation errors                                              #
# ------------------------------------------------------------------ #

class TestValidationErrors:
    def _assert_error_rerender(self, resp, demo_user):
        assert resp.status_code == 200, "Validation error should re-render"
        assert ERROR_MARKER in resp.data, "Expected an error alert element"
        assert b"Save Expense" in resp.data, "Expected the form re-rendered"
        assert _rows(demo_user) == [], "No row may be inserted on error"

    def test_post_missing_amount_shows_error(self, logged_in, demo_user):
        resp = logged_in.post("/expenses/add", data=_form(amount=None))
        self._assert_error_rerender(resp, demo_user)

    @pytest.mark.parametrize("amount", ["", "   ", "0", "0.0", "0.00"])
    def test_post_empty_or_zero_amount_shows_error(
        self, logged_in, demo_user, amount
    ):
        resp = logged_in.post("/expenses/add", data=_form(amount=amount))
        self._assert_error_rerender(resp, demo_user)

    @pytest.mark.parametrize("amount", ["-1", "-50.5"])
    def test_post_negative_amount_shows_error(
        self, logged_in, demo_user, amount
    ):
        resp = logged_in.post("/expenses/add", data=_form(amount=amount))
        self._assert_error_rerender(resp, demo_user)

    @pytest.mark.parametrize("amount", ["abc", "12abc", "1,5,0", "$50"])
    def test_post_non_numeric_amount_shows_error(
        self, logged_in, demo_user, amount
    ):
        resp = logged_in.post("/expenses/add", data=_form(amount=amount))
        self._assert_error_rerender(resp, demo_user)

    @pytest.mark.parametrize("category", [
        "Groceries", "food", "", "FOOD", "Food; DROP TABLE expenses",
    ])
    def test_post_invalid_category_shows_error(
        self, logged_in, demo_user, category
    ):
        resp = logged_in.post("/expenses/add", data=_form(category=category))
        self._assert_error_rerender(resp, demo_user)

    def test_post_missing_category_shows_error(self, logged_in, demo_user):
        resp = logged_in.post("/expenses/add", data=_form(category=None))
        self._assert_error_rerender(resp, demo_user)

    @pytest.mark.parametrize("bad_date", [
        "not-a-date", "2026-13-01", "2026-02-30", "20-03-2026",
        "03/20/2026", "", "2026-3",
    ])
    def test_post_invalid_date_shows_error(
        self, logged_in, demo_user, bad_date
    ):
        resp = logged_in.post("/expenses/add", data=_form(date=bad_date))
        self._assert_error_rerender(resp, demo_user)

    def test_post_missing_date_shows_error(self, logged_in, demo_user):
        resp = logged_in.post("/expenses/add", data=_form(date=None))
        self._assert_error_rerender(resp, demo_user)

    def test_post_error_retains_previously_entered_values(
        self, logged_in, demo_user
    ):
        resp = logged_in.post(
            "/expenses/add",
            data=_form(amount="0", description="KeepMeText",
                       category="Health", date="2026-02-11"),
        )
        html = resp.get_data(as_text=True)
        assert resp.status_code == 200
        assert "KeepMeText" in html, "Description should be retained"
        assert "2026-02-11" in html, "Date should be retained"
        selected = re.search(
            r'<option[^>]*value="Health"[^>]*selected', html
        ) or re.search(r'<option[^>]*selected[^>]*value="Health"', html)
        assert selected, "Category should remain selected"

    def test_post_error_retains_invalid_amount_text_in_form(
        self, logged_in
    ):
        resp = logged_in.post(
            "/expenses/add", data=_form(category="Nope", amount="42.5")
        )
        assert b"42.5" in resp.data, "Amount should be retained"

    def test_post_error_value_is_html_escaped(self, logged_in):
        resp = logged_in.post(
            "/expenses/add",
            data=_form(amount="0", description='<script>alert(1)</script>'),
        )
        assert b"<script>alert(1)</script>" not in resp.data


# ------------------------------------------------------------------ #
# Navigation links                                                    #
# ------------------------------------------------------------------ #

class TestNavigation:
    def test_profile_has_add_expense_link_to_form(self, logged_in):
        html = logged_in.get("/profile").get_data(as_text=True)
        assert re.search(
            r'<a[^>]*href="/expenses/add"[^>]*>\s*Add Expense', html
        ), "Profile should link to /expenses/add"

    def test_navbar_shows_add_expense_when_logged_in(self, logged_in):
        html = logged_in.get("/").get_data(as_text=True)
        assert "Add Expense" in html

    def test_navbar_hides_add_expense_when_logged_out(self, client):
        resp = client.get("/")
        assert b"Add Expense" not in resp.data
        resp = client.get("/login")
        assert b"Add Expense" not in resp.data
