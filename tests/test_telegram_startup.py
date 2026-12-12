import unittest
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

from telegram.error import NetworkError

from bot.main import (
	initialize_application_with_retries,
	sync_cookie_files_by_mtime,
)


class TelegramStartupTests(unittest.IsolatedAsyncioTestCase):
	def test_syncs_newer_root_cookies_to_auth_file(self):
		with tempfile.TemporaryDirectory() as tmp_dir:
			root = Path(tmp_dir) / "root-cookies.txt"
			auth = Path(tmp_dir) / "auth-cookies.txt"
			auth.write_text("old")
			auth.touch()
			root.write_text("new")
			root.touch()

			auth_time = auth.stat().st_mtime_ns
			root_time = root.stat().st_mtime_ns
			if root_time <= auth_time:
				import os
				os.utime(root, ns=(auth_time + 1_000_000, auth_time + 1_000_000))

			with patch("bot.main.YTDLP_INITIAL_COOKIES_PATH", root), patch(
				"bot.main.YTDLP_COOKIES_PATH",
				auth,
			):
				sync_cookie_files_by_mtime()

			self.assertEqual(auth.read_text(), "new")

	async def test_retries_network_error_and_initializes(self):
		class FlakyApplication:
			def __init__(self):
				self.attempts = 0

			async def initialize(self):
				self.attempts += 1
				if self.attempts == 1:
					raise NetworkError("temporary connection failure")

		app = FlakyApplication()
		with patch("bot.main.asyncio.sleep", new_callable=AsyncMock) as sleep:
			await initialize_application_with_retries(app)

		self.assertEqual(app.attempts, 2)
		sleep.assert_awaited_once_with(1)

	async def test_surfaces_network_error_after_retry_limit(self):
		class UnavailableApplication:
			def __init__(self):
				self.attempts = 0

			async def initialize(self):
				self.attempts += 1
				raise NetworkError("connection unavailable")

		app = UnavailableApplication()
		with patch("bot.main.asyncio.sleep", new_callable=AsyncMock) as sleep:
			with self.assertRaises(NetworkError):
				await initialize_application_with_retries(app)

		self.assertEqual(app.attempts, 3)
		self.assertEqual(sleep.await_count, 2)


if __name__ == "__main__":
	unittest.main()
