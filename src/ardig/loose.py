"""Redigere grenser og punkt der flatene ikke er dannet.

En ny grense deler grensene den møter, og blir selv delt der. Da er nettverket
klart til å danne flater av. Det av linjen som går langs en grense som finnes,
blir ikke tegnet en gang til. Inne i en flate som er dannet, er det flaten som må
deles, så der blir linjen avvist.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from itertools import pairwise

from .form import surface_around
from .rules import NewBoundary
from .sosi import Document, Group, SosiError, quote
from .split import _crosses_itself, _Cut, _Editor, _meetings, _near_segment, _without_repeats, property_rows
from .topology import CURVES, NE, _extend_area, is_area_point


@dataclass(frozen=True)
class BoundaryResult:
    document: Document
    boundaries: tuple[int, ...]
    """Serienumrene til de nye grensene."""
    cut: tuple[int, ...]
    """Serienumrene til grensene som ble delt."""


def add_boundary(
    document: Document, line: Sequence[NE], boundary: NewBoundary, values: Mapping[str, str]
) -> BoundaryResult:
    """Legg til en grense langs linjen. ``values`` er for eksempel fotodatoen og opphavet."""
    line = _without_repeats(line)
    if len(line) < 2:
        raise SosiError("Linjen må ha minst to ulike punkt")
    closed = line[0] == line[-1] and len(line) > 3
    if closed:
        # Endene møtes, så ringen sjekkes uten det siste og uten det første stykket, og i skjøten.
        crosses = any(map(_crosses_itself, (line[:-1], line[1:], [line[-2], line[0], line[1]])))
    else:
        crosses = _crosses_itself(line)
    if crosses:
        raise SosiError("Linjen krysser seg selv")
    low = min(p[0] for p in line) - 1, min(p[1] for p in line) - 1
    high = max(p[0] for p in line) + 1, max(p[1] for p in line) + 1
    curves = []
    for curve in document.groups:
        if curve.name not in CURVES or curve.serial is None or len(curve.points) < 2:
            continue
        (south, west), (north, east) = curve.box
        if south <= high[0] and north >= low[0] and west <= high[1] and east >= low[1]:
            curves.append(curve)
    line = _through(line, [point for curve in curves for point in curve.coordinates])
    editor = _Editor(document)
    meetings: set[tuple[tuple[int, Fraction], NE]] = set()
    cut = []
    for curve in curves:
        points = curve.coordinates
        cuts = set()
        for at, (index, along, place) in _meetings(line, points, curve.box):
            meetings.add((at, place))
            if along or 0 < index < len(points) - 1:
                cuts.add(_Cut(index, place, along))
        if cuts:
            editor.cut(curve.serial, sorted(cuts, key=lambda c: (c.index, c.along)))
            cut.append(curve.serial)

    pieces = _pieces(line, meetings)
    if closed and len(pieces) > 1 and all(place != line[0] for _, place in meetings):
        # Startpunktet er ikke et knutepunkt, så ringen skal ikke deles der.
        pieces = [pieces[-1] + pieces[0][1:], *pieces[1:-1]]
    pieces = [piece for piece in pieces if not _drawn(piece, curves)]
    if not pieces:
        raise SosiError("Det er alt en grense her")
    middles = [(Fraction(a[0] + b[0], 2), Fraction(a[1] + b[1], 2)) for a, b, *_ in pieces]
    if surface := surface_around(document, middles):
        raise SosiError(f"Linjen går inn i flate {surface.serial}. Den må deles med «Del flate»")
    chosen = {name: values[name] for name in boundary.from_surface if name in values}
    rows = property_rows(document, {**boundary.properties, **boundary.alone, **chosen})
    new = tuple(editor.add_curve(piece, rows) for piece in pieces)
    return BoundaryResult(_covering(editor.finish(), line), new, tuple(cut))


def add_point(document: Document, place: NE, properties: Mapping[str, str]) -> tuple[Document, int]:
    """Legg til et punkt med egenskapene til området det ligger i. Gir også serienummeret."""
    if surface := surface_around(document, [place]):
        raise SosiError(f"Stedet ligger i flate {surface.serial}, som er dannet")
    serial = max(document.by_serial, default=0) + 1
    eol = "\r\n" if "\r\n" in document.head.text else "\n"
    text = f".PUNKT {serial}:{eol}{property_rows(document, properties)}..NØ{eol}{place[0]} {place[1]}{eol}"
    return _covering(document.rewrite({}, [text]), [place]), serial


def move_area_point(document: Document, serial: int, to: NE) -> Document:
    """Flytt et punkt med egenskaper. Grensene er urørt."""
    group = document.by_serial.get(serial)
    if group is None or not is_area_point(group):
        raise SosiError(f"{serial} er ikke et punkt med arealtype")
    if len(group.points) != 1:
        raise SosiError(f"{group} har {len(group.points)} punkt, skal ha ett")
    if surface := surface_around(document, [to]):
        raise SosiError(f"Stedet ligger i flate {surface.serial}, som er dannet")
    point = group.points[0]
    index = document.groups.index(group)
    moved = document.replace({index: [(point.n_token, str(to[0])), (point.e_token, str(to[1]))]})
    return _covering(moved, [to])


def delete_objects(document: Document, serials: Iterable[int]) -> Document:
    """Slett grenser og punkt. En grense rundt en flate kan ikke slettes."""
    indexes = []
    for serial in dict.fromkeys(serials):
        group = document.by_serial.get(serial)
        if group is None:
            raise SosiError(f"Objekt {serial} finnes ikke")
        if group.name == "FLATE":
            raise SosiError(f"{group} kan ikke slettes. Slå den sammen med en nabo")
        if group.name not in CURVES and group.name != "PUNKT":
            raise SosiError(f"{group} kan ikke slettes her")
        if users := document.surfaces_by_curve.get(serial):
            names = ", ".join(str(document.groups[index].serial) for index in users)
            raise SosiError(f"{group} er grensen til flate {names}")
        indexes.append(document.groups.index(group))
    return document.rewrite({}, removed=indexes)


def _pieces(line: list[NE], meetings: set[tuple[tuple[int, Fraction], NE]]) -> list[list[NE]]:
    """Linjen, delt i stedene den møter andre grenser."""
    path: list[tuple[NE, bool]] = []
    for i, a in enumerate(line):
        path.append((a, False))
        path += [(place, True) for at, place in sorted(meetings) if at[0] == i]
    pieces: list[list[NE]] = [[line[0]]]
    for place, meets in path[1:]:
        if place != pieces[-1][-1]:
            pieces[-1].append(place)
        if meets and len(pieces[-1]) > 1:
            pieces.append([place])
    return [piece for piece in pieces if len(piece) > 1]


def _through(line: list[NE], points: Sequence[NE]) -> list[NE]:
    """Linjen, lagt innom punktene den går forbi med høyst én enhet.

    Et sted på et skrått linjestykke er avrundet, så en linje derfra og ut forbi enden
    treffer ikke enden helt nøyaktig.
    """
    ordered = sorted(set(points))
    result = [line[0]]
    for a, b in pairwise(line):
        # Bare punktene like ved linjestykket prøves, så en lang linje ikke gjør tegningen treg.
        first = bisect_left(ordered, (min(a[0], b[0]) - 1,))
        last = bisect_left(ordered, (max(a[0], b[0]) + 2,))
        west, east = min(a[1], b[1]) - 1, max(a[1], b[1]) + 1
        passed = [
            p for p in ordered[first:last] if west <= p[1] <= east and p not in (a, b) and _near_segment(p, a, b)
        ]
        result += sorted(passed, key=lambda p: (p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1]))
        result.append(b)
    return result


def _drawn(piece: Sequence[NE], curves: Sequence[Group]) -> bool:
    """Om hele stykket går langs grenser som finnes."""
    return all(
        any(
            all(p in (c, d) or _near_segment(p, c, d) for p in ends)
            for curve in curves
            if all(_near_box(p, curve.box) for p in ends)
            for c, d in pairwise(curve.coordinates)
        )
        for ends in pairwise(piece)
    )


def _near_box(p: NE, box: tuple[NE, NE]) -> bool:
    (south, west), (north, east) = box
    return south - 1 <= p[0] <= north + 1 and west - 1 <= p[1] <= east + 1


def _covering(document: Document, places: Iterable[NE]) -> Document:
    """OMRÅDE i filhodet skal dekke det som er nytt."""
    for place in places:
        if extension := _extend_area(document, place):
            document = document.replace({0: extension})
    return document
