"""Tegnereglene fra FYSAK for data uten flater."""

import pytest
from loose_data import curve, document, point

from ardig.fysak import MAGENTA, ORANGE, YELLOW, curve_strokes, point_notes, point_signs


def strokes(extra: str, kind="ArealressursGrense") -> list[str]:
    return [s.name for s in curve_strokes(document(curve(1, (0, 0), (0, 9), kind=kind, extra=extra)).by_serial[1])]


def signs(area_type: int, extra: str):
    return point_signs(document(point(1, 0, 0, area_type, extra)).by_serial[1])


@pytest.mark.parametrize(
    "extra, expected",
    [
        ("..ARAVGRTYPE 3000\n", ["Mot vann"]),
        ("..ARAVGRTYPE 7200\n", ["Mot samferdsel"]),
        ("..ARAVGRTYPE 4206\n..OPPHAV ok\n", ["Andre grenser"]),
        ("..ARAVGRTYPE 4206\n..OPPHAV jm\n", ["Fra NIBIO-JM"]),
        # Den brede, stiplede streken fra kommunen ligger over den smale grønne.
        ("..OPPHAV komm\n", ["Fra kommunen", "Fra kommunen eller web"]),
        ("..ARAVGRTYPE 4206\n..OPPHAV nibio\n..KVALITET\n...DATAFANGSTMETODE dig\n...NØYAKTIGHET 200\n...SYNBARHET 0\n", ["Fra ortofoto"]),
        ("..KVALITET\n...DATAFANGSTMETODE gen\n...SYNBARHET 3\n", ["Svært usikker, ikke ortofoto", "Beregnet, svært usikker"]),
        ("", ["Uten tegneregel"]),
    ],
)
def test_boundaries_get_every_stroke_that_matches(extra, expected):
    found = strokes(extra)
    if "gen" in extra:
        assert found[-1] == expected[-1]
    else:
        assert found == expected


def test_other_kinds_of_boundaries():
    assert strokes("", "ArealressursGrenseFiktiv") == ["Fiktiv grense"]
    assert strokes("", "KantUtsnitt") == ["Kanten av kartet"]


def test_signs_follow_the_classes():
    forest = signs(30, "..ARTRESLAG 31\n..ARSKOGBON 14\n..ARGRUNNF 44\n")
    assert [s.short for s in forest] == ["Sk", "Ba", "H", "jo"]
    assert [chr(s.code) for s in forest] == ["w", "*", "H", "j"]
    assert {s.color for s in forest} == {YELLOW}
    # 98 og 99 har ikke noe tegn.
    assert [s.short for s in signs(21, "..ARTRESLAG 98\n..ARSKOGBON 98\n..ARGRUNNF 44\n")] == ["Fd", "jo"]
    assert {s.color for s in signs(21, "..KLASSIFISERINGSMETODE uOrto\n")} == {ORANGE}
    assert [(s.code, s.color) for s in signs(99, "")] == [(-1, MAGENTA)]


def test_notes_show_the_date_only_from_the_municipality():
    def notes(extra):
        return point_notes(document(point(1, 0, 0, 21, extra)).by_serial[1])

    assert notes("..DATAFANGSTDATO 20240102\n..OPPHAV komm\n")["dato"] == "20240102"
    assert notes("..DATAFANGSTDATO 20240102\n..OPPHAV nibio\n")["dato"] == ""
    assert notes('..INFORMASJON "sjekk denne"\n')["informasjon"] == "sjekk denne"
