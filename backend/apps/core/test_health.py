from unittest.mock import patch

from django.db import OperationalError
from django.test import TestCase


class HealthLiveEndpointTests(TestCase):
    def test_live_returns_200_without_auth_and_no_store(self):
        response = self.client.get("/api/health/live/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")

    def test_live_remains_200_when_database_is_unavailable(self):
        with patch(
            "hms.health.connection.cursor",
            side_effect=OperationalError("DB down"),
        ):
            response = self.client.get("/api/health/live/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")

    def test_live_rejects_post(self):
        response = self.client.post("/api/health/live/")
        self.assertEqual(response.status_code, 405)


class HealthReadyEndpointTests(TestCase):
    def test_ready_returns_200_when_database_reachable(self):
        response = self.client.get("/api/health/ready/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "database": "ok"})
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")

    def test_ready_returns_generic_503_without_leaking_db_details(self):
        secret_msg = "FATAL: password authentication failed for user secret_user at internal-db"
        with patch(
            "hms.health.connection.cursor",
            side_effect=OperationalError(secret_msg),
        ):
            response = self.client.get("/api/health/ready/")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json(),
            {"status": "unavailable", "database": "unavailable"},
        )
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")
        body = response.content.decode("utf-8").lower()
        for leaked in ("fatal", "password", "secret_user", "internal-db", "operationalerror"):
            self.assertNotIn(leaked, body)

    def test_ready_rejects_post(self):
        response = self.client.post("/api/health/ready/")
        self.assertEqual(response.status_code, 405)
