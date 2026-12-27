"""Análisis puro de la lista de jugadores: sin red ni base de datos."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urljoin, urlsplit

from pipeline_common import season_from_url

PAGE_SIZE = 50
HEADERS = ["#", "Player", "Pos", "OVR", "POT", "Age", "Club", "Nation"]
PLAYER_HREF_RE = re.compile(r"/players/([0-9]+)-([^/]*)/((?:fifa|fc)[0-9]{2})/?")
TEAM_HREF_RE = re.compile(r"/teams/([0-9]+)-([^/]*)(?:/.*)?")
NATION_HREF_RE = re.compile(r"/nations/([0-9]+)-([^/]*)(?:/.*)?")


class ParseError(Exception):
    """La página no tiene la forma esperada; no se guarda nada de ella."""


@dataclass(frozen=True)
class Entity:
    id: int
    slug: str
    name: str


@dataclass(frozen=True)
class PlayerRow:
    player_id: int
    slug: str
    name: str
    position: str
    ovr: int
    pot: int
    age: int
    club: Entity | None
    nation: Entity


@dataclass(frozen=True)
class ListPage:
    rows: list[PlayerRow]
    declared_total: int
    page: int
    pages: int
    next_url: str | None


def page_number(url: str) -> int:
    value = parse_qs(urlsplit(url).query).get("page", ["1"])[0]
    return int(value) if value.isdigit() else 0


def _text(selector) -> str:
    return " ".join(" ".join(selector.css("*::text").getall()).split())


def _number(cell, field: str, low: int, high: int) -> int:
    value = _text(cell)
    if not value.isdecimal() or not low <= int(value) <= high:
        raise ParseError(f"{field} no válido: {value!r}")
    return int(value)


def _entity(cell, pattern: re.Pattern, field: str) -> Entity:
    link = cell.css("a[href]")
    match = pattern.fullmatch(urlsplit(link.attrib.get("href", "")).path)
    name = _text(link.css(".cell-label"))
    if not match or not name:
        raise ParseError(f"{field} no válido")
    return Entity(int(match[1]), match[2], name)


def _row(row, season: str) -> PlayerRow:
    cells = row.xpath("./td")
    if len(cells) != len(HEADERS):
        raise ParseError(f"fila con {len(cells)} celdas")
    link = cells[1].css("a.entity-link[href]")
    href = link.attrib.get("href", "")
    match = PLAYER_HREF_RE.fullmatch(urlsplit(href).path)
    if not match:
        raise ParseError(f"enlace de jugador no válido: {href!r}")
    if match[3] != season:
        raise ParseError(f"jugador de otra edición: {href!r}")
    name = _text(link.css(".cell-label"))
    if not name:
        raise ParseError(f"nombre vacío: {href!r}")
    position = _text(cells[2].css(".pos-tag"))
    if not re.fullmatch(r"[A-Z]{2,3}", position):
        raise ParseError(f"posición no válida: {position!r}")
    club = None
    if cells[6].css('a[href^="/teams/"]'):
        club = _entity(cells[6], TEAM_HREF_RE, "club")
    elif _text(cells[6]) != "Free Agent":
        raise ParseError(f"club no válido: {href!r}")
    return PlayerRow(
        player_id=int(match[1]),
        slug=match[2],
        name=name,
        position=position,
        ovr=_number(cells[3], "OVR", 1, 99),
        pot=_number(cells[4], "POT", 1, 99),
        age=_number(cells[5], "Age", 14, 70),
        club=club,
        nation=_entity(cells[7], NATION_HREF_RE, "nation"),
    )


def parse_list_page(response, season: str) -> ListPage:
    """Lee una página de la lista de `season`; falla ante cualquier duda."""
    if season_from_url(response.url) != season:
        raise ParseError(f"el sitio redirigió a otra edición (se pidió {season})")

    table = response.css("table.players-table")
    headers = [_text(th).rstrip(" ↓↑") for th in table.css("thead th")]
    if headers != HEADERS:
        raise ParseError(f"cabecera inesperada: {headers}")

    total = re.match(r"\s*([0-9][0-9,]*)\s*·", response.css(".page-subtitle::text").get(default=""))
    if not total:
        raise ParseError("falta el total de jugadores")
    pager = re.fullmatch(r"\s*([0-9]+)\s*/\s*([0-9]+)\s*", _text(response.css(".pager-info")))
    if not pager or not 1 <= int(pager[1]) <= int(pager[2]):
        raise ParseError("falta o no es válido el paginador")
    page, pages = int(pager[1]), int(pager[2])

    rows = [_row(row, season) for row in table.css("tbody tr")]
    if not 1 <= len(rows) <= PAGE_SIZE or (page < pages and len(rows) != PAGE_SIZE):
        raise ParseError(f"{len(rows)} filas en la página {page} de {pages}")

    next_url = None
    for link in response.css("nav.pager a[href]"):
        url = urljoin(response.url, link.attrib["href"])
        # La edición actual se enlaza sin temporada; se pide siempre con ella.
        path = urlsplit(url).path.rstrip("/")
        if page_number(url) == page + 1 and path in {"/players", f"/players/{season}"}:
            next_url = urljoin(url, f"/players/{season}?page={page + 1}")
    if (next_url is None) != (page == pages):
        raise ParseError(f"enlace a la página siguiente incoherente en {page} de {pages}")

    return ListPage(rows, int(total[1].replace(",", "")), page, pages, next_url)
