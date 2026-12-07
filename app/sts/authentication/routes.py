"""Sign-in and sign-out pages for the Authentication component."""

from flask import Blueprint, redirect, render_template, request, url_for

from sts.authentication import auth_api

bp = Blueprint("auth", __name__)


@bp.route("/sign-in", methods=["GET", "POST"])
def sign_in():
    error = None
    if request.method == "POST":
        staff = auth_api.sign_in(request.form.get("username", ""), request.form.get("password", ""))
        if staff:
            target = request.args.get("next", "")
            # Only follow local paths, never an outside address.
            if not target.startswith("/") or target.startswith("//"):
                target = url_for("dashboard.zone_list")
            return redirect(target)
        error = "Username or password is not correct."
    return render_template("sign_in.html", error=error)


@bp.route("/sign-out", methods=["POST"])
def sign_out():
    auth_api.sign_out()
    return redirect(url_for("auth.sign_in"))
