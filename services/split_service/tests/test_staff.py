import base64
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from split_app import create_app
from split_app.models import db
from werkzeug.security import generate_password_hash

UI = "https://frontend.example.com"


def basic(username, password):
    token = base64.b64encode(f"{username}:{password}".encode()).decode()
    return {"Authorization": f"Basic {token}"}


class StaffProxyTest(unittest.TestCase):
    """Staff requests passed on to the Bill Service behind the staff login."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret",
                "SQLALCHEMY_DATABASE_URI": "sqlite:///"
                + str(Path(self.directory.name) / "test.db"),
                "STAFF_USERNAME": "staff",
                "STAFF_PASSWORD_HASH": generate_password_hash("correct-password"),
                "CORS_ORIGIN": UI,
            }
        )
        with self.app.app_context():
            db.create_all()
        self.addCleanup(self.directory.cleanup)
        self.addCleanup(self._close_database)
        self.client = self.app.test_client()
        self.login = basic("staff", "correct-password")

        self.forward = patch(
            "split_app.bill_service._forward",
            return_value=(200, "application/json", b'[{"id": 1, "name": "Table 1"}]'),
        )
        self.forwarded = self.forward.start()
        self.addCleanup(self.forward.stop)

    def _close_database(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()

    def test_get_with_login_is_passed_on(self):
        response = self.client.get("/api/staff/bill/tables", headers=self.login)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, [{"id": 1, "name": "Table 1"}])
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.forwarded.assert_called_once_with("GET", "tables", "", None, None)

    def test_query_string_is_passed_on(self):
        self.client.get("/api/staff/bill/bills?status=open", headers=self.login)
        self.forwarded.assert_called_once_with("GET", "bills", "status=open", None, None)

    def test_write_with_login_and_header_is_passed_on_without_csrf_token(self):
        self.forwarded.return_value = (201, "application/json", b'{"id": 2}')
        response = self.client.post(
            "/api/staff/bill/tables",
            json={"name": "Table 2"},
            headers={**self.login, "X-EasyPay-Staff": "1"},
        )
        self.assertEqual(response.status_code, 201)
        method, path, query, body, content_type = self.forwarded.call_args.args
        self.assertEqual((method, path, query), ("POST", "tables", ""))
        self.assertEqual(body, b'{"name": "Table 2"}')
        self.assertEqual(content_type, "application/json")

    def test_bill_service_status_and_errors_are_kept(self):
        self.forwarded.return_value = (409, "application/json", b'{"error": "Bill is closed."}')
        response = self.client.post(
            "/api/staff/bill/bills/7/open", headers={**self.login, "X-EasyPay-Staff": "1"}
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json, {"error": "Bill is closed."})

    def test_delete_with_no_content_is_passed_on(self):
        self.forwarded.return_value = (204, "application/json", b"")
        response = self.client.delete(
            "/api/staff/bill/tables/3", headers={**self.login, "X-EasyPay-Staff": "1"}
        )
        self.assertEqual(response.status_code, 204)

    def test_write_without_staff_header_is_refused(self):
        response = self.client.post(
            "/api/staff/bill/tables", json={"name": "Table 2"}, headers=self.login
        )
        self.assertEqual(response.status_code, 403)
        self.forwarded.assert_not_called()

    def test_missing_or_wrong_login_is_refused(self):
        for headers in ({}, basic("staff", "wrong"), basic("someone", "correct-password")):
            response = self.client.get("/api/staff/bill/tables", headers=headers)
            self.assertEqual(response.status_code, 401)
            self.assertNotIn("WWW-Authenticate", response.headers)
        self.forwarded.assert_not_called()

    def test_login_not_configured_is_a_clear_error(self):
        self.app.config["STAFF_PASSWORD_HASH"] = ""
        response = self.client.get("/api/staff/bill/tables", headers=self.login)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json, {"error": "Staff login is not configured."})

    def test_only_staff_resources_can_be_reached(self):
        for path in ("health", "docs", "tables/../health", "bills/1%2F..", "menu"):
            response = self.client.get(f"/api/staff/bill/{path}", headers=self.login)
            self.assertEqual(response.status_code, 404, path)
        self.forwarded.assert_not_called()

    def test_bill_service_down_is_a_503(self):
        self.forwarded.return_value = None
        response = self.client.get("/api/staff/bill/tables", headers=self.login)
        self.assertEqual(response.status_code, 503)
        self.assertIn("error", response.json)

    def test_cors_preflight_allows_the_staff_headers_for_the_ui_only(self):
        preflight = {
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization, x-easypay-staff",
        }
        response = self.client.options(
            "/api/staff/bill/tables", headers={**preflight, "Origin": UI}
        )
        self.assertEqual(response.headers["Access-Control-Allow-Origin"], UI)
        self.assertIn("Authorization", response.headers["Access-Control-Allow-Headers"])
        self.assertIn("X-EasyPay-Staff", response.headers["Access-Control-Allow-Headers"])

        response = self.client.options(
            "/api/staff/bill/tables", headers={**preflight, "Origin": "https://evil.example.com"}
        )
        self.assertNotIn("Access-Control-Allow-Origin", response.headers)

    def test_guest_menu_is_public(self):
        self.forwarded.return_value = (200, "application/json", b'[{"name": "Curry"}]')
        response = self.client.get("/api/menu")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, [{"name": "Curry"}])
        self.forwarded.assert_called_once_with("GET", "menu", "", None, None)


if __name__ == "__main__":
    unittest.main()
