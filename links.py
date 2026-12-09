import re
from urllib.parse import urlparse

ALLOWED = {
    "youtube.com",
    "www.youtube.com",
    "youtu.be",
    "m.youtube.com",
    "tiktok.com",
    "www.tiktok.com",
    "instagram.com",
    "www.instagram.com",
}

def extract_urls(text):
    found = re.findall(r"https?://[^\s<>]+", text or "")
    result = []

    for url in found:
        url = url.rstrip(".,!?)]}")
        try:
            host = urlparse(url).hostname
            if host in ALLOWED and url not in result:
                result.append(url)
        except ValueError:
            continue

    return result
