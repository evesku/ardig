"""Sammenslåing av to naboflater.

Kurvene mellom flatene fjernes, og ..REF i den første flaten viser til kurvene
rundt begge. Den beholder serienummer, identifikasjon og egenskaper. Den andre
flaten fjernes. Knutepunktene der den felles grensen møtte de andre grensene
blir stående, så kurvene rundt er urørt.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .sosi import Document, Group, SosiError
from .split import _edges, _Editor, _trace
from .topology import _Ring, ring_coordinates


@dataclass(frozen=True)
class MergeResult:
    document: Document
    surface: int
    removed: tuple[int, ...]
    """Serienumrene til flaten og grensene som er fjernet."""


def neighbours(document: Document, surface: Group) -> set[int]:
    """Gruppenumrene til flatene som har minst én felles grense med flaten."""
    curves = {abs(ref) for ring in surface.rings for ref in ring}
    users = {index for curve in curves for index in document.surfaces_by_curve.get(curve, ())}
    return {index for index in users if document.groups[index].serial != surface.serial}


def merge_order(document: Document, serial: int, others: Sequence[int]) -> list[int]:
    """Rekkefølgen flatene i ``others`` kan slås inn i flaten ``serial``, en om gangen.

    Gir SosiError når en av dem ikke henger sammen med de andre.
    """
    order, left = [], list(others)
    while left:
        for other in left:
            try:
                document = merge_surfaces(document, serial, other).document
            except SosiError as error:
                failed = error
                continue
            order.append(other)
            left.remove(other)
            break
        else:
            raise failed
    return order


def merge_surfaces(document: Document, serial: int, other: int) -> MergeResult:
    """Slå sammen to flater. Den første beholder egenskapene sine.

    Resultatet er ikke kontrollert, det gjør ``ardig.evaluation``.
    """
    if serial == other:
        raise SosiError("En flate kan ikke slås sammen med seg selv")
    surfaces = []
    for number in (serial, other):
        surface = document.by_serial.get(number)
        if surface is None or surface.name != "FLATE":
            raise SosiError(f"Flate {number} finnes ikke")
        surfaces.append(surface)
    first, second = surfaces
    first_curves, second_curves = ({abs(ref) for ring in s.rings for ref in ring} for s in surfaces)
    shared = first_curves & second_curves
    if not shared:
        raise SosiError(f"Flate {serial} og {other} har ingen felles grense")
    ours = {document.groups.index(surface) for surface in surfaces}
    if any(set(document.surfaces_by_curve[curve]) - ours for curve in shared):
        raise SosiError("Den felles grensen brukes også av en tredje flate")

    rings = [[_Ring(ring_coordinates(document, refs)) for refs in surface.rings] for surface in surfaces]
    edges = [
        edge
        for surface, own in zip(surfaces, rings)
        for edge in _edges(surface.rings, own)
        if abs(edge) not in shared
    ]
    editor = _Editor(document)
    parts = _trace(edges, rings[0], editor.coordinates)
    if len(parts) != 1:
        raise SosiError(f"Flate {serial} og {other} blir ikke én hel flate")
    editor.set_boundary(first, parts[0])
    for number in (other, *sorted(shared)):
        editor.remove(number)
    return MergeResult(editor.finish(), serial, (other, *sorted(shared)))
