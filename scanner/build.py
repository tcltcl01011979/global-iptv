"""Главный запуск: python -m scanner.build"""
import argparse
import datetime as dt
import gzip
import json
import os
import shutil

from .check import FAIL, OK, check_all
from .classify import ASIA, COUNTRIES, EUROPE, categories, is_adult
from .collect import collect

FAILS_TO_HIDE = 3


def load_state(path):
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {"urls": {}, "history": []}


def update_stat(stat, status, now):
    stat["checks"] = stat.get("checks", 0) + 1
    stat["last_check"] = now
    stat["status"] = status
    stat["recent"] = (stat.get("recent", "") + status[0])[-10:]
    if status == FAIL:
        stat["fails"] = stat.get("fails", 0) + 1
    else:
        stat["fails"] = 0
        if status == OK:
            stat["last_ok"] = now


def visible(stat):
    return stat.get("fails", 0) < FAILS_TO_HIDE


def clean(value):
    return str(value).replace('"', "'").replace("\r", " ").replace("\n", " ")


def m3u(records, epg=()):
    head = "#EXTM3U" + (f' x-tvg-url="{clean(",".join(epg))}"' if epg else "")
    lines = [head]
    for r in records:
        title = f'{r["name"]} [{r["source"]}]'
        lines.append(
            f'#EXTINF:-1 tvg-id="{clean(r["tvg_id"])}" tvg-logo="{clean(r["logo"])}" '
            f'group-title="{clean(r["cats"][0])}",{clean(title)}'
        )
        lines.append(r["url"])
    return "\n".join(lines) + "\n"


def playlists(records):
    out = {"playlist.m3u": [r for r in records if r["visible"]], "all.m3u": records}
    shown = out["playlist.m3u"]
    for code, name in COUNTRIES.items():
        out[f"{name}.m3u"] = [r for r in shown if r["country"] == code]
    out["Other.m3u"] = [r for r in shown if r["country"] not in COUNTRIES]
    out["Europe.m3u"] = [r for r in shown if r["country"] in EUROPE]
    out["Asia.m3u"] = [r for r in shown if r["country"] in ASIA]
    for cat in ("News", "Sport", "Football", "Movies", "Series", "Music", "Kids", "Documentary",
                "Education", "Entertainment", "Regional", "International"):
        out[f"{cat}.m3u"] = [{**r, "cats": [cat]} for r in shown if cat in r["cats"]]
    return out


def read_blocklist(path="config/blocklist.txt"):
    with open(path, encoding="utf-8") as f:
        return [l.strip() for l in f if l.strip() and not l.startswith("#")]


def run(config, state_path, outdir, do_check=True, records=None, report=None,
        blocked=(), checker=None):
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if records is None:
        records, report = collect(config)
    records = [r for r in records if not is_adult(r)
               and not any(b in r["url"] or b == r["tvg_id"] for b in blocked)]
    if not records:
        raise SystemExit("Не найдено ни одного канала: старые плейлисты не заменяются")

    state = load_state(state_path)
    old = state["urls"]
    urls = list(dict.fromkeys(r["url"] for r in records))
    # сначала давно не проверявшиеся
    urls.sort(key=lambda u: old.get(u, {}).get("last_check", ""))
    results = {}
    if do_check:
        results = check_all(urls, **({"checker": checker} if checker else {}))

    stats, restored, lost = {}, 0, 0
    for url in urls:
        stat = dict(old.get(url, {}))
        was = visible(stat)
        if url in results:
            update_stat(stat, results[url], now)
        restored += not was and visible(stat)
        lost += was and not visible(stat)
        stats[url] = stat

    for r in records:
        stat = stats[r["url"]]
        r["cats"] = categories(r)
        r["visible"] = visible(stat)
        r["status"] = stat.get("status", "unchecked")
        r["last_check"] = stat.get("last_check")

    added = len(set(urls) - set(old)) if old else len(urls)
    removed = len(set(old) - set(urls))
    change = {"time": now, "new_urls": added, "gone_from_sources": removed,
              "restored": restored, "hidden": lost}
    state = {"urls": stats, "history": ([change] + state["history"])[:120]}

    names = {}
    for r in records:
        key = r["tvg_id"] or r["name"].lower()
        names.setdefault(key, set()).add(r["url"])
    status = {
        "updated": now,
        "entries": len(records),
        "channels": len(names),
        "unique_urls": len(urls),
        "working": sum(s.get("status") == "ok" for s in stats.values()),
        "geo_restricted": sum(s.get("status") == "geo" for s in stats.values()),
        "failing": sum(s.get("status") == "fail" for s in stats.values()),
        "hidden": sum(not visible(s) for s in stats.values()),
        "unchecked": sum("status" not in s for s in stats.values()),
        "countries": len({r["country"] for r in records if r["country"]}),
        "sources": sum(not s["error"] for s in report),
        "alternative_streams": sum(len(v) - 1 for v in names.values()),
        "epg": config.get("epg_urls", []),
        "history": state["history"],
    }

    os.makedirs(outdir, exist_ok=True)
    lists = playlists(records)
    for name, items in lists.items():
        with open(os.path.join(outdir, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(m3u(items, config.get("epg_urls", [])))
    status["playlists"] = {n: len(v) for n, v in lists.items()}

    def dump(name, data):
        with open(os.path.join(outdir, name), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)

    dump("status.json", status)
    dump("sources.json", report)
    with gzip.open(os.path.join(outdir, "channels.json.gz"), "wt", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False)
    with open(os.path.join(outdir, "changelog.md"), "w", encoding="utf-8") as f:
        f.write("# История изменений\n\n" + "".join(
            f'- {c["time"]}: новых {c["new_urls"]}, исчезли из источников {c["gone_from_sources"]}, '
            f'восстановлены {c["restored"]}, скрыты {c["hidden"]}\n' for c in state["history"]))
    shutil.copy("web/index.html", os.path.join(outdir, "index.html"))
    os.makedirs(os.path.dirname(state_path) or ".", exist_ok=True)
    with gzip.open(state_path, "wt", encoding="utf-8") as f:
        json.dump(state, f)
    return status


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="public")
    ap.add_argument("--state", default="state/state.json.gz")
    ap.add_argument("--no-check", action="store_true")
    args = ap.parse_args()
    with open("config/sources.json", encoding="utf-8") as f:
        config = json.load(f)
    status = run(config, args.state, args.out, do_check=not args.no_check, blocked=read_blocklist())
    status.pop("history")
    print(json.dumps(status, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
