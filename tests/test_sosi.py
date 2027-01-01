import difflib
import json
import math
import random
import re
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path

import pytest

from ardig.cli import main
from ardig.properties import set_properties
from ardig.sosi import Document, SosiError
from ardig.split import split_surface
from ardig.topology import EditRejected, _on_segment, _Ring, check, move_point, ring_coordinates, surface_area

FILE = Path(__file__).parent / "data" / "to_flater.sos"


@pytest.fixture
def doc():
    return Document.read(FILE)


def changed_lines(before: Document, after: Document) -> list[str]:
    diff = difflib.ndiff(before.text.splitlines(), after.text.splitlines())
    return [line for line in diff if line[0] in "+-"]


def variant(old: str, new: str) -> Document:
    text = FILE.read_text(encoding="utf-8")
    assert old in text
    return Document(text.replace(old, new, 1))


def test_area_is_exact_and_without_islands(doc):
    areas = {g.serial: surface_area(doc, g) for g in doc.groups if g.name == "FLATE"}
    assert areas == {5: 10025, 6: 9575, 7: 400}
    broken = variant("..REF :1 :2", "..REF :1")
    with pytest.raises(SosiError, match="ikke lukket"):
        surface_area(broken, broken.by_serial[5])


# Lesing og skriving


def test_round_trip_is_byte_identical(doc):
    assert doc.to_bytes() == FILE.read_bytes()


@pytest.mark.parametrize("charset", ["ISO8859-1", "ISO8859-10", "ANSI", "DOSN8"])
def test_old_charsets_and_crlf_survive_an_edit(charset):
    codec = {"ANSI": "cp1252", "DOSN8": "cp865"}.get(charset, charset)
    text = FILE.read_text(encoding="utf-8").replace("UTF-8", charset).replace("\n", "\r\n")
    data = text.encode(codec)
    doc = Document.from_bytes(data)
    assert doc.to_bytes() == data
    moved = move_point(doc, 1, 2, (6000, 9000)).document.to_bytes()
    assert moved == data.replace(b"6000 9900", b"6000 9000")


def test_bom_is_kept():
    data = b"\xef\xbb\xbf" + FILE.read_bytes()
    assert Document.from_bytes(data).to_bytes() == data


def test_reads_structure(doc):
    assert doc.by_serial[6].rings == ((3, -1), (-4,))
    assert [p.ne for p in doc.by_serial[1].points] == [(0, 10000), (3000, 10200), (6000, 9900), (10000, 10000)]
    assert [p.kp for p in doc.by_serial[1].points] == [1, None, None, 1]
    assert doc.by_serial[5].values("INFORMASJON") == ["\"Åkeren til 'Kåre' ! ikke en kommentar\""]


def test_heights_and_point_quality():
    doc = variant("..NØ\n3000 10200\n6000 9900", "..NØH\n3000 10200 55 ...KVALITET 24 200\n6000 9900 *")
    assert [p.ne for p in doc.by_serial[1].points][1:3] == [(3000, 10200), (6000, 9900)]
    moved = move_point(doc, 1, 1, (3000, 10500)).document
    assert changed_lines(doc, moved) == [
        "- 3000 10200 55 ...KVALITET 24 200",
        "+ 3000 10500 55 ...KVALITET 24 200",
    ]


@pytest.mark.parametrize(
    "old, new",
    [
        (".SLUTT\n", ""),
        ("kommentar\"", "kommentar"),
        (".KURVE 2:", ".KURVE 1:"),
        ("UTF-8", "ND7"),
    ],
)
def test_unsafe_files_are_refused(old, new):
    text = FILE.read_text(encoding="utf-8").replace(old, new, 1)
    with pytest.raises(SosiError):
        Document.from_bytes(text.encode())


# Felles grense


def test_shared_boundary_moves_for_both_surfaces(doc):
    result = move_point(doc, 1, 2, (6000, 9000))
    after = result.document
    assert (result.curves, result.surfaces) == ((1,), (5, 6))
    for surface in (5, 6):
        ring = ring_coordinates(after, after.by_serial[surface].rings[0])
        assert (6000, 9000) in ring and (6000, 9900) not in ring
        assert after.by_serial[surface].rings == doc.by_serial[surface].rings
    assert changed_lines(doc, after) == [
        "- 6000 9900 ! dette punktet flyttes i testene",
        "+ 6000 9000 ! dette punktet flyttes i testene",
    ]
    assert check(after) == []


def test_node_moves_on_every_curve(doc):
    result = move_point(doc, 1, 0, (0, 11000))
    after = result.document
    assert result.curves == (1, 2, 3)
    assert result.surfaces == (5, 6)
    assert result.points_left == (8,)
    assert check(after) == []
    assert after.text.count("0 11000 ...KP 1") == 3
    assert len(changed_lines(doc, after)) == 6


def test_closed_curve_moves_both_ends(doc):
    result = move_point(doc, 4, 0, (3500, 13500))
    assert (result.curves, result.surfaces) == ((4,), (6, 7))
    assert check(result.document) == []


def test_header_area_grows_when_needed(doc):
    result = move_point(doc, 3, 1, (-150, 20050))
    assert result.area_extended
    assert result.document.head.values("MIN-NØ") == ["6599998", "100000"]
    assert result.document.head.values("MAX-NØ") == ["6600100", "100201"]


def test_move_back_restores_the_file(doc):
    moved = move_point(doc, 1, 2, (6000, 9000)).document
    assert move_point(moved, 1, 2, (6000, 9900)).document.to_bytes() == FILE.read_bytes()


@pytest.mark.parametrize(
    "curve, index, to, code",
    [
        (1, 2, (6000, 15000), "KRYSSING"),  # inn i øya
        (1, 2, (6000, 25000), "KRYSSING"),  # ut gjennom motsatt side
        (1, 2, (5000, 1000), "REPRESENTASJONSPUNKT"),  # forbi punktet i flate 5
    ],
)
def test_invalid_moves_are_rejected(doc, curve, index, to, code):
    with pytest.raises(EditRejected) as error:
        move_point(doc, curve, index, to)
    assert code in {problem.code for problem in error.value.problems}
    assert doc.to_bytes() == FILE.read_bytes()


@pytest.mark.parametrize("island_in_node", [False, True])
def test_quick_check_agrees_with_full_check(island_in_node):
    text = FILE.read_text(encoding="utf-8")
    if island_in_node:
        text = text.replace("4000 14000 ...KP 1", "6000 9900 ...KP 1")
    rng = random.Random(2)
    doc = Document(text)
    outcomes = set()
    for _ in range(1500):
        curve = rng.randint(1, 4)
        index = rng.randrange(len(doc.by_serial[curve].points))
        n, e = doc.by_serial[curve].points[index].ne
        # Grovt rutenett, så punkt ofte havner på linjer og oppå andre punkt.
        reach = rng.choice([1, 5, 20])
        to = (n + 500 * rng.randint(-reach, reach), e + 500 * rng.randint(-reach, reach))
        try:
            result = move_point(doc, curve, index, to).document
        except EditRejected as error:
            outcomes |= {problem.code for problem in error.problems}
            # Den samme flyttingen gjort rett i teksten skal også gi feil.
            moved = doc.text
            for group in doc.groups:
                if group.name == "KURVE" and (n, e) in group.coordinates:
                    lines = [
                        re.sub(rf"^{n} {e}(?=\s|$)", f"{to[0]} {to[1]}", line)
                        for line in group.text.split("\n")
                    ]
                    moved = moved.replace(group.text, "\n".join(lines))
            assert {p.code for p in check(Document(moved))} >= {p.code for p in error.problems}
        else:
            outcomes.add("OK")
            fresh = Document(result.text)
            assert check(fresh) == []
            assert fresh.groups == result.groups
            assert fresh.by_serial == result.by_serial
            assert all(
                fresh.groups_at(ne) == result.groups_at(ne)
                for group in fresh.groups
                for ne in (*group.coordinates, (n, e))
            )
            doc = result
    assert outcomes >= {"OK", "KRYSSING", "REPRESENTASJONSPUNKT"}


def test_boundary_cannot_jump_over_an_island(doc):
    # Hjørnet flyttes forbi hele øya, uten at noen linjer krysser hverandre.
    with pytest.raises(EditRejected) as error:
        move_point(doc, 3, 1, (9000, 11000))
    assert {problem.code for problem in error.value.problems} == {"ØY", "REPRESENTASJONSPUNKT"}


# Kontroll av flater


@pytest.mark.parametrize(
    "old, new, code",
    [
        ("..REF :1 :2", "..REF :1 :99", "AVGRENSNING"),
        ("..REF :1 :2", "..REF :1 :-2", "AVGRENSNING"),
        ("..REF :1 :2", "..REF :1", "AVGRENSNING"),
        ("..REF :1 :2", "..REF :1 :2 (:4)", "ØY"),
        ("5000 5000\n", "5000 15000\n", "REPRESENTASJONSPUNKT"),
        ("2000 18000\n", "5000 15000\n", "REPRESENTASJONSPUNKT"),
    ],
)
def test_check_finds_broken_surfaces(old, new, code):
    assert code in {problem.code for problem in check(variant(old, new))}


def test_island_may_touch_the_boundary_in_a_node():
    text = FILE.read_text(encoding="utf-8").replace("4000 14000 ...KP 1", "6000 9900 ...KP 1")
    doc = Document(text)
    assert check(doc) == []
    result = move_point(doc, 1, 2, (6000, 9000))
    assert result.curves == (1, 4)
    assert result.surfaces == (5, 6, 7)


@pytest.mark.parametrize(
    ("corners", "codes"),
    [
        ("8000 15000\n10000 17000\n8000 18000", []),
        ("8000 15000\n10000 15000\n12000 16000\n10000 17000\n8000 18000", ["ØY"]),
    ],
)
def test_every_part_of_an_island_is_checked(corners, codes):
    """Øya starter inne i flaten. Den andre utgaven går ut mellom to felles knutepunkt."""
    first = corners.split("\n")[0]
    text = FILE.read_text(encoding="utf-8")
    old = text[text.index("4000 14000") : text.index(".FLATE 5")]
    text = text.replace(old, f"{corners}\n{first}\n")
    text = text.replace("10000 20000\n..NØ\n", "10000 20000\n10000 17000\n10000 15000\n..NØ\n")
    assert [p.code for p in check(Document(text)) if p.group == ".FLATE 6"] == codes


def test_locate_matches_a_plain_ray_cast():
    rng = random.Random(1)
    for _ in range(20):
        # En stjerneformet ring med tilfeldige radier krysser aldri seg selv.
        steps = [(math.tau * i / 40, rng.randint(20, 100)) for i in range(40)]
        ring = [(round(r * math.sin(v)), round(r * math.cos(v))) for v, r in steps]
        ring.append(ring[0])
        located = _Ring(ring)
        assert all(located.locate(p) == 0 for p in ring)
        for _ in range(200):
            n, e = rng.randint(-110, 110), rng.randint(-110, 110)
            edges = list(zip(ring, ring[1:]))
            if any(_on_segment((n, e), a, b) for a, b in edges):
                expected = 0
            else:
                hits = sum(
                    (a[0] > n) != (b[0] > n)
                    and a[1] + Fraction((n - a[0]) * (b[1] - a[1]), b[0] - a[0]) > e
                    for a, b in edges
                )
                expected = 1 if hits % 2 else -1
            assert located.locate((n, e)) == expected


def test_check_accepts_valid_file(doc):
    assert check(doc) == []


# Kommandolinje


def test_cli_moves_and_never_overwrites(tmp_path, capsys):
    out = tmp_path / "ut.sos"
    args = ["flytt", str(FILE), str(out), "--kurve", "1", "--punkt", "3", "--til", "6600060", "100090"]
    assert main(args) == 0
    assert "Berørte flater: 5, 6" in capsys.readouterr().out
    assert main(["kontroll", str(out)]) == 0
    before = out.read_bytes()
    assert main(args) == 2
    assert out.read_bytes() == before


# Uavhengig kontroll: GDAL leser SOSI med Kartverkets eget bibliotek, FYBA.


def gdal_surfaces(path: Path) -> dict[int, dict]:
    run = subprocess.run(
        ["ogr2ogr", "-f", "GeoJSON", "-lco", "RFC7946=NO", "/vsistdout/", str(path), "polygons"],
        capture_output=True,
        text=True,
        check=True,
    )
    return {int(f["properties"]["arealressursArealtype"]): f["geometry"] for f in json.loads(run.stdout)["features"]}


def _gdal_has_sosi() -> bool:
    if not shutil.which("ogr2ogr"):
        return False
    return "SOSI" in subprocess.run(["ogr2ogr", "--formats"], capture_output=True, text=True, encoding="utf-8").stdout


@pytest.mark.skipif(not _gdal_has_sosi(), reason="GDAL med SOSI er ikke installert")
def test_fyba_reads_a_split_surface(tmp_path):
    text = FILE.read_text(encoding="utf-8").replace("UTF-8", "ISO8859-1")
    result = split_surface(Document.from_bytes(text.encode("iso8859-1")), 6, [(5000, 9000), (5000, 21000)])
    # Hver del får sin egen arealtype, så de kan kjennes igjen.
    new = set_properties(result.document, result.surfaces[1], {"ARTYPE": "50"}).document
    path = tmp_path / "delt.sos"
    new.write(path)
    surfaces = gdal_surfaces(path)
    assert set(surfaces) == {21, 30, 50, 60}
    for serial in (*result.surfaces, 5, 7):
        group = new.by_serial[serial]
        expected = float(surface_area(new, group))
        assert area(surfaces[int(group.values("ARTYPE")[0])]) == pytest.approx(expected, abs=0.01)


def area(geometry: dict) -> float:
    def ring_area(ring):
        # Regn fra første punkt, så store koordinater ikke spiser presisjonen.
        x0, y0 = ring[0][:2]
        points = [(p[0] - x0, p[1] - y0) for p in ring]
        return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:]))) / 2

    outer, *holes = geometry["coordinates"]
    return ring_area(outer) - sum(map(ring_area, holes))


@pytest.mark.skipif(not shutil.which("ogr2ogr"), reason="GDAL er ikke installert")
def test_fyba_reads_the_edited_file(tmp_path):
    # FYBA 4.1.1 finner ikke ORIGO-NØ i UTF-8-filer, så her brukes ISO8859-1.
    text = FILE.read_text(encoding="utf-8").replace("UTF-8", "ISO8859-1")
    doc = Document.from_bytes(text.encode("iso8859-1"))
    formats = subprocess.run(["ogr2ogr", "--formats"], capture_output=True, text=True, encoding="utf-8").stdout
    if "SOSI" not in formats:
        pytest.skip("GDAL er bygget uten SOSI")
    before, after = tmp_path / "for.sos", tmp_path / "etter.sos"
    doc.write(before)
    move_point(doc, 1, 2, (6000, 9000)).document.write(after)
    old, new = gdal_surfaces(before), gdal_surfaces(after)

    assert set(old) == set(new) == {21, 30, 60}
    # Punktet flyttes 9 m vestover, og nabopunktene ligger 70 m fra hverandre: 315 m².
    assert area(new[21]) - area(old[21]) == pytest.approx(-315, abs=0.01)
    assert area(new[30]) - area(old[30]) == pytest.approx(315, abs=0.01)
    assert area(new[60]) == pytest.approx(area(old[60]), abs=0.01)
    assert sum(map(area, new.values())) == pytest.approx(20000, abs=0.01)


def test_a_point_is_not_moved_onto_its_neighbour(doc):
    neighbour = doc.by_serial[1].coordinates[1]
    with pytest.raises(SosiError, match="oppå nabopunktet"):
        move_point(doc, 1, 2, neighbour)
