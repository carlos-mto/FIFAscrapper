"""Visor web local y de solo lectura del estado del crawl."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import signal
import sqlite3
import sys
import unicodedata
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

PAGE = Path(__file__).with_name("web.html").read_bytes()
PAGE_SIZE = 50
STATUSES = {"ok", "partial", "pending", "in_progress", "rate_limited", "error"}
SORTS = {
    "name": "fold(display_name(player_id, name, url))",
    "height_cm": "height_cm",
    "status": "status",
    "fetched_at": "fetched_at",
}
# Letras que NFKD no descompone.
PLAIN = str.maketrans("øłđı", "oldi")


def csp() -> str:
    """Política que solo permite el estilo y el script incluidos en la página."""
    hashes = {}
    for tag in ("style", "script"):
        content = re.search(rb"<%b>(.*?)</%b>" % (tag.encode(), tag.encode()), PAGE, re.DOTALL)
        digest = base64.b64encode(hashlib.sha256(content[1]).digest()).decode()
        hashes[tag] = f"{tag}-src 'sha256-{digest}'"
    return f"default-src 'none'; {hashes['style']}; {hashes['script']}; connect-src 'self'"


CSP = csp()


def display_name(player_id: str, name: str | None, url: str) -> str:
    """Nombre guardado o, si aún no lo hay, el deducido del slug de la URL."""
    if name:
        return name
    parts = unquote(urlsplit(url).path).strip("/").split("/")
    slug = ""
    if len(parts) > 1 and parts[0] == "players":
        slug = re.sub(r"^\d+-?", "", parts[1])
    elif len(parts) > 2 and parts[0] == "player":
        slug = parts[2]
    return slug.replace("-", " ").title() or player_id


def fold(text: str) -> str:
    """Texto sin acentos ni distinción de mayúsculas."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c)).translate(PLAIN)


def connect(path: Path) -> sqlite3.Connection | None:
    """Abre la base en solo lectura; devuelve None si no hay base o tabla."""
    if not path.is_file():
        return None
    connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=1)
    try:
        table = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'players'"
        ).fetchone()
    except sqlite3.Error:
        connection.close()
        raise
    if not table:
        connection.close()
        return None
    connection.row_factory = sqlite3.Row
    connection.create_function("display_name", 3, display_name, deterministic=True)
    connection.create_function("fold", 1, fold, deterministic=True)
    return connection


def seasons(connection: sqlite3.Connection, requested: str) -> tuple[list[str], str | None]:
    """Temporadas disponibles, de la más reciente a la más antigua, y la elegida."""
    available = sorted(
        (row[0] for row in connection.execute("SELECT DISTINCT season FROM players")),
        key=lambda season: (int("".join(re.findall(r"\d", season)) or 0), season),
        reverse=True,
    )
    if requested in available:
        return available, requested
    return available, available[0] if available else None


def summary(path: Path, params: dict[str, str]) -> dict:
    result = {
        "seasons": [],
        "season": None,
        "counts": {},
        "total": 0,
        "height": {"min": None, "avg": None, "max": None},
        "histogram": [],
        "last_fetched_at": None,
    }
    connection = connect(path)
    if connection is None:
        return result
    with closing(connection):
        connection.execute("BEGIN")
        result["seasons"], season = seasons(connection, params.get("season", ""))
        result["season"] = season
        result["counts"] = dict(
            connection.execute(
                "SELECT status, COUNT(*) FROM players WHERE season = ? GROUP BY status", (season,)
            ).fetchall()
        )
        result["total"] = sum(result["counts"].values())
        row = connection.execute(
            """
            SELECT MIN(height_cm), ROUND(AVG(height_cm), 1), MAX(height_cm), MAX(fetched_at)
            FROM players WHERE season = ?
            """,
            (season,),
        ).fetchone()
        result["height"] = {"min": row[0], "avg": row[1], "max": row[2]}
        result["last_fetched_at"] = row[3]
        bins = dict(
            connection.execute(
                """
                SELECT height_cm / 5 * 5, COUNT(*) FROM players
                WHERE season = ? AND height_cm IS NOT NULL GROUP BY 1
                """,
                (season,),
            ).fetchall()
        )
        if bins:
            result["histogram"] = [
                {"from": start, "count": bins.get(start, 0)}
                for start in range(min(bins), max(bins) + 1, 5)
            ]
    return result


def players(path: Path, params: dict[str, str]) -> dict:
    result = {"total": 0, "page": 1, "pages": 1, "rows": []}
    connection = connect(path)
    if connection is None:
        return result
    with closing(connection):
        connection.execute("BEGIN")
        _, season = seasons(connection, params.get("season", ""))
        where = "season = ?"
        values: list[object] = [season]
        if params.get("status") in STATUSES:
            where += " AND status = ?"
            values.append(params["status"])
        query = fold(params.get("q", "").strip())
        if query:
            # instr trata % y _ como texto normal.
            where += " AND instr(fold(display_name(player_id, name, url)), ?) > 0"
            values.append(query)
        total = connection.execute(
            f"SELECT COUNT(*) FROM players WHERE {where}", values
        ).fetchone()[0]
        pages = max(1, -(-total // PAGE_SIZE))
        try:
            page = min(max(1, int(params.get("page", "1"))), pages)
        except ValueError:
            page = 1
        column = SORTS.get(params.get("sort"), SORTS["name"])
        direction = "DESC" if params.get("dir") == "desc" else "ASC"
        rows = connection.execute(
            f"""
            SELECT player_id, display_name(player_id, name, url) AS name, height_cm, status,
                last_error, fetched_at, url
            FROM players WHERE {where}
            ORDER BY {column} {direction} NULLS LAST, player_id
            LIMIT ? OFFSET ?
            """,
            [*values, PAGE_SIZE, (page - 1) * PAGE_SIZE],
        ).fetchall()
    return {"total": total, "page": page, "pages": pages, "rows": [dict(row) for row in rows]}


APIS = {"/api/summary": summary, "/api/players": players}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        url = urlsplit(self.path)
        if url.path == "/":
            self.reply(200, "text/html", PAGE)
            return
        api = APIS.get(url.path)
        if api is None:
            self.reply(404, "text/plain", b"No encontrado")
            return
        params = {key: values[0] for key, values in parse_qs(url.query).items()}
        try:
            status, data = 200, api(self.server.database, params)
        except sqlite3.Error as error:
            self.log_error("Error de SQLite: %s", error)
            status, data = 503, {"error": "No se pudo leer la base de datos"}
        self.reply(status, "application/json", json.dumps(data).encode())

    do_HEAD = do_GET

    def reply(self, status: int, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", CSP)
        super().end_headers()

    def log_request(self, code="-", size="-") -> None:
        """Sin registro por petición: la página y el healthcheck consultan sin parar."""


def create_server(database: str | Path, host: str, port: int) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), Handler)
    server.database = Path(database)
    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="Visor de los jugadores rastreados.")
    parser.add_argument("--db", default="players.sqlite3", help="base de datos SQLite")
    parser.add_argument("--host", default="127.0.0.1", help="dirección de escucha")
    parser.add_argument("--port", type=int, default=8000, help="puerto")
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    with create_server(args.db, args.host, args.port) as server:
        print(f"Visor disponible en el puerto {server.server_port}")
        server.serve_forever()


if __name__ == "__main__":
    main()
