"""Tegne en del av en grense på nytt.

Den nye linjen starter og slutter på samme kurve, og erstatter det som lå
mellom de to stedene. Kurven beholder serienummer og egenskaper, og punktene
utenfor delen står urørt i teksten. Flatene viser til kurven som før, så begge
sidene følger med. Knutepunktene i endene av kurven kan ikke tegnes bort.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from .sosi import COORDINATE_NAMES, Document, Group, SosiError
from .split import (
    _around,
    _crosses_itself,
    _dot,
    _double_area,
    _interior_point,
    _near_segment,
    _Part,
    _without_repeats,
)
from .topology import CURVES, NE, check_change, _extend_area, _on_segment, _Ring, ring_coordinates


@dataclass(frozen=True)
class RedrawResult:
    document: Document
    curve: int
    surfaces: tuple[int, ...]
    """Flatene som bruker kurven."""
    points_left: tuple[int, ...]
    """.PUNKT som lå på den gamle delen, og som ikke er flyttet."""


@dataclass(frozen=True, order=True)
class _Place:
    """Et sted på en kurve: punkt ``index``, eller et sted i linjestykket etter det."""

    index: int
    along: int
    ne: NE


def redraw_boundary(document: Document, serial: int, line: Sequence[NE]) -> RedrawResult:
    """Bytt ut delen av kurven mellom endene av linjen med linjen.

    Er kurven en lukket ring, byttes den delen som ligger nærmest linjen.
    Gir EditRejected hvis linjen skaper en feil i en flate som ikke var der fra før.
    """
    curve = document.by_serial.get(serial)
    if curve is None or curve.name not in CURVES:
        raise SosiError(f"Kurve {serial} finnes ikke eller kan ikke redigeres")
    names = {token.name for token in curve.tokens if token.kind == "name"}
    if names & COORDINATE_NAMES.keys() != {"NØ"}:
        raise SosiError(f"{curve} har høyder, og kan ikke tegnes om ennå")
    line = _without_repeats(line)
    if len(line) < 2:
        raise SosiError("Linjen må ha minst to ulike punkt")
    if _crosses_itself(line):
        raise SosiError("Linjen krysser seg selv")

    points = curve.coordinates
    closed = len(points) > 3 and points[0] == points[-1]
    start, end = _locate(points, line[0]), _locate(points, line[-1])
    if start is None or end is None:
        raise SosiError("Linjen må starte og slutte på samme grense")
    if end < start:
        start, end, line = end, start, line[::-1]
    text, replaced = _replace_between(curve, start, end, line)
    if closed:
        around = [*points[end.index + 1 :], *points[1 : start.index + (start.along > 0)]]
        inner = _swept(line, points[start.index + 1 : end.index + (end.along > 0)])
        if _swept(line[::-1], around) < inner:
            text, replaced = _replace_around(curve, start, end, line), around

    left = _things_on(document, curve, set(replaced) - set(line))
    result = document.rewrite({document.groups.index(curve): text})
    result = _keep_points_inside(document, result, serial)
    swept = {*line, *replaced, *points[start.index : start.index + 2], *points[end.index : end.index + 2]}
    surfaces = check_change(document, result, [serial], set(line), swept)
    norths, easts = zip(*line)
    extension = [
        change
        for corner in ((min(norths), min(easts)), (max(norths), max(easts)))
        for change in _extend_area(document, corner)
    ]
    if extension:
        known, result = result.known_problems, result.replace({0: extension})
        result.known_problems = known
    serials = (document.groups[index].serial for index in surfaces)
    return RedrawResult(result, serial, tuple(sorted(s for s in serials if s is not None)), left)


def nearest_curve(document: Document, serials: Iterable[int], line: Sequence[NE]) -> int | None:
    """Kurven som endres minst når linjen erstatter en del av den.

    None betyr at linjen ikke starter og slutter på noen av kurvene.
    """
    sizes = []
    for serial in serials:
        points = document.by_serial[serial].coordinates
        start, end = _locate(points, line[0]), _locate(points, line[-1])
        if start and end and line[0] != line[-1]:
            way = line if start < end else line[::-1]
            start, end = sorted((start, end))
            size = _swept(way, points[start.index + 1 : end.index + (end.along > 0)])
            if points[0] == points[-1]:
                around = [*points[end.index + 1 :], *points[1 : start.index + (start.along > 0)]]
                size = min(size, _swept(way[::-1], around))
            sizes.append((size, serial))
    return min(sizes)[1] if sizes else None


def _locate(points: Sequence[NE], place: NE) -> _Place | None:
    if place in points:
        return _Place(points.index(place), 0, place)
    segments = list(enumerate(zip(points, points[1:])))
    # Stedet kan være avrundet til like ved grensen.
    for touches in (_on_segment, _near_segment):
        for i, (a, b) in segments:
            if touches(place, a, b):
                return _Place(i, _dot(a, b, place), place)
    return None


def _swept(line: Sequence[NE], old: Sequence[NE]) -> int:
    """Det dobbelte arealet mellom linjen og den gamle delen, som går samme vei."""
    return abs(_double_area([*line, *reversed(old), line[0]]))


def _things_on(document: Document, curve: Group, places: set[NE]) -> tuple[int, ...]:
    """Punktobjektene på stedene. Gir SosiError når en annen kurve har et punkt der."""
    left: set[int] = set()
    for place in places:
        for number in document.groups_at(place):
            other = document.groups[number]
            if other.name == "PUNKT":
                left |= {other.serial} - {None}
            elif other is not curve:
                raise SosiError(f"{other} møter grensen på delen som tegnes om")
    return tuple(sorted(left))


# Skrive SOSI-tekst


def _replace_between(curve: Group, start: _Place, end: _Place, line: list[NE]) -> tuple[str, list[NE]]:
    """Teksten til kurven med linjen mellom de to stedene, og punktene som ble borte."""
    text, points = curve.text, curve.points
    eol = "\r\n" if "\r\n" in text else "\n"
    resume = end.index + (end.along > 0)
    new = line[start.along == 0 : len(line) - (end.along == 0)]
    stop, after, _ = _around(curve, start.index)
    # Et punkt med egenskaper, som KP, står alene under sin egen ..NØ.
    alone = stop > points[start.index].e_token.end
    head = text[:after]
    if not head.endswith("\n"):
        head += eol
    rows = "".join(f"{n} {e}{eol}" for n, e in new)
    tail = points[resume].n_token
    before_tail = curve.tokens[curve.tokens.index(tail) - 1]
    if alone:
        head += f"..NØ{eol}"
    if before_tail.kind == "name" and (rows or not alone):
        rows += f"..NØ{eol}"
    replaced = [point.ne for point in points[start.index + 1 : resume]]
    return head + rows + text[tail.start :], replaced


def _replace_around(curve: Group, start: _Place, end: _Place, line: list[NE]) -> str:
    """Behold delen mellom stedene i en lukket kurve, og bytt ut resten.

    Ringen får da et nytt sted å starte, så alle koordinatene skrives på nytt.
    """
    first = next(i for i, t in enumerate(curve.tokens) if t.kind == "name" and t.name in COORDINATE_NAMES)
    if any(token.kind == "name" and token.name not in ("NØ", "KP") for token in curve.tokens[first:]):
        raise SosiError(f"{curve} har egenskaper på punktene, og kan ikke tegnes om forbi startpunktet")
    kept = [start.ne, *curve.coordinates[start.index + 1 : end.index + (end.along > 0)]]
    ring = _without_repeats([*kept, *reversed(line)])
    eol = "\r\n" if "\r\n" in curve.text else "\n"
    rows = [f"{n} {e}" for n, e in ring]
    node = f"..NØ{eol}{rows[0]} ...KP 1{eol}"
    head = curve.text[: curve.tokens[first].start]
    return f"{head}{node}..NØ{eol}{eol.join(rows[1:-1])}{eol}{node}"


def _keep_points_inside(before: Document, after: Document, serial: int) -> Document:
    """Flytt representasjonspunkt som havnet utenfor flaten sin."""
    changes = {}
    for number in before.surfaces_by_curve.get(serial, ()):
        surface = after.groups[number]
        try:
            old, new = (
                _part([_Ring(ring_coordinates(document, refs)) for refs in surface.rings])
                for document in (before, after)
            )
        except SosiError:
            continue  # flaten var ødelagt fra før
        if len(surface.points) != 1:
            continue
        point = surface.points[0]
        if old.contains(point.ne) and not new.contains(point.ne):
            place = _interior_point(new)
            changes[number] = [(point.n_token, str(place[0])), (point.e_token, str(place[1]))]
    return after.replace(changes) if changes else after


def _part(rings: list[_Ring]) -> _Part:
    return _Part((), 0, rings[0], tuple(rings[1:]))
