"""Authentication component (P2 10.2 row "Authentication component").

Done-when from P2 10.2: "Unauthenticated dashboard requests redirect to
sign-in; automated test shows 100% of Dashboard API endpoints reject requests
with no session or a session idle for 31 minutes."
Requirements: FR-06, QR-04, QAS-03, CON-02.
"""

import pytest

# Every route the application has, except the two that must stay public.
PUBLIC = {"/sign-in", "/static/<path:filename>"}


def all_protected_routes(app):
    for rule in app.url_map.iter_rules():
        if rule.rule in PUBLIC:
            continue
        url = rule.rule.replace("<int:zone_id>", "1").replace("<int:notification_id>", "1") \
                       .replace("<int:report_id>", "1")
        for method in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            yield method, url


def sign_in(client, username="admin", password="pw-admin"):
    return client.post("/sign-in", data={"username": username, "password": password})


def test_every_route_is_covered(app):
    # Guards against the list below silently shrinking: the app has more than a handful of routes.
    assert len(list(all_protected_routes(app))) >= 15


def test_no_session_is_rejected_on_every_route(app, client):
    """QR-04 / QAS-03: 100% of endpoints reject a request with no session."""
    for method, url in all_protected_routes(app):
        r = client.open(url, method=method)
        if url.startswith("/api/"):
            assert r.status_code == 401, (method, url)
        else:
            assert r.status_code == 302 and "/sign-in" in r.headers["Location"], (method, url)


def test_dashboard_redirects_to_sign_in(client):
    """FR-06: the dashboard is not shown before sign-in."""
    r = client.get("/")
    assert r.status_code == 302
    assert "/sign-in" in r.headers["Location"]


def test_wrong_password_does_not_sign_in(client):
    r = sign_in(client, password="wrong")
    assert b"not correct" in r.data
    assert client.get("/api/zones").status_code == 401


def test_signed_in_user_sees_dashboard(client):
    sign_in(client)
    assert client.get("/").status_code == 200
    assert client.get("/api/zones").status_code == 200


def test_session_idle_31_minutes_is_rejected_on_every_route(app, client, fake_clock):
    """QR-04: a session idle for 31 minutes is rejected by 100% of endpoints."""
    sign_in(client)
    assert client.get("/api/zones").status_code == 200
    fake_clock.advance(minutes=31)
    for method, url in all_protected_routes(app):
        # Each request below fails, so it never refreshes the session's activity time.
        r = client.open(url, method=method)
        assert r.status_code in (302, 401), (method, url)


def test_session_idle_29_minutes_still_works(client, fake_clock):
    """Boundary on the other side of the 30-minute limit."""
    sign_in(client)
    fake_clock.advance(minutes=29)
    assert client.get("/api/zones").status_code == 200


def test_activity_resets_the_idle_clock(client, fake_clock):
    sign_in(client)
    for _ in range(3):
        fake_clock.advance(minutes=20)
        assert client.get("/api/zones").status_code == 200   # 60 minutes in total, never 30 idle


def test_maintenance_staff_cannot_configure_or_approve_skips(client):
    """Roles from the P2 4.2 primary actors: UC-02 and UC-04 are the administrator's."""
    sign_in(client, "maint", "pw-maint")
    assert client.get("/configuration").status_code == 403
    assert client.get("/notifications/1").status_code == 403
