import importlib
import os
import tempfile
import unittest
import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from bot.admin.stats import html_text
from bot.db import db
from bot.downloaders.youtube import YouTubeDownloader
from bot.downloaders.base import DownloadContext
from bot.pipeline.postprocess import _split_audio_by_time
from bot.pipeline.delivery import deliver
from bot.pipeline.errors import PostProcessingFailed
from bot.transport import state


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

	def test_base_opts_accepts_no_context(self):
		opts = YouTubeDownloader()._base_opts(None)
		self.assertIn("cookiefile", opts)
		self.assertIn("extractor_args", opts)

	def test_dev_and_docker_database_mounts_are_consistent(self):
		root = Path(__file__).resolve().parents[1]
		dev = (root / "docker-compose.dev.yml").read_text()
		prod = (root / "docker-compose.yml").read_text()
		self.assertIn("./storage/db:/storage/db", dev)
		self.assertIn("./storage/db:/storage/db", prod)

	def test_transport_state_is_locked_for_updates(self):
		route = "test_concurrent_route"
		with patch("bot.transport.state.set_last_successful_route"):
			state.mark_success(route)
			state.mark_403(route)
			self.assertFalse(state.is_blocked(route))
			state.mark_success(route)
			self.assertFalse(state.is_blocked(route))


class AsyncReliabilityTests(unittest.IsolatedAsyncioTestCase):
	async def test_partial_delivery_tracks_sent_parts(self):
		ctx = DownloadContext(
			user_id=1,
			video_url="https://youtu.be/test",
			delivery_method="telegram_split",
			output_files=[Path("/tmp/part1.m4a"), Path("/tmp/part2.m4a")],
		)
		ctx.video_title = "Test"
		ctx.video_artist = "Artist"

		class Bot:
			async def send_audio(self, **kwargs):
				if ctx.delivered_parts == 0:
					ctx.delivered_parts = 1
					return
				raise RuntimeError("send failed")

		bot = Bot()
		with patch(
			"bot.pipeline.delivery._send_audio_telegram",
			side_effect=[None, RuntimeError("send failed")],
	 ):
			with self.assertRaises(Exception):
				await deliver(ctx, bot, 123)

		self.assertEqual(ctx.delivered_parts, 1)


if __name__ == "__main__":
	unittest.main()
