"""Staff screens reach the Bill Service through the Split Service.

On Azure the Bill Service has internal ingress, so the browser cannot call it.
These routes pass the staff dashboard's requests on to it inside the Container
Apps environment, behind the staff login. /api/menu is the public guest menu.
"""

import re
import secrets

from flask import current_app, jsonify, make_response, request
from werkzeug.security import check_password_hash

from .. import bill_service
from .common import _error, api

# Write requests must carry this header. A plain HTML form on another site
# cannot set it, and a cross-site fetch that sets it needs a CORS preflight,
# which only the configured UI origin passes.
STAFF_HEADER = "X-EasyPay-Staff"

# Only the Bill Service resources the staff dashboard uses, and no "..".
BILL_PATH = re.compile(r"(tables|dishes|ingredients|bills)(/[A-Za-z0-9_-]+)*")


def _staff_login_error():
    """None if the request carries the staff login, otherwise the error response."""
    username = current_app.config["STAFF_USERNAME"]
    password_hash = current_app.config["STAFF_PASSWORD_HASH"]
    if not username or not password_hash:
        return _error("Staff login is not configured.", 503)
    auth = request.authorization
    if (
        auth is None
        or auth.type != "basic"
        or not secrets.compare_digest((auth.username or "").encode(), username.encode())
        or not check_password_hash(password_hash, auth.password or "")
    ):
        return (
            jsonify(error="Wrong staff username or password."),
            401,
            {"Cache-Control": "no-store"},
        )
    return None


def _pass_on(path):
    result = bill_service._forward(
        request.method,
        path,
        request.query_string.decode(),
        request.get_data() or None,
        request.content_type,
    )
    if result is None:
        return _error("Bill Service is unavailable. Try again shortly.", 503)
    status, content_type, body = result
    response = make_response(body, status)
    response.headers["Content-Type"] = content_type
    response.headers["Cache-Control"] = "no-store"
    return response


@api.route("/staff/bill/<path:path>", methods=["GET", "POST", "PUT", "DELETE"])
def staff_bill(path):
    if not BILL_PATH.fullmatch(path):
        return _error("Not found.", 404)
    if request.method != "GET" and request.headers.get(STAFF_HEADER) != "1":
        return _error("Missing staff request header.", 403)
    error = _staff_login_error()
    if error is not None:
        return error
    return _pass_on(path)


@api.get("/menu")
def guest_menu():
    return _pass_on("menu")
