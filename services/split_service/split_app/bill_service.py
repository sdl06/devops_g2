
"""HTTP client for Bill Service."""

import json
from http.client import HTTPConnection, HTTPSConnection
from urllib.parse import quote, urlsplit

from flask import current_app


def _bill(bill_id):
    """Return None on upstream failure; never accept a claim from stale cached data."""
    base = current_app.config["BILL_SERVICE_URL"].rstrip("/")
    if not base:
        return None

    try:
        parsed = urlsplit(base)

        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return None

        if parsed.username or parsed.password:
            return None

        connection_class = (
            HTTPSConnection if parsed.scheme == "https" else HTTPConnection
        )

        connection = connection_class(
            parsed.hostname,
            parsed.port,
            timeout=3,
        )

        path = f"{parsed.path.rstrip('/')}/bills/{quote(str(bill_id), safe='')}"

        try:
            connection.request("GET", path)
            response = connection.getresponse()

            if response.status != 200:
                return None

            return json.loads(response.read())
        finally:
            connection.close()

    except (OSError, ValueError):
        return None
