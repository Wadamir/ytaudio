import asyncio
import os
import logging
from collections import defaultdict, deque
from telegram import Bot  # type: ignore

from bot.workers.download_worker import process_job

DOWNLOAD_WORKERS = 2
MAX_PENDING_PER_USER = int(os.getenv("MAX_PENDING_PER_USER", "3"))


class FairDownloadQueue:
	def __init__(self, pending_per_user: int = 3):
		self.pending_per_user = pending_per_user
		self._queues: dict[int, deque] = defaultdict(deque)
		self._turn: deque[int] = deque()
		self._active: dict[int, int] = defaultdict(int)
		self._condition = asyncio.Condition()

	async def put(self, job: dict) -> bool:
		user_id = int(job["user_id"])
		async with self._condition:
			pending = len(self._queues[user_id]) + self._active[user_id]
			if pending >= self.pending_per_user:
				return False
			self._queues[user_id].append(job)
			if user_id not in self._turn:
				self._turn.append(user_id)
			self._condition.notify()
			return True

	async def get(self):
		async with self._condition:
			await self._condition.wait_for(lambda: bool(self._turn))
			while self._turn:
				user_id = self._turn.popleft()
				queue = self._queues.get(user_id)
				if queue:
					job = queue.popleft()
					self._active[user_id] += 1
					if queue:
						self._turn.append(user_id)
					else:
						self._queues.pop(user_id, None)
					return job
			return await self.get()

	async def task_done(self, job: dict) -> None:
		user_id = int(job["user_id"])
		async with self._condition:
			self._active[user_id] = max(0, self._active[user_id] - 1)
			self._condition.notify_all()

	def qsize(self) -> int:
		return sum(len(queue) for queue in self._queues.values())


download_queue = FairDownloadQueue(MAX_PENDING_PER_USER)
_worker_tasks: set[asyncio.Task] = set()
active_downloads = 0


def get_download_queue_stats() -> dict[str, int]:
	return {
		"active": active_downloads,
		"queued": download_queue.qsize(),
		"workers": DOWNLOAD_WORKERS,
	}


async def download_worker(worker_id: int, bot: Bot):
	global active_downloads
	logging.info(f"[worker {worker_id}] started")

	while True:
		job = await download_queue.get()
		active_downloads += 1
		try:
			logging.info(f"[worker {worker_id}] processing job")
			await process_job(job, bot)
		except Exception:
			logging.exception(f"[worker {worker_id}] job failed")
		finally:
			active_downloads -= 1
			await download_queue.task_done(job)


async def start_workers(bot: Bot):
	for i in range(DOWNLOAD_WORKERS):
		task = asyncio.create_task(download_worker(i + 1, bot), name=f"youtube-worker-{i + 1}")
		_worker_tasks.add(task)
		task.add_done_callback(_worker_tasks.discard)
