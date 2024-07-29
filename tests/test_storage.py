import csv

from storage import PlayerStore

PLAYER = {
    "player_id": "158023",
    "season": "fifa21",
    "url": "https://fifaindex.com/players/158023-lionel-messi/fifa21",
}


def test_store_tracks_success_and_exports_csv(tmp_path):
    database = tmp_path / "players.sqlite3"
    output = tmp_path / "players_info.csv"
    store = PlayerStore(database)

    store.upsert_urls([PLAYER, PLAYER])
    assert len(store.pending_players("fifa21")) == 1

    store.mark_attempt("158023", "fifa21")
    store.record_result(PLAYER, "Lionel Messi", 170, "ok")
    store.export_csv(output, "fifa21")
    store.close()

    with output.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    assert len(rows) == 1
    assert rows[0]["name"] == "Lionel Messi"
    assert rows[0]["height_cm"] == "170"
    assert rows[0]["status"] == "ok"


def test_store_marks_rate_limited_errors(tmp_path):
    store = PlayerStore(tmp_path / "players.sqlite3")
    store.upsert_urls([PLAYER])
    store.mark_attempt("158023", "fifa21")
    store.record_error(PLAYER, "HttpError", 403)

    assert store.summary("fifa21") == {"rate_limited": 1}
    assert store.pending_players("fifa21") == []
    assert store.pending_players("fifa21", retry_errors=True) == []
    store.close()
