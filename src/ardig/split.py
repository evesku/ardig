"""Deling av en flate langs en linje.

Linjen klippes mot grensen til flaten. Kurvene den treffer deles der, og alle
flater som viser til en delt kurve får med seg den nye delen i ..REF. Slik er
grensene fortsatt felles. Så følges kantene rundt hver del, og øyene fordeles.

Den største delen beholder objektet, med serienummer og identifikasjon. De
andre delene blir nye objekter med de samme egenskapene, men uten IDENT.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from functools import cmp_to_key
from itertools import pairwise

from .rules import NewBoundary
from .sosi import COORDINATE_NAMES, Document, Group, SosiError, parse_group, quote
from .topology import CURVES, LEGAL_END, NE, _Ring, _on_segment, _check_crossings, _side, _touch, check_change, ring_coordinates


@dataclass(frozen=True)
class SplitResult:
    document: Document
    surfaces: tuple[int, ...]
    """Serienumrene til delene. Den første er flaten som ble delt."""
    boundaries: tuple[int, ...]
    """Serienumrene til de nye grensene langs linjen."""


@dataclass(frozen=True)
class _Cut:
    """Et sted en kurve skal deles: på punkt ``index``, eller i linjestykket etter det."""

    index: int
    place: NE
    along: int = 0
    """Hvor langt ut i linjestykket stedet er. 0 betyr på selve punktet."""


def split_surface(
    document: Document, serial: int, line: Sequence[NE], boundary: NewBoundary | None = None
) -> SplitResult:
    """Del flaten langs linjen. Linjen må gå helt over, fra grense til grense.

    Uten ``boundary`` får den nye grensen de samme egenskapene som en av grensene
    rundt flaten. Resultatet er ikke kontrollert, det gjør ``ardig.evaluation``.
    """
    surface = document.by_serial.get(serial)
    if surface is None or surface.name != "FLATE":
        raise SosiError(f"Flate {serial} finnes ikke")
    line = _without_repeats(line)
    if len(line) < 2:
        raise SosiError("Linjen må ha minst to ulike punkt")
    if _crosses_itself(line):
        raise SosiError("Linjen krysser seg selv")

    rings = [_Ring(ring_coordinates(document, refs)) for refs in surface.rings]
    if not rings:
        raise SosiError(f"{surface} mangler avgrensning")
    curves = {abs(ref): document.by_serial[abs(ref)] for refs in surface.rings for ref in refs}
    pieces, inserted = _pieces(line, rings, curves)
    if not pieces:
        raise SosiError("Linjen går ikke over flaten")

    editor = _Editor(document)
    nodes = {place for piece in pieces for place in (piece[0], piece[-1])}
    for number, curve in curves.items():
        cuts = {_Cut(i, ne) for i, ne in enumerate(curve.coordinates[1:-1], 1) if ne in nodes}
        cuts |= {cut for place, cut in inserted.get(number, ()) if place in nodes}
        if cuts:
            editor.cut(number, sorted(cuts, key=lambda cut: (cut.index, cut.along)))

    properties = _boundary_properties(document, surface, boundary, curves.values())
    new = [editor.add_curve(piece, properties) for piece in pieces]
    edges = _edges([editor.refs(refs) for refs in surface.rings], rings)
    # Flaten ligger på begge sider av de nye grensene.
    edges += [ref for number in new for ref in (number, -number)]
    parts = _trace(edges, rings, editor.coordinates)
    used = [abs(ref) for part in parts for ring in part.rings for ref in ring]
    if len(parts) < 2 or any(used.count(number) != 2 for number in new):
        raise SosiError("Linjen deler ikke flaten")
    parts.sort(key=lambda part: part.area, reverse=True)
    surfaces = editor.split_surface(surface, parts)
    return SplitResult(editor.finish(), tuple(surfaces), tuple(new))


# Dele en grense


@dataclass(frozen=True)
class BoundarySplit:
    document: Document
    curves: tuple[int, int]
    """Delene. Den første beholder objektet."""
    surfaces: tuple[int, ...]
    """Flatene som bruker grensen."""


def split_boundary(document: Document, serial: int, place: NE, loose: bool = False) -> BoundarySplit:
    """Del kurven der den går nærmest ``place``. Delene får de samme egenskapene, og flatene er de samme.

    Ligger stedet midt i et linjestykke, settes det inn et punkt der, avrundet til filens enhet.

    Med ``loose`` får delene ikke noe knutepunkt, men hver sin lovlige løse ende (KP 999), så de kan
    flyttes og kortes inn hver for seg. Det går ikke med grensen til en flate. Møtes to grenser
    allerede ende mot ende på stedet, løsnes de fra hverandre.
    """
    curve = document.by_serial.get(serial)
    if curve is None or curve.name not in CURVES:
        raise SosiError(f"Kurve {serial} finnes ikke eller kan ikke redigeres")
    points = curve.coordinates
    cut = _nearest_cut(points, place)
    at_end = not cut.along and cut.index in (0, len(points) - 1)
    others = []
    if loose:
        if document.surfaces_by_curve.get(serial):
            raise SosiError(f"{curve} går rundt en flate, så delene må henge sammen. Klikk uten Alt")
        others = [
            other
            for other in (document.groups[i] for i in document.groups_at(cut.place))
            if other.name in CURVES and other is not curve
        ]
        if at_end and len(others) == 1 and _ends_at(others[0], cut.place):
            if document.surfaces_by_curve.get(others[0].serial):
                raise SosiError(f"{others[0]} går rundt en flate, så grensene må henge sammen")
            curves = (serial, others[0].serial)
            return BoundarySplit(_loosen_ends(document, curves, cut.place), curves, ())
        if others:
            raise SosiError("Her møtes flere grenser, så delene kan ikke løsnes")
    if at_end:
        raise SosiError(f"{curve} slutter her fra før, så det er ingenting å dele")
    editor = _Editor(document)
    editor.cut(serial, [cut])
    first, second = editor.refs((serial,))
    surfaces = (document.groups[i].serial for i in document.surfaces_by_curve.get(serial, ()))
    result = editor.finish()
    if loose:
        result = _loosen_ends(result, (first, second), cut.place)
    return BoundarySplit(result, (first, second), tuple(sorted(surfaces)))


def add_vertex(document: Document, serial: int, place: NE) -> Document:
    """Sett inn et punkt på kurven der den går nærmest ``place``, avrundet til filens enhet."""
    curve = document.by_serial.get(serial)
    if curve is None or curve.name not in CURVES:
        raise SosiError(f"Kurve {serial} finnes ikke eller kan ikke redigeres")
    names = {token.name for token in curve.tokens if token.kind == "name"}
    if names & COORDINATE_NAMES.keys() != {"NØ"}:
        raise SosiError(f"{curve} har høyder, og kan ikke få nye punkt ennå")
    points = curve.coordinates
    cut = _nearest_cut(points, place)
    if not cut.along:
        raise SosiError("Her er det alt et punkt")
    eol = "\r\n" if "\r\n" in document.head.text else "\n"
    stop, after, _ = _around(curve, cut.index)
    before = curve.text[:after] if curve.text[:after].endswith("\n") else curve.text[:after] + eol
    # Etter en egenskap på punktet må koordinatene begynne på nytt.
    resume = f"..NØ{eol}" if stop != curve.points[cut.index].e_token.end else ""
    index = document.groups.index(curve)
    result = document.rewrite({index: f"{before}{resume}{cut.place[0]} {cut.place[1]}{eol}{curve.text[after:]}"})
    near = {points[cut.index], points[cut.index + 1], cut.place}
    _check_crossings(result, [index], document, cut.place)
    check_change(document, result, {serial}, {cut.place}, near)
    return result


def _ends_at(curve: Group, place: NE) -> bool:
    return place in (curve.coordinates[0], curve.coordinates[-1])


def _loosen_ends(document: Document, curves: Sequence[int], place: NE) -> Document:
    """Merk endene på stedet som lovlige løse ender."""
    for serial in curves:
        group = document.by_serial[serial]
        for number in (0, len(group.points) - 1):
            if document.by_serial[serial].coordinates[number] == place:
                document = set_kp(document, document.by_serial[serial], number, LEGAL_END)
    return document


def _nearest_cut(points: Sequence[NE], place: NE) -> _Cut:
    """Stedet på linjen nærmest ``place``, i hele enheter."""
    best = None
    for i, (a, b) in enumerate(zip(points, points[1:])):
        length = _dot(a, b, b)
        if not length:
            continue
        share = Fraction(min(max(_dot(a, b, place), 0), length), length)
        foot = (a[0] + share * (b[0] - a[0]), a[1] + share * (b[1] - a[1]))
        distance = (foot[0] - place[0]) ** 2 + (foot[1] - place[1]) ** 2
        if best is None or distance < best[0]:
            best = distance, i, (round(foot[0]), round(foot[1]))
    if best is None:
        raise SosiError("Grensen har ingen lengde")
    _, i, found = best
    for index in (i, i + 1):
        if points[index] == found:
            return _Cut(index, found)
    return _Cut(i, found, _dot(points[i], points[i + 1], found))


# Klippe linjen mot grensen


def _pieces(
    line: list[NE], rings: list[_Ring], curves: Mapping[int, Group]
) -> tuple[list[list[NE]], dict[int, list[tuple[NE, _Cut]]]]:
    """Delene av linjen som ligger inne i flaten, og stedene de treffer midt i et linjestykke."""
    hits: list[tuple[int, Fraction, NE]] = []  # linjestykke, hvor langt ut i det, sted
    inserted: dict[int, list[tuple[NE, _Cut]]] = {}
    for i, (a, b) in enumerate(zip(line, line[1:])):
        length = _dot(a, b, b)
        for number, curve in curves.items():
            points = curve.coordinates
            for j, place in _touching(a, b, points):
                hits.append((i, Fraction(_dot(a, b, place), length), place))
                if place not in (points[j], points[j + 1]):
                    cut = _Cut(j, place, _dot(points[j], points[j + 1], place))
                    inserted.setdefault(number, []).append((place, cut))

    # Linjen med treffene satt inn, og delt i dem.
    path: list[NE] = []
    for i, a in enumerate(line):
        path += [a, *(place for _, _, place in sorted(hit for hit in hits if hit[0] == i))]
    places = {place for _, _, place in hits}
    pieces: list[list[NE]] = []
    current = path[:1]
    for p in path[1:]:
        if p != current[-1]:
            current.append(p)
        if p in places:
            if len(current) > 1 and _inside(current, rings):
                if current[0] not in places:
                    raise SosiError("Linjen må starte på grensen eller utenfor flaten")
                pieces.append(current)
            current = [p]
    if len(current) > 1 and _inside(current, rings):
        raise SosiError("Linjen må slutte på grensen eller utenfor flaten")
    return pieces, inserted


def _touching(a: NE, b: NE, points: Sequence[NE]) -> Iterator[tuple[int, NE]]:
    """Stedene linjestykket møter en kurve, med nummeret på linjestykket i kurven."""
    low = min(a[0], b[0]) - 1, min(a[1], b[1]) - 1
    high = max(a[0], b[0]) + 1, max(a[1], b[1]) + 1
    for j, (c, d) in enumerate(zip(points, points[1:])):
        if (
            (c[0] < low[0] and d[0] < low[0])
            or (c[0] > high[0] and d[0] > high[0])
            or (c[1] < low[1] and d[1] < low[1])
            or (c[1] > high[1] and d[1] > high[1])
            or c == d
        ):
            continue
        found: list[NE] = [p for p in (c, d) if _on_segment(p, a, b)]
        if not found:
            # Punkt på linjen kan være avrundet til like ved grensen.
            found = [p for p in (a, b) if _near_segment(p, c, d)]
        if not found and _touch(a, b, c, d):
            found = [_crossing(a, b, c, d)]
        for place in found:
            yield j, place


def _meetings(
    line: Sequence[NE], points: Sequence[NE], box: tuple[NE, NE] | None = None
) -> Iterator[tuple[tuple[int, Fraction], tuple[int, int, NE]]]:
    """Stedene en linje møter en kurve.

    Hvert sted er oppgitt på linjen, og på kurven som punkt eller linjestykke,
    hvor langt ut i linjestykket det er, og koordinatene. Med ``box``, rektangelet
    rundt kurven, hoppes det over linjestykkene som ikke er i nærheten.
    """
    for i, (a, b) in enumerate(zip(line, line[1:])):
        if box and (
            max(a[0], b[0]) < box[0][0] - 1
            or min(a[0], b[0]) > box[1][0] + 1
            or max(a[1], b[1]) < box[0][1] - 1
            or min(a[1], b[1]) > box[1][1] + 1
        ):
            continue
        for j, place in _touching(a, b, points):
            at = i, Fraction(_dot(a, b, place), _dot(a, b, b))
            if place == points[j + 1]:
                yield at, (j + 1, 0, place)
            else:
                yield at, (j, _dot(points[j], points[j + 1], place), place)


def _inside(piece: list[NE], rings: list[_Ring]) -> bool:
    (a_n, a_e), (b_n, b_e) = piece[:2]
    middle = Fraction(a_n + b_n, 2), Fraction(a_e + b_e, 2)
    outer, *holes = rings
    return outer.locate(middle) > 0 and all(hole.locate(middle) < 0 for hole in holes)


def _crossing(a: NE, b: NE, c: NE, d: NE) -> NE:
    """Krysningspunktet mellom to linjestykker, avrundet til filens enhet."""
    first, second = _cross(c, d, a), _cross(c, d, b)
    t = Fraction(first, first - second)
    return round(a[0] + t * (b[0] - a[0])), round(a[1] + t * (b[1] - a[1]))


def _near_segment(p: NE, a: NE, b: NE) -> bool:
    """Om punktet er høyst én enhet fra linjestykket."""
    along, length = _dot(a, b, p), _dot(a, b, b)
    return 0 < along < length and _cross(a, b, p) ** 2 <= length


def _without_repeats(points: Sequence[NE]) -> list[NE]:
    return [p for i, p in enumerate(points) if i == 0 or p != points[i - 1]]


def _crosses_itself(line: list[NE]) -> bool:
    segments = list(zip(line, line[1:]))
    for i, (a, b) in enumerate(segments):
        if i and _turns_back(segments[i - 1], (a, b)):
            return True
    return any(True for _ in _self_touches(line))


def _turns_back(before: tuple[NE, NE], after: tuple[NE, NE]) -> bool:
    """Om linjen snur og går tilbake der to linjestykker møtes."""
    return _on_segment(after[1], *before) or _on_segment(before[0], *after)


def _self_touches(line: list[NE], closed: bool = False) -> Iterator[tuple[int, int]]:
    """Linjestykkene som møtes uten å følge etter hverandre. I en ring følger det siste og det første."""
    segments = list(zip(line, line[1:]))
    # Bare linjestykker som overlapper fra sør til nord, kan møtes, så de prøves i den rekkefølgen.
    spans = sorted((min(a[0], b[0]), max(a[0], b[0]), i) for i, (a, b) in enumerate(segments))
    open_: list[tuple[int, int]] = []
    for low, high, i in spans:
        open_ = [(end, j) for end, j in open_ if end >= low]
        a, b = segments[i]
        west, east = min(a[1], b[1]), max(a[1], b[1])
        for _, j in open_:
            c, d = segments[j]
            if abs(i - j) < 2 or (c[1] < west and d[1] < west) or (c[1] > east and d[1] > east):
                continue
            if closed and abs(i - j) == len(segments) - 1:
                continue
            if _touch(a, b, c, d):
                yield min(i, j), max(i, j)
        open_.append((high, i))


def _self_nodes(line: list[NE]) -> set[tuple[tuple[int, Fraction], NE]]:
    """Stedene linjen møter seg selv, oppgitt på begge linjestykkene, som i ``_meetings``.

    Går linjen tilbake oppå seg selv, gir det SosiError.
    """
    back = SosiError("Linjen går tilbake oppå seg selv")
    segments = list(zip(line, line[1:]))
    closed = line[0] == line[-1] and len(line) > 3
    joined = [*pairwise(segments), *([(segments[-1], segments[0])] if closed else [])]
    if any(_turns_back(before, after) for before, after in joined):
        raise back
    found = set()
    for i, j in _self_touches(line, closed):
        (a, b), (c, d) = segments[i], segments[j]
        on = {p for p in (c, d) if _on_segment(p, a, b)} | {p for p in (a, b) if _on_segment(p, c, d)}
        if len(on) > 1:
            raise back
        place = on.pop() if on else _crossing(a, b, c, d)
        for number in (i, j):
            start, stop = segments[number]
            found.add(((number, Fraction(_dot(start, stop, place), _dot(start, stop, stop))), place))
    return found


def _cross(a: NE, b: NE, p: NE) -> int:
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def _dot(a: NE, b: NE, p: NE) -> int:
    return (b[0] - a[0]) * (p[0] - a[0]) + (b[1] - a[1]) * (p[1] - a[1])


# Finne delene


@dataclass(frozen=True)
class _Part:
    rings: tuple[tuple[int, ...], ...]
    """Referansene, ytre avgrensning først."""
    area: int
    """Det dobbelte arealet uten øyer, i filens enheter."""
    outer: _Ring
    holes: tuple[_Ring, ...]

    def contains(self, p: tuple) -> bool:
        return self.outer.locate(p) > 0 and all(hole.locate(p) < 0 for hole in self.holes)


def _edges(refs: Iterable[tuple[int, ...]], rings: list[_Ring]) -> list[int]:
    """Kantene rundt en flate, snudd så flaten ligger til venstre for alle.

    Da går den ytre avgrensningen mot klokken og øyene med klokken.
    """
    return [
        edge
        for i, (ring, points) in enumerate(zip(refs, rings))
        for edge in (ring if (_double_area(points.points) > 0) == (i == 0) else _reversed(ring))
    ]


def _trace(edges: list[int], old: list[_Ring], coordinates: Callable[[int], Sequence[NE]]) -> list[_Part]:
    """Delene som er omgitt av kantene. Hver del ligger til venstre for kantene sine.

    Ringene får samme retning som i ``old``, ringene flaten hadde fra før.
    """
    points = {edge: _without_repeats(coordinates(edge)) for edge in edges}
    # En grense uten lengde, fra en skadet fil, avgrenser ingenting.
    points = {edge: found for edge, found in points.items() if len(found) > 1}
    cycles = _cycles(points)

    outers: list[tuple[list[int], int, _Ring]] = []
    holes: list[tuple[list[int], int, _Ring]] = []
    for cycle in cycles:
        ring = _joined(points[edge] for edge in cycle)
        area = _double_area(ring)
        if area:
            (outers if area > 0 else holes).append((cycle, area, _Ring(ring)))

    inside: list[list[tuple[list[int], int, _Ring]]] = [[] for _ in outers]
    for hole in holes:
        around = [
            (outer[1], i)
            for i, outer in enumerate(outers)
            # Øya rundt en del har de samme kantene som delen, og ligger ikke i den.
            if set(outer[0]) != set(_reversed(hole[0])) and _ring_inside(hole[2], outer[2])
        ]
        if not around:
            raise SosiError("En øy havnet utenfor delene")
        # En del kan ligge inni en annen. Da hører øya til den innerste.
        inside[min(around)[1]].append(hole)

    # Behold retningene flaten hadde fra før.
    turn_outer = _double_area(old[0].points) < 0
    turn_hole = len(old) > 1 and _double_area(old[1].points) > 0
    return [
        _Part(
            rings=(
                _reversed(cycle) if turn_outer else tuple(cycle),
                *(_reversed(hole) if turn_hole else tuple(hole) for hole, _, _ in own),
            ),
            area=area + sum(hole_area for _, hole_area, _ in own),
            outer=ring,
            holes=tuple(hole_ring for _, _, hole_ring in own),
        )
        for (cycle, area, ring), own in zip(outers, inside)
    ]


def _cycles(points: Mapping[int, list[NE]]) -> list[list[int]]:
    """Ringene kantene danner, med området til venstre. Kantene er nøklene, og verdiene er punktene langs dem."""
    leaving: dict[NE, list[int]] = {}
    for edge in points:
        leaving.setdefault(points[edge][0], []).append(edge)

    cycles: list[list[int]] = []
    unused = dict.fromkeys(points)
    while unused:
        edge = next(iter(unused))
        path: list[int] = []
        while edge in unused:
            del unused[edge]
            path.append(edge)
            node = points[edge][-1]
            # En ring som møter seg selv i et knutepunkt er flere ringer.
            for i, earlier in enumerate(path):
                if points[earlier][0] == node:
                    cycles.append(path[i:])
                    del path[i:]
                    break
            if node not in leaving:  # flatene ligger oppå hverandre
                raise SosiError("Kantene rundt flaten henger ikke sammen")
            edge = _next_edge(points[edge][-2], node, leaving[node], points)
        if path:
            raise SosiError("Kantene rundt flaten henger ikke sammen")
    return cycles


def _next_edge(previous: NE, node: NE, leaving: list[int], points: Mapping[int, list[NE]]) -> int:
    """Den første kanten med klokken, regnet fra kanten vi kom fra."""

    def rank(edge: int) -> int:
        to = points[edge][1]
        side = _turn(node, previous, to)
        if side:
            return 0 if side < 0 else 2
        return 1 if _dot(node, previous, to) < 0 else 3

    def compare(first: int, second: int) -> int:
        return rank(first) - rank(second) or _turn(node, points[first][1], points[second][1])

    return min(leaving, key=cmp_to_key(compare))


def _turn(origin: NE, a: NE, b: NE) -> int:
    """1 når b ligger mot klokken fra a, -1 med klokken. Nord er opp og øst til høyre."""
    return -_side(origin, a, b)


def _double_area(ring: list[NE]) -> int:
    """Det dobbelte arealet, positivt når ringen går mot klokken."""
    return sum(a[1] * b[0] - b[1] * a[0] for a, b in zip(ring, ring[1:]))


def _ring_inside(inner: _Ring, outer: _Ring) -> bool:
    # Punkt på grensen avgjør ikke, for øyer kan berøre avgrensningen.
    for p in inner.points:
        if side := outer.locate(p):
            return side > 0
    return True


def _joined(lines: Iterable[list[NE]]) -> list[NE]:
    ring: list[NE] = []
    for line in lines:
        ring += line[1:] if ring else line
    return ring


def _reversed(refs: Iterable[int]) -> tuple[int, ...]:
    return tuple(-ref for ref in reversed(tuple(refs)))


def _interior_point(part: _Part) -> NE:
    """Et punkt godt inne i delen, midt på det bredeste stedet av noen snitt."""
    norths = sorted({p[0] for p in part.outer.points})
    low, high = norths[0], norths[-1]
    few = [low + (high - low) * i // 8 for i in (4, 3, 5, 2, 6, 1, 7)]
    every = [(a + b) // 2 for a, b in zip(norths, norths[1:])]
    for levels in (few, every):
        widest, best = 0, None
        for n in levels:
            crossings = sorted(
                a[1] + Fraction((n - a[0]) * (b[1] - a[1]), b[0] - a[0])
                for ring in (part.outer, *part.holes)
                for a, b in zip(ring.points, ring.points[1:])
                if (a[0] > n) != (b[0] > n)
            )
            for left, right in zip(crossings[::2], crossings[1::2]):
                place = n, round((left + right) / 2)
                if right - left > widest and part.contains(place):
                    widest, best = right - left, place
        if best:
            return best
    raise SosiError("En av delene er for smal til å få et representasjonspunkt")


# Skrive SOSI-tekst


class _Editor:
    """Samler nye og endrede grupper, og lager dokumentet til slutt."""

    def __init__(self, document: Document):
        self._document = document
        self._eol = "\r\n" if "\r\n" in document.head.text else "\n"
        self._texts: dict[int, str] = {}
        self._added: dict[int, str] = {}
        self._coordinates: dict[int, Sequence[NE]] = {}
        self._parts: dict[int, tuple[int, ...]] = {}
        self._removed: set[int] = set()
        self._next = max(document.by_serial, default=0) + 1

    def coordinates(self, ref: int) -> Sequence[NE]:
        serial = abs(ref)
        points = self._coordinates.get(serial) or self._document.by_serial[serial].coordinates
        return points if ref > 0 else points[::-1]

    def refs(self, refs: Iterable[int]) -> tuple[int, ...]:
        """Referansene, med alle delene av kurver som er delt."""
        return tuple(part for ref in refs for part in self._expand(ref))

    def _expand(self, ref: int) -> tuple[int, ...]:
        parts = self._parts.get(abs(ref), (abs(ref),))
        return parts if ref > 0 else _reversed(parts)

    def cut(self, serial: int, cuts: list[_Cut]) -> None:
        """Del en kurve. Den første delen beholder objektet."""
        curve = self._document.by_serial[serial]
        names = {token.name for token in curve.tokens if token.kind == "name"}
        if names & COORDINATE_NAMES.keys() != {"NØ"}:
            raise SosiError(f"{curve} har høyder, og kan ikke deles ennå")
        properties = _properties(curve)
        serials = [serial, *(self._new_serial() for _ in cuts)]
        rest = curve
        # Bakfra, så numrene på punktene foran gjelder hele tiden.
        for cut, number in reversed(list(zip(cuts, serials[1:]))):
            text = rest.text
            stop, after, has_kp = _around(rest, cut.index)
            node = f"..NØ{self._eol}{cut.place[0]} {cut.place[1]} ...KP 1{self._eol}"
            resume = "" if text.startswith("..", after) else f"..NØ{self._eol}"
            tail = f".{curve.name} {number}:{self._eol}{properties}{node}{resume}{text[after:]}"
            self._added[number] = tail
            self._coordinates[number] = parse_group(tail).coordinates
            if cut.along:
                head = text[:after] + ("" if text[:after].endswith("\n") else self._eol) + node
            else:
                head = text[:stop] + ("" if has_kp else " ...KP 1") + text[stop:after]
            rest = parse_group(head)
        self._texts[self._document.groups.index(curve)] = rest.text
        self._coordinates[serial] = rest.coordinates
        self._parts[serial] = tuple(serials)

    def _new_serial(self) -> int:
        self._next += 1
        return self._next - 1

    def add_curve(self, points: Sequence[NE], properties: str) -> int:
        serial, eol = self._new_serial(), self._eol
        rows = [f"{n} {e}" for n, e in points]
        rows[0] += " ...KP 1"
        rows[-1] += " ...KP 1"
        if len(rows) > 2:
            rows[1:-1] = ["..NØ", *rows[1:-1]]
        rows[-1:] = ["..NØ", rows[-1]]
        self._added[serial] = f".KURVE {serial}:{eol}{properties}..NØ{eol}{eol.join(rows)}{eol}"
        self._coordinates[serial] = points
        return serial

    def split_surface(self, surface: Group, parts: list[_Part]) -> list[int]:
        """Første del erstatter flaten, og resten legges til."""
        self.set_boundary(surface, parts[0])
        return [surface.serial, *(self.add_surface(surface, part) for part in parts[1:])]

    def add_surface(self, like: Group, part: _Part) -> int:
        """En ny flate med de samme egenskapene som en annen, men uten IDENT."""
        serial = self._new_serial()
        changes = [*self._boundary_changes(like, part), *_identity(like)]
        body = _splice(like.text, changes, like.tokens[2].start, like.tokens[-1].end)
        self._added[serial] = f".FLATE {serial}:{self._eol}{body}{self._eol}"
        return serial

    def set_boundary(self, surface: Group, part: _Part) -> None:
        """Gi en flate ny avgrensning. Resten av objektet er som før."""
        self._texts[self._document.groups.index(surface)] = _splice(
            surface.text, self._boundary_changes(surface, part)
        )

    def remove(self, serial: int) -> None:
        if self._added.pop(serial, None) is None:
            self._removed.add(self._document.groups.index(self._document.by_serial[serial]))

    def _boundary_changes(self, surface: Group, part: _Part) -> list[tuple[int, int, str]]:
        if len(surface.points) != 1:
            raise SosiError(f"{surface} må ha ett representasjonspunkt for å kunne endres")
        if len([t for t in surface.tokens if t.kind == "name" and t.name == "REF"]) != 1:
            raise SosiError(f"{surface} har flere ..REF, og kan ikke endres")
        refs, point = surface.value_tokens("REF"), surface.points[0]
        place = point.ne if part.contains(point.ne) else _interior_point(part)
        return [
            (refs[0].start, refs[-1].end, self._ref_text(part.rings)),
            (point.n_token.start, point.n_token.end, str(place[0])),
            (point.e_token.start, point.e_token.end, str(place[1])),
        ]

    def _ref_text(self, rings: tuple[tuple[int, ...], ...]) -> str:
        words = [f":{ref}" for ref in rings[0]]
        for ring in rings[1:]:
            hole = [f":{ref}" for ref in ring]
            hole[0] = "(" + hole[0]
            hole[-1] += ")"
            words += hole
        lines = [""]
        for word in words:
            if len(lines[-1]) + len(word) > 70:
                lines.append("")
            lines[-1] += f" {word}" if lines[-1] else word
        return self._eol.join(lines)

    def ref_rows(self, rings: tuple[tuple[int, ...], ...]) -> str:
        """..REF slik den skal stå i en flate, med linjeskift."""
        return f"..REF {self._ref_text(rings)}{self._eol}"

    def finish(self) -> Document:
        """Rett ..REF i de andre flatene, og lag dokumentet."""
        users = {i for serial in self._parts for i in self._document.surfaces_by_curve.get(serial, ())}
        for index in users - self._texts.keys():
            surface = self._document.groups[index]
            changes = [
                (token.start, token.end, re.sub(r":(-?\d+)", self._expand_text, token.text))
                for token in surface.value_tokens("REF")
            ]
            self._texts[index] = _splice(surface.text, changes)
        added = [self._added[number] for number in sorted(self._added)]
        return self._document.rewrite(self._texts, added, self._removed)

    def _expand_text(self, match: re.Match) -> str:
        ref = int(match[1])
        return " ".join(f":{part}" for part in self._expand(ref)) if abs(ref) in self._parts else match[0]


def _resume(text: str, number: int) -> str:
    group = parse_group(text)
    if number == len(group.points) - 1:
        return text
    _, after, _ = _around(group, number)
    if text.startswith("..", after):
        return text
    eol = "\r\n" if "\r\n" in text else "\n"
    return f"{text[:after]}..NØ{eol}{text[after:]}"


def set_kp(document: Document, curve: Group, number: int, value: int) -> Document:
    point = curve.points[number]
    stop, _, has_kp = _around(curve, number)
    index = document.groups.index(curve)
    if has_kp:
        start = point.e_token.end
        rows = re.sub(r"(\.\.\.KP[ \t]+)\d+", rf"\g<1>{value}", curve.text[start:stop], count=1, flags=re.IGNORECASE)
        return document.rewrite({index: curve.text[:start] + rows + curve.text[stop:]})
    text = f"{curve.text[:stop]} ...KP {value}{curve.text[stop:]}"
    return document.rewrite({index: _resume(text, number)})


def _around(curve: Group, index: int) -> tuple[int, int, bool]:
    """Slutten på et punkt med egenskapene sine, starten på det neste, og om punktet har KP."""
    point = curve.points[index]
    stop, line, attribute = point.e_token.end, point.e_token.line, False
    for token in curve.tokens:
        if token.start < stop:
            continue
        if token.level > 2:
            attribute = True
        elif token.kind == "name" or not attribute or token.line != line:
            return stop, token.start, point.kp is not None
        stop, line = token.end, token.line
    return stop, len(curve.text), point.kp is not None


def _properties(group: Group) -> str:
    """Teksten med egenskapene, uten IDENT og frem til koordinatene."""
    start = group.tokens[2].start
    end = next(t.start for t in group.tokens if t.kind == "name" and t.name in COORDINATE_NAMES)
    return _splice(group.text, _identity(group), start, end)


def _splice(
    text: str, changes: Iterable[tuple[int, int, str]], start: int = 0, end: int | None = None
) -> str:
    """Teksten mellom start og slutt, med endringene satt inn."""
    end = len(text) if end is None else end
    parts, position = [], start
    for first, last, new in sorted(changes):
        if first < start or first >= end:
            continue
        parts += [text[position:first], new]
        position = last
    return "".join([*parts, text[position:end]])


def _identity(group: Group) -> Iterator[tuple[int, int, str]]:
    """Fjerner ..IDENT. To objekter kan ikke ha samme identifikasjon."""
    starts = [t for t in group.tokens if t.kind == "name" and t.level <= 2]
    for token, following in zip(starts, [*starts[1:], None]):
        if token.name == "IDENT":
            yield token.start, following.start if following else len(group.text), ""


def _boundary_properties(
    document: Document, surface: Group, boundary: NewBoundary | None, curves: Iterable[Group]
) -> str:
    eol = "\r\n" if "\r\n" in document.head.text else "\n"
    if boundary is None:
        kind = next((c for c in curves if c.values("OBJTYPE")), None)
        return _properties(kind) if kind else ""
    text = property_rows(document, boundary.properties)
    for name in boundary.from_surface:
        if values := surface.values(name):
            text += f"..{name} {' '.join(values)}{eol}"
    return text


def property_rows(document: Document, properties: Mapping[str, str | Mapping[str, str]]) -> str:
    """Teksten med egenskapene til et nytt objekt."""
    eol = "\r\n" if "\r\n" in document.head.text else "\n"
    rows = []
    for name, value in properties.items():
        if isinstance(value, Mapping):
            rows += [f"..{name}", *(f"...{part} {quote(v)}" for part, v in value.items())]
        else:
            rows.append(f"..{name} {quote(value)}")
    text = "".join(row + eol for row in rows)
    try:
        text.encode(document.encoding)
    except UnicodeEncodeError:
        raise SosiError("En av egenskapene kan ikke skrives i tegnsettet til filen") from None
    return text
