import json
import threading
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

import pytest

from storage import PlayerStore
from web import create_server, display_name

BASE = "https://fifaindex.com"
PLAYERS = [
    ("1", f"{BASE}/players/1-kylian-mbappe/fifa21", "Kylian Mbappé", 178, "ok"),
    ("2", f"{BASE}/players/2-lionel-messi/fifa21", "Lionel Messi", 170, "ok"),
    ("3", f"{BASE}/players/3-virgil-van-dijk/fifa21", "Virgil 100% Dijk", 193, "partial"),
    ("4", f"{BASE}/players/4-erling-haaland/fifa21", None, None, "pending"),
    ("5", f"{BASE}/player/5/sergio-ramos/fifa21/", None, None, "pending"),
]


def add_players(path, players, season="fifa21"):
    store = PlayerStore(path)
    store.upsert_urls([{"player_id": p[0], "season": season, "url": p[1]} for p in players])
    for player_id, _, name, height, status in players:
        if status != "pending":
            player = {"player_id": player_id, "season": season}
            store.record_result(player, name, height, status)
    store.close()


@pytest.fixture
def serve(tmp_path):
    database = tmp_path / "players #1?.sqlite3"
    server = create_server(database, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()

    def get(path, **params):
        url = f"http://127.0.0.1:{server.server_port}{path}?{urlencode(params)}"
        with urlopen(url, timeout=5) as response:
            body = response.read()
            return json.loads(body) if path.startswith("/api/") else (response.headers, body)

    get.database = database
    yield get
    server.shutdown()
    server.server_close()


@pytest.fixture
def client(serve):
    add_players(serve.database, PLAYERS)
    return serve


def ids(result):
    return [row["player_id"] for row in result["rows"]]


def test_missing_database_is_empty_and_not_created(serve):
    assert serve("/api/summary")["total"] == 0
    assert serve("/api/players")["rows"] == []
    assert not serve.database.exists()


def test_database_without_table_is_empty(serve):
    serve.database.touch()

    assert serve("/api/summary")["seasons"] == []
    assert serve("/api/players")["total"] == 0


def test_page_has_security_headers(serve):
    headers, body = serve("/")

    assert b"<title>FIFA Scraper</title>" in body
    assert headers["Content-Type"] == "text/html; charset=utf-8"
    assert headers["Cache-Control"] == "no-store"
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert "default-src 'none'; style-src 'sha256-" in headers["Content-Security-Policy"]


def test_summary_and_default_season(client):
    add_players(client.database, PLAYERS[:1], "fifa09")
    result = client("/api/summary")

    assert result["seasons"] == ["fifa21", "fifa09"]
    assert result["season"] == "fifa21"
    assert result["counts"] == {"ok": 2, "partial": 1, "pending": 2}
    assert result["total"] == 5
    assert result["height"] == {"min": 170, "avg": 180.3, "max": 193}
    assert [b["count"] for b in result["histogram"]] == [1, 1, 0, 0, 1]
    assert result["last_fetched_at"]
    assert client("/api/summary", season="fifa09")["total"] == 1


def test_search_ignores_accents_and_case(client):
    assert ids(client("/api/players", q="MBAPPE")) == ["1"]
    assert ids(client("/api/players", q="mbappé")) == ["1"]


@pytest.mark.parametrize(("query", "expected"), [("%", ["3"]), ("_", [])])
def test_search_wildcards_are_literal(client, query, expected):
    assert ids(client("/api/players", q=query)) == expected


def test_names_come_from_url_slug(client):
    rows = client("/api/players", status="pending")["rows"]

    assert [row["name"] for row in rows] == ["Erling Haaland", "Sergio Ramos"]
    assert ids(client("/api/players", q="ramos")) == ["5"]


@pytest.mark.parametrize(
    ("direction", "expected"),
    [("asc", ["2", "1", "3", "4", "5"]), ("desc", ["3", "1", "2", "4", "5"])],
)
def test_sort_keeps_missing_heights_last(client, direction, expected):
    assert ids(client("/api/players", sort="height_cm", dir=direction)) == expected


def test_pagination(serve):
    add_players(
        serve.database,
        [
            (f"{i:03}", f"{BASE}/players/{i}-jugador/fifa21", None, None, "pending")
            for i in range(51)
        ],
    )
    second = serve("/api/players", page=2)

    assert (second["total"], second["page"], second["pages"]) == (51, 2, 2)
    assert ids(second) == ["050"]
    assert len(serve("/api/players")["rows"]) == 50
    assert serve("/api/players", page="9" * 30)["page"] == 2


def test_invalid_params_fall_back_to_defaults(client):
    default = client("/api/players")
    result = client(
        "/api/players", page="x", sort="url; DROP", dir="up", status="nope", season="fifa99"
    )

    assert result == default
    assert client("/api/players", page=-3) == default


def test_unknown_path_is_404(client):
    with pytest.raises(HTTPError) as error:
        client("/players.sqlite3")

    assert error.value.code == 404


def test_requests_do_not_write_database(client):
    before = client.database.read_bytes()

    client("/api/summary")
    client("/api/players", q="messi")

    assert client.database.read_bytes() == before


def test_percent_encoded_slug_is_decoded():
    url = f"{BASE}/player/161754/javi-garc%C3%ADa/fifa21/"

    assert display_name("161754", None, url) == "Javi García"
