"""Utilidades compartidas y protección contra rate-limit."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

from scrapy.utils.defer import deferred_from_coro, maybe_deferred_to_future
from twisted.internet.task import deferLater

SEASON_RE = re.compile(r"/((?:fifa|fc)[0-9]{2})/?$", re.IGNORECASE)
USER_AGENT = "mto-fifascrapper/1.0 (personal, non-commercial)"


def season_from_url(url: str) -> str | None:
    match = SEASON_RE.search(urlsplit(url).path)
    return match.group(1).lower() if match else None


def normalise_season(season: str) -> str:
    """Acepta «FIFA 21» o «fifa26»; desde la 24 el sitio usa el prefijo «fc»."""
    season = re.sub(r"[\s/]", "", season.lower())
    match = re.fullmatch(r"(?:fifa|fc)([0-9]{2})", season)
    if not match:
        raise ValueError(season)
    return f"{'fc' if int(match[1]) >= 24 else 'fifa'}{match[1]}"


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
    """Ejecuta el crawl y devuelve su finish_reason; aborta si no pudo arrancar.

    No instala manejadores de señales: de eso se encarga quien lo llama.
    """
    crawler = process.create_crawler(spider_cls)
    process.crawl(crawler, **kwargs)
    process.start(install_signal_handlers=False)
    if process.bootstrap_failed:
        raise SystemExit("El crawl falló al arrancar.")
    return crawler.stats.get_value("finish_reason", "")


def scrapy_settings() -> dict:
    return {
        "BOT_NAME": "fifa_scraper",
        "USER_AGENT": USER_AGENT,
        "DEFAULT_REQUEST_HEADERS": {
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
        "ROBOTSTXT_OBEY": True,
        "AUTOTHROTTLE_ENABLED": True,
        "AUTOTHROTTLE_START_DELAY": 5.0,
        "AUTOTHROTTLE_TARGET_CONCURRENCY": 0.2,
        "AUTOTHROTTLE_MAX_DELAY": 300.0,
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
        "LOG_LEVEL": "INFO",
        # Servidor local de Scrapy que ejecuta código; aquí no se usa.
        "REMOTE_CONTROL_ENABLED": False,
    }
