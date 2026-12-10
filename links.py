
import re
from urllib.parse import urlparse


ALLOWED_DOMAINS = {
    "youtube.com",
    "youtu.be",
    "tiktok.com",
    "instagram.com",
    "facebook.com",
    "fb.watch",
    "x.com",
    "twitter.com",
    "reddit.com",
    "redd.it",
    "vimeo.com",
    "dailymotion.com",
    "twitch.tv",
    "pinterest.com",
    "pin.it",
    "snapchat.com",
    "rumble.com",
    "bilibili.com",
    "b23.tv",
    "streamable.com",
    "loom.com",
    "ted.com",
    "likee.video",
    "kwai.com",
    "vk.com",
    "ok.ru",
}


def is_allowed_host(host: str) -> bool:
    if not host:
        return False

    host = host.lower().rstrip(".")

    return any(
        host == domain
        or host.endswith("." + domain)
        for domain in ALLOWED_DOMAINS
    )


def extract_urls(text: str):
    found = re.findall(
        r"https?://[^\s<>]+",
        text or "",
        flags=re.IGNORECASE,
    )

    result = []

    for url in found:
        url = url.rstrip(".,!?)]}'\"")

        try:
            parsed = urlparse(url)

            if parsed.scheme not in {"http", "https"}:
                continue

            if not is_allowed_host(parsed.hostname):
                continue

            if url not in result:
                result.append(url)

        except (ValueError, TypeError):
            continue

    return result
