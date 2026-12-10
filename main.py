
import os
import uuid
import asyncio
import logging
import tempfile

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


# ---------------- CONFIGURATION ----------------

BOT_TOKEN = os.getenv("BOT_TOKEN")

MAX_URLS = 50
MAX_FILE_SIZE = 45 * 1024 * 1024
MAX_ACTIVE_DOWNLOADS = 2
CACHE_LIMIT = 500

DOWNLOAD_SEMAPHORE = asyncio.Semaphore(
    MAX_ACTIVE_DOWNLOADS
)

VIDEO_CACHE = {}
ACTIVE_DOWNLOADS = set()

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

logger = logging.getLogger(__name__)


# ---------------- HELPERS ----------------

def format_duration(seconds):
    if not seconds:
        return "Näbelli"

    seconds = int(seconds)

    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)

    if hours:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"

    return f"{minutes:02d}:{seconds:02d}"


def save_video_url(url):
    key = uuid.uuid4().hex[:12]

    VIDEO_CACHE[key] = url

    while len(VIDEO_CACHE) > CACHE_LIMIT:
        oldest_key = next(iter(VIDEO_CACHE))
        VIDEO_CACHE.pop(oldest_key, None)

    return key


# ---------------- COMMANDS ----------------

async def start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await update.effective_message.reply_text(
        "Salam!\n\n"
        "Wideo salgysyny iber.\n"
        "Bot ilki wideo maglumatlaryny görkezer.\n\n"
        "Soňra Video ýa-da MP3 düwmesini saýlap bilersiň.\n\n"
        "50-e çenli salgyny bir habarda iberip bolýar."
    )


async def help_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await update.effective_message.reply_text(
        "Ulanylyşy:\n\n"
        "1. YouTube ýa-da beýleki goldanylýan platformanyň "
        "salgysyny iber.\n"
        "2. Wideo maglumatlaryna garaş.\n"
        "3. Video ýa-da MP3 düwmesine bas.\n\n"
        "Ýükleme platformanyň elýeterliligine we "
        "rugsatlaryna baglydyr."
    )


# ---------------- VIDEO PREVIEW ----------------

async def show_preview(
    update: Update,
    url: str,
):
    message = update.effective_message

    status = await message.reply_text(
        "Wideo maglumatlary alynýar..."
    )

    try:
        info = await asyncio.to_thread(
            get_video_info,
            url,
        )

        key = save_video_url(url)

        title = info.get("title", "Wideo")
        duration = format_duration(
            info.get("duration")
        )

        caption = (
            f"🎬 {title}\n\n"
            f"⏱ Dowamlylygy: {duration}"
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

        if thumbnail:
            try:
                await status.delete()

                await message.reply_photo(
                    photo=thumbnail,
                    caption=caption,
                    reply_markup=keyboard,
                )

                return

            except TelegramError:
                logger.warning(
                    "Thumbnail could not be sent."
                )

        await status.edit_text(
            caption,
            reply_markup=keyboard,
        )

    except Exception:
        logger.exception(
            "Video information failed."
        )

        await status.edit_text(
            "Wideo maglumatlaryny alyp bolmady.\n"
            "Platforma wagtlaýyn elýeterli däl ýa-da "
            "islegi kabul etmedi."
        )


# ---------------- SEND FILE ----------------

async def send_file(
    message,
    file_path,
    media_type,
):
    with open(file_path, "rb") as file:

        if media_type == "v":
            try:
                await message.reply_video(
                    video=file,
                    read_timeout=180,
                    write_timeout=180,
                    connect_timeout=30,
                )

                return

            except TelegramError:
                logger.warning(
                    "Video sending failed. Trying document."
                )

                file.seek(0)

        await message.reply_document(
            document=file,
            read_timeout=180,
            write_timeout=180,
            connect_timeout=30,
        )


# ---------------- DOWNLOAD CALLBACK ----------------

async def download_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query

    await query.answer()

    try:
        _, media_type, key = query.data.split(":")

    except (ValueError, AttributeError):
        await query.message.reply_text(
            "Düwmäniň maglumatlary nädogry."
        )
        return

    url = VIDEO_CACHE.get(key)

    if not url:
        await query.message.reply_text(
            "Salgynyň wagty geçdi. Täzeden iber."
        )
        return

    download_id = f"{query.from_user.id}:{key}"

    if download_id in ACTIVE_DOWNLOADS:
        await query.message.reply_text(
            "Bu wideo eýýäm ýüklenýär."
        )
        return

    ACTIVE_DOWNLOADS.add(download_id)

    media_name = (
        "Video" if media_type == "v"
        else "MP3"
    )

    status = await query.message.reply_text(
        f"{media_name} ýüklenýär..."
    )

    try:
        async with DOWNLOAD_SEMAPHORE:

            with tempfile.TemporaryDirectory() as folder:

                file_path = await asyncio.to_thread(
                    download_video,
                    url,
                    folder,
                    "video" if media_type == "v"
                    else "audio",
                )

                file_size = os.path.getsize(
                    file_path
                )

                if file_size <= 0:
                    raise RuntimeError(
                        "Faýl boş."
                    )

                if file_size > MAX_FILE_SIZE:
                    raise RuntimeError(
                        "Faýl 45 MB çäginden uly."
                    )

                await status.edit_text(
                    f"{media_name} taýýar. "
                    "Telegram-a iberilýär..."
                )

                await send_file(
                    query.message,
                    file_path,
                    media_type,
                )

        await status.delete()

    except Exception as error:

        logger.exception(
            "Video download failed: %s",
            error,
        )

        error_text = str(error).lower()

        if "sign in to confirm" in error_text:
            response = (
                "YouTube awtomatlaşdyrylan islegi "
                "kabul etmedi. Bu wideony häzir alyp bolmady."
            )

        elif "ffmpeg" in error_text:
            response = (
                "FFmpeg tapylmady. Railway Dockerfile "
                "sazlamasyny barla."
            )

        elif "max-filesize" in error_text:
            response = (
                "Faýl bellenen ölçeg çäginden uly."
            )

        else:
            response = (
                "Ýükleme şowsuz boldy.\n"
                "Railway Logs bölüminde sebäbini barla."
            )

        try:
            await status.edit_text(response)

        except TelegramError:
            await query.message.reply_text(response)

    finally:
        ACTIVE_DOWNLOADS.discard(download_id)


# ---------------- MESSAGE HANDLER ----------------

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
            "Bir habarda iň köp 50 salgy kabul edilýär."
        )

        urls = urls[:MAX_URLS]

    for url in urls:
        await show_preview(
            update,
            url,
        )


# ---------------- ERROR HANDLER ----------------

async def error_handler(
    update: object,
    context: ContextTypes.DEFAULT_TYPE,
):
    logger.error(
        "Telegram application error",
        exc_info=context.error,
    )


# ---------------- MAIN ----------------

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

    application.add_error_handler(
        error_handler
    )

    logger.info(
        "Telegram video bot started."
    )

    application.run_polling(
        drop_pending_updates=True
    )


if __name__ == "__main__":
    main()
