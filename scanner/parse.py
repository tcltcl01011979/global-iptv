"""Разбор M3U. Записи с DRM и подменой заголовков доступа пропускаются."""
import re
from urllib.parse import urlsplit

ATTR = re.compile(r'([\w-]+)="([^"]*)"')
EXTINF = re.compile(r'^#EXTINF:\s*-?[\d.]+((?:\s+[\w-]+="[^"]*")*)\s*,(.*)$')


def parse_m3u(text):
    entry, restricted = None, False
    for raw in text.lstrip("\ufeff").splitlines():
        line = raw.strip()
        if line.startswith("#EXTINF"):
            m = EXTINF.match(line)
            attrs = dict(ATTR.findall(m.group(1))) if m else {}
            name = (m.group(2) if m else line.rsplit(",", 1)[-1]).strip()
            entry = {"name": name, "attrs": attrs}
            restricted = any(k in attrs for k in ("http-referrer", "http-user-agent", "user-agent"))
        elif line.startswith(("#KODIPROP", "#EXTVLCOPT", "#EXTHTTP")):
            restricted = True
        elif line and not line.startswith("#"):
            if entry and not restricted and allowed_url(line):
                yield {**entry, "url": line}
            entry, restricted = None, False


def allowed_url(url):
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return False
    # логин/пароль в ссылке и DASH (обычно с DRM) не публикуем
    if "@" in parts.netloc or parts.path.lower().endswith(".mpd"):
        return False
    query = parts.query.lower()
    return not any(k in query for k in ("password=", "username="))
