from pathlib import Path

import pytest

from ardig.cli import main
from ardig.rules import RULE_TYPES, SpecError, load_specification, parse_specification, rule_type
from ardig.sosi import Document
from ardig.topology import Problem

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
    (rule,) = AR5.rules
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
        (spec("type: lovlige_kombinasjoner, egenskaper: [A], lovlige: [[1]], ekstra: 1"), "ukjente felt ekstra"),
        (spec("type: lovlige_kombinasjoner, egenskaper: [A, B], lovlige: [[1]]"), "én verdi for hver"),
        (spec("type: lovlige_kombinasjoner, egenskaper: [A], lovlige: [[1], [[1, 2]]]"), "flere ganger"),
        (spec("type: lovlige_kombinasjoner, egenskaper: [A], lovlige: [[1.10]]"), "anførselstegn"),
    ],
)
def test_bad_specifications_are_explained(text, message):
    with pytest.raises(SpecError, match=message):
        parse_specification(text)


def test_new_rule_type_needs_no_change_in_the_engine(monkeypatch):
    monkeypatch.setattr("ardig.rules.RULE_TYPES", dict(RULE_TYPES))

    @rule_type("forbudt")
    class Forbidden:
        def __init__(self, rule_id, object_type, name):
            self.id, self.object_type, self.name = rule_id, object_type, name

        @classmethod
        def from_yaml(cls, rule_id, object_type, fields):
            return cls(rule_id, object_type, fields["egenskap"])

        def check(self, group):
            if group.values(self.name):
                yield Problem(self.id, str(group), f"{self.name} er ikke tillatt")

    specification = parse_specification(spec("type: forbudt, egenskap: ARTYPE"))
    assert [str(p) for p in specification.check(surface(ARTYPE="21"))] == [".FLATE 1: ARTYPE er ikke tillatt"]


def test_cli(tmp_path, capsys):
    own = tmp_path / "egen.yaml"
    own.write_text(spec("type: lovlige_kombinasjoner, egenskaper: [ARTYPE], lovlige: [[[21, 30]]]"), encoding="utf-8")
    assert main(["kontroll", str(FILE), "--spesifikasjon", str(own)]) == 1
    out = capsys.readouterr().out
    assert "Objekter med regler: 3" in out
    assert "Regelbrudd: 1\n  .FLATE 7: ARTYPE 60 er ikke lovlig. Lovlige verdier: 21, 30" in out

    assert main(["kontroll", str(FILE), "--spesifikasjon", "finnes-ikke"]) == 2
    assert "Innebygde: fkb-ar5" in capsys.readouterr().err
