import re
from urllib.parse import urlparse

URL_PATTERN = re.compile(r"https?://[^\s<>]+")

ALLOWED_DOMAINS = {
    "youtube.com", "youtu.be",
    "tiktok.com",
    "instagram.com",
    "facebook.com", "fb.watch",
    "x.com", "twitter.com",
    "reddit.com", "redd.it",
    "vimeo.com",
    "dailymotion.com",
    "twitch.tv",
    "pinterest.com", "pin.it",
    "snapchat.com",
    "rumble.com",
    "bilibili.com", "b23.tv",
    "streamable.com",
    "loom.com",
    "ted.com",
    "likee.video",
    "kwai.com",
    "vk.com",
    "ok.ru",
}


def is_allowed_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return False

        host = (parsed.hostname or "").lower().rstrip(".")

        return any(
            host == domain or host.endswith("." + domain)
            for domain in ALLOWED_DOMAINS
        )
    except Exception:
        return False


def extract_urls(text: str) -> list[str]:
    if not text:
        return []

    found = URL_PATTERN.findall(text)
    result = []
    seen = set()

    for url in found:
        url = url.rstrip(".,!?;:)]}'\"")

        if is_allowed_url(url) and url not in seen:
            seen.add(url)
            result.append(url)

    return result