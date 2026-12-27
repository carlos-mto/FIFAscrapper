import pytest

from pipeline_common import normalise_season, season_from_url


@pytest.mark.parametrize(
    ("value", "expected"),
    [("fifa21", "fifa21"), ("FIFA 23", "fifa23"), ("fifa26", "fc26"), ("FC26", "fc26")],
)
def test_normalise_season(value, expected):
    assert normalise_season(value) == expected


@pytest.mark.parametrize(
    ("url", "season"),
    [
        ("https://fifaindex.com/players/fc26?page=2", "fc26"),
        ("https://fifaindex.com/players", None),
    ],
)
def test_season_from_url(url, season):
    assert season_from_url(url) == season
