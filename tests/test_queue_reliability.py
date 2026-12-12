import asyncio
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from bot.db import db
from bot.downloaders.youtube import YouTubeDownloader
from bot.workers.queue import FairDownloadQueue


class QueueReliabilityTests(unittest.IsolatedAsyncioTestCase):
	async def test_fair_queue_limits_and_rotates_users(self):
		queue = FairDownloadQueue(pending_per_user=2)
		await queue.put({"user_id": 1, "url": "1a"})
		await queue.put({"user_id": 1, "url": "1b"})
		self.assertFalse(await queue.put({"user_id": 1, "url": "1c"}))
		await queue.put({"user_id": 2, "url": "2a"})

		first = await queue.get()
		second = await queue.get()
		self.assertEqual(first["user_id"], 1)
		self.assertEqual(second["user_id"], 2)

	def test_duration_normalization_rejects_malformed_values(self):
		self.assertEqual(YouTubeDownloader.normalize_duration(3601), 3601)
		self.assertEqual(YouTubeDownloader.normalize_duration(3601.0), 3601)
		self.assertIsNone(YouTubeDownloader.normalize_duration(True))
		self.assertIsNone(YouTubeDownloader.normalize_duration(-1))
		self.assertIsNone(YouTubeDownloader.normalize_duration("3601"))
		self.assertIsNone(YouTubeDownloader.normalize_duration(float("inf")))
		self.assertIsNone(YouTubeDownloader.normalize_duration(float("nan")))


class DatabaseReliabilityTests(unittest.TestCase):
	def setUp(self):
		self.temp_dir = tempfile.TemporaryDirectory()
		self.db_patcher = patch.object(
			db,
			"DB_PATH",
			Path(self.temp_dir.name) / "bot.sqlite3",
		)
		self.db_patcher.start()
		db.init_db()

	def tearDown(self):
		self.db_patcher.stop()
		self.temp_dir.cleanup()

	def test_stale_reservations_are_cleaned(self):
		with db.get_conn() as conn:
			conn.execute(
				"INSERT OR IGNORE INTO users (user_id, registered_at, last_seen) VALUES (?, ?, ?)",
				(1, datetime.now(timezone.utc).isoformat(), datetime.now(timezone.utc).isoformat()),
			)
			conn.execute(
				"""
				INSERT OR IGNORE INTO download_reservations (
					user_id, video_url, created_at
				)
				VALUES (?, ?, ?)
				""",
				(1, "https://youtu.be/stale", "2020-01-01T00:00:00+00:00"),
			)
			conn.commit()

		self.assertGreaterEqual(db.cleanup_stale_download_reservations(), 1)

	def test_donation_charge_id_is_idempotent(self):
		with db.get_conn() as conn:
			conn.execute(
				"INSERT OR IGNORE INTO users (user_id, registered_at, last_seen) VALUES (?, ?, ?)",
				(1, datetime.now(timezone.utc).isoformat(), datetime.now(timezone.utc).isoformat()),
			)
			conn.commit()

		first = db.log_donation(
			user_id=1,
			amount=100,
			payload="donate_100",
			telegram_charge_id="charge-unique",
		)
		second = db.log_donation(
			user_id=1,
			amount=100,
			payload="donate_100",
			telegram_charge_id="charge-unique",
		)

		self.assertTrue(first)
		self.assertFalse(second)
		with db.get_conn() as conn:
			count = conn.execute(
				"SELECT COUNT(*) FROM donations WHERE telegram_charge_id = ?",
				("charge-unique",),
			).fetchone()[0]
		self.assertEqual(count, 1)


if __name__ == "__main__":
	unittest.main()
