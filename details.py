"""Obtiene información básica de cada jugador y la persiste en SQLite."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import ClassVar

import scrapy
from scrapy.crawler import CrawlerProcess

from pipeline_common import (
    extract_height_cm,
    extract_player_name,
    read_player_urls,
    run_crawl,
    scrapy_settings,
)
from storage import PlayerStore

DETAIL_FIELDS = [
    "player_id",
    "season",
    "url",
    "name",
    "height_cm",
    "status",
    "error",
]


class PlayerDetailsSpider(scrapy.Spider):
    name = "player_details"
    allowed_domains: ClassVar[list[str]] = ["fifaindex.com", "www.fifaindex.com"]

    def __init__(self, players: list[dict[str, str]], db_path: str, **kwargs):
        super().__init__(**kwargs)
        self.players = players
        self.store = PlayerStore(db_path)

    async def start(self):
        for player in self.players:
            self.store.mark_attempt(player["player_id"], player["season"])
            yield scrapy.Request(
                player["url"],
                callback=self.parse,
                errback=self.parse_error,
                meta={"player": player},
            )

    def parse(self, response):
        player = response.meta["player"]
        name = extract_player_name(response)
        height_cm = extract_height_cm(response)
        status = "ok" if name and height_cm is not None else "partial"
        self.store.record_result(player, name, height_cm, status, response.status)

        yield {
            **player,
            "name": name,
            "height_cm": height_cm or "",
            "status": status,
            "error": "",
        }

    def parse_error(self, failure):
        player = failure.request.meta["player"]
        response = getattr(failure.value, "response", None)
        http_status = response.status if response is not None else None
        error = failure.value.__class__.__name__
        self.store.record_error(player, error, http_status)
        yield {
            **player,
            "name": "",
            "height_cm": "",
            "status": "error",
            "error": error,
        }

    def closed(self, reason):
        self.store.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="players_urls.csv")
    parser.add_argument("--output", default="players_info.csv")
    parser.add_argument("--season", default="fifa21")
    parser.add_argument("--db", default="players.sqlite3")
    parser.add_argument("--limit", type=int, default=0, help="0 = todas las URLs")
    parser.add_argument("--jobdir", default=None, help="Directorio para pausar y reanudar el crawl")
    parser.add_argument("--retry-errors", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    store = PlayerStore(args.db)
    input_path = Path(args.input)
    if input_path.exists():
        store.upsert_urls(read_player_urls(input_path))
    players = store.pending_players(args.season, retry_errors=args.retry_errors, limit=args.limit)
    store.close()
    if not players:
        print(f"No hay jugadores pendientes para {args.season} en {args.db}")
        return

    # Sin JOBDIR por defecto: SQLite ya sabe qué falta y su filtro saltaría los reintentos.
    process = CrawlerProcess(scrapy_settings(None, DETAIL_FIELDS, jobdir=args.jobdir))
    reason = run_crawl(process, PlayerDetailsSpider, players=players, db_path=args.db)

    export_store = PlayerStore(args.db)
    export_store.export_csv(args.output, args.season)
    print(f"Resumen {args.season}: {export_store.summary(args.season)}")
    export_store.close()
    if reason != "finished":
        raise SystemExit(f"Crawl incompleto ({reason}); se exportó lo disponible.")


if __name__ == "__main__":
    main()
