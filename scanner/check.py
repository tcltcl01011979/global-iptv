"""Проверка потоков: HTTP, структура M3U8, получение видеоданных."""
import concurrent.futures as cf
import time
import urllib.error
import urllib.request
from urllib.parse import urljoin

from .parse import allowed_url

UA = "Mozilla/5.0 (SmartTV) global-iptv-scanner/1.0"
OK, GEO, FAIL = "ok", "geo", "fail"


def fetch(url, timeout, limit):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read(1024)
        # целиком читаем только плейлисты; для видео достаточно первых байт
        if data.lstrip(b"\xef\xbb\xbf \r\n").startswith(b"#EXTM3U"):
            data += r.read(limit)
        return r.geturl(), r.headers.get("Content-Type", ""), data


def check_stream(url, timeout=10, depth=0):
    try:
        final, ctype, data = fetch(url, timeout, 512_000)
        head = data.lstrip(b"\xef\xbb\xbf \r\n")
        if head.startswith(b"#EXTM3U"):
            uris = [l.strip() for l in head.decode("utf-8", "replace").splitlines()
                    if l.strip() and not l.startswith("#")]
            if not uris or depth > 2:
                return FAIL
            # в обычном плейлисте берём последний сегмент, в master первый вариант
            uri = uris[0] if b"#EXT-X-STREAM-INF" in head else uris[-1]
            target = urljoin(final, uri)
            return check_stream(target, timeout, depth + 1) if allowed_url(target) else FAIL
        if len(data) < 188 or head[:1] == b"<" or ctype.startswith(("text/", "application/json")):
            return FAIL
        return OK
    except urllib.error.HTTPError as e:
        # 403/451 с сервера в США часто означает ограничение по стране
        return GEO if e.code in (403, 451) else FAIL
    except Exception:
        return FAIL


def check_all(urls, workers=100, budget=3 * 3600, checker=check_stream):
    """Проверяет URL по очереди; что не успели за budget секунд, остаётся без результата."""
    results, deadline = {}, time.monotonic() + budget

    def one(u):
        if time.monotonic() > deadline:
            return u, None
        return u, checker(u)

    with cf.ThreadPoolExecutor(max_workers=workers) as pool:
        for url, status in pool.map(one, urls):
            if status:
                results[url] = status
    return results
