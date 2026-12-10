
import asyncio
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

FORMATS = [
    "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
    "b[height<=720][ext=mp4]/b[height<=720]/b",
    "b[ext=mp4]/b",
    "b",
]

VIDEO_EXTENSIONS = {
    ".mp4",
    ".mkv",
    ".webm",
    ".mov",
}


async def _run_attempt(
    url: str,
    folder: Path,
    format_selector: str,
    timeout: int,
    max_size_mb: int,
):
    folder.mkdir(parents=True, exist_ok=True)

    output_template = str(
        folder / "%(id)s.%(ext)s"
    )

    command = [
        "yt-dlp",
        "--no-warnings",
        "--no-playlist",
        "--no-progress",
        "--restrict-filenames",
        "--socket-timeout", "25",
        "--retries", "3",
        "--fragment-retries", "3",
        "--extractor-retries", "3",
        "--file-access-retries", "3",
        "--concurrent-fragments", "2",
        "--max-filesize", f"{max_size_mb}M",
        "-f", format_selector,
        "--merge-output-format", "mp4",
        "-o", output_template,
        url,
    ]

    process = await asyncio.create_subprocess_exec(
        *command,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    try:
        stdout, stderr = await asyncio.wait_for(
            process.communicate(),
            timeout=timeout,
        )

    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        raise RuntimeError("Download attempt timeout")

    except asyncio.CancelledError:
        process.kill()
        await process.wait()
        raise

    if process.returncode != 0:
        error = stderr.decode(
            "utf-8",
            errors="replace",
        )[-1200:]

        raise RuntimeError(
            error or "Download attempt failed"
        )

    files = [
        path for path in folder.iterdir()
        if path.is_file()
        and path.suffix.lower() in VIDEO_EXTENSIONS
    ]

    if not files:
        raise RuntimeError("Downloaded video not found")

    video = max(
        files,
        key=lambda path: path.stat().st_mtime,
    )

    if video.stat().st_size <= 0:
        raise RuntimeError("Downloaded file is empty")

    if video.stat().st_size > max_size_mb * 1024 * 1024:
        raise RuntimeError("Video exceeds size limit")

    return video


async def download_video(
    url: str,
    folder: str,
    max_file_size: int = 45 * 1024 * 1024,
    timeout: int = 300,
):
    base_folder = Path(folder)
    base_folder.mkdir(parents=True, exist_ok=True)

    max_size_mb = max(
        1,
        max_file_size // (1024 * 1024),
    )

    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    errors = []

    for index, format_selector in enumerate(
        FORMATS,
        start=1,
    ):
        remaining = deadline - loop.time()

        if remaining <= 0:
            break

        attempt_folder = (
            base_folder / f"attempt_{index}"
        )

        try:
            logger.info(
                "Download strategy %s/%s",
                index,
                len(FORMATS),
            )

            video = await _run_attempt(
                url=url,
                folder=attempt_folder,
                format_selector=format_selector,
                timeout=min(120, max(1, int(remaining))),
                max_size_mb=max_size_mb,
            )

            return video

        except asyncio.CancelledError:
            raise

        except Exception as error:
            logger.warning(
                "Download strategy %s failed: %s",
                index,
                error,
            )

            errors.append(str(error))

    raise RuntimeError(
        "Ähli ýükleme usullary şowsuz boldy."
    )
