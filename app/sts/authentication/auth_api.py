"""Auth API, provided by the Authentication component (P2 6.3).

Requirements realized:
  FR-06  The dashboard is shown only after sign-in; unauthenticated page
         requests redirect to the sign-in page.
  QR-04  A signed-in session expires after 30 minutes of inactivity, and
         100% of data endpoints reject unauthenticated requests.
  CON-02 Access only for authenticated staff; no public-facing page.
  QAS-03 Security scenario (P2 6.1).

P2 6.3 component view: the Web Dashboard requires the Auth API. Every
request is checked here in one place (``guard``), before any view runs, so a
new endpoint cannot be added without the check (P2 ADR-01: "one clear place
to enforce a sign-in").
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta
from functools import wraps
from typing import Optional

from flask import abort, current_app, g, jsonify, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from sts import clock
from sts.authentication.staff_member import Role, StaffMember

# Endpoints reachable without a session: the sign-in page itself and the
# stylesheet it needs. Nothing else.
PUBLIC_ENDPOINTS = {"auth.sign_in", "static"}


def hash_password(password: str) -> str:
    return generate_password_hash(password)


def _idle_limit() -> timedelta:
    return timedelta(minutes=current_app.config["SESSION_IDLE_MINUTES"])


def sign_in(username: str, password: str) -> Optional[StaffMember]:
    """Check the credentials and start a session. Returns the StaffMember, or None."""
    staff = current_app.data_access.find_staff_member(username)
    if staff is None or not check_password_hash(staff.password_hash, password):
        return None
    session.clear()
    session["staff_id"] = staff.id
    session["last_seen"] = clock.now().isoformat()
    session["csrf"] = secrets.token_urlsafe(32)
    return staff


def sign_out() -> None:
    session.clear()


def current_staff() -> Optional[StaffMember]:
    """The signed-in StaffMember for this request, or None if there is no
    session or the session has been idle longer than the limit (QR-04)."""
    staff_id = session.get("staff_id")
    last_seen = session.get("last_seen")
    if staff_id is None or last_seen is None:
        return None
    if clock.now() - datetime.fromisoformat(last_seen) > _idle_limit():
        session.clear()
        return None
    return current_app.data_access.get_staff_member(staff_id)


def _is_data_request() -> bool:
    return request.path.startswith("/api/") or request.accept_mimetypes.best == "application/json"


def guard():
    """Runs before every request (registered in sts.create_app)."""
    if request.endpoint in PUBLIC_ENDPOINTS:
        return None
    staff = current_staff()
    if staff is None:
        if _is_data_request():
            return jsonify(error="authentication required"), 401
        return redirect(url_for("auth.sign_in", next=request.path))
    session["last_seen"] = clock.now().isoformat()   # activity resets the idle clock
    g.staff = staff
    if request.method == "POST" and request.form.get("csrf") != session.get("csrf"):
        abort(400, "Form expired. Reload the page and try again.")
    return None


def requires_role(role: str):
    """Restrict a view to one role. Roles follow the P2 4.2 primary actors:
    UC-02 and UC-04 are performed by the Campus Facilities Administrator."""
    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if g.staff.role != role:
                abort(403, f"Only {role} staff can do this.")
            return view(*args, **kwargs)
        return wrapper
    return decorator


requires_administrator = requires_role(Role.ADMINISTRATOR)


def csrf_token() -> str:
    return session.get("csrf", "")
