import subprocess
import sys
import textwrap
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

import scrapper
from storage import PlayerStore

ROOT = Path(__file__).resolve().parents[1]
PLAYER = {
    "player_id": "158023",
    "season": "fifa21",
    "url": "https://fifaindex.com/players/158023-lionel-messi/fifa21",
}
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


settings = scrapy_settings(None, [])
settings.update(DOWNLOAD_DELAY=0, AUTOTHROTTLE_ENABLED=False)
print("REASON", run_crawl(CrawlerProcess(settings), TinySpider))
"""


def crawl_local_server(tmp_path, blocks: int) -> subprocess.CompletedProcess:
    """Rastrea un servidor local que responde 429 `blocks` veces y después 200."""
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
    threading.Thread(target=server.serve_forever, daemon=True).start()
    script = tmp_path / "tiny_spider.py"
    script.write_text(textwrap.dedent(SPIDER), encoding="utf-8")
    try:
        return subprocess.run(
            [sys.executable, str(script), f"http://127.0.0.1:{server.server_port}/"],
            check=False,
            cwd=tmp_path,
            env={"PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1"},
            capture_output=True,
            text=True,
            timeout=30,
        )
    finally:
        server.shutdown()
        server.server_close()


def test_crawl_retries_after_429(tmp_path):
    result = crawl_local_server(tmp_path, blocks=1)

    assert result.returncode == 0, result.stderr
    assert "PARSED 200" in result.stdout
    assert "REASON finished" in result.stdout
    assert "ScrapyDeprecationWarning" not in result.stderr


def test_three_consecutive_blocks_stop_the_crawl(tmp_path):
    result = crawl_local_server(tmp_path, blocks=3)

    assert result.returncode == 0, result.stderr
    assert "REASON rate_limited" in result.stdout
    assert "ScrapyDeprecationWarning" not in result.stderr


def run_scrapper(monkeypatch, tmp_path, reason="finished", failed=False, args=()):
    """Ejecuta scrapper.main() sin red, simulando el resultado del crawl."""
    stats = SimpleNamespace(get_value=lambda key, default=None: reason)
    process = SimpleNamespace(
        bootstrap_failed=failed,
        create_crawler=lambda spider_cls: SimpleNamespace(stats=stats),
        crawl=lambda crawler, **kwargs: None,
        start=lambda: None,
    )
    monkeypatch.setattr(scrapper, "CrawlerProcess", lambda settings: process)
    monkeypatch.setattr(sys, "argv", ["scrapper.py", *args])
    monkeypatch.chdir(tmp_path)
    scrapper.main()


def add_player(tmp_path):
    store = PlayerStore(tmp_path / "players.sqlite3")
    store.upsert_urls([PLAYER])
    store.close()


@pytest.mark.parametrize("failed", [True, False])
def test_failed_or_empty_crawl_keeps_existing_output(monkeypatch, tmp_path, failed):
    output = tmp_path / "players_urls.csv"
    output.write_text("previo\n", encoding="utf-8")

    with pytest.raises(SystemExit) as error:
        run_scrapper(monkeypatch, tmp_path, failed=failed)

    assert error.value.code
    assert output.read_text(encoding="utf-8") == "previo\n"


def test_incomplete_crawl_exports_and_fails(monkeypatch, tmp_path):
    add_player(tmp_path)

    with pytest.raises(SystemExit) as error:
        run_scrapper(monkeypatch, tmp_path, reason="rate_limited")

    assert error.value.code
    assert PLAYER["url"] in (tmp_path / "players_urls.csv").read_text(encoding="utf-8")


LIST_RUNNER = """
import sys
from urllib.parse import urlsplit

import scrapper

base = sys.argv.pop(1)
original = scrapper.scrapy_settings


def fast_settings(*args, **kwargs):
    fast = {"DOWNLOAD_DELAY": 0, "AUTOTHROTTLE_ENABLED": False, "RETRY_TIMES": 0}
    return original(*args, **kwargs) | fast


class LocalSpider(scrapper.PlayerListSpider):
    allowed_domains = [urlsplit(base).hostname]

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.start_urls = [f"{base}/players/fifa21"]


scrapper.scrapy_settings = fast_settings
scrapper.PlayerListSpider = LocalSpider
scrapper.main()
"""


@pytest.mark.parametrize(
    ("status", "reason"), [(500, "page_failed"), (404, "page_failed"), (429, "rate_limited")]
)
def test_list_failure_is_reported_and_rerun_completes(tmp_path, status, reason):
    """Falla la página 3 de 4; al repetir se obtiene la lista completa."""
    broken = [True]

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            page = int(self.path.partition("page=")[2] or 1)
            code = 404 if self.path == "/robots.txt" else 200
            if page == 3 and broken[0]:
                code = status
            body = f'<a href="/players/{page}-jugador/fifa21">x</a>'
            if page < 4:
                body += f'<a href="?page={page + 1}">Next</a>'
            self.send_response(code)
            self.send_header("Content-Type", "text/html")
            self.send_header("Retry-After", "1")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body.encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    script = tmp_path / "runner.py"
    script.write_text(LIST_RUNNER, encoding="utf-8")

    def run():
        return subprocess.run(
            [sys.executable, str(script), f"http://127.0.0.1:{server.server_port}"],
            check=False,
            cwd=tmp_path,
            env={"PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1"},
            capture_output=True,
            text=True,
            timeout=30,
        )

    try:
        first = run()
        broken[0] = False
        second = run()
    finally:
        server.shutdown()
        server.server_close()

    assert first.returncode != 0
    assert reason in first.stderr
    assert "Traceback" not in first.stderr
    assert second.returncode == 0, second.stderr
    assert "{'pending': 4}" in second.stdout
