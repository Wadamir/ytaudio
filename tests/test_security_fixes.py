import importlib
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from bot.admin.stats import html_text
from bot.db import db


class SecurityFixTests(unittest.TestCase):
	def test_dockerfile_and_dockerignore_exclude_cookies(self):
		root = Path(__file__).resolve().parents[1]
		dockerfile = (root / "Dockerfile").read_text()
		dockerignore = (root / ".dockerignore").read_text().splitlines()

		self.assertNotIn("COPY cookies.txt", dockerfile)
		self.assertIn("cookies.txt", dockerignore)
		self.assertIn("storage/auth/", dockerignore)

	def test_html_dynamic_text_is_escaped(self):
		self.assertEqual(
			html_text('<b>admin</b> & <a href="evil">user</a>'),
			"&lt;b&gt;admin&lt;/b&gt; &amp; &lt;a href=\"evil\"&gt;user&lt;/a&gt;",
		)

	def test_rolling_windows_use_fixed_iso_cutoffs(self):
		with tempfile.TemporaryDirectory() as tmp_dir:
			db_path = Path(tmp_dir) / "bot.sqlite3"
			with patch.object(db, "DB_PATH", db_path), patch.dict(
				os.environ,
				{"RESET_DB_ON_START": "true"},
			):
				db.init_db()
				now = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)

				with db.get_conn() as conn:
					conn.execute(
						"""
						INSERT OR IGNORE INTO plans (
							plan_id, name, daily_limit, max_subscriptions,
							priority, description, price_stars
						)
						VALUES (0, 'free', 0, 0, 0, '', 0)
						""",
					)
					conn.execute(
						"""
						INSERT OR IGNORE INTO users (
							user_id, registered_at, last_seen
						)
						VALUES (1, ?, ?)
						""",
						(now.isoformat(), now.isoformat()),
					)
					conn.execute(
						"""
						INSERT INTO downloads (
							user_id, video_url, video_id, duration_seconds,
							delivery_method, status, error_message,
							fallback_reason, created_at
						)
						VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
						""",
						(
							1,
							"https://youtu.be/old",
							"old",
							60,
							"failed",
							"failed",
							"old error",
							"failed",
							(now - timedelta(hours=25)).isoformat(),
						),
					)
					conn.execute(
						"""
						INSERT INTO downloads (
							user_id, video_url, video_id, duration_seconds,
							delivery_method, status, error_message,
							fallback_reason, created_at
						)
						VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
						""",
						(
							1,
							"https://youtu.be/new",
							"new",
							60,
							"failed",
							"failed",
							"new error",
							"failed",
							(now - timedelta(hours=23)).isoformat(),
						),
					)
					conn.commit()

				with patch("bot.db.db.utc_now", return_value=now):
					errors = db.get_failed_downloads_last_24h()

				self.assertEqual([item["error"] for item in errors], ["new error"])

	def test_socks_defaults_are_empty_when_not_configured(self):
		with patch.dict(
			os.environ,
			{
				"SOCKS_PROXY_PRIMARY": "",
				"SOCKS_PROXY_SECONDARY": "",
				"YT_PROXY_PRIMARY": "",
				"YT_PROXY_SECONDARY": "",
			},
			clear=False,
		):
			network = importlib.reload(__import__("bot.config.network", fromlist=["*"]))
			self.assertEqual(network.SOCKS_PROXY_PRIMARY, "")
			self.assertEqual(network.SOCKS_PROXY_SECONDARY, "")
			importlib.reload(network)


if __name__ == "__main__":
	unittest.main()
