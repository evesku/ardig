"""Tegne en ny flate over dem som finnes.

Ligger den nye flaten helt inni en annen, får den en egen, lukket grense, og
flaten rundt får den samme kurven som øy i ..REF. Ellers klippes linjen mot
grensene den møter. Hver flate linjen går gjennom deles, delene innenfor blir
den nye flaten, og grensene mellom dem fjernes.

Flater som ligger helt innenfor linjen er urørt, og blir øyer i den nye flaten.
Den starter med egenskapene til flaten den tar mest av, men uten IDENT.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction

from .rules import NewBoundary
from .sosi import Document, Group, SosiError
from .split import (
    _boundary_properties,
    _Cut,
    _double_area,
    _edges,
    _Editor,
    _inside,
    _joined,
    _meetings,
    _near_segment,
    _Part,
    _trace,
    _without_repeats,
)
from .topology import CURVES, NE, EditRejected, Problem, _first_crossing, _Ring, ring_coordinates


@dataclass(frozen=True)
class IslandResult:
    document: Document
    surface: int
    """Serienummeret til den nye flaten."""
    boundaries: tuple[int, ...]
    """Serienumrene til de nye grensene rundt den."""
    kept: tuple[int, ...] = ()
    """Serienumrene til flatene som ligger helt innenfor linjen, og er urørt."""


def add_island(
    document: Document, serial: int, line: Sequence[NE], boundary: NewBoundary | None = None
) -> IslandResult:
    """Lag en ny flate av området innenfor linjen, som må ligge helt inne i flaten.

    Linjen lukkes hvis den ikke er det. ``boundary`` virker som i ``split_surface``.
    Gir EditRejected hvis linjen går utenfor flaten eller krysser en grense.
    """
    surface = document.by_serial.get(serial)
    if surface is None or surface.name != "FLATE":
        raise SosiError(f"Flate {serial} finnes ikke")
    ring = _closed(line)

    rings = [_Ring(ring_coordinates(document, refs)) for refs in surface.rings]
    if not rings:
        raise SosiError(f"{surface} mangler avgrensning")
    around = _Part((), 0, rings[0], tuple(rings[1:]))
    if not all(map(around.contains, ring)) or _first_crossing(
        [ring, *(old.points for old in rings)], frozenset(ring)
    ):
        raise EditRejected([Problem("KRYSSING", str(surface), "linjen må ligge helt inne i flaten")])

    curves = {abs(ref): document.by_serial[abs(ref)] for refs in surface.rings for ref in refs}
    editor = _Editor(document)
    new = editor.add_curve(ring, _boundary_properties(document, surface, boundary, curves.values()))
    edges = [*_edges(surface.rings, rings), new, -new]
    parts = _trace(edges, rings, editor.coordinates)
    outer = {abs(ref) for ref in surface.rings[0]}
    parts.sort(key=lambda part: abs(part.rings[0][0]) not in outer)
    _, island = editor.split_surface(surface, parts)
    kept = {abs(ref) for refs in parts[1].rings[1:] for ref in refs}
    return IslandResult(editor.finish(), island, (new,), _surfaces_inside(document, kept, {surface.serial}))


def add_surface(
    document: Document,
    line: Sequence[NE],
    boundary: Callable[[Group], NewBoundary | None] = lambda surface: None,
) -> IslandResult:
    """Lag en ny flate av området innenfor linjen, også når den går over flere flater.

    Det som ligger utenfor alle flatene blir ikke med. ``boundary`` gir
    egenskapene til de nye grensene i en flate, som i ``split_surface``.
    """
    ring = _closed(line)
    if _double_area(ring) < 0:
        ring.reverse()  # da ligger den nye flaten til venstre for linjen
    curves, cuts = _hits(document, ring)
    if not curves:
        around = _surface_at(document, ring[0])
        if around is None:
            raise SosiError("Linjen ligger ikke i en flate")
        return add_island(document, around.serial, ring, boundary(around))

    indexes = sorted({i for serial in curves for i in document.surfaces_by_curve.get(serial, ())})
    crossed = []
    pieces = [piece for piece in _between(ring, cuts) if not _along(piece, curves.values())]
    for surface in map(document.groups.__getitem__, indexes):
        rings = [_Ring(ring_coordinates(document, refs)) for refs in surface.rings]
        if rings and (own := [piece for piece in pieces if _inside(piece, rings)]):
            crossed.append((surface, rings, own))
    if not crossed:
        raise SosiError("Linjen følger grenser som finnes, så det blir ingen ny flate")

    editor = _Editor(document)
    nodes = {place for *_, own in crossed for piece in own for place in (piece[0], piece[-1])}
    for serial, curve in curves.items():
        last = len(curve.coordinates) - 1
        inner = {_Cut(i, ne) for i, ne in enumerate(curve.coordinates[1:-1], 1) if ne in nodes}
        inner |= {_Cut(*cut) for cut in cuts[serial] if cut[1] in nodes and (cut[2] or 0 < cut[0] < last)}
        if inner:
            editor.cut(serial, sorted(inner, key=lambda cut: (cut.index, cut.along)))

    new: list[int] = []
    taken: list[tuple[Group, _Part]] = []
    remaining: list[tuple[Group, list[_Part]]] = []
    for surface, rings, own in crossed:
        around = [document.by_serial[abs(ref)] for refs in surface.rings for ref in refs]
        properties = _boundary_properties(document, surface, boundary(surface), around)
        added = [editor.add_curve(piece, properties) for piece in own]
        new += added
        edges = _edges([editor.refs(refs) for refs in surface.rings], rings)
        parts = _trace([*edges, *added, *(-ref for ref in added)], rings, editor.coordinates)
        inside = [part for part in parts if not set(added).isdisjoint(_left_edges(part, editor))]
        outside = sorted((part for part in parts if part not in inside), key=lambda p: p.area, reverse=True)
        if not inside or not outside:
            raise SosiError(f"Linjen deler ikke {surface}")
        taken += [(surface, part) for part in inside]
        remaining.append((surface, outside))
    for surface, outside in remaining:
        editor.split_surface(surface, outside)

    # Grensene som har den nye flaten på begge sider faller bort.
    edges = [ref for _, part in taken for ref in _left_edges(part, editor)]
    shared = {abs(ref) for ref in edges if -ref in edges}
    if any(len(document.surfaces_by_curve.get(s, ())) > 2 for s in shared):
        raise SosiError("En grense innenfor linjen brukes av mer enn to flater")
    largest = max(taken, key=lambda item: item[1].area)[0]
    old = [_Ring(ring_coordinates(document, refs)) for refs in largest.rings]
    whole = _trace([ref for ref in edges if abs(ref) not in shared], old, editor.coordinates)
    if len(whole) != 1:
        raise SosiError("Flatene innenfor linjen henger ikke sammen")
    for serial in sorted(shared):
        editor.remove(serial)
    # Den nye flaten står sist, etter delene som er til overs.
    serial = editor.add_surface(largest, whole[0])
    holes = {abs(ref) for refs in whole[0].rings[1:] for ref in refs}
    kept = _surfaces_inside(document, holes, {surface.serial for surface, *_ in crossed})
    return IslandResult(editor.finish(), serial, tuple(new), kept)


def _closed(line: Sequence[NE]) -> list[NE]:
    ring = _without_repeats([*line, *line[:1]])
    if len(set(ring)) < 3:
        raise SosiError("Den nye flaten må ha minst tre ulike punkt")
    if _double_area(ring) == 0 or _first_crossing([ring]):
        raise EditRejected([Problem("KRYSSING", "Ny flate", "linjen krysser seg selv")])
    return ring


Hit = tuple[int, NE, int]
"""Et sted på en kurve: punkt eller linjestykke, koordinatene, og hvor langt ut i linjestykket."""


def _hits(document: Document, ring: list[NE]) -> tuple[dict[int, Group], dict[int, list[Hit]]]:
    """Kurvene linjen møter, og stedene på hver av dem."""
    low, high = (tuple(pick(p[axis] for p in ring) for axis in (0, 1)) for pick in (min, max))
    curves, found = {}, {}
    for group in document.groups:
        if group.name not in CURVES or group.serial is None:
            continue
        (south, west), (north, east) = group.box
        if south > high[0] + 1 or north < low[0] - 1 or west > high[1] + 1 or east < low[1] - 1:
            continue
        if hits := [(index, place, along) for _, (index, along, place) in _meetings(ring, group.coordinates)]:
            curves[group.serial], found[group.serial] = group, hits
    return curves, found


def _between(ring: list[NE], cuts: Mapping[int, list[Hit]]) -> list[list[NE]]:
    """Delene av linjen mellom stedene den møter en kurve."""
    places = {place for hits in cuts.values() for _, place, _ in hits}
    path: list[NE] = []
    for a, b in zip(ring, ring[1:]):
        path.append(a)
        on_it = [p for p in places if p not in (a, b) and _near_segment(p, a, b)]
        path += sorted(on_it, key=lambda p: (p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1]))
    first = next(i for i, p in enumerate(path) if p in places)
    path = _without_repeats([*path[first:], *path[: first + 1]])
    pieces, current = [], path[:1]
    for p in path[1:]:
        current.append(p)
        if p in places:
            pieces.append(current)
            current = [p]
    return pieces


def _along(piece: list[NE], curves: Iterable[Group]) -> bool:
    """Om delen av linjen følger en grense som finnes. Avrundingen kan gi én enhet i forskjell."""
    if len(piece) != 2:
        return False
    (a_n, a_e), (b_n, b_e) = piece
    middle = Fraction(a_n + b_n, 2), Fraction(a_e + b_e, 2)
    return any(
        _near_segment(middle, c, d)
        for curve in curves
        for c, d in zip(curve.coordinates, curve.coordinates[1:])
        if all(p in (c, d) or _near_segment(p, c, d) for p in piece)
    )


def _left_edges(part: _Part, editor: _Editor) -> list[int]:
    """Kantene rundt delen, snudd så delen ligger til venstre for alle."""
    return _edges(part.rings, [_Ring(_joined(map(editor.coordinates, refs))) for refs in part.rings])


def _surface_at(document: Document, place: NE) -> Group | None:
    """Flaten stedet ligger i. Den bruker den nærmeste grensen mot vest."""
    north, east = place
    nearest, found = None, []
    for group in document.groups:
        if group.name not in CURVES or group.serial is None:
            continue
        (south, west), (top, _) = group.box
        if not south <= north <= top or west > east:
            continue
        for a, b in zip(group.coordinates, group.coordinates[1:]):
            if (a[0] > north) != (b[0] > north):
                at = a[1] + Fraction((north - a[0]) * (b[1] - a[1]), b[0] - a[0])
                if at <= east and (nearest is None or at >= nearest):
                    found = [*found, group.serial] if at == nearest else [group.serial]
                    nearest = at
    for index in {i for serial in found for i in document.surfaces_by_curve.get(serial, ())}:
        surface = document.groups[index]
        outer, *holes = (_Ring(ring_coordinates(document, refs)) for refs in surface.rings)
        if outer.locate(place) > 0 and all(hole.locate(place) < 0 for hole in holes):
            return surface
    return None


def _surfaces_inside(document: Document, curves: Iterable[int], but: set[int]) -> tuple[int, ...]:
    """Flatene som bruker kurvene, uten dem i ``but``."""
    users = {i for curve in curves for i in document.surfaces_by_curve.get(curve, ())}
    return tuple(sorted({document.groups[i].serial for i in users} - but))
