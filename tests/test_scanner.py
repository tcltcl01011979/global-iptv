import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from scanner.build import run
from scanner.check import check_stream
from scanner.parse import parse_m3u


class Handler(BaseHTTPRequestHandler):
    pages = {
        "/master.m3u8": b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nmedia.m3u8\n",
        "/media.m3u8": b"#EXTM3U\n#EXTINF:4,\nseg.ts\n",
        "/seg.ts": b"G" * 1000,
        "/page": b"<html>" + b" " * 500,
    }

    def do_GET(self):
        body = self.pages.get(self.path)
        self.send_response(200 if body else 403 if self.path == "/geo" else 404)
        self.send_header("Content-Type", "text/html" if self.path == "/page" else "video/mp2t")
        self.end_headers()
        self.wfile.write(body or b"")

    def log_message(self, *a):
        pass


def rec(url, source="a", name="Ch", nsfw=False, country="UZ"):
    return {"name": name, "url": url, "source": source, "tvg_id": "Ch.uz", "country": country,
            "group": "", "categories": ["news"], "logo": "", "nsfw": nsfw}


class ParseTest(unittest.TestCase):
    def test_attrs_and_restrictions(self):
        text = ('#EXTM3U\n#EXTINF:-1 tvg-id="A.ru" group-title="x, y",A, one\nhttp://h/a.m3u8\n'
                '#EXTINF:-1 http-referrer="http://x",B\nhttp://h/b.m3u8\n'
                '#EXTINF:-1,C\n#KODIPROP:license\nhttp://h/c.m3u8\n'
                '#EXTINF:-1,D\nhttp://u:p@h/d.m3u8\n#EXTINF:-1,E\nhttp://h/e.mpd\n'
                '#EXTINF:-1,F\nhttp://h/get.php?username=1&password=2\n')
        items = list(parse_m3u(text))
        self.assertEqual([i["name"] for i in items], ["A, one"])


class CheckTest(unittest.TestCase):
    def test_statuses(self):
        os.environ["no_proxy"] = "127.0.0.1"
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            got = [check_stream(base + p) for p in ("/master.m3u8", "/geo", "/nope", "/page")]
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(got, ["ok", "geo", "fail", "fail"])


class BuildTest(unittest.TestCase):
    def test_alternatives_hide_restore(self):
        with tempfile.TemporaryDirectory() as d:
            status = {"v": "fail"}

            def go():
                return run({}, f"{d}/s.json.gz", f"{d}/out",
                           records=[rec("http://h/1"), rec("http://h/2", "b"), rec("http://h/x", nsfw=True)],
                           report=[{"error": None}],
                           checker=lambda u: "ok" if u.endswith("1") else status["v"])

            def count():
                with open(f"{d}/out/Uzbekistan.m3u", encoding="utf-8") as f:
                    return f.read().count("#EXTINF")

            s = go()
            self.assertEqual((s["entries"], s["alternative_streams"], count()), (2, 1, 2))
            go()
            self.assertEqual(go()["hidden"], 1)
            self.assertEqual(count(), 1)
            status["v"] = "ok"
            self.assertEqual(go()["history"][0]["restored"], 1)
            self.assertEqual(count(), 2)
            with open(f"{d}/out/status.json", encoding="utf-8") as f:
                self.assertEqual(json.load(f)["working"], 2)


if __name__ == "__main__":
    unittest.main()
