"""Persistencia SQLite para crawls reanudables."""

from __future__ import annotations

import csv
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

FIELDS = [
    "player_id",
    "season",
    "url",
    "name",
    "height_cm",
    "status",
    "http_status",
    "attempts",
    "last_error",
    "next_retry_at",
    "fetched_at",
]


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


class PlayerStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA journal_mode=WAL")
        self._create_schema()

    def _create_schema(self) -> None:
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS players (
                player_id TEXT NOT NULL,
                season TEXT NOT NULL,
                url TEXT NOT NULL,
                name TEXT,
                height_cm INTEGER,
                status TEXT NOT NULL DEFAULT 'pending',
                http_status INTEGER,
                attempts INTEGER NOT NULL DEFAULT 0,
                last_error TEXT,
                next_retry_at TEXT,
                fetched_at TEXT,
                PRIMARY KEY (player_id, season)
            );
            CREATE INDEX IF NOT EXISTS idx_players_work
                ON players (season, status, next_retry_at);
            """
        )
        self.connection.commit()

    def upsert_urls(self, players: list[dict[str, str]]) -> None:
        with self.connection:
            self.connection.executemany(
                """
                INSERT INTO players (player_id, season, url)
                VALUES (?, ?, ?)
                ON CONFLICT (player_id, season) DO UPDATE SET url = excluded.url
                """,
                [(p["player_id"], p["season"], p["url"]) for p in players],
            )

    def pending_players(
        self,
        season: str,
        retry_errors: bool = False,
        limit: int = 0,
    ) -> list[dict[str, str]]:
        statuses = ["pending", "in_progress", "partial", "rate_limited"]
        if retry_errors:
            statuses.append("error")
        placeholders = ", ".join("?" for _ in statuses)
        sql = f"""
            SELECT player_id, season, url
            FROM players
            WHERE season = ?
              AND status IN ({placeholders})
              AND (next_retry_at IS NULL OR next_retry_at <= ?)
            ORDER BY player_id
        """
        params: list[object] = [season, *statuses, utc_now()]
        if limit:
            sql += " LIMIT ?"
            params.append(max(0, limit))
        rows = self.connection.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def mark_attempt(self, player_id: str, season: str) -> None:
        with self.connection:
            self.connection.execute(
                """
                UPDATE players
                SET status = 'in_progress', attempts = attempts + 1,
                    last_error = NULL, next_retry_at = NULL
                WHERE player_id = ? AND season = ?
                """,
                (player_id, season),
            )

    def record_result(
        self,
        player: dict[str, str],
        name: str,
        height_cm: int | None,
        status: str,
        http_status: int = 200,
    ) -> None:
        with self.connection:
            self.connection.execute(
                """
                UPDATE players
                SET name = ?, height_cm = ?, status = ?, http_status = ?,
                    last_error = NULL, next_retry_at = NULL, fetched_at = ?
                WHERE player_id = ? AND season = ?
                """,
                (
                    name,
                    height_cm,
                    status,
                    http_status,
                    utc_now(),
                    player["player_id"],
                    player["season"],
                ),
            )

    def record_error(
        self,
        player: dict[str, str],
        error: str,
        http_status: int | None = None,
    ) -> None:
        status = "rate_limited" if http_status in {403, 429} else "error"
        delay = 300 if http_status == 403 else 60 if http_status == 429 else None
        next_retry = (datetime.now(UTC) + timedelta(seconds=delay)).isoformat() if delay else None
        with self.connection:
            self.connection.execute(
                """
                UPDATE players
                SET status = ?, http_status = ?, last_error = ?, next_retry_at = ?, fetched_at = ?
                WHERE player_id = ? AND season = ?
                """,
                (
                    status,
                    http_status,
                    error,
                    next_retry,
                    utc_now(),
                    player["player_id"],
                    player["season"],
                ),
            )

    def export_csv(self, output: str | Path, season: str) -> None:
        rows = self.connection.execute(
            "SELECT * FROM players WHERE season = ? ORDER BY player_id", (season,)
        ).fetchall()
        with Path(output).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(dict(row) for row in rows)

    def export_urls_csv(self, output: str | Path, season: str) -> None:
        rows = self.connection.execute(
            "SELECT player_id, season, url FROM players WHERE season = ? ORDER BY player_id",
            (season,),
        ).fetchall()
        with Path(output).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["player_id", "season", "url"])
            writer.writeheader()
            writer.writerows(dict(row) for row in rows)

    def summary(self, season: str) -> dict[str, int]:
        rows = self.connection.execute(
            "SELECT status, COUNT(*) AS count FROM players WHERE season = ? GROUP BY status",
            (season,),
        ).fetchall()
        return {row["status"]: row["count"] for row in rows}

    def close(self) -> None:
        self.connection.close()
