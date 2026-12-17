import tempfile
import unittest
from pathlib import Path

from click.testing import CliRunner

from fastapi.testclient import TestClient

from app import create_app
from app.cli import cli
from app.db import connect
from tests.helpers import create_test_database


class CliTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.app = create_app({
            "TESTING": True,
            "APP_ENV": "testing",
            "DATABASE_URL": create_test_database(self),
            "ADMIN_API_KEY": "test-admin-key",
            "CORS_ORIGINS": "http://localhost:3000",
        })
        self.runner = CliRunner()

    def invoke(self, args):
        return self.runner.invoke(cli, args, obj=self.app.state.config)

    def tearDown(self):
        self.temp.cleanup()

    def test_prunes_expired_auth_tokens(self):
        client = TestClient(self.app)
        client.post("/api/auth/register", json={
            "email": "user@example.com",
            "password": "password123",
            "display_name": "tester",
        })
        client.post("/api/auth/login", json={
            "email": "user@example.com",
            "password": "password123",
        })
        with connect(self.app.state.config["DATABASE_URL"]) as db:
            db.execute(
                "UPDATE auth_tokens SET expires_at = '2000-01-01T00:00:00+00:00'"
            )

        result = self.invoke(["prune-auth-tokens"])
        self.assertEqual(result.exit_code, 0)
        self.assertIn("1개", result.output)
        with connect(self.app.state.config["DATABASE_URL"]) as db:
            count = db.execute("SELECT COUNT(*) AS n FROM auth_tokens").fetchone()["n"]
        self.assertEqual(count, 0)

    def test_prunes_old_login_attempts(self):
        with connect(self.app.state.config["DATABASE_URL"]) as db:
            db.execute(
                "INSERT INTO login_attempts VALUES ('old', 5, 1), ('recent', 1, 9999999999)"
            )
        result = self.invoke(["prune-login-attempts"])
        self.assertEqual(result.exit_code, 0)
        self.assertIn("1개", result.output)
        with connect(self.app.state.config["DATABASE_URL"]) as db:
            keys = [row["attempt_key"] for row in db.execute("SELECT attempt_key FROM login_attempts")]
        self.assertEqual(keys, ["recent"])


if __name__ == "__main__":
    unittest.main()
