"""HTTP client for the internal Bill Service."""

import json
from http.client import HTTPConnection, HTTPSConnection
from urllib.parse import quote, urlsplit

from flask import current_app


def _get(path):
    """Fetch read-only data from Bill Service over the internal network."""
    base = current_app.config["BILL_SERVICE_URL"].rstrip("/")
    if not base:
        return None

    try:
        parsed = urlsplit(base)

        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return None

        if parsed.username or parsed.password:
            return None

        connection_class = HTTPSConnection if parsed.scheme == "https" else HTTPConnection
        connection = connection_class(parsed.hostname, parsed.port, timeout=3)

        try:
            request_path = f"{parsed.path.rstrip('/')}/{path.lstrip('/')}"
            connection.request("GET", request_path)
            response = connection.getresponse()

            if response.status != 200:
                return None

            return json.loads(response.read())
        finally:
            connection.close()

    except (OSError, ValueError):
        return None


def _bill(bill_id):
    """Fetch a bill by ID."""
    return _get(f"bills/{quote(str(bill_id), safe='')}")


def _current_bill_for_table(table_id):
    """Fetch the current open bill for a table."""
    return _get(f"tables/{quote(str(table_id), safe='')}/current-bill")


def _forward(method, path, query="", body=None, content_type=None):
    """Send a staff request on to Bill Service over the internal network.

    Returns (status, content type, body) as Bill Service answered, or None if it
    could not be reached.
    """
    base = current_app.config["BILL_SERVICE_URL"].rstrip("/")
    if not base:
        return None

    try:
        parsed = urlsplit(base)

        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return None

        if parsed.username or parsed.password:
            return None

        connection_class = HTTPSConnection if parsed.scheme == "https" else HTTPConnection
        connection = connection_class(parsed.hostname, parsed.port, timeout=10)

        try:
            target = f"{parsed.path.rstrip('/')}/{path.lstrip('/')}"
            if query:
                target += f"?{query}"
            headers = {"Content-Type": content_type} if body and content_type else {}
            connection.request(method, target, body=body, headers=headers)
            response = connection.getresponse()
            return (
                response.status,
                response.getheader("Content-Type") or "application/json",
                response.read(),
            )
        finally:
            connection.close()

    except (OSError, ValueError):
        return None
