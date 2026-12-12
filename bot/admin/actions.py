import asyncio
import logging
import os
import shutil
import time
from pathlib import Path

import psutil
from telegram import Update # type: ignore
from telegram.ext import ContextTypes # type: ignore

# from typing import Optional
from bot.config.app import ADMIN_USER_ID
from bot.keyboards.main import get_main_keyboard_for_context
from bot.workers.queue import get_download_queue_stats

logger = logging.getLogger(__name__)


def build_system_info_text() -> str:
    uptime_seconds = 0.0
    try:
        uptime_seconds = float(Path("/proc/uptime").read_text().split()[0])
    except (OSError, ValueError, IndexError):
        uptime_seconds = max(0.0, time.time() - psutil.boot_time())

    uptime_days, uptime_remainder = divmod(int(uptime_seconds), 86400)
    uptime_hours, uptime_remainder = divmod(uptime_remainder, 3600)
    uptime_minutes = uptime_remainder // 60
    if uptime_days:
        uptime_text = f"{uptime_days}d {uptime_hours}h {uptime_minutes}m"
    elif uptime_hours:
        uptime_text = f"{uptime_hours}h {uptime_minutes}m"
    else:
        uptime_text = f"{uptime_minutes}m"

    cpu_usage = psutil.cpu_percent(interval=None)
    system_memory = psutil.virtual_memory()
    bot_memory = psutil.Process(os.getpid()).memory_info().rss

    disk_path = "/storage/audio"
    if not Path(disk_path).exists():
        disk_path = "/"
    disk = shutil.disk_usage(disk_path)
    disk_used_percent = round(disk.used / disk.total * 100, 1) if disk.total else 0.0

    queue_stats = get_download_queue_stats()

    return (
        "⚙️ <b>System Information</b>\n"
        f"Uptime: {uptime_text}\n"
        f"CPU Usage: {cpu_usage:.1f}%\n"
        f"Memory Usage: {system_memory.percent:.1f}% "
        f"(Bot RSS: {bot_memory / 1024 / 1024:.1f} MB)\n"
        f"Disk Space: {disk_used_percent:.1f}% used ({disk_path})\n"
        f"Active Downloads: {queue_stats['active']}/{queue_stats['workers']}\n"
        f"Queued Downloads: {queue_stats['queued']}"
    )

async def system_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_USER_ID:
        logger.warning(
            "Unauthorized /system attempt by user %s",
            update.effective_user.id
        )		
        return

    text = await asyncio.to_thread(build_system_info_text)
    await update.message.reply_text(
        text,
        parse_mode="HTML",
        disable_web_page_preview=True,
        reply_markup=get_main_keyboard_for_context(
            update.effective_user.id,
            context,
        ),
    )