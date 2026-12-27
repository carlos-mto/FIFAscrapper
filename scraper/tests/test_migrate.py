import sqlite3

import pytest

from migrate_sqlite import migrate, read_legacy

BASE = "https://fifaindex.com/players"
ROWS = [
    ("1", "fc26", f"{BASE}/1-kylian-mbappe/fc26", None, None, "pending", 0, None),
    (
        "2",
        "fifa21",
        f"{BASE}/2-lionel-messi/fifa21",
        "Lionel Messi",
        170,
        "ok",
        1,
        "2026-12-01T10:00:00+00:00",
    ),
    (
        "3",
        "fifa21",
        "https://fifaindex.com/player/3/sergio-ramos/fifa21/",
        None,
        None,
        "in_progress",
        1,
        None,
    ),
]


@pytest.fixture
def legacy(tmp_path):
    path = tmp_path / "players.sqlite3"
    connection = sqlite3.connect(path)
    with connection:
        connection.execute(
            "CREATE TABLE players (player_id TEXT, season TEXT, url TEXT, name TEXT, "
            "height_cm INTEGER, status TEXT, attempts INTEGER, fetched_at TEXT)"
        )
        connection.executemany("INSERT INTO players VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ROWS)
    connection.close()
    return path


def test_refuses_a_pending_wal(legacy):
    legacy.with_name("players.sqlite3-wal").write_bytes(b"x")

    with pytest.raises(SystemExit):
        read_legacy(legacy)


def test_import_is_idempotent(legacy, store):
    before = legacy.read_bytes()

    for _ in range(2):
        assert migrate(store, read_legacy(legacy)) == {"fc26": 1, "fifa21": 2}

    query = "SELECT player_id, name, last_seen_run_id FROM players ORDER BY player_id"
    assert [tuple(r) for r in store.connection.execute(query).fetchall()] == [
        (1, "Kylian Mbappe", None),
        (2, "Lionel Messi", None),
        (3, "Sergio Ramos", None),
    ]
    details = store.connection.execute(
        "SELECT player_id, status, height_cm, attempts FROM player_details"
    ).fetchall()
    assert [tuple(r) for r in details] == [(2, "partial", 170, 1)]
    assert legacy.read_bytes() == before
    assert sorted(p.name for p in legacy.parent.iterdir()) == ["players.sqlite3"]
