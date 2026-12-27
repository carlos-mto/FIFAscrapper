"""Rastrea la lista de jugadores de una temporada y la guarda en PostgreSQL."""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
from pathlib import Path
from typing import ClassVar

import scrapy
from scrapy.crawler import CrawlerProcess
from scrapy.exceptions import CloseSpider
from scrapy.http import HtmlResponse

from parsing import ParseError, page_number, parse_list_page
from pipeline_common import normalise_season, run_crawl, scrapy_settings
from store import Store

BASE_URL = "https://fifaindex.com"


class PlayerListSpider(scrapy.Spider):
    name = "player_list"
    allowed_domains: ClassVar[list[str]] = ["fifaindex.com", "www.fifaindex.com"]

    def __init__(
        self,
        season: str,
        store: Store,
        run_id: int,
        start_url: str,
        limit: int,
        result: dict,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.season = season
        self.store = store
        self.run_id = run_id
        self.start_url = start_url
        self.limit = limit
        self.result = result
        self.seen = 0

    async def start(self):
        yield self.request(self.start_url, page_number(self.start_url))

    def request(self, url: str, page: int) -> scrapy.Request:
        return scrapy.Request(url, errback=self.page_failed, dont_filter=True, meta={"page": page})

    def page_failed(self, failure):
        """Sin una página no se conoce la siguiente: la lista quedaría incompleta."""
        response = getattr(failure.value, "response", None)
        blocked = response is not None and response.status in {403, 429}
        self.result["error"] = f"{failure.request.url}: {failure.value!r}"
        self.logger.error("Falló la página %s", self.result["error"])
        raise CloseSpider("rate_limited" if blocked else "page_failed")

    def parse(self, response):
        try:
            page = parse_list_page(response, self.season)
            if page.page != response.meta["page"]:
                raise ParseError(f"se pidió la página {response.meta['page']} y llegó {page.page}")
        except ParseError as error:
            self.result["error"] = f"{response.url}: {error}"
            self.logger.error("Página no válida %s", self.result["error"])
            raise CloseSpider("parse_error") from None

        if self.limit:
            del page.rows[self.limit - self.seen :]
        self.store.save_page(self.run_id, self.season, page)
        self.seen += len(page.rows)

        if page.next_url is None or (self.limit and self.seen >= self.limit):
            self.result["complete"] = True
        else:
            yield self.request(page.next_url, page.page + 1)


def crawl_site(store: Store, run_id: int, season: str, start_url: str, limit: int):
    """Devuelve el motivo de cierre y el detalle del error, si lo hubo."""
    result = {"complete": False, "error": None}

    def stop(signum, frame):
        from twisted.internet import reactor

        # Dentro del reactor no hay ninguna transacción a medias. Se sale sin esperar
        # a Scrapy, que puede estar dormido varios minutos tras un 429.
        def close():
            try:
                store.finish_run(run_id, "shutdown")
            finally:
                logging.shutdown()
                os._exit(1)

        reactor.callFromThread(close)

    process = CrawlerProcess(scrapy_settings())
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    reason = run_crawl(
        process,
        PlayerListSpider,
        season=season,
        store=store,
        run_id=run_id,
        start_url=start_url,
        limit=limit,
        result=result,
    )
    if reason == "finished" and not result["complete"]:
        # Excepción en un callback, redirección fuera del sitio, robots.txt...
        reason = "page_failed"
        result["error"] = result["error"] or "la lista no llegó a su última página"
    return reason, result["error"]


def ingest_file(store: Store, run_id: int, season: str, path: Path):
    """Carga una página guardada, sin red."""
    response = HtmlResponse(url=f"{BASE_URL}/players/{season}", body=path.read_bytes())
    try:
        page = parse_list_page(response, season)
    except ParseError as error:
        return "parse_error", f"{path}: {error}"
    store.save_page(run_id, season, page)
    return "finished", None


def season_argument(value: str) -> str:
    try:
        return normalise_season(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"temporada no válida: {value}") from None


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season", type=season_argument, default="fc26", help="fifa21, fc26...")
    parser.add_argument("--limit", type=int, default=0, help="0 = todos los jugadores")
    parser.add_argument("--triggered-by", choices=["schedule", "manual"], default="manual")
    parser.add_argument("--from-file", type=Path, help="cargar una página guardada, sin red")
    args = parser.parse_args(argv)
    if args.limit < 0:
        parser.error("--limit no puede ser negativo")
    if args.from_file and (args.limit or not args.from_file.is_file()):
        parser.error("--from-file necesita un fichero existente y no admite --limit")

    store = Store()
    store.check_schema()
    if not store.lock():
        print("ya hay un crawl en curso", file=sys.stderr)
        return

    kind = "sample" if args.limit or args.from_file else "list"
    run = store.open_run(args.season, kind, args.triggered_by)
    if args.from_file:
        reason, error = ingest_file(store, run.id, args.season, args.from_file)
    else:
        start_url = run.next_url or f"{BASE_URL}/players/{args.season}"
        reason, error = crawl_site(store, run.id, args.season, start_url, args.limit)
    reason = store.finish_run(run.id, reason, error)
    store.close()
    print(f"Ejecución {run.id} ({args.season}, {kind}): {reason}", file=sys.stderr)
    if reason != "finished":
        raise SystemExit(f"Crawl incompleto ({reason}): {error or 'sin detalle'}")


if __name__ == "__main__":
    main()
