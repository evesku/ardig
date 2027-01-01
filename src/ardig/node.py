"""Sette og fjerne knutepunkt der grenser krysser hverandre."""

from __future__ import annotations

from fractions import Fraction
from itertools import combinations, pairwise
from math import atan2, dist, pi

from .newparts import join_ends_at
from .repair import _curves_at, _cuts_at
from .sosi import Document, Group, SosiError
from .split import _crossing, _Editor, _near_segment, set_kp
from .topology import CURVES, LEGAL_END, NE, _on_segment, _touch


def find_crossing(document: Document, place: NE, reach: float) -> NE | None:
    """Stedet nærmest ``place`` der grenser møtes uten knutepunkt, høyst ``reach`` av filens enheter unna."""
    near: list[tuple[Group, int, NE, NE]] = []
    for curve in document.groups:
        if curve.name not in CURVES or curve.serial is None or len(curve.points) < 2:
            continue
        (south, west), (north, east) = curve.box
        if not (south - reach <= place[0] <= north + reach and west - reach <= place[1] <= east + reach):
            continue
        near += [
            (curve, i, a, b)
            for i, (a, b) in enumerate(pairwise(curve.coordinates))
            if a != b and _distance(place, a, b) <= reach
        ]
    best = None
    for (first, i, a, b), (second, j, c, d) in combinations(near, 2):
        if first is second and abs(i - j) < 2:
            continue
        if not (_touch(a, b, c, d) or any(_near_segment(p, c, d) for p in (a, b)) or any(_near_segment(p, a, b) for p in (c, d))):
            continue
        # Et punkt som finnes, går foran et nytt like ved siden av.
        found = [p for p in (a, b) if _near_segment(p, c, d) or _on_segment(p, c, d)]
        found += [p for p in (c, d) if _near_segment(p, a, b) or _on_segment(p, a, b)]
        for point in found or [_crossing(a, b, c, d)]:
            distance = dist(point, place)
            if distance <= reach and (best is None or distance < best[0]) and _through(document, point):
                best = distance, point
    return best and best[1]


def set_node(document: Document, place: NE) -> tuple[Document, tuple[int, ...]]:
    """Del grensene som går gjennom stedet, så de møtes i et knutepunkt. Gir også serienumrene til delene."""
    through = _through(document, place)
    ending = [
        curve
        for curve in _curves_at(document, place)
        if place in (curve.coordinates[0], curve.coordinates[-1])
    ]
    if not through:
        if len(ending) > 1:
            raise SosiError("Her er det alt et knutepunkt")
        raise SosiError("Her møtes ikke to grenser")
    if sum(len(cuts) for _, cuts in through) + len({c.serial for c in ending} - {c.serial for c, _ in through}) < 2:
        raise SosiError("Her møtes ikke to grenser. «Splitt grense» deler én")
    for curve in ending:
        # En ende som møter noe, er ikke lenger en lovlig løs ende.
        for number in (0, len(curve.points) - 1):
            current = document.by_serial[curve.serial]
            if current.coordinates[number] == place and current.points[number].kp == LEGAL_END:
                document = set_kp(document, current, number, 1)
    editor = _Editor(document)
    for curve, cuts in _through(document, place):
        editor.cut(curve.serial, cuts)
    parts = tuple(part for curve, _ in through for part in editor.refs((curve.serial,)))
    return editor.finish(), parts


def remove_node(document: Document, place: NE) -> tuple[Document, tuple[int, ...]]:
    """Slå grensene sammen tvers over knutepunktet. Gir også serienumrene til grensene som går gjennom.

    Møtes fire grenser der, slås de som ligger rett overfor hverandre sammen, så to grenser krysser
    uten knutepunkt. Møtes tre, slås de to som går rettest fram sammen, og den tredje ender inntil dem.
    """
    ends = []
    for curve in _curves_at(document, place):
        points = curve.coordinates
        for end, along in ((0, points), (-1, points[::-1])):
            if points[end] == place:
                towards = next((p for p in along if p != place), place)
                ends.append((atan2(towards[1] - place[1], towards[0] - place[0]), curve.serial))
    if len(ends) < 2:
        raise SosiError("Her er det ikke noe knutepunkt")
    if len(ends) == 2:
        raise SosiError("Her møtes bare to grenser. Bruk «Slå sammen grenser»")
    if len(ends) > 4:
        raise SosiError("Her møtes for mange grenser til å fjerne knutepunktet")
    ends.sort()
    serials = [serial for _, serial in ends]
    if len(serials) == 4:
        first, second = (serials[0], serials[2]), (serials[1], serials[3])
        document, kept = join_ends_at(document, *first, place, drop=True)
        gone = set(first) - {kept}
        second = tuple(kept if serial in gone else serial for serial in second)
        document, other = join_ends_at(document, *second, place, drop=True)
        return document, (kept, other)
    straightest = sorted(combinations(range(3), 2), key=lambda pair: abs(abs(ends[pair[0]][0] - ends[pair[1]][0]) - pi))
    refused = None
    for i, j in straightest:
        try:
            document, kept = join_ends_at(document, serials[i], serials[j], place)
        except SosiError as error:
            refused = refused or error
            continue
        return document, (kept,)
    raise refused


def _through(document: Document, place: NE) -> list:
    """Grensene som går gjennom stedet uten å være delt der, med hvor de skal deles."""
    return [(curve, cuts) for curve in _curves_at(document, place) if (cuts := _cuts_at(curve.coordinates, place))]


def _distance(p: NE, a: NE, b: NE) -> float:
    north, east = b[0] - a[0], b[1] - a[1]
    share = Fraction((p[0] - a[0]) * north + (p[1] - a[1]) * east, north * north + east * east)
    share = min(max(share, 0), 1)
    return dist(p, (float(a[0] + share * north), float(a[1] + share * east)))
