import subprocess
import threading
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

import scheduler

NOW = datetime(2026, 12, 27, tzinfo=UTC)


def run(age_hours, reason="finished", attempts=1, open_=False):
    moment = NOW - timedelta(hours=age_hours)
    return SimpleNamespace(
        started_at=moment,
        heartbeat_at=moment,
        finished_at=None if open_ else moment,
        reason=None if open_ else reason,
        attempts=attempts,
    )


@pytest.mark.parametrize(
    ("last", "due"),
    [
        (None, True),
        (run(24), False),
        (run(7 * 24), True),
        (run(5, "rate_limited"), False),
        (run(6, "rate_limited"), True),
        (run(6, "page_failed", attempts=3), False),
        (run(30, "shutdown"), False),
        (run(12, "parse_error"), False),
        (run(12, "incomplete_list"), False),
        (run(1, open_=True), False),
        (run(7, open_=True), True),
    ],
)
def test_is_due(last, due):
    assert scheduler.is_due(NOW, last, 7) is due


@pytest.mark.parametrize(
    ("runs", "crawled"),
    [
        ({"fc26": None, "fc27": None}, ["fc26"]),
        ({"fc26": run(1), "fc27": None}, ["fc27"]),
        ({"fc26": run(1, "rate_limited"), "fc27": None}, []),
        ({"fc26": None, "fc27": run(1, "rate_limited")}, []),
        ({"fc26": run(7, "rate_limited"), "fc27": None}, ["fc26"]),
    ],
)
def test_tick_runs_one_season_and_none_after_a_block(monkeypatch, runs, crawled):
    store = SimpleNamespace(check_schema=lambda: None, last_list_run=runs.get, close=lambda: None)
    clock = SimpleNamespace(now=lambda tz: NOW)
    started = []
    monkeypatch.setattr(scheduler, "Store", lambda: store)
    monkeypatch.setattr(scheduler, "datetime", clock)
    monkeypatch.setattr(scheduler, "run_child", lambda season, stop: started.append(season))

    scheduler.tick(["fc26", "fc27"], 7, threading.Event())

    assert started == crawled


def test_settings_have_a_floor_of_seven_days():
    assert scheduler.settings({}) == (["fc26", "fc27"], 7)
    env = {"CRAWL_SEASONS": "fifa26, fifa21", "CRAWL_INTERVAL_DAYS": "1"}
    assert scheduler.settings(env) == (["fc26", "fifa21"], 7)


@pytest.mark.parametrize("value", [None, "", "0", "true", "1 "])
def test_disabled_never_crawls(monkeypatch, tmp_path, value):
    stop = threading.Event()
    heartbeat = tmp_path / "heartbeat"
    monkeypatch.setattr(scheduler, "HEARTBEAT", heartbeat)
    monkeypatch.setattr(scheduler, "Store", None)
    monkeypatch.setattr(subprocess, "Popen", None)
    monkeypatch.setattr(stop, "wait", lambda timeout: stop.set())

    scheduler.serve({} if value is None else {"CRAWL_ENABLED": value}, stop)

    assert heartbeat.exists()


def test_stop_terminates_and_waits_for_the_child(monkeypatch, tmp_path):
    child = tmp_path / "crawl.py"
    child.write_text("import time\ntime.sleep(30)\n", encoding="utf-8")
    monkeypatch.setattr(scheduler, "CRAWL", child)
    monkeypatch.setattr(scheduler, "HEARTBEAT", tmp_path / "heartbeat")
    started = []
    original = subprocess.Popen

    def popen(command):
        started.append(original(command))
        return started[0]

    monkeypatch.setattr(subprocess, "Popen", popen)
    stop = threading.Event()
    stop.set()

    scheduler.run_child("fc26", stop)

    assert started[0].returncode == -15
