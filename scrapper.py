"""Obtiene URLs únicas de jugadores para una temporada."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import ClassVar

import scrapy
from scrapy.crawler import CrawlerProcess

from pipeline_common import (
    is_player_url,
    next_page_url,
    normalise_url,
    player_id_from_url,
    scrapy_settings,
    season_from_url,
)
from storage import PlayerStore

LIST_FIELDS = ["player_id", "season", "url"]


class PlayerListSpider(scrapy.Spider):
    name = "player_list"
    allowed_domains: ClassVar[list[str]] = ["fifaindex.com", "www.fifaindex.com"]

    def __init__(self, season: str = "fifa21", limit: int = 0, db_path: str = "players.sqlite3", **kwargs):
        super().__init__(**kwargs)
        self.season = season.lower().replace("/", "")
        self.limit = max(0, int(limit))
        self.seen_ids: set[str] = set()
        self.store = PlayerStore(db_path)
        self.start_urls = [f"https://fifaindex.com/players/{self.season}"]

    def parse(self, response):
        page_items = []
        for href in response.css("a::attr(href)").getall():
            url = normalise_url(response.url, href)
            if not is_player_url(url) or season_from_url(url) != self.season:
                continue

            player_id = player_id_from_url(url)
            if not player_id or player_id in self.seen_ids:
                continue

            self.seen_ids.add(player_id)
            page_items.append({"player_id": player_id, "season": self.season, "url": url})

            if self.limit and len(self.seen_ids) >= self.limit:
                break

        self.store.upsert_urls(page_items)
        yield from page_items

        if not self.limit or len(self.seen_ids) < self.limit:
            following = next_page_url(response)
            if following:
                yield response.follow(following, callback=self.parse)

    def closed(self, reason):
        self.store.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season", default="fifa21", help="Ejemplo: fifa21 o fifa22")
    parser.add_argument("--output", default="players_urls.csv")
    parser.add_argument("--db", default="players.sqlite3")
    parser.add_argument("--limit", type=int, default=0, help="0 = todos los jugadores")
    parser.add_argument("--jobdir", default=None, help="Directorio para pausar y reanudar el crawl")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    jobdir = args.jobdir or str(Path("crawls") / args.season / "list")
    process = CrawlerProcess(scrapy_settings(None, LIST_FIELDS, jobdir=jobdir))
    process.crawl(
        PlayerListSpider,
        season=args.season,
        limit=args.limit,
        db_path=args.db,
    )
    process.start()

    store = PlayerStore(args.db)
    store.export_urls_csv(args.output, args.season)
    print(f"Resumen {args.season}: {store.summary(args.season)}")
    store.close()


if __name__ == "__main__":
    main()
