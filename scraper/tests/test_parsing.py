from pathlib import Path

import pytest
from pages import page_html, row_html
from scrapy.http import HtmlResponse

from parsing import Entity, ParseError, parse_list_page

FIXTURE = (Path(__file__).parent / "fixtures" / "list_fc26.html").read_text(encoding="utf-8")
URL = "https://fifaindex.com/players/fc26"


def parse(body: str, url: str = URL, season: str = "fc26"):
    return parse_list_page(HtmlResponse(url=url, body=body.encode(), encoding="utf-8"), season)


def test_saved_page_rows():
    page = parse(FIXTURE)

    assert (page.declared_total, page.page, page.pages, page.next_url) == (3, 1, 1, None)
    putellas, mbappe, riquelme = page.rows
    assert (putellas.player_id, putellas.slug) == (227203, "alexia-putellas")
    assert (putellas.position, putellas.ovr, putellas.pot, putellas.age) == ("CM", 91, 91, 31)
    assert putellas.club == Entity(116325, "fc-barcelona", "FC Barcelona")
    assert putellas.nation == Entity(45, "spain", "Spain")
    assert (mbappe.name, mbappe.pot) == ("Kylian Mbappé", 92)
    assert riquelme.club is None
    assert riquelme.nation.name == "Argentina"


def test_full_page_has_next_url():
    page = parse(page_html(range(1, 51), pages=2, total=60))

    assert len(page.rows) == 50
    assert page.next_url == f"{URL}?page=2"


@pytest.mark.parametrize(
    ("href", "accepted"),
    [("/players?page=2", True), ("/players/fc25?page=2", False), ("/teams?page=2", False)],
)
def test_next_link_may_omit_the_current_season(href, accepted):
    body = page_html(range(1, 51), pages=2, total=60).replace("/players/fc26?page=2", href)

    if accepted:
        assert parse(body).next_url == f"{URL}?page=2"
    else:
        with pytest.raises(ParseError):
            parse(body)


@pytest.mark.parametrize("season", ["fifa05", "fifa23", "fc24"])
def test_other_seasons_share_the_markup(season):
    page = parse(FIXTURE.replace("fc26", season), f"https://fifaindex.com/players/{season}", season)

    assert len(page.rows) == 3


MID = page_html(range(1, 51), pages=2, total=60)


@pytest.mark.parametrize(
    "body",
    [
        FIXTURE.replace(">Pos<", ">Position<"),
        FIXTURE.replace("<strong>91</strong>", "", 1),
        FIXTURE.replace(">31</td>", ">131</td>"),
        FIXTURE.replace("Free Agent</span></td>", "Unknown</span></td>"),
        FIXTURE.replace('href="/nations/45-spain/fc26"', 'href="/x"'),
        FIXTURE.replace("3 · Search", "Search"),
        FIXTURE.replace("1 / 1", "1"),
        FIXTURE.replace("/players/227203-alexia-putellas/fc26", "/players/227203-alexia/fc25"),
        MID.replace(row_html(50), ""),
        MID.replace('<a href="/players/fc26?page=2">Next →</a>', ""),
        "<html><body></body></html>",
    ],
)
def test_unexpected_markup_fails(body):
    with pytest.raises(ParseError):
        parse(body)


@pytest.mark.parametrize(
    "url", ["https://fifaindex.com/players", "https://fifaindex.com/players/fc25"]
)
def test_redirect_to_another_edition_fails(url):
    with pytest.raises(ParseError, match="redirigió"):
        parse(FIXTURE, url)
