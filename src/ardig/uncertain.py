"""Merke strekkene der kanten er utydelig, med synbarhet 3.

Bare det som er nytt i kartet vurderes. Synbarheten gjelder en hel grense, så
grensen deles der verdien skifter. Nye sikre strekk får 0, og det som sto fra
før, beholder verdien sin.
"""

from __future__ import annotations

from collections.abc import Sequence
from itertools import pairwise
from math import hypot

from .details import _find, add_property
from .newparts import _has_heights, _move_identity, _with_values
from .sosi import Document
from .split import _Cut, _Editor, _near_segment
from .topology import CURVES, NE

PROPERTY = "KVALITET.SYNBARHET"
SURE, UNSURE = "0", "3"
NEAR = 1.0
"""Så nær den tegnede linjen må et linjestykke ligge for å være tegnet nå, i meter."""


def mark_uncertain(
    before: Document, after: Document, line: Sequence[NE], stretches: Sequence[tuple[float, float]]
) -> tuple[Document, float]:
    """Sett synbarhet på det nye langs ``line``. Gir også hvor mange meter som fikk 3.

    ``line`` er den tegnede linjen i filens enheter, og ``stretches`` er de usikre
    strekningene langs den, i meter fra starten.
    """
    unit = float(after.unit)
    old = _segments(before, line)
    marked = 0.0
    new_curves = [
        serial
        for serial, curve in after.by_serial.items()
        if curve.name in CURVES and curve is not before.by_serial.get(serial)
    ]
    for serial in new_curves:
        curve = after.by_serial[serial]
        found = _find(curve, PROPERTY)[2]
        current = found[0].text.strip('"') if len(found) == 1 else None
        points = curve.coordinates
        # Hver bit er (start, slutt, verdi, om den er ny), med nye punkt der en strekning begynner.
        pieces: list[tuple[NE, NE, int, str | None, bool]] = []
        for number, (a, b) in enumerate(pairwise(points)):
            if a == b:
                continue
            start, end = _along(line, a, unit), _along(line, b, unit)
            if start is None or end is None or _is_old(old, a, b):
                pieces.append((a, b, number, current, False))
                continue
            shares = [0.0, 1.0]
            if start != end:
                shares += [
                    share for at in (x for pair in stretches for x in pair) if 0 < (share := (at - start) / (end - start)) < 1
                ]
            for low, high in pairwise(sorted(shares)):
                first, last = (_between(a, b, share) for share in (low, high))
                if first == last:
                    continue
                middle = start + (end - start) * (low + high) / 2
                value = UNSURE if any(x <= middle <= y for x, y in stretches) else SURE
                pieces.append((first, last, number, value, True))
        if not any(new for *_, new in pieces):
            continue
        if _has_heights(curve):
            # En kurve med høyder kan ikke deles, så da må hele være ny og lik.
            values = {value for _, _, _, value, new in pieces}
            if all(new for *_, new in pieces) and len(values) == 1:
                after = _set(after, serial, values.pop())
            continue
        cuts, values = [], [pieces[0][3]]
        for (_, _, _, value, _), (place, _, number, following, _) in zip(pieces, pieces[1:]):
            if following != value:
                cuts.append(_Cut(number, place, place != points[number]))
                values.append(following)
        parts = [serial]
        if cuts:
            editor = _Editor(after)
            editor.cut(serial, cuts)
            parts = list(editor.refs((serial,)))
            after = editor.finish()
            kept = [part for part, value in zip(parts, values) if value == current]
            if kept:
                after = _move_identity(after, {serial: kept})
        for part, value in zip(parts, values):
            if value is not None and value != current:
                after = _set(after, part, value)
        marked += sum(
            hypot(b[0] - a[0], b[1] - a[1]) * unit for a, b, _, value, new in pieces if new and value == UNSURE
        )
    return after, marked


def _set(document: Document, serial: int, value: str) -> Document:
    curve = document.by_serial[serial]
    if not _find(curve, PROPERTY)[2]:
        return add_property(document, (serial,), PROPERTY, value)
    text = _with_values(curve, {PROPERTY: value})
    return document if text == curve.text else document.rewrite({document.groups.index(curve): text})


def _segments(document: Document, line: Sequence[NE]) -> list:
    """Rammen og punktene til grensene i nærheten av linjen."""
    norths, easts = zip(*line)
    margin = 2 * NEAR / float(document.unit)
    south, north, west, east = min(norths) - margin, max(norths) + margin, min(easts) - margin, max(easts) + margin
    found = []
    for curve in document.by_serial.values():
        if curve.name not in CURVES or not curve.points:
            continue
        (low_n, low_e), (high_n, high_e) = curve.box
        if low_n <= north and high_n >= south and low_e <= east and high_e >= west:
            found.append((curve.box, curve.coordinates))
    return found


def _is_old(curves: list, a: NE, b: NE) -> bool:
    """Om linjestykket går langs en grense som sto der fra før."""
    for ((south, west), (north, east)), points in curves:
        if not all(south - 1 <= n <= north + 1 and west - 1 <= e <= east + 1 for n, e in (a, b)):
            continue
        segments = list(pairwise(points))
        if all(any(p in (c, d) or _near_segment(p, c, d) for c, d in segments) for p in (a, b)):
            return True
    return False


def _along(line: Sequence[NE], place: NE, unit: float) -> float | None:
    """Hvor langt ut på linjen stedet ligger, i meter, eller None når det ikke ligger på den."""
    best, result, gone = NEAR / unit, None, 0.0
    for a, b in pairwise(line):
        d_n, d_e = b[0] - a[0], b[1] - a[1]
        length = hypot(d_n, d_e)
        if not length:
            continue
        t = min(max(((place[0] - a[0]) * d_n + (place[1] - a[1]) * d_e) / length**2, 0), 1)
        away = hypot(a[0] + t * d_n - place[0], a[1] + t * d_e - place[1])
        if away <= best:
            best, result = away, (gone + t * length) * unit
        gone += length
    return result


def _between(a: NE, b: NE, share: float) -> NE:
    return round(a[0] + share * (b[0] - a[0])), round(a[1] + share * (b[1] - a[1]))
