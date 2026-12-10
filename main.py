
import asyncio
import logging
import os
import tempfile
from pathlib import Path

from telegram import Update
from telegram.constants import ChatAction
from telegram.error import TelegramError
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from links import extract_urls
from downloader import download_video


# =====================================
# SETTINGS
# =====================================

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()

MAX_URLS = 50
MAX_FILE_SIZE = 1000 * 1024 * 1024
DOWNLOAD_TIMEOUT = 300
MAX_CONCURRENT_DOWNLOADS = 2

REQUEST_COOLDOWN = 10

DOWNLOAD_SEMAPHORE = asyncio.Semaphore(
    MAX_CONCURRENT_DOWNLOADS
)

USER_TASKS = {}
USER_LAST_REQUEST = {}


# =====================================
# LOGGING
# =====================================

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

logger = logging.getLogger(__name__)


# =====================================
# START
# =====================================

async def start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await update.effective_message.reply_text(
        "Salam! Wideo ýükleýji bot taýýar.\n\n"
        "Goldanylýan platformalar:\n"
        "• YouTube\n"
        "• TikTok\n"
        "• Instagram\n"
        "• Facebook\n"
        "• X / Twitter\n"
        "• Reddit\n"
        "• Vimeo\n"
        "• Dailymotion\n"
        "• Twitch\n"
        "• Pinterest\n"
        "• Snapchat\n"
        "• Rumble\n"
        "• Bilibili\n"
        "• Beýleki goldanylýan saýtlaryň käbiri\n\n"
        "Wideo salgysyny iber.\n\n"
        f"Bir habarda iň köp {MAX_URLS} salgy.\n"
        "/help — kömek\n"
        "/cancel — ýüklemäni ýatyrmak\n\n"
        "Diňe köpçülige açyk we ýüklemäge "
        "rugsat berlen wideolary ulan."
    )


# =====================================
# HELP
# =====================================

async def help_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await update.effective_message.reply_text(
        "BOTYŇ ULANYLYŞY\n\n"
        "1. Goldanylýan saýtdan wideo salgysyny iber.\n"
        "2. Bot birnäçe ýükleme usulyny synap görer.\n"
        "3. Wideo Telegram arkaly iberiler.\n\n"
        "Çäkler:\n"
        f"• Bir habarda iň köp {MAX_URLS} salgy.\n"
        "• Bir faýl üçin iň köp 45 MB.\n"
        "• Ýükleme wagty iň köp 300 sekunt.\n"
        "• Bir wagtda iň köp 2 ýükleme.\n\n"
        "/cancel — häzirki nobaty ýatyrmak."
    )


# =====================================
# CANCEL
# =====================================

async def cancel(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    user_id = update.effective_user.id
    task = USER_TASKS.get(user_id)

    if task and not task.done():
        task.cancel()

        await update.effective_message.reply_text(
            "Ýükleme nobaty ýatyryldy."
        )
    else:
        await update.effective_message.reply_text(
            "Häzirki wagtda işjeň ýükleme ýok."
        )


# =====================================
# SEND VIDEO WITH DOCUMENT FALLBACK
# =====================================

async def send_downloaded_file(
    message,
    video: Path,
    index: int,
    total: int,
):
    try:
        with video.open("rb") as file:
            await message.reply_video(
                video=file,
                caption=f"Taýýar: {index}/{total}",
                read_timeout=120,
                write_timeout=120,
                connect_timeout=30,
            )

        return

    except TelegramError as error:
        logger.warning(
            "Telegram video upload failed: %s",
            error,
        )

    # Video hökmünde ibermek başa barmasa,
    # faýl görnüşinde ibermegi syna.

    with video.open("rb") as file:
        await message.reply_document(
            document=file,
            filename=video.name,
            caption=f"Taýýar (faýl): {index}/{total}",
            read_timeout=120,
            write_timeout=120,
            connect_timeout=30,
        )


# =====================================
# PROCESS VIDEO
# =====================================

async def process_url(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    url: str,
    index: int,
    total: int,
):
    message = update.effective_message

    await message.reply_text(
        f"({index}/{total}) Wideo ýüklenýär. "
        "Birnäçe usul synalyp bilner..."
    )

    try:
        async with DOWNLOAD_SEMAPHORE:

            with tempfile.TemporaryDirectory(
                prefix="video_bot_"
            ) as temp_dir:

                video = await download_video(
                    url=url,
                    folder=temp_dir,
                    max_file_size=MAX_FILE_SIZE,
                    timeout=DOWNLOAD_TIMEOUT,
                )

                await context.bot.send_chat_action(
                    chat_id=message.chat_id,
                    action=ChatAction.UPLOAD_VIDEO,
                )

                await send_downloaded_file(
                    message=message,
                    video=video,
                    index=index,
                    total=total,
                )

    except asyncio.CancelledError:
        raise

    except Exception as error:
        logger.warning(
            "Video processing failed: %s",
            error,
        )

        await message.reply_text(
            f"({index}/{total}) Wideo iberilip bilinmedi.\n"
            "Ähli ýükleme usullary synaldy, emma netije "
            "bolmady. Salgy elýetersiz ýa-da platforma "
            "tarapyndan çäklendirilen bolup biler."
        )


# =====================================
# DOWNLOAD QUEUE
# =====================================

async def run_queue(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    urls: list,
    user_id: int,
):
    message = update.effective_message
    total = len(urls)

    try:
        await message.reply_text(
            f"{total} sany salgy kabul edildi. "
            "Ýükleme başlaýar."
        )

        for index, url in enumerate(urls, start=1):
            await process_url(
                update=update,
                context=context,
                url=url,
                index=index,
                total=total,
            )

        await message.reply_text(
            "Nobatdaky wideolaryň işlenişi tamamlandy."
        )

    except asyncio.CancelledError:
        try:
            await message.reply_text(
                "Ýükleme nobaty ýatyryldy."
            )
        except Exception:
            pass

    except Exception:
        logger.exception("Queue error")

        try:
            await message.reply_text(
                "Iş wagtynda näsazlyk ýüze çykdy."
            )
        except Exception:
            pass

    finally:
        USER_TASKS.pop(user_id, None)


# =====================================
# MESSAGE HANDLER
# =====================================

async def handle_message(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    message = update.effective_message
    user_id = update.effective_user.id

    if not message or not message.text:
        return

    urls = extract_urls(message.text)

    if not urls:
        await message.reply_text(
            "Goldanylýan platformadan wideo salgysyny iber."
        )
        return

    if len(urls) > MAX_URLS:
        await message.reply_text(
            f"Bir habarda iň köp {MAX_URLS} "
            "salgy iberip bilersiň."
        )
        return

    previous = USER_TASKS.get(user_id)

    if previous and not previous.done():
        await message.reply_text(
            "Seniň öňki ýükleme nobatyň dowam edýär. "
            "/cancel bilen ony ýatyryp bilersiň."
        )
        return

    loop = asyncio.get_running_loop()
    now = loop.time()

    last_request = USER_LAST_REQUEST.get(
        user_id,
        0,
    )

    if now - last_request < REQUEST_COOLDOWN:
        await message.reply_text(
            "Täze nobat başlamazdan öň biraz garaş."
        )
        return

    USER_LAST_REQUEST[user_id] = now

    task = asyncio.create_task(
        run_queue(
            update=update,
            context=context,
            urls=urls,
            user_id=user_id,
        )
    )

    USER_TASKS[user_id] = task


# =====================================
# ERROR HANDLER
# =====================================

async def error_handler(
    update: object,
    context: ContextTypes.DEFAULT_TYPE,
):
    logger.error(
        "Telegram error: %s",
        context.error,
    )


# =====================================
# MAIN
# =====================================

def main():
    if not BOT_TOKEN:
        raise RuntimeError(
            "BOT_TOKEN Railway Variables bölüminde ýok."
        )

    application = (
        Application.builder()
        .token(BOT_TOKEN)
        .concurrent_updates(16)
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

    application.add_error_handler(
        error_handler
    )

    logger.info(
        "Multi-strategy video bot starting..."
    )

    application.run_polling(
        drop_pending_updates=True
    )


if __name__ == "__main__":
    main()
