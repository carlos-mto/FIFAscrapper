"""Persistencia en PostgreSQL. El esquema lo crean las migraciones de la web."""

from __future__ import annotations

import os
from dataclasses import dataclass

import psycopg
from psycopg.rows import namedtuple_row

from parsing import ListPage

LOCK_KEY = 0x46494641  # «FIFA»: un solo crawl a la vez
MIN_SEEN_RATIO = 0.98
RESUMABLE = ("rate_limited", "page_failed", "shutdown", "interrupted")
RESUME_HOURS = 24

COLUMNS = {
    "crawl_runs": (
        "id, season, kind, triggered_by, started_at, heartbeat_at, finished_at, reason, error, "
        "attempts, next_url, pages_done, pages_total, declared_total, players_seen, players_new, "
        "players_changed, players_removed"
    ),
    "clubs": "id, slug, name, updated_at",
    "nations": "id, slug, name, updated_at",
    "players": (
        "season, player_id, slug, name, position, ovr, pot, age, club_id, nation_id, "
        "first_seen_at, last_seen_at, last_seen_run_id, removed_at"
    ),
    "player_rating_history": "season, player_id, run_id, observed_at, ovr, pot, club_id",
    "player_details": "season, player_id, status, attempts, fetched_at, height_cm",
}


@dataclass(frozen=True)
class Run:
    id: int
    next_url: str | None


class Store:
    def __init__(self, url: str | None = None):
        url = url or os.environ.get("DATABASE_URL")
        if not url:
            raise SystemExit("Falta la variable de entorno DATABASE_URL.")
        self.connection = psycopg.connect(url, autocommit=True, row_factory=namedtuple_row)

    def close(self) -> None:
        self.connection.close()

    def check_schema(self) -> None:
        for table, columns in COLUMNS.items():
            try:
                self.connection.execute(f"SELECT {columns} FROM {table} LIMIT 0")
            except (psycopg.errors.UndefinedTable, psycopg.errors.UndefinedColumn) as error:
                raise SystemExit(
                    f"El esquema no coincide ({table}): {error}. ¿Se aplicaron las migraciones?"
                ) from None

    def lock(self) -> bool:
        """Bloqueo de sesión: se libera solo al cerrar la conexión."""
        query = "SELECT pg_try_advisory_lock(%s) AS locked"
        return self.connection.execute(query, (LOCK_KEY,)).fetchone().locked

    def open_run(self, season: str, kind: str, triggered_by: str) -> Run:
        """Abre una ejecución o reanuda la última lista interrumpida. Requiere `lock()`."""
        with self.connection.transaction():
            # Con el bloqueo en la mano, cualquier fila abierta quedó huérfana.
            self.connection.execute(
                "UPDATE crawl_runs SET finished_at = now(), reason = 'interrupted' "
                "WHERE finished_at IS NULL"
            )
            if kind == "list":
                last = self.connection.execute(
                    "SELECT id, reason, next_url, "
                    "finished_at > now() - make_interval(hours => %s) AS recent "
                    "FROM crawl_runs WHERE season = %s AND kind = 'list' "
                    "ORDER BY started_at DESC, id DESC LIMIT 1",
                    (RESUME_HOURS, season),
                ).fetchone()
                if last and last.recent and last.reason in RESUMABLE:
                    self.connection.execute(
                        "UPDATE crawl_runs SET finished_at = NULL, reason = NULL, error = NULL, "
                        "attempts = attempts + 1, heartbeat_at = now() WHERE id = %s",
                        (last.id,),
                    )
                    return Run(last.id, last.next_url)
            row = self.connection.execute(
                "INSERT INTO crawl_runs (season, kind, triggered_by) VALUES (%s, %s, %s) "
                "RETURNING id",
                (season, kind, triggered_by),
            ).fetchone()
            return Run(row.id, None)

    def save_page(self, run_id: int, season: str, page: ListPage) -> None:
        """Guarda una página y el punto de reanudación en una sola transacción."""
        rows = {row.player_id: row for row in page.rows}
        with self.connection.transaction(), self.connection.cursor() as cursor:
            cursor.execute(
                "SELECT player_id, last_seen_run_id, ovr, pot, club_id FROM players "
                "WHERE season = %s AND player_id = ANY(%s)",
                (season, list(rows)),
            )
            known = {row.player_id: row for row in cursor.fetchall()}

            clubs = {row.club.id: row.club for row in rows.values() if row.club}
            nations = {row.nation.id: row.nation for row in rows.values()}
            for table, entities in (("clubs", clubs), ("nations", nations)):
                cursor.executemany(
                    f"INSERT INTO {table} AS t (id, slug, name) VALUES (%s, %s, %s) "
                    "ON CONFLICT (id) DO UPDATE SET slug = excluded.slug, name = excluded.name, "
                    "updated_at = now() "
                    "WHERE (t.slug, t.name) IS DISTINCT FROM (excluded.slug, excluded.name)",
                    [(e.id, e.slug, e.name) for e in entities.values()],
                )

            players, history, new, changed = [], [], 0, 0
            for row in rows.values():
                club_id = row.club.id if row.club else None
                players.append(
                    (
                        season,
                        row.player_id,
                        row.slug,
                        row.name,
                        row.position,
                        row.ovr,
                        row.pot,
                        row.age,
                        club_id,
                        row.nation.id,
                        run_id,
                    )
                )
                old = known.get(row.player_id)
                # Un jugador importado y nunca listado cuenta como nuevo.
                first = old is None or old.last_seen_run_id is None
                if first or (old.ovr, old.pot, old.club_id) != (row.ovr, row.pot, club_id):
                    new += first
                    changed += not first
                    history.append((season, row.player_id, run_id, row.ovr, row.pot, club_id))

            cursor.executemany(
                "INSERT INTO players (season, player_id, slug, name, position, ovr, pot, age, "
                "club_id, nation_id, last_seen_run_id, last_seen_at) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now()) "
                "ON CONFLICT (season, player_id) DO UPDATE SET slug = excluded.slug, "
                "name = excluded.name, position = excluded.position, ovr = excluded.ovr, "
                "pot = excluded.pot, age = excluded.age, club_id = excluded.club_id, "
                "nation_id = excluded.nation_id, last_seen_run_id = excluded.last_seen_run_id, "
                "last_seen_at = excluded.last_seen_at, removed_at = NULL",
                players,
            )
            cursor.executemany(
                "INSERT INTO player_rating_history (season, player_id, run_id, ovr, pot, club_id) "
                "VALUES (%s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (season, player_id, run_id) DO UPDATE SET ovr = excluded.ovr, "
                "pot = excluded.pot, club_id = excluded.club_id",
                history,
            )
            cursor.execute(
                "UPDATE crawl_runs SET heartbeat_at = now(), next_url = %s, pages_done = %s, "
                "pages_total = %s, declared_total = %s, players_new = players_new + %s, "
                "players_changed = players_changed + %s, players_seen = "
                "(SELECT count(*) FROM players WHERE season = %s AND last_seen_run_id = %s) "
                "WHERE id = %s",
                (
                    page.next_url,
                    page.page,
                    page.pages,
                    page.declared_total,
                    new,
                    changed,
                    season,
                    run_id,
                    run_id,
                ),
            )

    def finish_run(self, run_id: int, reason: str, error: str | None = None) -> str:
        """Cierra la ejecución; marca las bajas solo si la lista está completa.

        Una ejecución reanudada nunca marca bajas: entre intentos las páginas se
        desplazan y un jugador pudo quedar sin ver.
        """
        with self.connection.transaction():
            run = self.connection.execute(
                "SELECT season, kind, attempts, declared_total, players_seen FROM crawl_runs "
                "WHERE id = %s",
                (run_id,),
            ).fetchone()
            removed = 0
            if reason == "finished" and run.kind == "list":
                if not run.declared_total or run.players_seen < MIN_SEEN_RATIO * run.declared_total:
                    reason = "incomplete_list"
                    error = f"vistos {run.players_seen} de {run.declared_total}"
                elif run.attempts == 1:
                    removed = self.connection.execute(
                        "UPDATE players SET removed_at = now() WHERE season = %s "
                        "AND last_seen_run_id IS DISTINCT FROM %s AND removed_at IS NULL",
                        (run.season, run_id),
                    ).rowcount
            self.connection.execute(
                "UPDATE crawl_runs SET finished_at = now(), heartbeat_at = now(), reason = %s, "
                "error = %s, players_removed = %s WHERE id = %s",
                (reason, error, removed, run_id),
            )
        return reason

    def last_list_run(self, season: str):
        return self.connection.execute(
            "SELECT started_at, heartbeat_at, finished_at, reason, attempts FROM crawl_runs "
            "WHERE season = %s AND kind = 'list' ORDER BY started_at DESC, id DESC LIMIT 1",
            (season,),
        ).fetchone()
