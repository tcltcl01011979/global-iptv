"""Сбор записей из источников и обогащение метаданными iptv-org/database."""
import csv
import glob
import hashlib
import os
import re
import subprocess
import tempfile
import urllib.request

from .parse import parse_m3u

UA = "global-iptv-scanner/1.0"


def clone(url, workdir):
    path = os.path.join(workdir, hashlib.sha1(url.encode()).hexdigest()[:10])
    if not os.path.isdir(path):
        subprocess.run(["git", "clone", "-q", "--depth", "1", url, path], check=True, timeout=600)
    return path


def read_source(src, workdir):
    if src["type"] == "file":
        with open(src["url"], encoding="utf-8") as f:
            return [f.read()]
    if src["type"] == "git":
        root = clone(src["url"], workdir)
        texts = []
        for name in sorted(glob.glob(os.path.join(root, src["glob"]))):
            with open(name, encoding="utf-8", errors="replace") as f:
                texts.append(f.read())
        if not texts:
            raise RuntimeError("в репозитории не найдено плейлистов")
        return texts
    req = urllib.request.Request(src["url"], headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=90) as r:
        return [r.read(50_000_000).decode("utf-8", "replace")]


def load_database(url, workdir):
    root = os.path.join(clone(url, workdir), "data")

    def rows(name):
        with open(os.path.join(root, name), encoding="utf-8", newline="") as f:
            yield from csv.DictReader(f)

    channels = {r["id"]: r for r in rows("channels.csv")}
    feeds, logos = {}, {}
    for r in rows("feeds.csv"):
        feeds[(r["channel"], r["id"])] = r
        if r["is_main"] == "TRUE":
            feeds[(r["channel"], "")] = r
    for r in rows("logos.csv"):
        if r["in_use"] == "TRUE":
            logos.setdefault(r["channel"], r["url"])
    return channels, feeds, logos


def enrich(entry, source, db):
    channels, feeds, logos = db
    attrs = entry["attrs"]
    tvg_id = attrs.get("tvg-id", "")
    cid, _, feed_id = tvg_id.partition("@")
    ch = channels.get(cid, {})
    feed = feeds.get((cid, feed_id)) or feeds.get((cid, "")) or {}
    suffix = re.search(r"\.([a-z]{2})$", cid)
    country = ch.get("country") or (suffix.group(1).upper() if suffix else "")
    group = attrs.get("group-title", "")
    return {
        "name": entry["name"],
        "url": entry["url"],
        "source": source,
        "tvg_id": tvg_id,
        "country": "GB" if country == "UK" else country,
        "group": group,
        "language": feed.get("languages", "") or attrs.get("tvg-language", ""),
        "timezone": feed.get("timezones", ""),
        "region": feed.get("name", "") if feed_id else "",
        "categories": [c for c in ch.get("categories", "").split(";") if c],
        "logo": attrs.get("tvg-logo") or logos.get(cid, ""),
        "nsfw": ch.get("is_nsfw") == "TRUE",
    }


def collect(config, workdir=None):
    """Возвращает (записи, отчёт по источникам)."""
    workdir = workdir or tempfile.mkdtemp()
    db = load_database(config["database"], workdir)
    records, report, seen = [], [], set()
    for src in config["sources"]:
        if not src.get("enabled", True):
            continue
        info = {"name": src["name"], "url": src["url"], "entries": 0, "error": None}
        try:
            for text in read_source(src, workdir):
                for entry in parse_m3u(text):
                    key = (src["name"], entry["url"])  # удаляем только полный повтор
                    if key in seen:
                        continue
                    seen.add(key)
                    records.append(enrich(entry, src["name"], db))
                    info["entries"] += 1
        except Exception as e:  # один источник не должен ломать остальные
            info["error"] = f"{type(e).__name__}: {e}"
        report.append(info)
    return records, report
