"""Utilidades compartidas y protección contra rate-limit."""

from __future__ import annotations

import csv
import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit, urlunsplit

from scrapy.utils.defer import deferred_from_coro, maybe_deferred_to_future
from twisted.internet.task import deferLater

PLAYER_ID_RE = re.compile(r"/players?/([0-9]+)(?:[-/])", re.IGNORECASE)
SEASON_RE = re.compile(r"/(fifa[0-9]{2})/?$", re.IGNORECASE)
HEIGHT_RE = re.compile(r"(?<![0-9])([0-9]{3})\s*cm", re.IGNORECASE)


def normalise_url(base_url: str, href: str) -> str:
    """Construye una URL absoluta y elimina fragmentos irrelevantes."""
    absolute = urljoin(base_url, href.strip())
    parsed = urlsplit(absolute)
    if not parsed.scheme or not parsed.netloc:
        return ""
    path = parsed.path.rstrip("/") or "/"
    return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), path, parsed.query, ""))


def player_id_from_url(url: str) -> str | None:
    match = PLAYER_ID_RE.search(urlsplit(url).path)
    return match.group(1) if match else None


def season_from_url(url: str) -> str | None:
    match = SEASON_RE.search(urlsplit(url).path)
    return match.group(1).lower() if match else None


def is_player_url(url: str) -> bool:
    return player_id_from_url(url) is not None and season_from_url(url) is not None


def extract_player_name(response) -> str:
    return " ".join(text.strip() for text in response.css("h1::text, h1 *::text").getall() if text.strip())


def extract_height_cm(response) -> int | None:
    """Extrae altura desde el selector antiguo o desde el texto visible actual."""
    candidates = response.css("span.data-units::text, .data-units::text").getall()
    candidates.append(response.xpath("string(//body)").get(default=""))
    for candidate in candidates:
        match = HEIGHT_RE.search(candidate)
        if match:
            return int(match.group(1))
    return None


def next_page_url(response) -> str | None:
    """Encuentra la página siguiente sin depender de índices fijos del HTML."""
    current_page = parse_qs(urlsplit(response.url).query).get("page", ["1"])[0]
    try:
        next_page = int(current_page) + 1
    except ValueError:
        next_page = 2

    for href in response.css("a::attr(href)").getall():
        url = normalise_url(response.url, href)
        page = parse_qs(urlsplit(url).query).get("page", [None])[0]
        if page and page.isdigit() and int(page) == next_page:
            return url

    for selector in (
        'a[rel="next"]::attr(href)',
        'a[aria-label*="Next"]::attr(href)',
        'a[title*="Next"]::attr(href)',
    ):
        href = response.css(selector).get()
        if href:
            return normalise_url(response.url, href)

    for link in response.css("a"):
        label = " ".join(link.css("::text").getall()).strip().lower()
        if label in {"next", "next page", "siguiente", "siguiente página"}:
            href = link.css("::attr(href)").get()
            if href:
                return normalise_url(response.url, href)
    return None


def read_player_urls(path: str | Path) -> list[dict[str, str]]:
    """Lee el CSV nuevo y también el CSV antiguo de una sola línea."""
    csv_path = Path(path)
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.reader(handle))
    if not rows:
        return []

    header = {cell.strip().lower() for cell in rows[0]}
    if {"url", "player_id"}.issubset(header):
        columns = [cell.strip().lower() for cell in rows[0]]
        url_index = columns.index("url")
        raw_urls = [row[url_index].strip() for row in rows[1:] if len(row) > url_index]
    else:
        raw_urls = [cell.strip() for row in rows for cell in row]

    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw_url in raw_urls:
        if not raw_url or not is_player_url(raw_url) or raw_url in seen:
            continue
        seen.add(raw_url)
        result.append(
            {
                "player_id": player_id_from_url(raw_url) or "",
                "season": season_from_url(raw_url) or "",
                "url": raw_url,
            }
        )
    return result


def _retry_after_seconds(response) -> int | None:
    value = response.headers.get(b"Retry-After")
    if not value:
        return None
    raw = value.decode("ascii", errors="ignore").strip()
    if raw.isdigit():
        return max(1, min(int(raw), 900))
    try:
        retry_at = parsedate_to_datetime(raw)
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=UTC)
        return max(1, min(int((retry_at - datetime.now(UTC)).total_seconds()), 900))
    except (TypeError, ValueError, OverflowError):
        return None


class RateLimitMiddleware:
    """Pausa y corta el crawler ante bloqueos consecutivos del sitio."""

    def __init__(self, crawler, max_retries: int = 2, block_threshold: int = 3):
        self.crawler = crawler
        self.max_retries = max_retries
        self.block_threshold = block_threshold
        self.consecutive_blocks = 0

    @classmethod
    def from_crawler(cls, crawler):
        return cls(
            crawler,
            max_retries=crawler.settings.getint("RATE_LIMIT_RETRIES", 2),
            block_threshold=crawler.settings.getint("RATE_LIMIT_BLOCK_THRESHOLD", 3),
        )

    async def process_response(self, request, response):
        if response.status not in {403, 429}:
            self.consecutive_blocks = 0
            return response

        self.consecutive_blocks += 1
        attempts = int(request.meta.get("rate_limit_attempts", 0))
        if self.consecutive_blocks >= self.block_threshold:
            self.crawler.spider.logger.error(
                "Rate-limit detectado %s veces; deteniendo crawler para preservar estado.",
                self.consecutive_blocks,
            )
            # Sin await: el cierre espera a las peticiones en curso, incluida esta.
            deferred_from_coro(self.crawler.engine.close_spider_async(reason="rate_limited"))

        if attempts >= self.max_retries or self.consecutive_blocks >= self.block_threshold:
            return response

        delay = _retry_after_seconds(response)
        if delay is None:
            delay = min(60 * (5 ** (self.consecutive_blocks - 1)), 900)
        retry_request = request.copy()
        retry_request.dont_filter = True
        retry_request.meta["rate_limit_attempts"] = attempts + 1
        self.crawler.spider.logger.warning(
            "HTTP %s en %s; reintentando en %s segundos.", response.status, request.url, delay
        )
        # Importarlo al cargar el módulo instalaría un reactor distinto al que pide Scrapy.
        from twisted.internet import reactor

        await maybe_deferred_to_future(deferLater(reactor, delay, lambda: None))
        return retry_request


def run_crawl(process, spider_cls, **kwargs) -> str:
    """Ejecuta el crawl y devuelve su finish_reason; aborta si no pudo arrancar."""
    crawler = process.create_crawler(spider_cls)
    process.crawl(crawler, **kwargs)
    process.start()
    if process.bootstrap_failed:
        raise SystemExit("El crawl falló al arrancar; no se exporta ningún CSV.")
    return crawler.stats.get_value("finish_reason", "")


def scrapy_settings(
    output: str | Path | None,
    fields: list[str],
    jobdir: str | Path | None = None,
) -> dict:
    settings = {
        "BOT_NAME": "fifa_scraper",
        "USER_AGENT": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
        ),
        "DEFAULT_REQUEST_HEADERS": {
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
        "ROBOTSTXT_OBEY": True,
        "AUTOTHROTTLE_ENABLED": True,
        "AUTOTHROTTLE_START_DELAY": 5.0,
        "AUTOTHROTTLE_TARGET_CONCURRENCY": 0.2,
        "AUTOTHROTTLE_MAX_DELAY": 300.0,
        # Una sola en vuelo: así una parada termina antes de que Docker mate el proceso.
        "CONCURRENT_REQUESTS": 1,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
        "DOWNLOAD_DELAY": 5.0,
        "DOWNLOAD_TIMEOUT": 30,
        "RETRY_TIMES": 3,
        "RETRY_HTTP_CODES": [408, 500, 502, 503, 504, 522, 524],
        "RATE_LIMIT_RETRIES": 2,
        "RATE_LIMIT_BLOCK_THRESHOLD": 3,
        "DOWNLOADER_MIDDLEWARES": {
            "pipeline_common.RateLimitMiddleware": 543,
        },
        "FEED_EXPORT_ENCODING": "utf-8",
        "LOG_LEVEL": "INFO",
        # Servidor local de Scrapy que ejecuta código; aquí no se usa.
        "REMOTE_CONTROL_ENABLED": False,
    }
    if output is not None:
        settings["FEEDS"] = {
            str(Path(output)): {
                "format": "csv",
                "fields": fields,
                "overwrite": True,
            }
        }
    if jobdir is not None:
        settings["JOBDIR"] = str(Path(jobdir))
    return settings
