import os
import re
import uuid
import asyncio
import logging
import tempfile

from pathlib import Path

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.error import TelegramError
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

from links import extract_urls
from downloader import get_video_info, download_video


logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

logger = logging.getLogger(__name__)

BOT_TOKEN = os.getenv("BOT_TOKEN")

MAX_URLS = 50
DOWNLOAD_SEMAPHORE = asyncio.Semaphore(2)

# Wideo salgylaryny düwmeler bilen baglanyşdyrmak üçin.
VIDEO_CACHE = {}


def format_duration(seconds):
    if not seconds:
        return "Näbelli"

    seconds = int(seconds)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)

    if hours:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"

    return f"{minutes:02d}:{seconds:02d}"


async def start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await update.message.reply_text(
        "Salam! Wideo salgysyny iber.\n\n"
        "Goldanylýan platformalar:\n"
        "YouTube, TikTok, Instagram, Facebook, "
        "X, Reddit, Vimeo we beýlekiler.\n\n"
        "YouTube salgysynda ilki wideo maglumatlary "
        "we saýlaw düwmeleri görkeziler."
    )


async def help_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await update.message.reply_text(
        "Ulanylyşy:\n"
        "1. Wideo salgysyny iber.\n"
        "2. Wideo maglumatlaryna garaş.\n"
        "3. Video ýa-da MP3 düwmesine bas.\n\n"
        "Bir habarda 50-e çenli salgyny iberip bolýar.\n"
        "Ýükleme mümkinçiligi platformanyň rugsatlaryna "
        "we serweriň elýeterliligine baglydyr."
    )


async def show_preview(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    url: str,
):
    message = update.effective_message

    status = await message.reply_text(
        "Wideo maglumatlary alynýar..."
    )

    try:
        info = await asyncio.to_thread(get_video_info, url)

        key = uuid.uuid4().hex[:12]
        VIDEO_CACHE[key] = url

        # Keşiň çäksiz ulalmagynyň öňüni al.
        while len(VIDEO_CACHE) > 500:
            VIDEO_CACHE.pop(next(iter(VIDEO_CACHE)))

        title = info["title"]
        duration = format_duration(info["duration"])

        caption = (
            f"🎬 {title}\n\n"
            f"⏱ Dowamlylygy: {duration}\n"
            f"Platforma: wideo çeşmesi"
        )

        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    "🎬 Video",
                    callback_data=f"dl:v:{key}",
                ),
                InlineKeyboardButton(
                    "🎵 MP3",
                    callback_data=f"dl:a:{key}",
                ),
            ]
        ])

        thumbnail = info.get("thumbnail")

        try:
            if thumbnail:
                await status.delete()
                await message.reply_photo(
                    photo=thumbnail,
                    caption=caption,
                    reply_markup=keyboard,
                )
            else:
                await status.edit_text(
                    caption,
                    reply_markup=keyboard,
                )
        except TelegramError:
            await status.edit_text(
                caption,
                reply_markup=keyboard,
            )

    except Exception as error:
        logger.warning(
            "Video information failed: %s",
            error,
        )

        await status.edit_text(
            "Wideo maglumatlaryny alyp bolmady.\n\n"
            "Sebäbi: maglumat çeşmesi jogap bermedi "
            "ýa-da platforma bu islegi kabul etmedi."
        )


async def download_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query
    await query.answer()

    try:
        _, _, media_type, key = query.data.split(":")
    except (ValueError, AttributeError):
        await query.message.reply_text(
            "Düwmäniň maglumatlary nädogry."
        )
        return

    url = VIDEO_CACHE.get(key)

    if not url:
        await query.message.reply_text(
            "Bu salgynyň wagty geçdi. Salgyny täzeden iber."
        )
        return

    media_name = "Video" if media_type == "v" else "MP3"

    status = await query.message.reply_text(
        f"{media_name} ýüklenýär. Garaş..."
    )

    try:
        async with DOWNLOAD_SEMAPHORE:
            with tempfile.TemporaryDirectory() as folder:
                file_path = await asyncio.to_thread(
                    download_video,
                    url,
                    folder,
                    "video" if media_type == "v" else "audio",
                )

                file_size = os.path.getsize(file_path)

                if file_size > 45 * 1024 * 1024:
                    raise RuntimeError(
                        "Faýl 45 MB çäginden uly."
                    )

                await status.edit_text(
                    f"{media_name} taýýar. Telegram-a iberilýär..."
                )

                with open(file_path, "rb") as file:
                    try:
                        if media_type == "v":
                            await query.message.reply_video(
                                video=file,
                                read_timeout=180,
                                write_timeout=180,
                                connect_timeout=30,
                            )
                        else:
                            await query.message.reply_audio(
                                audio=file,
                                read_timeout=180,
                                write_timeout=180,
                                connect_timeout=30,
                            )

                    except TelegramError:
                        file.seek(0)

                        await query.message.reply_document(
                            document=file,
                            read_timeout=180,
                            write_timeout=180,
                            connect_timeout=30,
                        )

        await status.delete()

    except Exception as error:
        logger.warning(
            "Video download failed: %s",
            error,
        )

        error_text = str(error).lower()

        if "sign in to confirm" in error_text:
            message = (
                "YouTube bu awtomatlaşdyrylan islegi kabul etmedi. "
                "Bu wideo häzir ýüklenip bilinmedi."
            )
        elif "ffmpeg" in error_text:
            message = (
                "MP3 taýýarlamak üçin FFmpeg tapylmady. "
                "Railway Dockerfile sazlamasyny barla."
            )
        else:
            message = (
                "Ýükleme şowsuz boldy.\n"
                "Railway Logs bölüminden doly sebäbini barla."
            )

        await status.edit_text(message)


async def handle_message(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    text = update.effective_message.text or ""
    urls = extract_urls(text)

    if not urls:
        await update.effective_message.reply_text(
            "Goldanylýan platformanyň wideo salgysyny iber."
        )
        return

    if len(urls) > MAX_URLS:
        await update.effective_message.reply_text(
            "Bir gezekde iň köp 50 sany salgy iberip bolýar."
        )
        urls = urls[:MAX_URLS]

    for url in urls:
        await show_preview(update, context, url)


async def error_handler(
    update: object,
    context: ContextTypes.DEFAULT_TYPE,
):
    logger.exception(
        "Telegram bot error:",
        exc_info=context.error,
    )


def main():
    if not BOT_TOKEN:
        raise RuntimeError(
            "BOT_TOKEN Railway Variables bölüminde ýok."
        )

    application = (
        Application.builder()
        .token(BOT_TOKEN)
        .build()
    )

    application.add_handler(
        CommandHandler("start", start)
    )

    application.add_handler(
        CommandHandler("help", help_command)
    )

    application.add_handler(
        CallbackQueryHandler(
            download_callback,
            pattern=r"^dl:[va]:",
        )
    )

    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_message,
        )
    )

    application.add_error_handler(error_handler)

    logger.info("Telegram video bot started.")

    application.run_polling(
        drop_pending_updates=True
    )


if __name__ == "__main__":
    main()