"""Importa una sola vez la base SQLite antigua a PostgreSQL. No modifica el fichero."""

from __future__ import annotations

import argparse
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from urllib.parse import unquote, urlsplit

from pipeline_common import normalise_season
from store import Store

LEGACY = Path("/legacy/players.sqlite3")


def slug_from_url(url: str) -> str:
    """Admite /players/<id>-<slug>/<temporada> y /player/<id>/<slug>/<temporada>."""
    parts = unquote(urlsplit(url).path).strip("/").split("/")
    if len(parts) > 1 and parts[0] == "players":
        return re.sub(r"^\d+-?", "", parts[1])
    if len(parts) > 2 and parts[0] == "player":
        return parts[2]
    return ""


def read_legacy(path: Path) -> list[sqlite3.Row]:
    if not path.is_file():
        raise SystemExit(f"No existe {path}.")
    wal = path.with_name(f"{path.name}-wal")
    if wal.is_file() and wal.stat().st_size:
        raise SystemExit(f"{wal} no está vacío: detén quien escribe y consolida la base antes.")
    uri = f"{path.resolve().as_uri()}?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        return connection.execute("SELECT * FROM players").fetchall()


def migrate(store: Store, rows: list[sqlite3.Row]) -> dict[str, int]:
    """Inserta sin sobrescribir nada y devuelve cuántos jugadores hay por temporada."""
    ids = defaultdict(list)
    with store.connection.transaction(), store.connection.cursor() as cursor:
        for row in rows:
            season = normalise_season(row["season"])
            player_id = int(row["player_id"])
            slug = slug_from_url(row["url"])
            name = row["name"] or slug.replace("-", " ").title() or row["player_id"]
            ids[season].append(player_id)
            cursor.execute(
                "INSERT INTO players (season, player_id, slug, name) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT DO NOTHING",
                (season, player_id, slug, name),
            )
            if row["status"] == "ok":
                cursor.execute(
                    "INSERT INTO player_details "
                    "(season, player_id, status, height_cm, fetched_at, attempts) "
                    "VALUES (%s, %s, 'partial', %s, %s, %s) ON CONFLICT DO NOTHING",
                    (season, player_id, row["height_cm"], row["fetched_at"], row["attempts"]),
                )

    counts = {}
    for season, expected in sorted(ids.items()):
        found = (
            store.connection.execute(
                "SELECT count(*) AS n FROM players WHERE season = %s AND player_id = ANY(%s)",
                (season, expected),
            )
            .fetchone()
            .n
        )
        if found != len(expected):
            raise SystemExit(f"{season}: hay {found} de {len(expected)} jugadores.")
        counts[season] = found
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, nargs="?", default=LEGACY)
    args = parser.parse_args()
    rows = read_legacy(args.path)
    store = Store()
    store.check_schema()
    counts = migrate(store, rows)
    store.close()
    print(f"Importados: {counts}; total {sum(counts.values())}")


if __name__ == "__main__":
    main()
