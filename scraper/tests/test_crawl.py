import os
import signal
import subprocess
import sys
import textwrap
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from pages import page_html

import crawl
from store import Store

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).parent / "fixtures" / "list_fc26.html"

SPIDER = """
import sys

import scrapy
from scrapy.crawler import CrawlerProcess

from pipeline_common import run_crawl, scrapy_settings


class TinySpider(scrapy.Spider):
    name = "tiny"
    start_urls = [sys.argv[1]]

    def parse(self, response):
        print("PARSED", response.status)


settings = scrapy_settings()
settings.update(DOWNLOAD_DELAY=0, AUTOTHROTTLE_ENABLED=False)
print("REASON", run_crawl(CrawlerProcess(settings), TinySpider))
"""

RUNNER = """
import sys
from urllib.parse import urlsplit

import crawl

crawl.BASE_URL = sys.argv.pop(1)
crawl.PlayerListSpider.allowed_domains = [urlsplit(crawl.BASE_URL).hostname]
original = crawl.scrapy_settings
crawl.scrapy_settings = lambda: original() | {
    "DOWNLOAD_DELAY": 0, "AUTOTHROTTLE_ENABLED": False, "RETRY_TIMES": 0,
    "RATE_LIMIT_RETRIES": 0,
}
crawl.main()
"""


class Site:
    """Servidor local: `pages` asigna a cada número de página (estado, HTML)."""

    def __init__(self):
        self.pages = {}
        self.requested = []
        self.hang = threading.Event()
        self.release = threading.Event()
        site = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                url = urlsplit(self.path)
                if url.path == "/robots.txt":
                    return self.reply(404, "")
                page = int(url.query.partition("page=")[2] or 1)
                site.requested.append(page)
                status, body = site.pages[page]
                if status == "hang":
                    site.hang.set()
                    site.release.wait(30)
                    return None
                return self.reply(status, body)

            def reply(self, status, body):
                data = body.encode()
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Retry-After", "1")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def serve(self, *pages, total=None, ovr=None):
        """Publica una lista completa; cada argumento son los ids de una página."""
        total = total or sum(len(ids) for ids in pages)
        self.pages = {
            n: (200, page_html(ids, n, len(pages), total, ovr=ovr))
            for n, ids in enumerate(pages, 1)
        }
        self.requested = []

    def close(self):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def site():
    server = Site()
    yield server
    server.close()


def start(tmp_path, code, *args) -> subprocess.Popen:
    script = tmp_path / "runner.py"
    script.write_text(textwrap.dedent(code), encoding="utf-8")
    env = {
        "PYTHONPATH": str(ROOT),
        "PYTHONDONTWRITEBYTECODE": "1",
        "DATABASE_URL": os.environ.get("DATABASE_URL", ""),
    }
    return subprocess.Popen(
        [sys.executable, str(script), *args],
        cwd=tmp_path,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def finish(process: subprocess.Popen):
    stdout, stderr = process.communicate(timeout=30)
    return process.returncode, stdout, stderr


def run(tmp_path, site, *args):
    return finish(start(tmp_path, RUNNER, site.url, "--season", "fc26", *args))


def rows(store, query):
    return [tuple(row) for row in store.connection.execute(query).fetchall()]


RUNS = (
    "SELECT kind, reason, attempts, pages_done, players_seen, players_new, players_changed, "
    "players_removed FROM crawl_runs ORDER BY id"
)
PAGES = (range(1, 51), range(51, 101), range(101, 111))


@pytest.mark.parametrize(("blocks", "reason"), [(1, "finished"), (3, "rate_limited")])
def test_rate_limit_middleware(tmp_path, blocks, reason):
    """Un 429 se reintenta; tres seguidos detienen el crawl."""
    statuses = [429] * blocks

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            robots = self.path == "/robots.txt"
            status = 404 if robots else statuses.pop() if statuses else 200
            self.send_response(status)
            if status == 429:
                self.send_header("Retry-After", "1")
            self.send_header("Content-Length", "0")
            self.end_headers()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/"
        code, stdout, stderr = finish(start(tmp_path, SPIDER, url))
    finally:
        server.shutdown()
        server.server_close()

    assert code == 0, stderr
    assert f"REASON {reason}" in stdout
    assert "ScrapyDeprecationWarning" not in stderr


def test_full_runs_track_history_and_removals(tmp_path, store, site):
    site.serve(*PAGES)
    code, _, stderr = run(tmp_path, site)
    assert code == 0, stderr
    assert rows(store, RUNS) == [("list", "finished", 1, 3, 110, 110, 0, 0)]

    # Cambia la nota del 1 y desaparece el 110.
    site.serve(range(1, 51), range(51, 101), range(101, 110), ovr={1: 85})
    code, _, stderr = run(tmp_path, site)
    assert code == 0, stderr
    assert rows(store, RUNS)[1] == ("list", "finished", 1, 3, 109, 0, 1, 1)
    assert rows(store, "SELECT player_id FROM players WHERE removed_at IS NOT NULL") == [(110,)]
    history = "SELECT count(*) FROM player_rating_history WHERE player_id = "
    assert rows(store, history + "1") == [(2,)]
    assert rows(store, history + "2") == [(1,)]

    # Reaparece: se quita la marca.
    site.serve(*PAGES, ovr={1: 85})
    assert run(tmp_path, site)[0] == 0
    assert rows(store, "SELECT count(*) FROM players WHERE removed_at IS NOT NULL") == [(0,)]


@pytest.mark.parametrize(
    ("status", "reason"),
    [(500, "page_failed"), (429, "rate_limited"), (403, "rate_limited"), (200, "parse_error")],
)
def test_failed_page_closes_the_run(tmp_path, store, site, status, reason):
    site.serve(*PAGES)
    site.pages[3] = (status, "<html></html>")

    code, _, stderr = run(tmp_path, site)

    assert code != 0
    assert "Traceback" not in stderr
    assert rows(store, RUNS) == [("list", reason, 1, 2, 100, 100, 0, 0)]
    assert rows(store, "SELECT next_url FROM crawl_runs") == [(f"{site.url}/players/fc26?page=3",)]


def test_resumed_run_continues_and_never_marks_removals(tmp_path, store, site):
    site.serve(*PAGES)
    assert run(tmp_path, site)[0] == 0
    site.serve(*PAGES)
    site.pages[3] = (500, "")
    assert run(tmp_path, site)[0] != 0

    # Entre intentos las páginas se desplazan: el 100 reaparece y el 101 no se ve.
    site.serve(range(1, 51), range(51, 101), [100, *range(102, 111)], total=110)
    code, _, stderr = run(tmp_path, site)

    assert code == 0, stderr
    assert site.requested == [3]
    assert rows(store, RUNS)[1] == ("list", "finished", 2, 3, 109, 0, 0, 0)
    assert rows(store, "SELECT count(*) FROM players WHERE removed_at IS NOT NULL") == [(0,)]


def test_short_list_is_incomplete_and_removes_nothing(tmp_path, store, site):
    site.serve(range(1, 51), [51, 52])
    assert run(tmp_path, site)[0] == 0
    site.serve(range(1, 51), total=52)

    code, _, _ = run(tmp_path, site)

    assert code != 0
    assert rows(store, RUNS)[1][:2] == ("list", "incomplete_list")
    assert rows(store, "SELECT count(*) FROM players WHERE removed_at IS NOT NULL") == [(0,)]


def test_redirect_to_another_edition_stores_nothing(tmp_path, store, site):
    site.pages = {1: (200, page_html(range(1, 4), season="fc27"))}

    code, _, _ = run(tmp_path, site)

    assert code != 0
    assert rows(store, RUNS) == [("list", "parse_error", 1, 0, 0, 0, 0, 0)]
    assert rows(store, "SELECT count(*) FROM players") == [(0,)]


def test_limit_is_a_sample_that_removes_nothing(tmp_path, store, site):
    site.serve(*PAGES)

    code, _, stderr = run(tmp_path, site, "--limit", "60")

    assert code == 0, stderr
    assert site.requested == [1, 2]
    assert rows(store, RUNS) == [("sample", "finished", 1, 2, 60, 60, 0, 0)]


def test_lock_refuses_a_second_crawl(tmp_path, store, site):
    assert store.lock()

    code, _, stderr = run(tmp_path, site)

    assert code == 0
    assert "ya hay un crawl en curso" in stderr
    assert rows(store, RUNS) == []


def test_sigterm_closes_the_run_and_it_can_be_resumed(tmp_path, store, site):
    site.serve(*PAGES)
    site.pages[2] = ("hang", "")
    process = start(tmp_path, RUNNER, site.url, "--season", "fc26")
    assert site.hang.wait(20)

    process.send_signal(signal.SIGTERM)
    code, _, stderr = finish(process)

    assert code != 0, stderr
    assert rows(store, RUNS) == [("list", "shutdown", 1, 1, 50, 50, 0, 0)]


def test_orphan_run_is_closed_as_interrupted_and_resumed(store):
    first = store.open_run("fc26", "list", "manual")
    other = store.open_run("fifa21", "list", "manual")
    assert rows(store, "SELECT reason FROM crawl_runs ORDER BY id") == [("interrupted",), (None,)]

    store.finish_run(other.id, "parse_error")

    assert store.open_run("fc26", "list", "schedule").id == first.id
    assert Store().lock()


def test_from_file_is_a_sample_without_network(store, monkeypatch):
    monkeypatch.setattr(crawl, "CrawlerProcess", None)

    crawl.main(["--season", "fifa26", "--from-file", str(FIXTURE)])

    assert rows(store, RUNS) == [("sample", "finished", 1, 1, 3, 3, 0, 0)]
    assert rows(store, "SELECT name FROM players WHERE name_search = 'kylian mbappe'") == [
        ("Kylian Mbappé",)
    ]


def test_from_file_of_another_season_fails(store):
    with pytest.raises(SystemExit) as error:
        crawl.main(["--season", "fc25", "--from-file", str(FIXTURE)])

    assert error.value.code
    assert rows(store, RUNS)[0][:2] == ("sample", "parse_error")
