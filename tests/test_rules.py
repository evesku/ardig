from pathlib import Path

import pytest

from ardig.cli import main
from ardig.evaluation import run_tool
from ardig.extensions import load_registry
from ardig.rules import SpecError, load_specification, parse_specification
from ardig.sosi import Document

FILE = Path(__file__).parent / "data" / "to_flater.sos"
AR5 = load_specification("fkb-ar5")


def surface(**values: str) -> Document:
    properties = "".join(f"..{name} {value}\n" for name, value in values.items())
    return Document(f".HODE\n..TEGNSETT UTF-8\n.FLATE 1:\n..OBJTYPE ArealressursFlate\n{properties}.SLUTT\n")


def ar5(code: str) -> list[str]:
    names = ("ARTYPE", "ARTRESLAG", "ARSKOGBON", "ARGRUNNF")
    return [problem.message for problem in AR5.check(surface(**dict(zip(names, code.split()))))]


def spec(rule: str) -> str:
    return f"navn: Test\nversjon: 1\nregler:\n  - {{id: R, objekttype: ArealressursFlate, {rule}}}\n"


def test_ar5_has_every_allowed_class():
    rule = AR5.rules[0]
    per_type = {}
    for combination in rule.allowed:
        per_type[combination[0]] = per_type.get(combination[0], 0) + 1
    # Antall per arealtype i vedlegg C i FKB-AR5 5.0.1.
    assert per_type == {
        "11": 1, "12": 1, "21": 2, "22": 3, "23": 15, "30": 54,
        "50": 10, "60": 16, "70": 1, "81": 1, "82": 1, "99": 1,
    }  # fmt: skip
    assert len(rule.allowed) == 106


@pytest.mark.parametrize("code", ["21 98 98 44", "23 99 98 43", "30 31 11 42", "50 39 11 46", "60 32 13 45", "81 98 98 98"])
def test_allowed_classes(code):
    assert ar5(code) == []


@pytest.mark.parametrize(
    "code, message",
    [
        ("21 98 98 43", "ARGRUNNF 43 er ikke lovlig med ARTYPE 21 ARTRESLAG 98 ARSKOGBON 98. Lovlige verdier: 44, 45"),
        ("21 31 98 44", "ARTRESLAG 31 er ikke lovlig med ARTYPE 21. Lovlige verdier: 98"),
        ("30 31 12 42", "ARGRUNNF 42 er ikke lovlig med ARTYPE 30 ARTRESLAG 31 ARSKOGBON 12. Lovlige verdier: 41, 43, 44, 45"),
        ("50 39 12 44", "ARSKOGBON 12 er ikke lovlig med ARTYPE 50 ARTRESLAG 39. Lovlige verdier: 11, 13, 14, 15"),
    ],
)
def test_forbidden_classes_say_what_is_allowed(code, message):
    assert ar5(code) == [message]


def test_unknown_first_value():
    assert ar5("24 98 98 44")[0].startswith("ARTYPE 24 er ikke lovlig. Lovlige verdier: 11, 12,")


def test_missing_and_repeated_values():
    document = surface(ARTYPE="21 22", ARTRESLAG="98", ARSKOGBON="98")
    assert [p.message for p in AR5.check(document)] == ["ARTYPE har 2 verdier, skal ha én", "ARGRUNNF mangler"]


def test_quotes_do_not_matter():
    assert ar5("'21' \"98\" 98 44") == []


def test_other_object_types_are_ignored():
    document = Document(surface(ARTYPE="21").text.replace("ArealressursFlate", "Bygning"))
    assert AR5.check(document) == []
    assert not any(map(AR5.covers, document.groups))


@pytest.mark.parametrize(
    "text, message",
    [
        ("navn: [", "Ugyldig YAML"),
        ("navn: Test\nversjon: 1\n", "mangler regler"),
        (spec("type: finnes_ikke"), "ukjent type"),
        (spec("type: lovlige_kombinasjoner, egenskaper: [A], lovlig: [[1]]"), "mangler lovlige"),
        (spec("type: lovlige_kombinasjoner, egenskaper: [A], lovlige: [[1]], hurtigklasser: [[2]]"), "hurtigklassen 2"),
        (spec("type: lovlige_kombinasjoner, egenskaper: [A], lovlige: [[1]], ekstra: 1"), "ukjente felt ekstra"),
        (spec("type: lovlige_kombinasjoner, egenskaper: [A, B], lovlige: [[1]]"), "én verdi for hver"),
        (spec("type: lovlige_kombinasjoner, egenskaper: [A], lovlige: [[1], [[1, 2]]]"), "flere ganger"),
        (spec("type: lovlige_kombinasjoner, egenskaper: [A], lovlige: [[1.10]]"), "anførselstegn"),
    ],
)
def test_bad_specifications_are_explained(text, message):
    with pytest.raises(SpecError, match=message):
        parse_specification(text)


def test_cli(tmp_path, capsys):
    own = tmp_path / "egen.yaml"
    own.write_text(spec("type: lovlige_kombinasjoner, egenskaper: [ARTYPE], lovlige: [[[21, 30]]]"), encoding="utf-8")
    assert main(["kontroll", str(FILE), "--spesifikasjon", str(own)]) == 1
    out = capsys.readouterr().out
    assert "Objekter med regler: 3" in out
    assert "Regelbrudd: 1\n  .FLATE 7: ARTYPE 60 er ikke lovlig. Lovlige verdier: 21, 30" in out

    assert main(["kontroll", str(FILE), "--spesifikasjon", "finnes-ikke"]) == 2
    assert "Kjente: fkb-ar5" in capsys.readouterr().err


# Minsteareal. Flate 7 er 0,4 daa myr inni flate 6, som er skog.


def small(document: Document, specification=AR5) -> list[str]:
    return [str(p) for p in specification.check(document) if p.advisory]


def with_types(**types: str) -> Document:
    text = FILE.read_text(encoding="utf-8")
    for old, new in types.items():
        text = text.replace(f"..ARTYPE {old[1:]}\n", f"..ARTYPE {new}\n")
    return Document(text)


@pytest.mark.parametrize(
    "around, limit", [("30", "2"), ("23", "1"), ("22", "0,5"), ("21", None), ("12", "2")]
)
def test_minimum_area_depends_on_what_is_around(around, limit):
    expected = [f".FLATE 7: 0,40 daa er under minstearealet på {limit} daa"] if limit else []
    assert small(with_types(_30=around)) == expected


def test_agricultural_land_keeps_its_own_limit_inside_other_agricultural_land():
    assert small(with_types(_30="21", _60="23")) == [".FLATE 7: 0,40 daa er under minstearealet på 0,5 daa"]


@pytest.mark.parametrize("kind, official", [("12", "samf"), ("81", "vann"), ("82", "vann")])
def test_only_official_road_and_water_data_have_no_minimum_area(kind, official):
    expected = [".FLATE 7: 0,40 daa er under minstearealet på 0,5 daa"]
    assert small(inside({"ARTYPE": "30"}, {"ARTYPE": kind, "OPPHAV": official})) == []
    assert small(inside({"ARTYPE": "30"}, {"ARTYPE": kind, "OPPHAV": "nibio"})) == expected
    assert small(inside({"ARTYPE": "30"}, {"ARTYPE": kind})) == expected
    # Grensen inni innmarksbeite er 1 daa, men den gjør ikke kravet strengere.
    assert small(inside({"ARTYPE": "23"}, {"ARTYPE": kind})) == expected
    assert small(inside({"ARTYPE": "30"}, {"ARTYPE": "30", "OPPHAV": official})) != []


def inside(outer: dict[str, str], inner: dict[str, str]) -> Document:
    """Filen med nye egenskaper på flate 6, og på flate 7 som ligger inni den."""
    text = FILE.read_text(encoding="utf-8")
    start, end = text.split("..ARTYPE 30\n")
    middle, end = end.split("..ARTYPE 60\n")
    first, second = ("".join(f"..{name} {value}\n" for name, value in v.items()) for v in (outer, inner))
    return Document(start + first + middle + second + end)


def classes(code: str) -> dict[str, str]:
    return dict(zip(("ARTYPE", "ARTRESLAG", "ARSKOGBON", "ARGRUNNF"), code.split()))


@pytest.mark.parametrize(
    "outer, inner, limit",
    [
        # Bonitet: én klasse, to klasser, og impediment
        ("30 31 13 44", "30 31 12 44", "5"),
        ("30 31 11 44", "30 31 12 44", "5"),
        ("30 31 14 44", "30 31 12 44", "2"),
        ("30 31 11 44", "30 31 13 44", "2"),
        ("30 31 12 44", "30 31 15 44", "2"),
        ("30 31 12 44", "30 31 11 44", "2"),
        ("30 31 13 44", "30 31 11 44", "0,5"),
        # Treslag og grunnforhold
        ("30 31 13 44", "30 32 13 44", "5"),
        ("30 31 13 44", "30 31 13 45", "5"),
        ("30 31 13 44", "30 31 13 43", "10"),
        ("30 31 13 44", "30 31 14 43", "5"),
        ("50 39 11 44", "50 39 11 46", "2"),
        ("50 39 11 46", "50 39 11 43", "2"),
        ("50 39 11 43", "50 39 11 44", "2"),
        ("50 39 11 44", "50 39 11 42", "10"),
        ("60 39 11 45", "60 31 13 45", "2"),
        ("21 98 98 44", "21 98 98 45", "4"),
        ("22 98 98 44", "22 98 98 43", "4"),
        ("23 39 98 44", "23 31 98 44", "4"),
    ],
)
def test_minimum_area_inside_the_same_land_type(outer, inner, limit):
    message = f".FLATE 7: 0,40 daa er under minstearealet på {limit} daa når flatene rundt har samme ARTYPE"
    assert small(inside(classes(outer), classes(inner))) == [message]


def test_equal_neighbours_leave_the_ordinary_minimum_area():
    same = classes("30 31 13 44")
    assert small(inside(same, same)) == [".FLATE 7: 0,40 daa er under minstearealet på 2 daa"]


def test_roads_along_the_surface_do_not_count_as_neighbours():
    rule = "type: minsteareal, egenskap: ARTYPE, daa: {30: 2}, naboer: {%sgrenser: [{verdi: 30, egenskap: B, daa: 90}]}"
    text = ".HODE\n..TEGNSETT UTF-8\n..TRANSPAR\n...KOORDSYS 22\n...ORIGO-NØ 0 0\n...ENHET 1\n"
    lines = {1: "0 0\n100 0", 2: "0 0\n0 100\n100 100\n100 0", 3: "100 0\n200 0\n200 -100\n-100 -100\n-100 0\n0 0"}
    lines[4] = "0 0\n-100 0\n-100 200\n200 200\n200 0\n100 0"
    text += "".join(f".KURVE {n}:\n..NØ\n{points}\n" for n, points in lines.items())
    for number, kind, bonitet, refs in ((5, 30, 1, ":1 :-2"), (6, 30, 2, ":1 :3"), (7, 12, 0, ":2 :4")):
        text += f".FLATE {number}:\n..OBJTYPE ArealressursFlate\n..ARTYPE {kind}\n..B {bonitet}\n..REF {refs}\n"
    document = Document(text + ".SLUTT\n")
    # Flate 6 er også under grensen, men mot kanten av filen vet vi ikke hva som er utenfor.
    ignoring = small(document, parse_specification(spec(rule % "se_bort_fra: 12, ")))
    assert ignoring == [".FLATE 5: 10,00 daa er under minstearealet på 90 daa når flatene rundt har samme ARTYPE"]
    assert small(document, parse_specification(spec(rule % ""))) == []


def test_neighbours_are_judged_again_when_the_surface_around_changes():
    registry, _ = load_registry()
    document = inside(classes("30 31 13 44"), classes("30 31 11 44"))
    assert small(document) != []
    before = inside(classes("21 98 98 44"), classes("30 31 11 44"))
    assert small(before) == []
    values = {"objekt": 6, "sett": ["ARTYPE=30", "ARTRESLAG=31", "ARSKOGBON=12"]}
    changed = run_tool(registry, "endre", before, values, AR5)
    assert [p.group for p in changed.new.findings] == [".FLATE 7"]


def test_minimum_area_follows_moves_and_changes_to_neighbours():
    registry, _ = load_registry()
    ten = parse_specification(spec("type: minsteareal, egenskap: ARTYPE, daa: {21: 10}"))
    document = Document.read(FILE)
    values = {"kurve": 1, "punkt": 3, "til": [6600060, 100090]}
    values["til"] = [document.origin[0] + 60, document.origin[1] + 90]
    moved = run_tool(registry, "flytt", document, values, ten)
    assert [str(p) for p in moved.new.findings] == [".FLATE 5: 9,71 daa er under minstearealet på 10 daa"]
    assert moved.new.rules == ()

    # Flate 7 blir vurdert på nytt når flaten rundt får en ny arealtype.
    meadow = with_types(_30="21")
    assert small(meadow) == []
    changed = run_tool(registry, "endre", meadow, {"objekt": 6, "sett": ["ARTYPE=30"]}, AR5)
    assert [p.group for p in changed.new.findings] == [".FLATE 7"]


def test_minimum_area_is_advisory_on_the_command_line(tmp_path, capsys):
    path = tmp_path / "regler.yaml"
    path.write_text(spec("type: minsteareal, egenskap: ARTYPE, daa: {60: 2}"), encoding="utf-8")
    assert main(["kontroll", str(FILE), "--spesifikasjon", str(path)]) == 0
    out = capsys.readouterr().out
    assert "Regelbrudd: 0" in out and "Funn fra R: 1\n  .FLATE 7: 0,40 daa" in out


@pytest.mark.parametrize(
    "limits",
    [
        "{}, inni: 3",
        "2",
        "{21: 0}",
        "{21: ja}",
        "{21: .inf}",
        "{21: 1}, ukjent: 1",
        "{21: 1}, unntak: {for: {12: samf}}",
        "{21: 1}, unntak: {egenskap: A, for: 12}",
        "{21: 1}, naboer: {grenser: 3}",
        "{21: 1}, naboer: {grenser: [{verdi: 21, egenskap: A}]}",
        "{21: 1}, naboer: {grenser: [{verdi: 21, egenskap: A, daa: 0}]}",
        "{21: 1}, naboer: {grenser: [{verdi: 21, egenskap: 3, daa: 1}]}",
        "{21: 1}, naboer: {grenser: [{verdi: 1.5, egenskap: A, daa: 1}]}",
    ],
)
def test_bad_minimum_areas_are_refused(limits):
    with pytest.raises(SpecError):
        parse_specification(spec(f"type: minsteareal, egenskap: ARTYPE, daa: {limits}"))


# Lovlige valg når egenskaper endres


def test_every_code_in_the_combinations_has_a_name():
    rule = AR5.rules[0]
    for row in rule.allowed:
        for name, value in zip(rule.properties, row):
            assert AR5.codes[name][value]


def test_options_follow_the_values_in_front():
    rule = AR5.combinations_for(surface(ARTYPE="30").by_serial[1])
    assert len(rule.options([])) == 12
    assert rule.options(["21"]) == ["98"]
    assert rule.options(["30", "31", "15"]) == ["44", "45"]
    assert rule.options(["30", "98"]) == []


@pytest.mark.parametrize(
    "chosen, wanted, result",
    [
        ("21", "30 31 13 44", "21 98 98 44"),  # grunnforholdet beholdes
        ("11", "30 31 13 44", "11 98 98 98"),  # bare ett svar er mulig
        ("30", "21 98 98 44", "30 - - -"),  # treslaget må velges
        ("30 32", "21 98 98 44", "30 32 - -"),
        ("30 32 13", "21 98 98 44", "30 32 13 44"),
        ("60", "30 31 13 44", "60 31 13 45"),
    ],
)
def test_changing_one_value_keeps_what_is_still_allowed(chosen, wanted, result):
    values = AR5.rules[0].complete(chosen.split(), wanted.split())
    assert " ".join(value or "-" for value in values) == result


@pytest.mark.parametrize("codes", ["3", "{ARTYPE: 3}", "{ARTYPE: {1.5: x}}"])
def test_bad_code_names_are_refused(codes):
    with pytest.raises(SpecError):
        parse_specification(f"koder: {codes}\n" + spec("type: minsteareal, egenskap: ARTYPE, daa: {21: 1}"))
