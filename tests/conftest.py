import pytest

import database.db as db  # importing db.py has no side effects


@pytest.fixture
def app(tmp_path, monkeypatch):
    """Flask app wired to a throwaway SQLite file.

    app.py runs init_db()/seed_db() on import, so DB_PATH must be patched
    *before* the import — never import app at module level in tests.
    """
    db_file = tmp_path / "test.db"
    monkeypatch.setattr(db, "DB_PATH", str(db_file))
    from app import app as flask_app

    # The first import of app runs seed_db() against this temp file; start
    # every test from an empty DB regardless of import order.
    db_file.unlink(missing_ok=True)
    db.init_db()
    flask_app.config.update(TESTING=True)
    yield flask_app


@pytest.fixture
def users_with_email(app):
    """Return a function that fetches all users rows for a given email."""
    def _fetch(email):
        conn = db.get_db()
        try:
            return conn.execute(
                "SELECT * FROM users WHERE email = ?", (email,)
            ).fetchall()
        finally:
            conn.close()
    return _fetch


# ------------------------------------------------------------------ #
# Profile / backend-connection fixtures (Step 5)                      #
# ------------------------------------------------------------------ #

DEMO_NAME = "Demo User"
DEMO_EMAIL = "demo@spendly.com"
DEMO_PASSWORD = "demo123"


@pytest.fixture
def demo_user(app):
    """Create the demo user (no expenses) and return its id."""
    return db.create_user(DEMO_NAME, DEMO_EMAIL, DEMO_PASSWORD)


@pytest.fixture
def logged_in(client, demo_user):
    """Return a client logged in as the demo user (no expenses)."""
    resp = client.post(
        "/login", data={"email": DEMO_EMAIL, "password": DEMO_PASSWORD}
    )
    assert resp.status_code == 302
    return client


@pytest.fixture
def add_expense(app):
    """Return a function that inserts an expense row and returns its id."""
    def _add(user_id, amount, category, date, description=None):
        conn = db.get_db()
        try:
            cur = conn.execute(
                "INSERT INTO expenses "
                "(user_id, amount, category, date, description) "
                "VALUES (?, ?, ?, ?, ?)",
                (user_id, amount, category, date, description),
            )
            conn.commit()
            return cur.lastrowid
        finally:
            conn.close()
    return _add


@pytest.fixture
def seeded(app):
    """Run seed_db() on the empty temp DB; return the demo user's id."""
    db.seed_db()
    return db.get_user_by_email(DEMO_EMAIL)["id"]


@pytest.fixture
def seed_client(client, seeded):
    """Return a client logged in as the seeded demo user (8 expenses)."""
    resp = client.post(
        "/login", data={"email": DEMO_EMAIL, "password": DEMO_PASSWORD}
    )
    assert resp.status_code == 302
    return client
