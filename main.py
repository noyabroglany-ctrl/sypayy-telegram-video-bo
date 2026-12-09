
import asyncio
import logging
import os
import re
import subprocess
import tempfile
from pathlib import Path

from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from links import extract_urls

# ==============================
# CONFIGURATION
# ==============================

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
BOT_OWNER_ID = os.getenv("BOT_OWNER_ID", "").strip()

MAX_URLS = 50
MAX_FILE_SIZE = 45 * 1024 * 1024
DOWNLOAD_TIMEOUT = 300
MAX_CONCURRENT_JOBS = 2

DOWNLOAD_SEMAPHORE = asyncio.Semaphore(MAX_CONCURRENT_JOBS)

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

logger = logging.getLogger(__name__)


# ==============================
# ACCESS CONTROL
# ==============================

def is_owner(update: Update) -> bool:
    if not update.effective_user:
        return False

    try:
        return update.effective_user.id == int(BOT_OWNER_ID)
    except (ValueError, TypeError):
        return False


async def deny_access(update: Update):
    if update.effective_message:
        await update.effective_message.reply_text(
            "Bu bot diňe eýesi tarapyndan ulanylyp bilner."
        )


# ==============================
# COMMANDS
# ==============================

async def start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    if not is_owner(update):
        await deny_access(update)
        return

    await update.effective_message.reply_text(
        "Salam! Wideo ýükleýji bot taýýar.\n\n"
        "TikTok, Instagram ýa-da YouTube açyk wideo "
        "salgysyny iber.\n\n"
        "Bir habarda 50-ä çenli salgy iberip bilersiň.\n"
        "/help — kömek\n"
        "/cancel — häzirki işleri ýatyrmak"
    )


async def help_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    if not is_owner(update):
        await deny_access(update)
        return

    await update.effective_message.reply_text(
        "Ulanylyşy:\n"
        "1. Wideo salgysyny iber.\n"
        "2. Bot ony ýüklemäge synanyşar.\n"
        "3. Wideo Telegram arkaly iberiler.\n\n"
        "Bir gezekde iň köp 50 salgy.\n"
        "Diňe köpçülige açyk we ýüklemäge rugsat berlen "
        "wideolar goldanylýar.\n\n"
        "/cancel — nobatdaky işleri ýatyrmak."
    )


async def cancel(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    if not is_owner(update):
        await deny_access(update)
        return

    task = context.user_data.get("download_task")

    if task and not task.done():
        task.cancel()
        await update.effective_message.reply_text(
            "Ýükleme işi ýatyryldy."
        )
    else:
        await update.effective_message.reply_text(
            "Häzirki wagtda işjeň ýükleme ýok."
        )


# ==============================
# DOWNLOAD
# ==============================

def download_video(url: str, folder: str) -> Path:
    output_template = str(
        Path(folder) / "%(title).100s.%(ext)s"
    )

    command = [
        "yt-dlp",
        "--no-warnings",
        "--no-playlist",
        "--no-progress",
        "--restrict-filenames",
        "--max-filesize",
        "45M",
        "-f",
        "best[ext=mp4]/best",
        "--merge-output-format",
        "mp4",
        "-o",
        output_template,
        url,
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=DOWNLOAD_TIMEOUT,
        check=False,
    )

    if result.returncode != 0:
        error = (result.stderr or result.stdout or "")[-1200:]
        raise RuntimeError(error or "Wideo ýüklenmedi.")

    files = [
        p for p in Path(folder).iterdir()
        if p.is_file() and p.suffix.lower() in {
            ".mp4", ".mkv", ".webm", ".mov"
        }
    ]

    if not files:
        raise RuntimeError("Wideo faýly tapylmady.")

    video = max(files, key=lambda p: p.stat().st_mtime)

    if video.stat().st_size > MAX_FILE_SIZE:
        raise RuntimeError(
            "Faýl Telegram üçin bellenen ölçegden uly."
        )

    return video


# ==============================
# PROCESS ONE URL
# ==============================

async def process_url(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    url: str,
    number: int,
    total: int,
):
    message = update.effective_message

    await message.reply_text(
        f"({number}/{total}) Wideo taýýarlanylýar..."
    )

    try:
        async with DOWNLOAD_SEMAPHORE:
            with tempfile.TemporaryDirectory(
                prefix="video_bot_"
            ) as temp_dir:

                video = await asyncio.to_thread(
                    download_video,
                    url,
                    temp_dir,
                )

                await context.bot.send_chat_action(
                    chat_id=message.chat_id,
                    action=ChatAction.UPLOAD_VIDEO,
                )

                with video.open("rb") as file:
                    await message.reply_video(
                        video=file,
                        caption=f"Taýýar: {number}/{total}",
                        read_timeout=120,
                        write_timeout=120,
                        connect_timeout=30,
                    )

    except asyncio.CancelledError:
        raise

    except subprocess.TimeoutExpired:
        await message.reply_text(
            f"({number}/{total}) Wagt gutardy. "
            "Bu wideo ýüklenmedi."
        )

    except Exception as error:
        logger.warning("Download failed: %s", error)

        await message.reply_text(
            f"({number}/{total}) Ýüklemek başartmady.\n"
            "Salgy nädogry, wideo elýetersiz ýa-da "
            "platforma tarapyndan goldanylmaýan bolup biler."
        )


# ==============================
# URL MESSAGE HANDLER
# ==============================

async def handle_message(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    if not is_owner(update):
        await deny_access(update)
        return

    message = update.effective_message

    if not message or not message.text:
        return

    urls = extract_urls(message.text)

    if not urls:
        await message.reply_text(
            "YouTube, TikTok ýa-da Instagram wideo "
            "salgysyny iber."
        )
        return

    if len(urls) > MAX_URLS:
        await message.reply_text(
            f"Bir gezekde iň köp {MAX_URLS} salgy iberip bilersiň."
        )
        return

    previous = context.user_data.get("download_task")

    if previous and not previous.done():
        await message.reply_text(
            "Öňki ýükleme işi heniz dowam edýär. "
            "/cancel bilen ony ýatyryp bilersiň."
        )
        return

    async def run_queue():
        total = len(urls)

        await message.reply_text(
            f"{total} sany wideo nobata goşuldy."
        )

        for index, url in enumerate(urls, start=1):
            await process_url(
                update,
                context,
                url,
                index,
                total,
            )

        await message.reply_text(
            "Ähli salgylaryň işlenişi tamamlandy."
        )

    task = asyncio.create_task(run_queue())
    context.user_data["download_task"] = task

    try:
        await task
    except asyncio.CancelledError:
        logger.info("Download queue cancelled.")
    finally:
        context.user_data.pop("download_task", None)


# ==============================
# ERROR HANDLER
# ==============================

async def error_handler(
    update: object,
    context: ContextTypes.DEFAULT_TYPE
):
    logger.error(
        "Telegram error: %s",
        context.error,
    )


# ==============================
# MAIN
# ==============================

def main():
    if not BOT_TOKEN:
        raise RuntimeError(
            "BOT_TOKEN Railway Variables bölüminde ýok."
        )

    if not BOT_OWNER_ID:
        raise RuntimeError(
            "BOT_OWNER_ID Railway Variables bölüminde ýok."
        )

    try:
        int(BOT_OWNER_ID)
    except ValueError:
        raise RuntimeError(
            "BOT_OWNER_ID san görnüşinde bolmaly."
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
        CommandHandler("cancel", cancel)
    )

    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_message,
        )
    )

    application.add_error_handler(error_handler)

    logger.info("Video bot starting...")

    application.run_polling(
        drop_pending_updates=True
    )


if __name__ == "__main__":
    main()
