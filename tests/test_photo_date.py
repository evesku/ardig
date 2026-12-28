"""Fotodatoen settes på det som er registrert på nytt, og ikke på naboene."""

from datetime import date, timedelta
from pathlib import Path

import pytest

from ardig.cli import main
from ardig.evaluation import run_tool
from ardig.extensions import load_registry
from ardig.sosi import Document, SosiError

FILE = Path(__file__).parent / "data" / "to_flater.sos"
DATES = "..DATAFANGSTDATO 19920601\n..VERIFISERINGSDATO 20010203\n"
PHOTO = date(2025, 6, 14)


def dated() -> str:
    """Testfilen med datoer på alt unntatt kurve 4."""
    text = FILE.read_text(encoding="utf-8")
    for start in (".KURVE 1:", ".KURVE 2:", ".KURVE 3:", ".FLATE 5:", ".FLATE 6:", ".FLATE 7:"):
        kind = "ArealressursGrense" if "KURVE" in start else "ArealressursFlate"
        old = f"{start}\n..OBJTYPE {kind}\n"
        assert old in text
        text = text.replace(old, old + DATES)
    return text


@pytest.fixture
def run():
    registry, _ = load_registry()
    specification = registry.load_specification("fkb-ar5")

    def run(tool, values, photo_date=PHOTO, text=None):
        document = Document(text or dated())
        after = run_tool(registry, tool, document, values, specification, photo_date).document
        assert [g.text for g in Document(after.text).groups] == [g.text for g in after.groups]
        return after

    return run


def with_photo_date(document) -> set[int]:
    found = {s for s, g in document.by_serial.items() if g.values("DATAFANGSTDATO") == ["20250614"]}
    assert found == {s for s, g in document.by_serial.items() if g.values("VERIFISERINGSDATO") == ["20250614"]}
    return found


def test_only_the_moved_curves_get_the_date(run):
    move = {"kurve": 1, "punkt": 3, "til": (6600060, 100090)}
    assert with_photo_date(run("flytt", move)) == {1}
    node = {"kurve": 1, "punkt": 4, "til": (6600100, 100090)}
    assert with_photo_date(run("flytt", node)) == {1, 2, 3}
    assert with_photo_date(run("flytt", move, photo_date=None)) == set()


def test_a_curve_without_dates_does_not_get_them(run):
    after = run("flytt", {"kurve": 4, "punkt": 2, "til": (6600040, 100170)})
    assert with_photo_date(after) == set()
    assert "DATAFANGSTDATO" not in after.by_serial[4].text


def test_changed_properties_give_the_date_to_that_object(run):
    assert with_photo_date(run("endre", {"objekt": 5, "sett": ["ARTYPE=22"]})) == {5}


def test_a_date_given_directly_is_kept(run):
    after = run("endre", {"objekt": 5, "sett": ["DATAFANGSTDATO=20200101"]})
    assert after.by_serial[5].values("DATAFANGSTDATO") == ["20200101"]
    assert after.by_serial[5].values("VERIFISERINGSDATO") == ["20250614"]


def test_split_gives_the_date_to_the_parts_and_the_new_boundary(run):
    line = (6600030, 99990, 6600030, 100110)
    after = run("del", {"flate": 5, "linje": line})
    # Kurve 9 og 10 er deler av gamle grenser, og er ikke tegnet på nytt.
    assert with_photo_date(after) == {5, 11, 12}
    assert after.by_serial[9].values("DATAFANGSTDATO") == ["19920601"]
    after = run("del", {"flate": 5, "linje": line}, photo_date=None)
    assert after.by_serial[11].values("VERIFISERINGSDATO") == ["20010203"]


def test_future_dates_and_missing_specification_are_refused(run):
    with pytest.raises(SosiError, match="frem i tid"):
        run("endre", {"objekt": 5, "sett": ["ARTYPE=22"]}, date.today() + timedelta(1))
    registry, _ = load_registry()
    with pytest.raises(SosiError, match="krever en spesifikasjon"):
        run_tool(registry, "endre", Document(dated()), {"objekt": 5, "sett": ["ARTYPE=22"]}, None, PHOTO)


def test_command_line(tmp_path, capsys):
    source, out = tmp_path / "inn.sos", tmp_path / "ut.sos"
    source.write_text(dated(), encoding="utf-8")
    move = ["flytt", str(source), str(out), "--kurve", "1", "--punkt", "3", "--til", "6600060", "100090"]
    assert main([*move, "--fotodato", "20250614"]) == 2
    assert not out.exists()
    assert main([*move, "--fotodato", "20250614", "--spesifikasjon", "fkb-ar5"]) == 0
    assert with_photo_date(Document.read(out)) == {1}
    for bad in ("2025-06-14", "20250231"):
        with pytest.raises(SystemExit):
            main([*move, "--fotodato", bad])
    assert "20250231 er ikke en dato" in capsys.readouterr().err
