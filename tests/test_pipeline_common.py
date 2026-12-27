from scrapy.http import TextResponse

from pipeline_common import (
    extract_height_cm,
    extract_player_name,
    is_player_url,
    next_page_url,
    player_id_from_url,
    read_player_urls,
)


def response(url: str, body: str) -> TextResponse:
    return TextResponse(url=url, body=body.encode("utf-8"), encoding="utf-8")


def test_player_url_helpers_support_current_and_legacy_urls():
    current = "https://fifaindex.com/players/158023-lionel-messi/fifa21"
    legacy = "https://www.fifaindex.com/player/158023/lionel-messi/fifa21/"

    assert is_player_url(current)
    assert is_player_url(legacy)
    assert player_id_from_url(current) == "158023"
    assert player_id_from_url(legacy) == "158023"


def test_next_page_uses_page_parameter():
    page = response(
        "https://fifaindex.com/players/fifa21",
        '<a href="?page=2">Next</a><a href="?page=3">3</a>',
    )

    assert next_page_url(page) == "https://fifaindex.com/players/fifa21?page=2"


def test_detail_fields_are_extracted_from_visible_text():
    detail = response(
        "https://fifaindex.com/players/158023-lionel-messi/fifa21",
        "<html><body><h1>Lionel Messi</h1><p>34 y.o.170 cm 72 kg</p></body></html>",
    )

    assert extract_player_name(detail) == "Lionel Messi"
    assert extract_height_cm(detail) == 170


def test_height_supports_adjacent_html_text_nodes():
    detail = response(
        "https://fifaindex.com/players/158023-lionel-messi/fifa21",
        "<html><body><span>170 cm</span><span>72 kg</span></body></html>",
    )

    assert extract_height_cm(detail) == 170


def test_height_supports_definition_list_markup():
    detail = response(
        "https://fifaindex.com/players/158023-lionel-messi/fifa21",
        "<html><body><dl><dt>Height</dt><dd>170 cm</dd>"
        "<dt>Weight</dt><dd>72 kg</dd></dl></body></html>",
    )

    assert extract_height_cm(detail) == 170


def test_read_player_urls_supports_structured_csv(tmp_path):
    path = tmp_path / "players.csv"
    path.write_text(
        "player_id,season,url\n"
        "158023,fifa21,https://fifaindex.com/players/158023-lionel-messi/fifa21\n"
        "158023,fifa21,https://fifaindex.com/players/158023-lionel-messi/fifa21\n",
        encoding="utf-8",
    )

    rows = read_player_urls(path)

    assert len(rows) == 1
    assert rows[0]["player_id"] == "158023"
