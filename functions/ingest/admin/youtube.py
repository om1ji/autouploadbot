"""Канал YouTube по тому, что прислал человек: ID, ссылка или @handle."""

import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from html import unescape

CHANNEL_ID = re.compile(r"\b(UC[\w-]{22})\b")
HANDLE = re.compile(r"(?:youtube\.com/)?(@[\w.-]{3,})")
FEED = "https://www.youtube.com/feeds/videos.xml?channel_id={}"
FEED_ATTEMPTS = 5
OG_TITLE = re.compile(r'<meta property="og:title" content="([^"]*)"')
ATOM = {"a": "http://www.w3.org/2005/Atom"}
# на странице канала встречаются ID чужих каналов (рекомендации, коллаборации),
# поэтому доверяем только каноничной ссылке и мета-тегу самого канала
OWN_ID = (
    re.compile(
        r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"'
    ),
    re.compile(r'<meta itemprop="identifier" content="(UC[\w-]{22})"'),
)


class NotFound(ValueError):
    pass


def fetch_feed(channel_id: str) -> bytes | None:
    """Фид канала или None, если YouTube так и не отдал его.

    Фид YouTube иногда отвечает 404 и 500 даже живым каналам, поэтому
    спрашиваем несколько раз.
    """
    for attempt in range(FEED_ATTEMPTS):
        if attempt:
            time.sleep(1)
        try:
            with urllib.request.urlopen(FEED.format(channel_id), timeout=10) as response:
                return response.read()
        except urllib.error.HTTPError:
            continue
    return None

def channel_name(channel_id: str) -> str:
    """Имя канала; заодно проверка, что канал существует.

    Если фид не ответил, имя берём со страницы канала.
    """
    feed = fetch_feed(channel_id)
    if feed is None:
        return name_from_page(channel_id)
    author = ET.fromstring(feed).find("a:author/a:name", ATOM)
    return (author.text or channel_id).strip() if author is not None else channel_id

def name_from_page(channel_id: str) -> str:
    html = fetch_page(f"https://www.youtube.com/channel/{channel_id}", channel_id)
    # у несуществующего канала YouTube отдаёт 200, но без canonical и og:title
    canonical = OWN_ID[0].search(html)
    title = OG_TITLE.search(html)
    if not canonical or canonical.group(1) != channel_id or not title:
        raise NotFound(f"канала {channel_id} нет на YouTube — проверьте ID")
    return unescape(title.group(1)).strip() or channel_id

def fetch_page(url: str, what: str) -> str:
    request = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"}
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.read().decode(errors="replace")
    except urllib.error.HTTPError as error:
        raise NotFound(
            f"YouTube не отдал страницу {what} (HTTP {error.code})"
        ) from None

def id_from_handle(handle: str) -> str:
    html = fetch_page(f"https://www.youtube.com/{handle}", handle)
    for pattern in OWN_ID:
        if found := pattern.search(html):
            return found.group(1)
    # из AWS YouTube иногда отдаёт страницу согласия или проверку вместо канала
    raise NotFound(
        f"не смог прочитать ID канала {handle} со страницы YouTube. "
        "Пришлите ссылку вида youtube.com/channel/UC…"
    )


def resolve(text: str) -> tuple[str, str]:
    """(ID канала, имя) по ID, ссылке /channel/UC… или @handle."""
    text = text.strip()
    if found := CHANNEL_ID.search(text):
        channel_id = found.group(1)
    elif found := HANDLE.search(text):
        channel_id = id_from_handle(found.group(1))
    else:
        raise NotFound(
            "не похоже на канал YouTube. Пришлите ссылку youtube.com/@… или youtube.com/channel/UC…"
        )
    return channel_id, channel_name(channel_id)
