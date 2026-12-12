# bot/pipeline/delivery.py
import logging
from pathlib import Path

from telegram import Bot  # type: ignore
from telegram.error import TelegramError  # type: ignore

from bot.downloaders.base import DownloadContext
from .errors import DeliveryFailed, DeliveryUnsupportedMethod

from bot.config.bot import (
    BOT_USERNAME,
    BOT_CAPTION_PREFIX,
)

logger = logging.getLogger(__name__)


async def _send_audio_telegram(bot: Bot, chat_id: int, file: Path, title: str = "", performer: str = "", duration: int = 0, caption: str = ""):
    try:
        with file.open("rb") as f:
            await bot.send_audio(
                chat_id=chat_id, 
                audio=f, 
                title=title, 
                performer=performer, 
                duration=duration,
                caption=caption,
            )
    except TelegramError as e:
        cause = e.__cause__
        logger.warning(
            "[delivery] Telegram send_audio failed (%s; cause=%s)",
            type(e).__name__,
            type(cause).__name__ if cause else "none",
        )
        raise DeliveryFailed(f"Telegram delivery failed: {e}") from e


async def deliver(ctx: DownloadContext, bot: Bot, chat_id: int):
    bot_caption = f"{BOT_CAPTION_PREFIX} {BOT_USERNAME}"
    if not ctx.output_files:
        raise DeliveryFailed("No output files to deliver")

    if ctx.delivery_method == "telegram" or ctx.delivery_method == "telegram_split":
        for index, part in enumerate(ctx.output_files, start=1):
            ctx.delivered_parts = index - 1
            part_title = ctx.video_title
            part_duration = (
                int(ctx.duration_seconds / len(ctx.output_files))
                if ctx.duration_seconds
                else 0
            )
            if len(ctx.output_files) > 1:
                part_index = ctx.output_files.index(part) + 1
                part_title = f"Part {part_index}/{len(ctx.output_files)} - {ctx.video_title}"
            await _send_audio_telegram(
                bot, 
                chat_id, 
                part, 
                title=part_title, 
                performer=ctx.video_artist, 
                duration=part_duration,
                caption=bot_caption
            )
            ctx.delivered_parts = index

    elif ctx.delivery_method == "link":
        raise DeliveryFailed("Link delivery not implemented")

    else:
        raise DeliveryUnsupportedMethod(f"Unsupported delivery method: {ctx.delivery_method}")
