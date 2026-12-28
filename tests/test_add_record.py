import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import add_record as ar


def album(artist, name, year=2020, genre="Alternative", id=1):
    return {"artistName": artist, "collectionName": name, "releaseDate": f"{year}-01-01T00:00:00Z",
            "primaryGenreName": genre, "collectionId": id, "collectionType": "Album",
            "artworkUrl100": "https://example.com/100x100bb.jpg"}


def form(**changes):
    return {"artist": "A", "album": "B", "genre": "", "year": "", "notes": "", **changes}


SWIFT = [album("Taylor Swift", n) for n in ("Red", "Red (Taylor's Version)", "Red (Deluxe Edition)")]


@pytest.mark.parametrize("artist, title, albums, expected", [
    pytest.param("haim", "days are gone", [album("HAIM", "Days Are Gone")], "Days Are Gone", id="ignores-case"),
    pytest.param("billie eilish", "don't smile at me", [album("Billie Eilish", "dont smile at me")],
                 "dont smile at me", id="ignores-apostrophe"),
    pytest.param("michael buble", "christmas", [album("Michael Bublé", "Christmas")], "Christmas", id="ignores-accent"),
    pytest.param("strokes", "the new abnormal", [album("The Strokes", "The New Abnormal")],
                 "The New Abnormal", id="ignores-leading-the"),
    pytest.param("phoebe bridgers", "stanger in the alps", [album("Phoebe Bridgers", "Stranger in the Alps")],
                 "Stranger in the Alps", id="accepts-small-typo"),
    pytest.param("taylor swift", "red", SWIFT, "Red", id="prefers-exact-title"),
    pytest.param("taylor swift", "red taylors version", SWIFT, "Red (Taylor's Version)", id="keeps-taylors-version"),
    pytest.param("abc", "hits vol 1", [album("ABC", "Hits Vol. 2")], None, id="rejects-other-volume"),
    pytest.param("disclosure", "energy", [album("Energy Band", "Energy")], None, id="rejects-other-artist"),
    pytest.param("bon iver", "bon iver", [album("Bon Iver", "Bon Iver, Bon Iver")], None, id="asks-when-unclear"),
    pytest.param("nobody", "nothing", [], None, id="no-results"),
])
def test_rank(artist, title, albums, expected):
    match, _ = ar.rank(artist, title, albums)
    assert (match and match["collectionName"]) == expected


@pytest.mark.parametrize("body, expected", [
    pytest.param("### Artist\n\nLorde\n\n### Album\n\nMelodrama\n\n### Genre\n\nPick for me\n\n### Year\n\n"
                 "_No response_\n\n### Notes\n\n_No response_",
                 form(artist="Lorde", album="Melodrama"), id="empty-optionals"),
    pytest.param("### Artist\r\n\r\nLorde\r\n\r\n### Album\r\n\r\nMelodrama\r\n\r\n### Genre\r\n\r\nPop\r\n\r\n"
                 "### Year\r\n\r\n2017\r\n\r\n### Notes\r\n\r\nBlue vinyl",
                 form(artist="Lorde", album="Melodrama", genre="Pop", year=2017, notes="Blue vinyl"), id="all-fields-crlf"),
    pytest.param("### Artist\n\nWet Leg\n\n### Album\n\nSelf-Titled", form(artist="Wet Leg", album="Wet Leg"),
                 id="self-titled"),
])
def test_parse_form(body, expected):
    assert ar.parse_form(body) == expected


@pytest.mark.parametrize("body", [
    pytest.param("### Artist\n\nLorde\n\n### Album\n\n_No response_", id="no-album"),
    pytest.param("### Artist\n\nLorde\n\n### Album\n\nX\n\n### Year\n\n77", id="bad-year"),
])
def test_parse_form_rejects(body):
    with pytest.raises(ValueError):
        ar.parse_form(body)


HAIM = [{"artist": "Haim", "title": "Days Are Gone", "genre": "Indie"}]


@pytest.mark.parametrize("fields, found, records, expected", [
    pytest.param({}, album("HAIM", "Women", genre="Pop"), HAIM, {"artist": "Haim", "genre": "Indie"},
                 id="reuses-shelf-spelling-and-genre"),
    pytest.param({}, album("HAIM", "Xmas", genre="Holiday"), HAIM, {"genre": "Holiday"}, id="holiday-beats-usual-genre"),
    pytest.param({"genre": "Rock"}, album("HAIM", "Women"), HAIM, {"genre": "Rock"}, id="form-genre-wins"),
    pytest.param({}, album("Nas", "Illmatic", genre="Hip-Hop/Rap"), [], {"genre": "Hip-Hop"}, id="maps-apple-genre"),
    pytest.param({}, album("X", "HIT ME HARD AND SOFT"), [], {"title": "Hit Me Hard and Soft"}, id="fixes-all-caps"),
    pytest.param({}, album("X", "Torches (Deluxe Edition)"), [], {"title": "Torches"}, id="drops-edition"),
    pytest.param({"album": "Torches (Deluxe Edition)"}, album("X", "Torches (Deluxe Edition)"), [],
                 {"title": "Torches (Deluxe Edition)"}, id="keeps-requested-edition"),
    pytest.param({}, album("X", "Demo - EP"), [], {"title": "Demo", "notes": "EP."}, id="marks-ep"),
    pytest.param({"year": 1965}, album("X", "Y", year=2022), [], {"year": 1965}, id="form-year-wins"),
    pytest.param({"artist": "Local Band", "album": "Tape"}, None, [], {"artist": "Local Band", "title": "Tape"},
                 id="no-match-uses-form"),
])
def test_make_record(fields, found, records, expected):
    record = ar.make_record(form(**fields), found, [found] if found else [], records)
    assert {k: record.get(k) for k in expected} == expected


@pytest.mark.parametrize("record, expected, count", [
    pytest.param({"artist": "Lorde", "title": "Melodrama", "issue": 2}, "added", 2, id="new"),
    pytest.param({"artist": "HAIM", "title": "Days are gone", "issue": 2}, "duplicate", 1, id="duplicate"),
    pytest.param({"artist": "Haim", "title": "Women", "issue": 1}, "updated", 1, id="same-issue-updates"),
])
def test_upsert(record, expected, count):
    records = [{"artist": "Haim", "title": "Days Are Gone", "label": "Columbia", "issue": 1}]
    assert ar.upsert(records, record) == expected
    assert len(records) == count
    assert records[0]["label"] == "Columbia"
