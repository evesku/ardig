"""Spørringer i objektene, uten kartvindu."""

import pytest

from ardig.query import Finder, Hits, QueryError
from ardig.rules import SpecError, load_specification, parse_specification
from ardig.sosi import Document

HEAD = """.HODE
..TEGNSETT UTF-8
..TRANSPAR
...KOORDSYS 23
...ORIGO-NØ 0 0
...ENHET 0.01
"""


def surface(serial, kind, species=98, quality=98, more="", place=(0, 0)):
    return (
        f".FLATE {serial}:\n..OBJTYPE ArealressursFlate\n..ARTYPE {kind}\n..ARTRESLAG {species}\n"
        f"..ARSKOGBON {quality}\n{more}..NØ\n{place[0]} {place[1]}\n"
    )


OBJECTS = [
    surface(1, 21, more="..DATAFANGSTDATO 20140614\n..OPPHAV komm\n"),
    surface(2, 22, more="..DATAFANGSTDATO 20150101\n..OPPHAV Komm\n"),
    surface(3, 30, 31, 13, "..INFORMASJON \"Kåres skog\"\n"),
    surface(4, 30, 39, 14),
    surface(5, 60, 32, 15),
    ".KURVE 6:\n..OBJTYPE ArealressursGrense\n..KVALITET 24 200 2\n..NØ\n0 0 ...KP 1\n300 400\n",
    ".KURVE 7:\n..OBJTYPE ArealressursGrense\n..KVALITET\n...DATAFANGSTMETODE dig\n...NØYAKTIGHET 1000\n..NØ\n0 0\n0 2000\n",
    ".PUNKT 8:\n..OBJTYPE Grensepunkt\n..NØ\n5 5\n",
    ".PUNKT 9:\n..OBJTYPE ArealressursFlate\n..ARTYPE 21\n..NØ\n5 5\n",
]
AREAS = {1: 400, 2: 3000, 3: 1500, 4: 90000, 5: 500}


@pytest.fixture
def finder():
    document = Document(HEAD + "".join(OBJECTS) + ".SLUTT\n")
    finder = Finder(document, load_specification("fkb-ar5"))
    finder.update(document, AREAS)
    return finder


def found(finder, text):
    return [record.group.serial for record in finder.find(finder.parse(text))]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("fulldyrka jord", [1, 9]),
        ("Fulldyrka", [1, 9]),
        ("ARTYPE=21,22", [1, 2, 9]),
        ("arealtype 21 eller 22", [1, 2, 9]),
        ("jordbruksarealer og flater", [1, 2]),
        ("skog, myr", [3, 4, 5]),
        ("myr eller skog under 2 daa", [3, 5]),
        ("skog eller (myr og treslag barskog)", [3, 4]),
        ("ikke tresatt", [4]),
        ("treslag ikke relevant", [1, 2]),
        # Grensene og punktet uten arealtype er ikke noe annet enn skog. De har ingen arealtype.
        ("ikke skog", [1, 2, 5, 9]),
        ("skog og ikke barskog", [4]),
        ("bonitet høy eller særs høy", [4, 5]),
        ("bonitet >= 14", [4, 5]),  # 98 er «Ikke relevant», og ikke et trinn over
        ("bonitet != 13", [1, 2, 4, 5]),
        ("areal < 0,5", [1]),
        ("< 500 m2", [1]),
        ("areal<=0.5daa", [1, 5]),
        ("> 5 ha", [4]),
        ("lengde = 5", [6]),
        ("> 5 m", [7]),
        ("synbarhet 2", [6]),
        ("nøyaktighet > 200", [7]),
        ("mangler synbarhet", [7]),
        ("grenser og uten synbarhet", [7]),
        ("opphav mangler og flater", [3, 4, 5]),
        ("opphav komm", [1, 2]),
        ("opphav kommune", [1, 2]),
        ("datafangstdato < 2015", [1]),
        ("datafangstdato 2015", [2]),
        ("datafangstdato > 2014", [2]),
        ("datafangstdato >= 14.06.2014", [1, 2]),
        ('informasjon "kåres skog"', [3]),
        ("informasjon kår*", [3]),
        ("punkter", [8, 9]),
        ("nr 3, 7", [3, 7]),
        ("objtype Grensepunkt", [8]),
        ("treslag 77", []),
    ],
)
def test_finds(finder, text, expected):
    assert found(finder, text) == expected


@pytest.mark.parametrize(
    "text, reason",
    [
        ("", "tom"),
        ("skog og", "Skriv et vilkår til"),
        ("skog og myr", "Skriv «eller»"),
        ("tullball", "Forstår ikke «tullball»"),
        ("21", "nr 21"),
        ("ikke relevant", "treslag ikke relevant"),
        ("treslag eik", "Treslag har ikke verdien «eik»"),
        ("treslag", "Skriv en verdi for Treslag"),
        ("opphav > komm", "ikke et tall"),
        ("mangler farge", "«farge»"),
        ("areal", "areal < 2 daa"),
        ("areal < 5 m", "m for lengde"),
        ("areal < 5km2", "enheten"),
        ("(skog", "sluttparentes"),
        ("skog)", "parentes for mye"),
        ("skog 'x", "Forstår ikke"),
    ],
)
def test_explains_what_is_wrong(finder, text, reason):
    with pytest.raises(QueryError, match=None) as error:
        finder.parse(text)
    assert reason in str(error.value)


def test_shows_how_the_query_was_understood(finder):
    assert finder.parse("myr eller skog under 2 daa").text == "(60 (Myr) eller 30 (Skog)) og areal < 2 daa"
    assert finder.parse("artype=21,22").text == "Arealtype 21 (Fulldyrka jord) eller 22 (Overflatedyrka jord)"
    assert finder.parse("ikke (skog eller punkt)").text == "ikke (30 (Skog) eller punkter)"


@pytest.mark.parametrize(
    "text, start, first",
    [
        ("fulldyrka j", 0, "Fulldyrka jord"),
        ("skog og bon", 8, "Bonitet"),
        ("bonitet ", 8, "Impediment"),
        ("bonitet = hø", 10, "Høy"),
        ("synbarhet ", 10, "Fullt ut synlig"),
        ("ikke tre", 0, "Ikke tresatt"),
    ],
)
def test_suggests_the_next_word(finder, text, start, first):
    place, options = finder.suggest(text)
    assert (place, options[0]) == (start, first)


def test_suggestions_show_the_code(finder):
    assert finder.shown("Fulldyrka jord") == "21 (Fulldyrka jord)"
    assert finder.shown("Fullt ut synlig", "synbarhet ") == "0 (Fullt ut synlig)"
    assert finder.shown("Ferskvann", "") == "81 (Ferskvann)" and finder.shown("areal") == "areal"
    assert finder.shown("Jordbruksarealer") == "Jordbruksarealer"  # flere koder
    assert finder.shown("Lav", "bonitet ") == "12 (Lav)"


def test_nothing_is_suggested_after_a_whole_condition(finder):
    assert finder.suggest("skog ")[1] == [] and finder.suggest("skog")[1] == []


def test_works_without_a_specification():
    finder = Finder(Document(HEAD + "".join(OBJECTS) + ".SLUTT\n"))
    assert found(finder, "artype 30") == [3, 4]
    with pytest.raises(QueryError):
        finder.parse("skog")


def test_follows_changes_in_the_document(finder):
    document = Document(HEAD + "".join(OBJECTS) + ".SLUTT\n")
    finder.update(document, AREAS)
    group = document.groups[3]
    changed = document.replace({3: [(group.value_tokens("ARTYPE")[0], "60")]})
    finder.update(changed, {**AREAS, 4: 10})
    assert found(finder, "skog") == [4] and found(finder, "myr") == [3, 5]
    assert found(finder, "< 0,1 daa") == [4]


def test_steps_through_the_hits_and_keeps_the_place():
    rows = [surface(10 * n + e, 21, place=(1000 - 100 * n, 100 * e)) for n in range(1, 4) for e in range(1, 4)]
    finder = Finder(Document(HEAD + "".join(rows) + ".SLUTT\n"))
    records = finder.find(finder.parse("flater"))
    hits = Hits(records)
    order = [hits.step().group.serial for _ in range(9)]
    assert sorted(order) == [11, 12, 13, 21, 22, 23, 31, 32, 33]
    assert hits.step().group.serial == order[0] and hits.step(False).group.serial == order[-1]
    # Treffet brukeren er på blir rettet og faller ut. Den neste er den samme som før.
    hits.visit(next(record for record in records if record.group.serial == order[3]))
    hits.replace([record for record in records if record.group.serial != order[3]])
    assert hits.row is None and hits.step().group.serial == order[4]
    assert hits.step(False).group.serial == order[2]
    assert Hits().step() is None


def test_titles_must_be_names():
    rule = "{id: A, type: minsteareal, objekttype: X, egenskap: Y, daa: {1: 2}}"
    text = f"navn: x\nversjon: 1\nregler: [{rule}]\n"
    assert parse_specification(text + "egenskaper: {y: Type}").titles == {"Y": "Type"}
    with pytest.raises(SpecError, match="egenskaper"):
        parse_specification(text + "egenskaper: [y]")
