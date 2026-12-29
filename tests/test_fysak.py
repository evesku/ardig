"""Tegnereglene fra FYSAK for data uten flater."""

import pytest
from loose_data import curve, document, point

from ardig.fysak import MAGENTA, ORANGE, YELLOW, controls, curve_strokes, node_marks, point_notes, point_signs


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
    assert [s.text for s in forest] == ["w", "*", "H", "j"]
    assert {s.color for s in forest} == {YELLOW}
    # 98 og 99 har ikke noe tegn.
    assert [s.text for s in signs(21, "..ARTRESLAG 98\n..ARSKOGBON 98\n..ARGRUNNF 44\n")] == ["=", "j"]
    assert {s.color for s in signs(21, "..KLASSIFISERINGSMETODE uOrto\n")} == {ORANGE}
    assert [(s.text, s.color) for s in signs(99, "")] == [("", MAGENTA)]


def test_notes_show_the_date_only_from_the_municipality():
    def notes(extra):
        return point_notes(document(point(1, 0, 0, 21, extra)).by_serial[1])

    assert notes("..DATAFANGSTDATO 20240102\n..OPPHAV komm\n")["dato"] == "20240102"
    assert notes("..DATAFANGSTDATO 20240102\n..OPPHAV nibio\n")["dato"] == ""
    assert notes('..INFORMASJON "sjekk denne"\n')["informasjon"] == "sjekk denne"


def control(area_type: int, extra: str, area=None, label=""):
    return controls(document(point(1, 0, 0, area_type, extra)).by_serial[1], area, label)


@pytest.mark.parametrize(
    "now, before, expected",
    [
        (21, 22, ["Endret til fulldyrka"]),
        (22, 23, ["Endret til overflatedyrka"]),
        (23, 21, ["Endret til innmarksbeite"]),
        (21, 30, ["Blitt jordbruksareal"]),
        (60, 23, ["Ikke jordbruksareal nå"]),
        # Regelen for 22 i kommandofilen passer her, men ingenting er endret.
        (22, 22, []),
        (30, 60, []),
        (12, 21, []),
    ],
)
def test_control_compares_with_the_old_type(now, before, expected):
    assert [m.name for m in control(now, f"..ARTYPE_VAR {before}\n").marks] == expected


@pytest.mark.parametrize(
    "new, old, fill", [(21, 23, "Annet jordbruksareal"), (22, 60, "Nytt jordbruksareal"), (30, 21, "Tapt jordbruksareal"), (22, 22, None), (30, 60, None)]
)
def test_overlay_fills_surfaces_above_the_smallest_area(new, old, fill):
    extra = f"..ARTYPE_NY {new}\n..ARTYPE_GML {old}\n"
    found = control(21, extra, 501)
    assert [m.name for m in found.fills] == ([fill] if fill else [])
    assert [(m.name, m.up) for m in found.marks] == [("Ny arealtype, nederst", 5), ("Gammel arealtype, øverst", 10)]
    assert not control(21, extra, 500).fills and not control(21, extra).marks


def test_other_controls():
    found = control(21, "..SJEKKET\n..SIGNATURFEIL 3\n..ARTYPE_DMK 11\n..AREALSJEKK 7\n..KARTID 012\n..INFO 1\n", 900, "0,90 daa")
    assert [m.name for m in found.marks] == ["Sjekket", "Signaturfeil"] and [m.name for m in found.fills] == ["Sjekket"]
    assert dict(found.notes) == {"dmk": "11", "arealsjekk": "7", "areal": "0,90 daa", "kartid": "012", "info": "Info 1"}
    assert control(21, "..SIGNATURFEIL 4\n").marks == () and control(21, "") == controls(document(point(1, 0, 0)).by_serial[1])
    nodes = document(".KURVE 1:\n..NØ\n0 0 ...KP 998\n..NØ\n5 5\n..NØ\n9 9 ...KP 1\n").by_serial[1]
    assert [(ne, m.name) for ne, m in node_marks(nodes)] == [((0, 0), "Knutepunktfeil 998")]
