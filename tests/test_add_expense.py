"""Tests for Step 7: Add Expense (insert_expense helper + /expenses/add)."""
import re
from datetime import date

import pytest

CATEGORIES = [
    "Food", "Transport", "Bills", "Health",
    "Entertainment", "Shopping", "Other",
]
ADD_URL = "/expenses/add"

VALID = {
    "amount": "50.0",
    "category": "Food",
    "date": "2026-03-20",
    "description": "Lunch",
}


# ------------------------------------------------------------------ #
# Helpers                                                             #
# ------------------------------------------------------------------ #

def _rows(where="1=1", params=()):
    import database.db as db
    conn = db.get_db()
    try:
        return conn.execute(
            f"SELECT * FROM expenses WHERE {where}", params  # test-only constant clauses
        ).fetchall()
    finally:
        conn.close()


def _count():
    return len(_rows())


def _tags(html, tag):
    return re.findall(r"<%s\b[^>]*>" % tag, html, flags=re.S)


def _post(client, **overrides):
    data = dict(VALID)
    data.update(overrides)
    # drop keys explicitly set to None
    data = {k: v for k, v in data.items() if v is not None}
    return client.post(ADD_URL, data=data)


def _assert_error_rerender(client, resp, before):
    assert resp.status_code == 200, "Validation errors must re-render with 200"
    assert b"<form" in resp.data, "Form should be re-rendered"
    body = resp.get_data(as_text=True)
    # The form's `required` attributes would satisfy a loose keyword check,
    # so look for the rendered error block itself.
    assert 'class="auth-error"' in body, "Expected an inline error message"
    assert _count() == before, "No row may be inserted on validation error"


# ------------------------------------------------------------------ #
# insert_expense unit tests                                           #
# ------------------------------------------------------------------ #

class TestInsertExpense:
    def test_insert_expense_valid_persists_row_and_returns_id(self, demo_user):
        from database.db import insert_expense
        new_id = insert_expense(demo_user, 50.0, "Food", "2026-03-20", "Lunch")
        assert isinstance(new_id, int)
        rows = _rows("id = ?", (new_id,))
        assert len(rows) == 1
        row = rows[0]
        assert row["user_id"] == demo_user
        assert row["amount"] == 50.0
        assert row["category"] == "Food"
        assert row["date"] == "2026-03-20"
        assert row["description"] == "Lunch"

    def test_insert_expense_description_none_stores_null(self, demo_user):
        from database.db import insert_expense
        new_id = insert_expense(demo_user, 12.5, "Bills", "2026-03-21", None)
        row = _rows("id = ?", (new_id,))[0]
        assert row["description"] is None

    def test_insert_expense_description_omitted_stores_null(self, demo_user):
        from database.db import insert_expense
        new_id = insert_expense(demo_user, 12.5, "Bills", "2026-03-21")
        assert _rows("id = ?", (new_id,))[0]["description"] is None

    def test_insert_expense_returns_distinct_ids(self, demo_user):
        from database.db import insert_expense
        a = insert_expense(demo_user, 1.0, "Food", "2026-03-20")
        b = insert_expense(demo_user, 2.0, "Food", "2026-03-20")
        assert a != b

    def test_insert_expense_sql_injection_in_description_stored_literally(
            self, demo_user):
        from database.db import insert_expense
        evil = "x'); DROP TABLE expenses;--"
        new_id = insert_expense(demo_user, 5.0, "Other", "2026-03-20", evil)
        assert _rows("id = ?", (new_id,))[0]["description"] == evil


# ------------------------------------------------------------------ #
# GET /expenses/add                                                   #
# ------------------------------------------------------------------ #

class TestGetAddExpense:
    def test_get_add_expense_logged_out_redirects_to_login(self, client):
        resp = client.get(ADD_URL)
        assert resp.status_code == 302
        assert "/login" in resp.headers["Location"]

    def test_get_add_expense_logged_in_returns_200(self, logged_in):
        assert logged_in.get(ADD_URL).status_code == 200

    def test_get_add_expense_has_post_form_with_action(self, logged_in):
        html = logged_in.get(ADD_URL).get_data(as_text=True)
        forms = [f for f in _tags(html, "form")
                 if re.search(r'action="/expenses/add"', f)]
        assert forms, "Expected a form with action=/expenses/add"
        assert re.search(r'method="post"', forms[0], re.I), \
            "Form method must be POST"

    def test_get_add_expense_select_has_exactly_seven_categories(
            self, logged_in):
        html = logged_in.get(ADD_URL).get_data(as_text=True)
        m = re.search(
            r'<select\b[^>]*name="category"[^>]*>(.*?)</select>', html, re.S)
        assert m, "Expected <select name=\"category\">"
        # A disabled, empty-valued placeholder ("Choose a category") is
        # allowed; it can't be submitted. The selectable options must be
        # exactly the 7 categories, in order.
        options = re.findall(
            r"<option\b(?![^>]*\bdisabled\b)[^>]*>\s*(.*?)\s*</option>",
            m.group(1), re.S)
        assert options == CATEGORIES, f"Unexpected options: {options}"

    def test_get_add_expense_date_prefilled_with_today(self, logged_in):
        html = logged_in.get(ADD_URL).get_data(as_text=True)
        inputs = [i for i in _tags(html, "input") if 'name="date"' in i]
        assert inputs, "Expected a date input"
        assert 'type="date"' in inputs[0]
        assert f'value="{date.today().isoformat()}"' in inputs[0]

    def test_get_add_expense_has_amount_and_description_fields(
            self, logged_in):
        html = logged_in.get(ADD_URL).get_data(as_text=True)
        assert 'name="amount"' in html
        assert 'name="description"' in html

    def test_get_add_expense_uses_rupee_not_other_currency(self, logged_in):
        html = logged_in.get(ADD_URL).get_data(as_text=True)
        assert "£" not in html and "$" not in html


# ------------------------------------------------------------------ #
# POST /expenses/add — auth and success                               #
# ------------------------------------------------------------------ #

class TestPostAddExpense:
    def test_post_add_expense_logged_out_redirects_and_inserts_nothing(
            self, client, demo_user):
        resp = client.post(ADD_URL, data=VALID)
        assert resp.status_code == 302
        assert "/login" in resp.headers["Location"]
        assert _count() == 0

    def test_post_add_expense_valid_redirects_to_profile(
            self, logged_in, demo_user):
        resp = _post(logged_in)
        assert resp.status_code == 302
        assert resp.headers["Location"].endswith("/profile")

    def test_post_add_expense_valid_persists_row_for_user(
            self, logged_in, demo_user):
        _post(logged_in)
        rows = _rows("user_id = ?", (demo_user,))
        assert len(rows) == 1
        row = rows[0]
        assert row["amount"] == 50.0
        assert row["category"] == "Food"
        assert row["date"] == "2026-03-20"
        assert row["description"] == "Lunch"

    def test_post_add_expense_valid_follow_redirect_shows_flash_and_expense(
            self, logged_in, demo_user):
        resp = logged_in.post(ADD_URL, data=VALID, follow_redirects=True)
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)
        assert "Expense added." in html
        assert "Lunch" in html
        assert "₹50.00" in html

    def test_post_add_expense_no_description_stores_null(
            self, logged_in, demo_user):
        resp = _post(logged_in, description=None)
        assert resp.status_code == 302
        rows = _rows("user_id = ?", (demo_user,))
        assert len(rows) == 1
        assert rows[0]["description"] is None

    def test_post_add_expense_blank_description_stores_null(
            self, logged_in, demo_user):
        resp = _post(logged_in, description="   ")
        assert resp.status_code == 302
        assert _rows("user_id = ?", (demo_user,))[0]["description"] is None

    def test_post_add_expense_description_is_stripped(
            self, logged_in, demo_user):
        _post(logged_in, description="  Lunch  ")
        assert _rows("user_id = ?", (demo_user,))[0]["description"] == "Lunch"

    def test_post_add_expense_description_200_chars_accepted(
            self, logged_in, demo_user):
        resp = _post(logged_in, description="a" * 200)
        assert resp.status_code == 302
        assert len(_rows("user_id = ?", (demo_user,))) == 1

    @pytest.mark.parametrize("category", CATEGORIES)
    def test_post_add_expense_each_valid_category_accepted(
            self, logged_in, demo_user, category):
        resp = _post(logged_in, category=category)
        assert resp.status_code == 302
        assert _rows("user_id = ?", (demo_user,))[0]["category"] == category

    def test_post_add_expense_amount_rounds_to_two_decimals(
            self, logged_in, demo_user):
        _post(logged_in, amount="12.345")
        amount = _rows("user_id = ?", (demo_user,))[0]["amount"]
        assert amount == pytest.approx(12.35), f"Got {amount}"

    def test_post_add_expense_unpadded_date_normalised(
            self, logged_in, demo_user):
        resp = _post(logged_in, date="2026-3-5")
        assert resp.status_code == 302
        assert _rows("user_id = ?", (demo_user,))[0]["date"] == "2026-03-05"

    def test_post_add_expense_sql_injection_in_description_is_safe(
            self, logged_in, demo_user):
        evil = "x'); DROP TABLE expenses;--"
        resp = _post(logged_in, description=evil)
        assert resp.status_code == 302
        assert _rows("user_id = ?", (demo_user,))[0]["description"] == evil

    def test_post_add_expense_forged_user_id_ignored(
            self, app, logged_in, demo_user):
        import database.db as db
        other_id = db.create_user("Other", "other@spendly.com", "otherpass1")
        resp = _post(logged_in, user_id=str(other_id))
        assert resp.status_code == 302
        assert len(_rows("user_id = ?", (demo_user,))) == 1
        assert len(_rows("user_id = ?", (other_id,))) == 0

    def test_post_add_expense_forged_user_id_not_visible_to_other_user(
            self, app, logged_in, demo_user):
        import database.db as db
        other_id = db.create_user("Other", "other@spendly.com", "otherpass1")
        _post(logged_in, user_id=str(other_id), description="SecretLunchXYZ")
        other_client = app.test_client()
        resp = other_client.post(
            "/login", data={"email": "other@spendly.com",
                            "password": "otherpass1"})
        assert resp.status_code == 302
        html = other_client.get("/profile").get_data(as_text=True)
        assert "SecretLunchXYZ" not in html


# ------------------------------------------------------------------ #
# POST /expenses/add — validation                                     #
# ------------------------------------------------------------------ #

class TestPostAddExpenseValidation:
    @pytest.mark.parametrize("amount", [
        None, "", "0", "-5", "abc", "nan", "inf", "-inf", "0.001",
    ])
    def test_post_add_expense_invalid_amount_rerenders_with_error(
            self, logged_in, demo_user, amount):
        resp = _post(logged_in, amount=amount)
        _assert_error_rerender(logged_in, resp, 0)

    @pytest.mark.parametrize("category", [
        "Crypto", "food", "FOOD", "", None, "Food ",
    ])
    def test_post_add_expense_invalid_category_rerenders_with_error(
            self, logged_in, demo_user, category):
        resp = _post(logged_in, category=category)
        _assert_error_rerender(logged_in, resp, 0)

    @pytest.mark.parametrize("bad_date", [
        "2026-13-45", "", None, "not-a-date", "2026-02-30",
    ])
    def test_post_add_expense_invalid_date_rerenders_with_error(
            self, logged_in, demo_user, bad_date):
        resp = _post(logged_in, date=bad_date)
        _assert_error_rerender(logged_in, resp, 0)

    def test_post_add_expense_description_201_chars_rerenders_with_error(
            self, logged_in, demo_user):
        resp = _post(logged_in, description="a" * 201)
        _assert_error_rerender(logged_in, resp, 0)

    def test_post_add_expense_error_echoes_submitted_values(
            self, logged_in, demo_user):
        resp = _post(logged_in, amount="-5", category="Health",
                     date="2026-04-01", description="Pharmacy run")
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)

        amount_inputs = [i for i in _tags(html, "input")
                         if 'name="amount"' in i]
        assert amount_inputs and 'value="-5"' in amount_inputs[0]

        date_inputs = [i for i in _tags(html, "input") if 'name="date"' in i]
        assert date_inputs and 'value="2026-04-01"' in date_inputs[0]

        desc_inputs = [i for i in _tags(html, "input")
                       if 'name="description"' in i]
        assert desc_inputs and 'value="Pharmacy run"' in desc_inputs[0]

        m = re.search(r'<select\b[^>]*name="category"[^>]*>(.*?)</select>',
                      html, re.S)
        assert m
        selected = [o for o in _tags(m.group(1), "option")
                    if "selected" in o]
        assert len(selected) == 1, "Exactly one option should be selected"
        assert 'value="Health"' in selected[0]
        assert _count() == 0

    def test_post_add_expense_error_echo_escapes_html(
            self, logged_in, demo_user):
        resp = _post(logged_in, amount="0", description='"><script>x</script>')
        html = resp.get_data(as_text=True)
        assert resp.status_code == 200
        assert "<script>x</script>" not in html


# ------------------------------------------------------------------ #
# Navigation links                                                    #
# ------------------------------------------------------------------ #

def _add_anchors(html):
    return [a for a in _tags(html, "a")
            if re.search(r'href="/expenses/add"', a)]


class TestNavigation:
    def test_navbar_add_expense_link_hidden_when_logged_out(self, client):
        html = client.get("/").get_data(as_text=True)
        assert "Add Expense" not in html
        assert not _add_anchors(html)

    def test_navbar_add_expense_link_hidden_on_login_page(self, client):
        html = client.get("/login").get_data(as_text=True)
        assert not _add_anchors(html)

    def test_navbar_add_expense_link_shown_when_logged_in(self, logged_in):
        html = logged_in.get("/profile").get_data(as_text=True)
        assert _add_anchors(html), "Expected link to /expenses/add"
        assert "Add Expense" in html

    def test_navbar_add_expense_link_is_active_on_add_page(self, logged_in):
        html = logged_in.get(ADD_URL).get_data(as_text=True)
        active = [a for a in _add_anchors(html) if "is-active" in a]
        assert active, "Nav link should have is-active on /expenses/add"
        assert 'class="' in active[0]

    def test_navbar_add_expense_link_not_active_on_profile(self, logged_in):
        html = logged_in.get("/profile").get_data(as_text=True)
        nav_active = [a for a in _add_anchors(html) if "is-active" in a]
        assert not nav_active, "is-active must only be set on the add page"

    def test_profile_has_add_expense_link(self, seed_client):
        html = seed_client.get("/profile").get_data(as_text=True)
        assert _add_anchors(html), "Profile should link to /expenses/add"


# ------------------------------------------------------------------ #
# Other expense routes remain stubs                                   #
# ------------------------------------------------------------------ #

class TestRemainingStubs:
    @pytest.mark.parametrize("path", ["/expenses/1/edit", "/expenses/1/delete"])
    def test_edit_delete_routes_still_stubs_do_not_insert_or_500(
            self, logged_in, demo_user, path):
        resp = logged_in.get(path)
        assert resp.status_code < 500
        assert _count() == 0
