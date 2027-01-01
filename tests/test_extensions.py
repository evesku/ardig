from pathlib import Path

import pytest

import ardig.extensions
from ardig.cli import main
from ardig.evaluation import affected_groups, evaluate, run_tool
from ardig.extensions import Check, ExtensionError, Parameter, Registry, Tool, ToolResult, load_registry
from ardig.rules import parse_specification
from ardig.sosi import Document
from ardig.topology import EditRejected, Problem, check

ROOT = Path(__file__).parent.parent
FILE = ROOT / "tests" / "data" / "to_flater.sos"
EXAMPLE = ROOT / "examples" / "ardig-smaflater" / "ardig_smaflater.py"


@pytest.fixture
def doc():
    return Document.read(FILE)


@pytest.fixture
def registry(monkeypatch):
    # Pluginer som er installert på maskinen skal ikke påvirke testene.
    monkeypatch.setattr(ardig.extensions, "entry_points", lambda group: [])
    return load_registry()[0]


@pytest.fixture
def extended(registry):
    return load_registry([EXAMPLE])[0]


def tool(run, *parameters) -> Tool:
    return Tool("prove", "prøv", run, parameters)


# Innmelding


def test_core_tools_use_the_same_api(registry):
    surfaces = {"flytt", "fjern-punkt", "del-grense", "del-grense-løs", "slå-sammen-grenser", "legg-til-punkt", "sett-knutepunkt", "fjern-knutepunkt", "endre", "del", "slå-sammen", "tegn-om", "ny-flate", "streng", "påkrevd", "kopier", "rediger", "ny-egenskap"}
    loose = {"dann-flater", "fjern-flater", "ny-grense", "nytt-punkt", "flytt-punkt", "slett", "rett-topologi", "dann-flate", "fjern-flate", "knytt"}
    assert set(registry.tools) == surfaces | loose
    assert set(registry.rule_types) == {"lovlige_kombinasjoner", "minsteareal"}
    assert set(registry.specifications) == {"fkb-ar5"}


def test_failed_extension_leaves_nothing_behind(registry):
    def register(target):
        target.add_check(Check("ny", "", lambda document, group: []))
        raise RuntimeError("oi")

    with pytest.raises(ExtensionError, match="Pluginen feil kunne ikke lastes: oi"):
        registry.install("feil", register)
    assert registry.checks == {}


@pytest.mark.parametrize(
    "new, message",
    [
        (Tool("flytt", "", None), "finnes fra før"),
        (Tool("kontroll", "", None), "reservert"),
        (Tool("To Ord", "", None), "små bokstaver"),
        (tool(None, Parameter("--a", int, "")), "små bokstaver"),
        (tool(None, Parameter("a", int, ""), Parameter("a", int, "")), "samme navn"),
    ],
)
def test_bad_tools_are_refused(registry, new, message):
    with pytest.raises(ExtensionError, match=message):
        registry.add_tool(new)


def test_installed_extensions_are_found_and_bad_ones_skipped(monkeypatch):
    class Point:
        def __init__(self, name, target):
            self.name, self.target = name, target

        def load(self):
            if self.target is None:
                raise ImportError("mangler pakke")
            return self.target

    good = Point("god", lambda target: target.add_check(Check("ny", "", lambda document, group: [])))
    monkeypatch.setattr(ardig.extensions, "entry_points", lambda group: [Point("feil", None), good])
    registry, errors = load_registry()
    assert set(registry.checks) == {"ny"}
    assert [str(error) for error in errors] == ["Pluginen feil kunne ikke lastes: mangler pakke"]


@pytest.mark.parametrize(
    "code, message", [("x = 1\n", "mangler funksjonen register"), ("1/0\n", "division by zero"), (None, "finnes ikke")]
)
def test_bad_files_are_explained(registry, tmp_path, code, message):
    file = tmp_path / "ny.py"
    if code:
        file.write_text(code, encoding="utf-8")
    with pytest.raises(ExtensionError, match=message):
        load_registry([file])


def test_new_rule_type_and_specification(registry, doc, tmp_path):
    class Forbidden:
        def __init__(self, rule_id, object_type, fields):
            self.id, self.object_type, self.name = rule_id, object_type, fields["egenskap"]

        def check(self, document, group):
            if group.values(self.name):
                yield Problem(self.id, str(group), f"{self.name} er ikke tillatt")

    text = "navn: T\nversjon: 1\nregler:\n- {id: R, type: forbudt, objekttype: ArealressursFlate, egenskap: INFORMASJON}\n"
    (tmp_path / "t.yaml").write_text(text, encoding="utf-8")
    registry.add_rule_type("forbudt", Forbidden)
    registry.add_specification("min", tmp_path / "t.yaml")
    specification = registry.load_specification("min")
    assert [str(p) for p in specification.check(doc)] == [".FLATE 5: INFORMASJON er ikke tillatt"]
    assert parse_specification(text, registry.rule_types).rules[0].id == "R"


# Verktøyene kontrolleres utenfra


def test_careless_tool_cannot_break_shared_boundaries(registry, doc):
    def only_one_curve(document):
        # Flytter knutepunktet på én av de tre kurvene som møtes.
        point = document.by_serial[1].points[0]
        index = document.groups.index(document.by_serial[1])
        return ToolResult(document.replace({index: [(point.n_token, "500")]}))

    registry.add_tool(tool(only_one_curve))
    assert check(doc) == []
    with pytest.raises(EditRejected) as error:
        run_tool(registry, "prove", doc, {})
    assert {p.group for p in error.value.problems} == {".FLATE 5", ".FLATE 6"}


def test_tool_that_rebuilds_the_file_is_checked_in_full(registry, doc):
    def remove_curve(document):
        text = document.text
        return ToolResult(Document(text[: text.index(".KURVE 4:")] + text[text.index(".FLATE 5:") :]))

    registry.add_tool(tool(remove_curve))
    with pytest.raises(EditRejected, match="viser til 4, som ikke finnes"):
        run_tool(registry, "prove", doc, {})


def test_existing_errors_do_not_block_other_work(registry):
    doc = Document(FILE.read_text(encoding="utf-8").replace("..REF :4\n", "..REF :99\n"))
    result = run_tool(registry, "endre", doc, {"objekt": 5, "sett": ["ARTYPE=22"]})
    assert result.new.geometry == ()
    assert [p.group for p in evaluate(result.document, registry).geometry] == [".FLATE 7"]


def test_only_affected_objects_are_evaluated(registry, doc):
    seen = []
    registry.add_check(Check("ser", "", lambda document, group: seen.append(group.serial) or []))
    run_tool(registry, "flytt", doc, {"kurve": 4, "punkt": 2, "til": (6600040, 100165)})
    assert sorted(seen) == [6, 6, 7, 7]  # før og etter


def test_affected_groups(doc):
    index = {group.serial: i for i, group in enumerate(doc.groups)}
    point = doc.by_serial[1].points[1]
    after = doc.replace({index[1]: [(point.e_token, "10300")]})
    assert affected_groups(doc, after) == {index[1], index[5], index[6]}
    assert affected_groups(doc, Document(doc.text)) == set()


def test_crash_in_an_extension_is_named(registry, doc):
    registry.add_tool(tool(lambda document: 1 / 0))
    with pytest.raises(ExtensionError, match="Verktøyet prove feilet"):
        run_tool(registry, "prove", doc, {})
    registry.add_check(Check("feil", "", lambda document, group: [1 / 0]))
    with pytest.raises(ExtensionError, match="Kontrollen feil feilet på .FLATE 5"):
        evaluate(doc, registry)


# Eksempelpluginen


def test_example_check(extended, doc):
    assert [str(p) for p in evaluate(doc, extended).findings] == [".FLATE 7: arealet er 400 m²"]


def test_example_tool_makes_room_for_a_boundary(extended, doc):
    move = {"kurve": 1, "punkt": 3, "til": (6600050, 100030)}
    with pytest.raises(EditRejected, match="representasjonspunktet"):
        run_tool(extended, "flytt", doc, move)
    result = run_tool(extended, "flytt-flatepunkt", doc, {"flate": 5, "til": (6600050, 100010)})
    after = run_tool(extended, "flytt", result.document, move).document
    assert check(Document(after.text)) == []
    with pytest.raises(EditRejected):
        run_tool(extended, "flytt-flatepunkt", doc, {"flate": 5, "til": (6600050, 100150)})


def test_example_in_cli(registry, tmp_path, capsys):
    out = tmp_path / "ut.sos"
    options = ["--plugin", str(EXAMPLE)]
    assert main([*options, "pluginer"]) == 0
    assert main(["--utvidelse", str(EXAMPLE), "utvidelser"]) == 0  # navnene før det het plugin
    assert "flytt-flatepunkt: flytt representasjonspunktet" in capsys.readouterr().out
    args = ["flytt-flatepunkt", str(FILE), str(out), "--flate", "5", "--til", "6600050", "100010"]
    assert main([*options, *args]) == 0
    assert "5000 1000\n" in out.read_text(encoding="utf-8")
    assert main([*options, "kontroll", str(out)]) == 0
    assert "Funn fra smaflater: 1" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(args)  # kommandoen finnes ikke uten pluginen


def test_new_findings_are_shown_but_do_not_stop(registry, tmp_path, capsys):
    extension = tmp_path / "vest.py"
    extension.write_text(
        "from ardig.extensions import Check\n"
        "def west(document, curve):\n"
        "    if any(e < 9500 for _, e in curve.coordinates[1:-1]) and curve.serial == 1:\n"
        "        yield 'går langt vest'\n"
        "def register(registry):\n"
        "    registry.add_check(Check('vest', 'finn kurver i vest', west, frozenset({'KURVE'})))\n",
        encoding="utf-8",
    )
    out = tmp_path / "ut.sos"
    args = ["flytt", str(FILE), str(out), "--kurve", "1", "--punkt", "3", "--til", "6600060", "100090"]
    assert main(["--plugin", str(extension), *args]) == 0
    assert "Nytt funn (vest): .KURVE 1: går langt vest" in capsys.readouterr().out
    assert out.exists()


@pytest.mark.parametrize(
    ("pick", "count", "allowed"),
    [("flate", 1, True), ("sted", 2, True), ("linje", None, True), ("ny grense", None, True), ("sted", 1, False), ("hus", 1, False)],
)
def test_what_can_be_picked_in_the_map(registry, pick, count, allowed):
    new = tool(lambda document, sted: None, Parameter("sted", float, "et sted", count, pick=pick))
    if allowed:
        registry.add_tool(new)
    else:
        with pytest.raises(ExtensionError, match="kan ikke hentes i kartet"):
            registry.add_tool(new)
