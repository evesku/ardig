"""Tegne en ny flate inni en annen.

Den nye flaten får en egen, lukket grense, og flaten rundt får den samme kurven
som øy i ..REF. Øyer som ligger innenfor den nye grensen flyttes over til den
nye flaten. Den starter med egenskapene til flaten rundt, men uten IDENT.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .rules import NewBoundary
from .sosi import Document, SosiError
from .split import _boundary_properties, _double_area, _edges, _Editor, _Part, _trace, _without_repeats
from .topology import NE, EditRejected, Problem, _first_crossing, _Ring, ring_coordinates


@dataclass(frozen=True)
class IslandResult:
    document: Document
    surface: int
    """Serienummeret til den nye flaten."""
    boundary: int
    """Serienummeret til grensen rundt den."""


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
    ring = _without_repeats([*line, *line[:1]])
    if len(set(ring)) < 3:
        raise SosiError("Den nye flaten må ha minst tre ulike punkt")
    if _double_area(ring) == 0 or _first_crossing([ring]):
        raise EditRejected([Problem("KRYSSING", str(surface), "linjen krysser seg selv")])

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
    return IslandResult(editor.finish(), island, new)
