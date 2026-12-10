import os
import glob
from pathlib import Path

import yt_dlp


MAX_FILE_SIZE = 45 * 1024 * 1024


def get_video_info(url: str) -> dict:
    options = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "socket_timeout": 25,
        "extractor_retries": 2,
    }

    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(url, download=False)

    if not info:
        raise RuntimeError("Wideo maglumatlary tapylmady.")

    return {
        "title": info.get("title") or "Wideo",
        "thumbnail": info.get("thumbnail"),
        "duration": info.get("duration"),
        "webpage_url": info.get("webpage_url") or url,
    }


def download_video(
    url: str,
    folder: str,
    media_type: str = "video",
) -> str:

    output_template = os.path.join(folder, "%(title).80s.%(ext)s")

    options = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "socket_timeout": 25,
        "retries": 3,
        "fragment_retries": 3,
        "extractor_retries": 2,
        "outtmpl": output_template,
        "max_filesize": 45 * 1024 * 1024,
    }

    if media_type == "audio":
        options.update({
            "format": "bestaudio/best",
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }],
        })
    else:
        options.update({
            "format": (
                "best[ext=mp4]/"
                "best"
            ),
            "merge_output_format": "mp4",
        })

    with yt_dlp.YoutubeDL(options) as ydl:
        ydl.download([url])

    files = [
        path for path in glob.glob(os.path.join(folder, "*"))
        if os.path.isfile(path)
        and not path.endswith((".jpg", ".png", ".webp", ".part"))
    ]

    if not files:
        raise RuntimeError("Ýüklenen faýl tapylmady.")

    files.sort(key=os.path.getmtime, reverse=True)
    result = files[0]

    size = os.path.getsize(result)

    if size == 0:
        raise RuntimeError("Ýüklenen faýl boş.")

    if size > MAX_FILE_SIZE:
        Path(result).unlink(missing_ok=True)
        raise RuntimeError(
            "Faýl Telegram üçin bellenen 45 MB çäginden uly."
        )

    return result