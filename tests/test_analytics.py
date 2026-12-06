"""Tests for the Analytics coming-soon page and its navbar link."""


def test_analytics_redirects_logged_out_user_to_login(client):
    resp = client.get("/analytics")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")


def test_analytics_renders_for_logged_in_user(logged_in):
    resp = logged_in.get("/analytics")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Advanced Analytics" in html
    assert "Coming soon" in html
    assert "css/analytics.css" in html


def test_analytics_nav_link_hidden_when_logged_out(client):
    html = client.get("/").get_data(as_text=True)
    assert 'href="/analytics"' not in html


def test_analytics_nav_link_visible_when_logged_in(logged_in):
    html = logged_in.get("/profile").get_data(as_text=True)
    assert 'href="/analytics"' in html


def test_analytics_nav_link_active_on_analytics_page(logged_in):
    html = logged_in.get("/analytics").get_data(as_text=True)
    assert '<a href="/analytics" class="is-active" aria-current="page">Analytics</a>' in html
    assert '<a href="/profile">Profile</a>' in html


def test_analytics_nav_link_not_active_on_profile_page(logged_in):
    html = logged_in.get("/profile").get_data(as_text=True)
    assert '<a href="/analytics">Analytics</a>' in html
    assert '<a href="/profile" class="is-active" aria-current="page">Profile</a>' in html
