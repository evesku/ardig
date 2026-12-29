import pytest

from ardig.cli import main
from ardig.properties import set_properties
from ardig.rules import load_specification
from ardig.sosi import Document, SosiError, quote, unquote
from ardig.topology import check, move_point

AR5 = load_specification("fkb-ar5")
TEXT = """.HODE
..TEGNSETT ISO8859-1
..TRANSPAR
...ENHET 1
..OMRÅDE
...MIN-NØ 0 0
...MAX-NØ 100 100
.KURVE 1:
..OBJTYPE ArealressursGrense
..KVALITET
...DATAFANGSTMETODE fot
...SYNBARHET 0
..NØ
0 0 ...KP 1
..NØ
0 100
100 100 ...SYNBARHET 3
100 0
..NØ
0 0 ...KP 1
.FLATE 2:
..OBJTYPE ArealressursFlate
..ARTYPE 21   ! fulldyrka
..ARTRESLAG "98"
..ARSKOGBON 98
..ARGRUNNF 44
..INFORMASJON 'gammel tekst'
..KVALITET 24 200
..REF :1
..NØ
50 50
.SLUTT
"""


@pytest.fixture
def doc():
    return Document(TEXT, "iso8859-1")


def test_only_the_values_change(doc):
    result = set_properties(doc, 2, {"ARTYPE": "23", "artreslag": "39"}, AR5)
    assert result.document.text == TEXT.replace("ARTYPE 21 ", "ARTYPE 23 ").replace('"98"', "39")
    assert result.problems == ()
    assert doc.text == TEXT


def test_rules_are_checked_and_can_be_fixed_in_steps(doc):
    first = set_properties(doc, 2, {"ARTYPE": "30"}, AR5)
    assert [p.message for p in first.new_problems] == [
        "ARTRESLAG 98 er ikke lovlig med ARTYPE 30. Lovlige verdier: 31, 32, 33"
    ]
    second = set_properties(first.document, 2, {"INFORMASJON": "x"}, AR5)
    assert second.problems == first.problems
    assert second.new_problems == ()
    third = set_properties(second.document, 2, {"ARTRESLAG": "31", "ARSKOGBON": "13"}, AR5)
    assert third.problems == ()


def test_only_the_object_value_changes_not_the_point_value(doc):
    result = set_properties(doc, 1, {"SYNBARHET": "3"})
    assert result.document.text == TEXT.replace("SYNBARHET 0", "SYNBARHET 3")


@pytest.mark.parametrize("value", ["enkel", "to ord", "Kåre sa \"hei\"", "it's", "!", ".5", "", ":1", "a & b", "(x)", "100%"])
def test_any_text_survives(doc, value):
    changed = set_properties(doc, 2, {"INFORMASJON": value}).document
    again = Document.from_bytes(changed.to_bytes())
    (raw,) = again.by_serial[2].values("INFORMASJON")
    assert unquote(raw) == value
    assert unquote(quote(value)) == value
    assert [g.name for g in again.groups] == [g.name for g in doc.groups]


@pytest.mark.parametrize(
    "serial, values, message",
    [
        (99, {"ARTYPE": "21"}, "finnes ikke"),
        (2, {"FINNES_IKKE": "1"}, "har ikke egenskapen"),
        (2, {"KVALITET": "1"}, "nøyaktig én verdi"),
        (2, {"REF": ":9"}, "kan ikke endres"),
        (2, {"NØ": "1"}, "kan ikke endres"),
        (2, {"INFORMASJON": "a\n.SLUTT"}, "linjeskift"),
        (2, {"INFORMASJON": "日本"}, "tegnsettet"),
        (2, {"ARTYPE": "21", "..artype": "22"}, "flere ganger"),
    ],
)
def test_unsafe_changes_are_refused(doc, serial, values, message):
    with pytest.raises(SosiError, match=message):
        set_properties(doc, serial, values)


def test_works_together_with_moving(doc):
    assert check(doc) == []
    changed = set_properties(doc, 2, {"ARGRUNNF": "45"}, AR5).document
    moved = move_point(changed, 1, 2, (90, 90)).document
    assert moved.text == TEXT.replace("ARGRUNNF 44", "ARGRUNNF 45").replace("100 100 ...S", "90 90 ...S")
    assert check(Document(moved.text)) == []


def test_cli(doc, tmp_path, capsys):
    source, out = tmp_path / "inn.sos", tmp_path / "ut.sos"
    doc.write(source)
    base = ["endre", str(source), str(out), "--objekt", "2", "--spesifikasjon", "fkb-ar5", "--sett"]
    assert main([*base, "ARGRUNNF=43"]) == 1
    assert "Lovlige verdier: 44, 45" in capsys.readouterr().err
    assert not out.exists()
    assert main([*base, "ARGRUNNF"]) == 2
    assert main([*base, "ARGRUNNF=45", "INFORMASJON=a=b"]) == 0
    assert Document.read(out).by_serial[2].values("INFORMASJON") == ["a=b"]
    assert main([*base, "ARGRUNNF=44"]) == 2
    assert Document.read(out).by_serial[2].values("ARGRUNNF") == ["45"]


def test_several_objects_get_the_same_values():
    second = TEXT[TEXT.index(".FLATE 2:") : TEXT.index(".SLUTT")].replace(".FLATE 2:", ".FLATE 3:")
    third = second.replace(".FLATE 3:", ".FLATE 4:")
    document = Document(TEXT.replace(".SLUTT", f"{second}{third}.SLUTT"))
    changed = set_properties(document, [2, 4], {"ARTYPE": "23"}).document
    assert [changed.by_serial[serial].values("ARTYPE") for serial in (2, 3, 4)] == [["23"], ["21"], ["23"]]
    with pytest.raises(SosiError, match="Objekt 99 finnes ikke"):
        set_properties(document, [2, 99], {"ARTYPE": "23"})


@pytest.mark.parametrize("gone", [["ARTYPE"], ["ARTRESLAG", "ARSKOGBON"], ["ARTYPE", "ARTRESLAG", "ARSKOGBON", "ARGRUNNF"]])
def test_missing_class_is_put_back_in_order(gone):
    full = {"ARTYPE": "21", "ARTRESLAG": "98", "ARSKOGBON": "98", "ARGRUNNF": "44"}
    text = TEXT.replace('"98"', "98").replace("   ! fulldyrka", "")
    lines = [line for line in text.splitlines(True) if not any(line.startswith(f"..{name} ") for name in gone)]
    result = set_properties(Document("".join(lines), "iso8859-1"), 2, {name: full[name] for name in gone}, AR5)
    assert {name: result.document.by_serial[2].values(name) for name in full} == {n: [v] for n, v in full.items()}
    assert result.problems == () and sorted(result.document.text) == sorted(text)
    if gone != ["ARTYPE"] and len(gone) < 4:
        assert result.document.text == text
