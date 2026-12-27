"""Lanza crawl.py cuando toca. No rastrea nada si CRAWL_ENABLED no es «1»."""

from __future__ import annotations

import logging
import os
import signal
import subprocess
import sys
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg

from pipeline_common import normalise_season
from store import RESUMABLE, RESUME_HOURS, Store

HEARTBEAT = Path("/tmp/heartbeat")
CRAWL = Path(__file__).with_name("crawl.py")
TICK_SECONDS = 60
RETRY_AFTER = timedelta(hours=6)
MAX_ATTEMPTS = 3
MIN_INTERVAL_DAYS = 7
CHILD_STOP_SECONDS = 50  # por debajo del stop_grace_period de compose
log = logging.getLogger("scheduler")


def is_due(now: datetime, run, interval_days: int) -> bool:
    """¿Toca rastrear, dada la última ejecución de lista de la temporada?"""
    if run is None or now - run.started_at >= timedelta(days=interval_days):
        return True
    if run.finished_at is None:
        # Huérfana (SIGKILL o reinicio): crawl.py la cierra y la reanuda.
        return now - run.heartbeat_at >= RETRY_AFTER
    return (
        run.reason in RESUMABLE
        and run.attempts < MAX_ATTEMPTS
        and RETRY_AFTER <= now - run.finished_at < timedelta(hours=RESUME_HOURS)
    )


def blocked(now: datetime, run) -> bool:
    """¿Bloqueó el sitio este rastreo hace poco? Entonces no se pide nada más."""
    return run is not None and run.reason == "rate_limited" and now - run.finished_at < RETRY_AFTER


def settings(env) -> tuple[list[str], int]:
    names = env.get("CRAWL_SEASONS", "").replace(",", " ").split()
    seasons = [normalise_season(name) for name in names] or ["fc26", "fc27"]
    days = int(env.get("CRAWL_INTERVAL_DAYS") or MIN_INTERVAL_DAYS)
    return seasons, max(MIN_INTERVAL_DAYS, days)


def run_child(season: str, stop: threading.Event) -> None:
    command = [sys.executable, str(CRAWL), "--season", season, "--triggered-by", "schedule"]
    child = subprocess.Popen(command)
    while child.poll() is None:
        HEARTBEAT.touch()
        if stop.wait(1):
            child.terminate()
            try:
                child.wait(CHILD_STOP_SECONDS)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
    log.info("crawl.py %s terminó con código %s", season, child.returncode)


def tick(seasons: list[str], interval_days: int, stop: threading.Event) -> None:
    """Rastrea como mucho una temporada; la siguiente espera al próximo turno."""
    store = Store()
    try:
        store.check_schema()
        runs = {season: store.last_list_run(season) for season in seasons}
    finally:
        store.close()
    now = datetime.now(UTC)
    if any(blocked(now, run) for run in runs.values()):
        return
    for season, run in runs.items():
        if is_due(now, run, interval_days):
            run_child(season, stop)
            return


def serve(env, stop: threading.Event) -> None:
    enabled = env.get("CRAWL_ENABLED") == "1"
    if enabled:
        seasons, days = settings(env)
        log.info("Rastreo activado: %s cada %s días", ", ".join(seasons), days)
    else:
        log.info("Rastreo desactivado (CRAWL_ENABLED no es «1»).")
    while not stop.is_set():
        HEARTBEAT.touch()
        if enabled:
            try:
                tick(seasons, days, stop)
            except (psycopg.Error, SystemExit) as error:
                log.error("No se pudo consultar la base de datos: %s", error)
        stop.wait(TICK_SECONDS)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    serve(os.environ, stop)


if __name__ == "__main__":
    main()
