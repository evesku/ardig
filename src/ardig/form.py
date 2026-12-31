"""Danne flater av grenser og punkt, og gå tilbake igjen.

Data uten flater har bare grensene, og et punkt med egenskapene i hvert område.
Når flatene dannes, deles grensene først der de møtes. Så følges kantene rundt
hvert område, og punktet i området blir til flaten, med samme serienummer og
egenskaper. Områdene som ikke har nøyaktig ett punkt blir stående, og meldes med
stedet, så de kan rettes før flatene dannes på nytt.

Når flatene fjernes, blir hver av dem til punktet sitt igjen. Grensene er urørt.

Begge deler kan også gjøres for ett sted om gangen. Da deles bare grensene rundt
det området, og resten av filen står som den er.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from itertools import pairwise

from .sosi import COORDINATE_NAMES, Document, Group, SosiError
from .split import (
    _crossing,
    _Cut,
    _cycles,
    _dot,
    _double_area,
    _Editor,
    _interior_point,
    _joined,
    _near_segment,
    _Part,
    _without_repeats,
)
from .topology import (
    CURVES,
    LEGAL_END,
    NE,
    Problem,
    _on_segment,
    _Ring,
    _side,
    _touch,
    check_surface,
    is_area_point,
    ring_coordinates,
)

GRID = 500
"""Antall ruter langs den lengste siden når linjestykker som ligger nær hverandre skal finnes."""
COARSE = 64
"""Det samme når området rundt et punkt skal finnes."""


@dataclass(frozen=True)
class Place:
    """Noe som må rettes på et sted der det ikke er noen flate å vise til."""

    message: str
    ne: NE


@dataclass(frozen=True)
class FormResult:
    document: Document
    formed: tuple[int, ...]
    """Serienumrene til flatene som er dannet."""
    cut: tuple[int, ...]
    """Serienumrene til grensene som ble delt der de møter andre."""
    places: tuple[Place, ...]
    """Det som må rettes før resten av flatene kan dannes."""


def form_surfaces(document: Document) -> FormResult:
    """Dann en flate rundt hvert punkt med egenskaper. Flater som finnes fra før, beholdes."""
    curves = {
        group.serial: group
        for group in document.groups
        if group.name in CURVES and group.serial is not None and len(set(group.coordinates)) > 1
    }
    points = [group for group in document.groups if is_area_point(group)]
    if not points:
        raise SosiError("Filen har ingen punkt med arealtype å danne flater av")
    if not curves:
        raise SosiError("Filen har ingen grenser")

    cutter = _Editor(document)
    cuts = _cuts(curves)
    for serial, found in cuts.items():
        cutter.cut(serial, sorted(found, key=lambda cut: (cut.index, cut.along)))
    whole = {part: curve for serial, curve in curves.items() for part in cutter.refs((serial,))}
    pieces = [part for serial in curves for part in cutter.refs((serial,))]
    edges, places = _unique(document, {piece: _without_repeats(cutter.coordinates(piece)) for piece in pieces})
    legal = {p.ne for curve in curves.values() for p in (curve.points[0], curve.points[-1]) if p.kp == LEGAL_END}
    places += [place for place in _loose_ends(edges) if place.ne not in legal]
    areas = _areas(edges)

    inside: dict[int, list[Group]] = {}
    taken: set[int] = set()
    find = _Finder(areas)
    for group in document.groups:
        if group.name == "FLATE":
            taken.update(found for ne in group.coordinates if (found := find(ne)) is not None)
    for group in points:
        if len(group.coordinates) != 1:
            places.append(Place(f"{group} har {len(group.coordinates)} punkt, skal ha ett", _first(group)))
        elif (area := find(group.coordinates[0])) is None:
            places.append(Place(f"{group} ligger ikke inne i et lukket område", group.coordinates[0]))
        else:
            inside.setdefault(area, []).append(group)

    chosen: dict[int, tuple[Group, _Part]] = {}
    for number, part in enumerate(areas):
        found = inside.get(number, [])
        if number in taken:
            places += [Place(f"{group} ligger i en flate som finnes", group.coordinates[0]) for group in found]
        elif len(found) == 1:
            chosen[found[0].serial] = found[0], part
        elif found:
            names = ", ".join(str(group.serial) for group in found)
            places.append(Place(f"Området har {len(found)} punkt: {names}", found[0].coordinates[0]))
        elif not _unmapped(part, whole):
            places.append(Place(f"Området på {_size(document, part)} mangler punkt", _inside(part)))

    network = cutter.finish()
    result = _convert(network, chosen, cutter)
    # Er noe likevel galt med en flate, blir den stående som punkt.
    broken: dict[int, tuple[Problem, ...]] = {}
    for index, group in enumerate(result.groups):
        if group.serial in chosen and (problems := check_surface(result, index)):
            broken[group.serial] = problems
    if broken:
        for serial, problems in broken.items():
            point, _ = chosen.pop(serial)
            places.append(Place(f"{point}: {problems[0].message}", point.coordinates[0]))
        result = _convert(network, chosen, cutter)
    return FormResult(result, tuple(sorted(chosen)), tuple(sorted(cuts)), tuple(places))


def form_surface(document: Document, place: NE) -> tuple[Document, int, tuple[int, ...]]:
    """Dann flaten rundt ett sted, av punktet i området.

    Gir det nye dokumentet, serienummeret til flaten og serienumrene til grensene
    som ble delt. Gir SosiError med hva som må rettes når flaten ikke kan dannes.
    """
    curves = {
        group.serial: group
        for group in document.groups
        if group.name in CURVES and group.serial is not None and len(set(group.coordinates)) > 1
    }
    if not curves:
        raise SosiError("Filen har ingen grenser")
    cuts = _cuts(curves)

    def divide(serials: Iterable[int]) -> tuple[_Editor, list[_Part]]:
        editor = _Editor(document)
        for serial in cuts:
            if serial in serials:
                editor.cut(serial, sorted(cuts[serial], key=lambda cut: (cut.index, cut.along)))
        pieces = [part for serial in curves if serial in serials for part in editor.refs((serial,))]
        edges, _ = _unique(document, {piece: _without_repeats(editor.coordinates(piece)) for piece in pieces})
        return editor, _areas(edges)

    # Først alle grensene, for å finne området. Så bare de rundt det, så ingen andre blir delt.
    editor, areas = divide(curves)
    if (number := _Finder(areas)(place)) is None:
        raise SosiError("Stedet ligger ikke inne i et lukket område")
    sides = {abs(edge) for ring in areas[number].rings for edge in ring}
    around = {serial for serial in curves if sides & {abs(part) for part in editor.refs((serial,))}}
    editor, areas = divide(around)
    find = _Finder(areas)
    number = find(place)
    part = areas[number]

    if any(group.name == "FLATE" and any(find(ne) == number for ne in group.coordinates) for group in document.groups):
        raise SosiError("Området er allerede en flate")
    found = [
        group
        for group in document.groups
        if is_area_point(group) and len(group.coordinates) == 1 and find(group.coordinates[0]) == number
    ]
    if not found:
        raise SosiError(f"Området på {_size(document, part)} mangler punkt")
    if len(found) > 1:
        names = ", ".join(str(group.serial) for group in found)
        raise SosiError(f"Området har {len(found)} punkt: {names}")
    serial = found[0].serial

    result = _convert(editor.finish(), {serial: (found[0], part)}, editor)
    index = next(i for i, group in enumerate(result.groups) if group.serial == serial)
    if problems := check_surface(result, index):
        raise SosiError(f"{found[0]}: {problems[0].message}")
    return result, serial, tuple(sorted(around & set(cuts)))


def dissolve_surfaces(
    document: Document, serials: Collection[int] | None = None
) -> tuple[Document, tuple[int, ...]]:
    """Gjør flatene om til punkt med de samme egenskapene, og gi serienumrene deres. Grensene er urørt.

    Uten ``serials`` gjelder det alle flatene.
    """
    texts: dict[int, str] = {}
    for index, group in enumerate(document.groups):
        if group.name != "FLATE" or (serials is not None and group.serial not in serials):
            continue
        if len(group.points) != 1:
            raise SosiError(f"{group} har {len(group.points)} representasjonspunkt, skal ha ett")
        texts[index] = _as_point(group)
    if not texts:
        raise SosiError("Filen har ingen flater" if serials is None else "Velg en flate først")
    serials = tuple(document.groups[index].serial for index in texts)
    return document.rewrite(texts, converted=True), serials


# Skrive SOSI-tekst


def _convert(document: Document, chosen: Mapping[int, tuple[Group, _Part]], editor: _Editor) -> Document:
    texts = {}
    for index, group in enumerate(document.groups):
        if group.serial in chosen:
            texts[index] = _as_surface(group, editor.ref_rows(chosen[group.serial][1].rings))
    return document.rewrite(texts, converted=True) if texts else document


def _as_surface(point: Group, refs: str) -> str:
    start = next(t.start for t in point.tokens if t.kind == "name" and t.name in COORDINATE_NAMES)
    name = point.tokens[0]
    return f"{point.text[:name.start]}.FLATE{point.text[name.end:start]}{refs}{point.text[start:]}"


def _as_point(surface: Group) -> str:
    text, tokens = surface.text, surface.tokens
    for i in reversed(range(len(tokens))):
        if tokens[i].kind == "name" and tokens[i].name == "REF":
            last = next((j for j in range(i + 1, len(tokens)) if tokens[j].kind == "name"), len(tokens)) - 1
            # Linjeskiftet etter den siste verdien hører til ..REF, men ikke en kommentar.
            end = tokens[last].end
            rest = text[end:]
            blank = len(rest) - len(rest.lstrip(" \t\r"))
            end += blank + 1 if rest[blank : blank + 1] == "\n" else 0
            text = text[: tokens[i].start] + text[end:]
    name = tokens[0]
    return f"{text[:name.start]}.PUNKT{text[name.end:]}"


# Dele grensene der de møtes


def _cuts(curves: Mapping[int, Group]) -> dict[int, set[_Cut]]:
    """Stedene hver kurve må deles for at alle kurver bare møtes i endene."""
    cuts: dict[int, set[_Cut]] = {}
    ends: set[NE] = set()
    users: dict[NE, int] = {}
    for curve in curves.values():
        points = curve.coordinates
        ends |= {points[0], points[-1]}
        for ne in _without_repeats(points):
            users[ne] = users.get(ne, 0) + 1
    # Stedene to linjestykker møtes utenom punktene sine.
    places: set[NE] = set()
    for first, i, second, j in _close_segments(curves):
        a, b = curves[first].coordinates[i : i + 2]
        c, d = curves[second].coordinates[j : j + 2]
        for serial, index, place in _contacts((first, i, a, b), (second, j, c, d)):
            start, stop = curves[serial].coordinates[index : index + 2]
            cuts.setdefault(serial, set()).add(_Cut(index, place, _dot(start, stop, place)))
            places.add(place)
    for serial, curve in curves.items():
        points = curve.coordinates
        for i in range(1, len(points) - 1):
            ne = points[i]
            if points[i - 1] != ne and (ne in ends or ne in places or users[ne] > 1):
                cuts.setdefault(serial, set()).add(_Cut(i, ne))
    return cuts


_Segment = tuple[int, int, NE, NE]
"""Serienummeret til kurven, nummeret på linjestykket, og endene."""


def _contacts(first: _Segment, second: _Segment) -> Iterator[tuple[int, int, NE]]:
    """Kurven, linjestykket og stedet for hvert nytt punkt som trengs der linjestykkene møtes."""
    serial, i, a, b = first
    other, j, c, d = second
    shared = {a, b} & {c, d}
    if shared and not (_side(a, b, c) == 0 and _side(a, b, d) == 0):
        return
    found = False
    for p in {c, d} - shared:
        if _on_segment(p, a, b) or _near_segment(p, a, b):
            found = True
            yield serial, i, p
    for p in {a, b} - shared:
        if _on_segment(p, c, d) or _near_segment(p, c, d):
            found = True
            yield other, j, p
    if not found and not shared and _touch(a, b, c, d):
        place = _crossing(a, b, c, d)
        if place not in (a, b):
            yield serial, i, place
        if place not in (c, d):
            yield other, j, place


def _close_segments(curves: Mapping[int, Group]) -> Iterator[tuple[int, int, int, int]]:
    """Par av linjestykker som har rektangler med høyst én enhet mellom seg."""
    boxes = [curve.box for curve in curves.values()]
    if not boxes:
        return  # En fil kan ha bare punkt.
    low = min(box[0][0] for box in boxes) - 1, min(box[0][1] for box in boxes) - 1
    high = max(box[1][0] for box in boxes) + 1, max(box[1][1] for box in boxes) + 1
    size = max(high[0] - low[0], high[1] - low[1]) // GRID + 1
    cells: dict[tuple[int, int], list[tuple]] = {}
    for serial, curve in curves.items():
        for i, (a, b) in enumerate(pairwise(curve.coordinates)):
            if a == b:
                continue
            south, north = (a[0], b[0]) if a[0] < b[0] else (b[0], a[0])
            west, east = (a[1], b[1]) if a[1] < b[1] else (b[1], a[1])
            item = south, north, west, east, serial, i
            for row in range((south - 1 - low[0]) // size, (north + 1 - low[0]) // size + 1):
                for column in range((west - 1 - low[1]) // size, (east + 1 - low[1]) // size + 1):
                    cells.setdefault((row, column), []).append(item)
    seen = set()
    for items in cells.values():
        for n, (south, north, west, east, serial, i) in enumerate(items):
            for other in items[:n]:
                if (
                    other[0] <= north + 1
                    and other[1] >= south - 1
                    and other[2] <= east + 1
                    and other[3] >= west - 1
                    and (serial != other[4] or abs(i - other[5]) > 1)
                ):
                    pair = other[4], other[5], serial, i
                    if pair not in seen:
                        seen.add(pair)
                        yield pair


# Finne områdene


def _unique(document: Document, pieces: Mapping[int, list[NE]]) -> tuple[dict[int, list[NE]], list[Place]]:
    """Kantene i begge retninger. Ligger to grenser oppå hverandre, brukes bare den første."""
    edges: dict[int, list[NE]] = {}
    places: list[Place] = []
    known: set[tuple[NE, ...]] = set()
    for serial, points in pieces.items():
        shape = min(tuple(points), tuple(reversed(points)))
        if len(points) < 2:
            continue
        if shape in known:
            places.append(Place("To grenser ligger oppå hverandre", points[len(points) // 2]))
            continue
        known.add(shape)
        edges[serial], edges[-serial] = points, points[::-1]
    return edges, places


def _loose_ends(edges: Mapping[int, list[NE]]) -> list[Place]:
    meeting: dict[NE, int] = {}
    for points in edges.values():
        meeting[points[0]] = meeting.get(points[0], 0) + 1
    return [Place("Grensen har en løs ende", ne) for ne, count in meeting.items() if count == 1]


def _is_edge(curve: Group) -> bool:
    """Om grensen er kanten av det som er kartlagt: LTEMA 9101 eller et kantutsnitt."""
    return "9101" in curve.values("LTEMA") or "KantUtsnitt" in curve.values("OBJTYPE")


def _unmapped(part: _Part, curves: Mapping[int, Group]) -> bool:
    """Om området bare er omgitt av slike grenser. Det hører ikke til kommunen, og skal ikke ha punkt.

    ``curves`` gir grensen hver kant i ``part`` er en del av.
    """
    return all(_is_edge(curves[abs(edge)]) for ring in part.rings for edge in ring)


def _areas(edges: Mapping[int, list[NE]]) -> list[_Part]:
    """Alle lukkede områder, med øyene sine. Det minste kommer først."""
    outers: list[tuple[int, list[int], _Ring]] = []
    holes: list[tuple[int, list[int], _Ring]] = []
    for cycle in _cycles(edges):
        ring = _joined(edges[edge] for edge in cycle)
        # En løs grense går fram og tilbake, og har ikke noe areal.
        if area := _double_area(ring):
            (outers if area > 0 else holes).append((abs(area), cycle, _Ring(ring)))
    outers.sort(key=lambda outer: outer[0])
    cells = _Cells([ring for _, _, ring in outers])
    inside: dict[int, list[tuple[int, list[int], _Ring]]] = {}
    for hole in holes:
        for number in cells.at(hole[2].points[0]):
            # Ytterkanten av hele kartet ligger ikke i noe område.
            if outers[number][0] > hole[0] and _lies_inside(hole[2], outers[number][2]):
                inside.setdefault(number, []).append(hole)
                break
    return [
        _Part(
            rings=(tuple(cycle), *(tuple(hole) for _, hole, _ in inside.get(number, ()))),
            area=area - sum(hole for hole, _, _ in inside.get(number, ())),
            outer=ring,
            holes=tuple(hole for _, _, hole in inside.get(number, ())),
        )
        for number, (area, cycle, ring) in enumerate(outers)
    ]


def _lies_inside(inner: _Ring, outer: _Ring) -> bool:
    for p in inner.points:
        if side := outer.locate(p):
            return side > 0
    # Alle punktene ligger på grensen, så da må linjene mellom dem avgjøre.
    for a, b in pairwise(inner.points):
        if side := outer.locate((Fraction(a[0] + b[0], 2), Fraction(a[1] + b[1], 2))):
            return side > 0
    return False


class _Cells:
    """Hvilke ringer som kan ligge rundt et sted, i samme rekkefølge som de ble gitt."""

    def __init__(self, rings: list[_Ring]):
        self._cells: dict[tuple[int, int], list[int]] = {}
        if not rings:
            return
        self._low = min(r._low[0] for r in rings), min(r._low[1] for r in rings)
        high = max(r._high[0] for r in rings), max(r._high[1] for r in rings)
        self._size = max(high[0] - self._low[0], high[1] - self._low[1]) // COARSE + 1
        for number, ring in enumerate(rings):
            (south, west), (north, east) = self._cell(ring._low), self._cell(ring._high)
            for row in range(south, north + 1):
                for column in range(west, east + 1):
                    self._cells.setdefault((row, column), []).append(number)

    def _cell(self, p: NE) -> tuple[int, int]:
        return (p[0] - self._low[0]) // self._size, (p[1] - self._low[1]) // self._size

    def at(self, p: NE) -> list[int]:
        return self._cells.get(self._cell(p), []) if self._cells else []


class _Finder:
    """Nummeret på området et punkt ligger i, eller None når det er på en grense eller utenfor."""

    def __init__(self, areas: list[_Part]):
        self._areas = areas
        self._cells = _Cells([area.outer for area in areas])

    def __call__(self, p: NE) -> int | None:
        return next((number for number in self._cells.at(p) if self._areas[number].contains(p)), None)


def _inside(part: _Part) -> NE:
    try:
        return _interior_point(part)
    except SosiError:
        return part.outer.points[0]


def _first(group: Group) -> NE:
    return group.coordinates[0] if group.coordinates else (0, 0)


def _size(document: Document, part: _Part) -> str:
    """Arealet i dekar, eller i kvadratmeter når det er en smal rest mellom to grenser."""
    square_metres = Decimal(part.area) / 2 * document.unit**2
    small = square_metres < 10
    value = square_metres if small else square_metres / 1000
    text = str(value.quantize(Decimal("0.01"), ROUND_HALF_UP)).replace(".", ",")
    return f"{text} {'m²' if small else 'daa'}"


def surface_around(document: Document, places: Iterable[tuple]) -> Group | None:
    """Den første flaten som har et av stedene inne i seg. En grense eller et punkt der hører ikke hjemme."""
    places = list(places)
    for group in document.groups:
        if group.name != "FLATE":
            continue
        try:
            boxes = [document.by_serial[abs(ref)].box for ref in group.rings[0]]
            low = min(box[0][0] for box in boxes), min(box[0][1] for box in boxes)
            high = max(box[1][0] for box in boxes), max(box[1][1] for box in boxes)
            near = [p for p in places if low[0] <= p[0] <= high[0] and low[1] <= p[1] <= high[1]]
            if not near:
                continue
            outer, *holes = (_Ring(ring_coordinates(document, refs)) for refs in group.rings)
        except (SosiError, KeyError, IndexError, ValueError):
            continue
        if any(outer.locate(p) > 0 and all(hole.locate(p) < 0 for hole in holes) for p in near):
            return group
    return None
