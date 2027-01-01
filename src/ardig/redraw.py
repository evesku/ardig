"""Tegne en del av grensen på nytt.

Den nye linjen tegnes over den gamle grensen. Delen mellom det første og det
siste stedet de møtes byttes ut, og det som stikker utenfor klippes bort. Er det
flere veier langs grensene mellom de to stedene, byttes den som ligger nærmest.

Kurvene beholder serienummer og egenskaper, og flatene viser til de samme
kurvene som før. Derfor følger alle sidene med. Går linjen forbi et knutepunkt,
flyttes knutepunktet til linjen: de andre grensene der kortes inn når linjen
krysser dem, og forlenges når den ikke når dem.

Begynner linjen i en løs ende av en grense uten flate, og møter den ikke grensen
igjen, forlenges grensen med linjen.
"""

from __future__ import annotations

import heapq
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from itertools import count, pairwise
from math import hypot

from .form import surface_around
from .loose import _through
from .sosi import COORDINATE_NAMES, Document, Group, SosiError, parse_group
from .split import (
    _around,
    _cross,
    _crosses_itself,
    _Cut,
    _dot,
    _double_area,
    _Editor,
    _interior_point,
    _meetings,
    _Part,
    _splice,
    _without_repeats,
    set_kp,
)
from .topology import (
    CURVES,
    NE,
    EditRejected,
    Problem,
    _extend_area,
    _Ring,
    check_change,
    ring_coordinates,
)


MAX_NODES = 200
"""Så mange knutepunkt letes det gjennom etter en vei langs grensene."""
MAX_WAYS = 6
"""Så mange veier sammenlignes med linjen."""


@dataclass(frozen=True)
class RedrawResult:
    document: Document
    curves: tuple[int, ...]
    """Kurvene som er tegnet om."""
    adjusted: tuple[int, ...]
    """Kurvene som er kortet inn eller forlenget for å møte linjen."""
    surfaces: tuple[int, ...]
    """Flatene som bruker minst én av kurvene."""
    points_left: tuple[int, ...]
    """.PUNKT som lå på den gamle delen, og som ikke er flyttet."""
    extended: bool = False
    """Om grensen er forlenget fra en løs ende, uten at noe av den er byttet ut."""


@dataclass(frozen=True, order=True)
class _Place:
    """Et sted på en kurve: punkt ``index``, eller et sted i linjestykket etter det."""

    index: int
    along: int
    ne: NE


@dataclass(frozen=True)
class _Piece:
    """En del av en kurve, i retningen linjen går."""

    curve: Group
    start: _Place
    end: _Place

    @property
    def points(self) -> list[NE]:
        low, high = sorted((self.start, self.end))
        points = [low.ne, *self.curve.coordinates[low.index + 1 : high.index + (high.along > 0)], high.ne]
        return _without_repeats(points if self.start <= self.end else points[::-1])


@dataclass(frozen=True)
class _Edit:
    """Bytt ut punktene mellom to steder på en kurve, og flytt endepunktene som er oppgitt."""

    low: _Place
    high: _Place
    between: list[NE] = field(default_factory=list)
    first: NE | None = None
    last: NE | None = None


def redraw_boundary(document: Document, line: Sequence[NE]) -> RedrawResult:
    """Bytt ut grensen under linjen med linjen.

    Gir EditRejected hvis linjen skaper en feil i en flate som ikke var der fra før.
    """
    line = _without_repeats(line)
    if len(line) < 2:
        raise SosiError("Linjen må ha minst to ulike punkt")
    if _crosses_itself(line):
        raise SosiError("Linjen krysser seg selv")
    if curve := _loose_end_at(document, line):
        return _extend(document, curve, line)
    line, starts, ends = _trim(document, line)
    path = _find_path(document, line, starts, ends)
    if not path or not path[0].points:
        raise SosiError("Linjen må krysse eller berøre grensen to steder")

    edits: dict[int, list[_Edit]] = {}
    # Stedene på linjen der kurvene langs den møtes, eller møter andre.
    joints: dict[NE, tuple[int, Fraction]] = {}
    old = [path[0].points[0]]
    adjusted: set[int] = set()
    latest: tuple[int, Fraction] | None = None
    moved: dict[NE, NE] = {}
    for number, piece in enumerate(path):
        points = piece.points
        old += points[1:]
        last = number == len(path) - 1
        for node in points[1:-1] if last else points[1:]:
            along = [piece.curve] if node != points[-1] else [piece.curve, path[number + 1].curve]
            branches = _branches(document, node, along)
            if not branches and node != points[-1]:
                continue
            at, place = _joint(line, node, branches, latest)
            # Et knutepunkt kan flyttes helt til enden av linjen, men ingen kurve kan bli borte.
            inside = node != points[-1]
            at_start = place == line[0] and not inside and (number or piece.start in _ends(piece.curve))
            at_end = place == line[-1] and not inside and (
                number != len(path) - 2 or path[-1].end in _ends(path[-1].curve)
            )
            if (latest is not None and at <= latest) or at_start or at_end:
                raise SosiError("Linjen må møte grensene i samme rekkefølge som den gamle grensen")
            latest = at
            joints[place], moved[node] = at, place
            for branch in branches:
                if edit := _reach(branch, node, line, place):
                    edits.setdefault(branch.serial, []).append(edit)
                    adjusted.add(branch.serial)

    full = _with_joints(line, joints)
    for number, piece in enumerate(path):
        start = line[0] if number == 0 else moved[piece.start.ne]
        end = line[-1] if number == len(path) - 1 else moved[piece.end.ne]
        new = full[full.index(start) : full.index(end) + 1]
        low, high = piece.start, piece.end
        if len(new) < 2 and start != end:
            raise SosiError("Linjen må møte grensene i samme rekkefølge som den gamle grensen")
        if start == end:
            where, towards_end = (low, low < high) if number == 0 else (high, high < low)
            edit = _cut_back(piece.curve, where, towards_end)
        elif low < high:
            edit = _Edit(low, high, new[1:-1], new[0], new[-1])
        else:
            edit = _Edit(high, low, new[-2:0:-1], new[-1], new[0])
        edits.setdefault(piece.curve.serial, []).append(edit)

    texts, gone, swept = {}, set(old[1:-1]), {*old, *full}
    for serial, changes in edits.items():
        curve = document.by_serial[serial]
        index = next(i for i in document.groups_at(curve.coordinates[0]) if document.groups[i] is curve)
        texts[index], replaced = _apply(curve, changes)
        gone |= replaced
        for edit in changes:
            swept.update(curve.coordinates[max(edit.low.index - 1, 0) : edit.high.index + 2])
    left = _things_on(document, gone - set(full), edits.keys())
    result = _keep_points_inside(document, document.rewrite(texts), edits)
    surfaces = check_change(document, result, edits, set(full), swept)
    _check_directions(document, result, surfaces)

    result = _covering(result, full)
    serials = (document.groups[index].serial for index in surfaces)
    drawn = tuple(dict.fromkeys(piece.curve.serial for piece in path))
    return RedrawResult(
        result,
        drawn,
        tuple(sorted(adjusted.difference(drawn))),
        tuple(sorted(s for s in serials if s is not None)),
        left,
    )


# Forlenge fra en løs ende


def _loose_end_at(document: Document, line: list[NE]) -> Group | None:
    """Grensen linjen forlenger: den slutter løst der linjen begynner, og linjen møter den ikke igjen."""
    start = line[0]
    there = [document.groups[i] for i in document.groups_at(start)]
    curves = [group for group in there if group.name in CURVES]
    if len(curves) != 1:
        return None
    curve = curves[0]
    points = curve.coordinates
    if (
        curve.serial is None
        or curve.serial in document.surfaces_by_curve
        or points[0] == points[-1]
        or points.count(start) != 1
        or start not in (points[0], points[-1])
        or any(where[2] != start for _, where in _meetings(line, points))
    ):
        return None
    # Går en annen grense gjennom enden, uten punkt der, er enden ikke løs.
    for other in _near(document, line):
        if other is not curve and any(at == (0, 0) for at, _ in _meetings(line, other.coordinates)):
            return None
    return curve


def _near(document: Document, line: list[NE]) -> list[Group]:
    """Grensene med en ramme som når inntil rammen rundt linjen."""
    norths, easts = zip(*line)
    south, north, west, east = min(norths) - 1, max(norths) + 1, min(easts) - 1, max(easts) + 1
    found = []
    for curve in document.by_serial.values():
        if curve.name not in CURVES or not curve.points:
            continue
        (low_n, low_e), (high_n, high_e) = curve.box
        if low_n <= north and high_n >= south and low_e <= east and high_e >= west:
            found.append(curve)
    return found


def _extend(document: Document, curve: Group, line: list[NE]) -> RedrawResult:
    """Legg linjen til grensen. Den slutter på den første grensen den møter."""
    start, serial = line[0], curve.serial
    others = [other for other in _near(document, line) if other is not curve]
    line = _through(line, [point for other in others for point in other.coordinates])
    met = [
        (at, other, where)
        for other in others
        for at, where in _meetings(line, other.coordinates)
        if where[2] != start
    ]
    target = None
    if met:
        at, _, (_, _, target) = min(met, key=lambda item: item[0])
        line = _without_repeats([*(p for i, p in enumerate(line) if (i, 0) < at), target])
    if any(point in curve.coordinates for point in line[1:]):
        raise SosiError(f"Linjen går tilbake på {curve}")
    middles = [(Fraction(a[0] + b[0], 2), Fraction(a[1] + b[1], 2)) for a, b in pairwise(line)]
    if surface := surface_around(document, middles):
        raise SosiError(f"Linjen går inn i flate {surface.serial}. Den må deles med «Del flate»")

    points = curve.coordinates
    first, last = _ends(curve)
    at_end = last.ne == start
    if at_end:
        stay = _Place(len(points) - 2, 0, points[-2])
        edit = _Edit(stay, last, [start, *line[1:-1]], last=line[-1])
    else:
        stay = _Place(1, 0, points[1])
        edit = _Edit(first, stay, [*line[-2:0:-1], start], first=line[-1])
    index = next(i for i in document.groups_at(start) if document.groups[i] is curve)
    result = document.rewrite({index: _apply(curve, [edit])[0]})

    if target:
        # Der linjen ender på en annen grense, blir det knutepunkt.
        editor, ends = _Editor(result), []
        for other in others:
            cuts = set()
            for _, (number, along, place) in _meetings(line, other.coordinates):
                if place != target:
                    continue
                if along or 0 < number < len(other.coordinates) - 1:
                    cuts.add(_Cut(number, place, along))
                else:
                    ends.append((other.serial, number))
            if cuts:
                editor.cut(other.serial, sorted(cuts, key=lambda c: (c.index, c.along)))
        result = editor.finish()
        ends.append((serial, len(result.by_serial[serial].points) - 1 if at_end else 0))
        for other, number in ends:
            result = set_kp(result, result.by_serial[other], number, 1)
    return RedrawResult(_covering(result, line), (serial,), (), (), (), extended=True)


# Finne delen som skal byttes ut


def _trim(document: Document, line: list[NE]) -> tuple[list[NE], dict[int, _Place], dict[int, _Place]]:
    """Linjen fra det første til det siste stedet den møter en grense, og kurvene på de to stedene."""
    found = [
        (at, curve, _Place(*where))
        for curve in _near(document, line)
        for at, where in _meetings(line, curve.coordinates)
    ]
    if found:
        (first, _, start), (last, _, end) = min(found, key=lambda f: f[0]), max(found, key=lambda f: f[0])
    if not found or start.ne == end.ne:
        raise SosiError("Linjen må krysse eller berøre grensen to steder")
    starts, ends = (
        {curve.serial: _open_start(curve, where) for _, curve, where in found if where.ne == place.ne}
        for place in (start, end)
    )
    inside = [p for i, p in enumerate(line) if first < (i, 0) < last]
    return _without_repeats([start.ne, *inside, end.ne]), starts, ends


def _open_start(curve: Group, place: _Place) -> _Place:
    """Slutten på en lukket kurve er det samme stedet som starten."""
    return _Place(0, 0, place.ne) if place.ne == curve.coordinates[0] else place


def _ends(curve: Group) -> tuple[_Place, _Place]:
    points = curve.coordinates
    return _Place(0, 0, points[0]), _Place(len(points) - 1, 0, points[-1])


def _find_path(
    document: Document, line: list[NE], starts: dict[int, _Place], ends: dict[int, _Place]
) -> list[_Piece]:
    """Veien langs grensene som ligger nærmest linjen.

    Ligger begge endene på samme kurve, er det alltid den kurven som tegnes om.
    """
    curves = document.by_serial
    start_node, end_node = (
        any(place in _ends(curves[serial]) for serial, place in places.items()) for places in (starts, ends)
    )

    def apart(pieces: list[_Piece]) -> float:
        points = _without_repeats([p for piece in pieces for p in piece.points])
        return _distance(points, line) + _distance(line, points)

    ways = []
    for serial in starts.keys() & ends.keys():
        curve, start, end = curves[serial], starts[serial], ends[serial]
        ways.append([_Piece(curve, start, end)])
        first, last = _ends(curve)
        if first.ne == last.ne:
            around = [(start, last), (first, end)] if start > end else [(start, first), (last, end)]
            ways.append([_Piece(curve, a, b) for a, b in around if a.ne != b.ne])
    if ways and not (start_node and end_node):
        return min(ways, key=apart)

    # Dijkstra fra knutepunkt til knutepunkt. Den regner bare avstanden fra grensene til
    # linjen, og ikke fra linjen til grensene. Derfor sammenlignes noen av de beste til slutt.
    order = count()
    start_ne, end_ne = line[0], line[-1]
    queue: list[tuple[float, int, NE, list[_Piece]]] = []

    def push(so_far: float, pieces: list[_Piece], piece: _Piece) -> None:
        total = so_far + _distance(piece.points, line)
        heapq.heappush(queue, (total, next(order), piece.end.ne, [*pieces, piece]))

    if start_node:
        queue.append((0.0, next(order), start_ne, []))
    else:
        for serial, place in starts.items():
            for end in _ends(curves[serial]):
                push(0.0, [], _Piece(curves[serial], place, end))
    done: set[NE] = set()
    limit: float | None = None
    while queue and len(done) < MAX_NODES:
        so_far, _, node, pieces = heapq.heappop(queue)
        if limit is not None and so_far > limit:
            break
        if node == end_ne:
            limit = limit or 5 * so_far
            ways.append(pieces)
            if len(ways) == MAX_WAYS:
                break
            continue
        if node in done:
            continue
        done.add(node)
        for index in document.groups_at(node):
            curve = document.groups[index]
            if curve.name not in CURVES or curve.serial is None:
                continue
            for here, there in (_ends(curve), _ends(curve)[::-1]):
                if here.ne != node or there.ne == node:
                    continue
                if curve.serial in ends and not end_node:
                    push(so_far, pieces, _Piece(curve, here, ends[curve.serial]))
                elif start_node or curve.serial not in starts:
                    push(so_far, pieces, _Piece(curve, here, there))
    if not ways:
        raise SosiError("Linjen må starte og slutte på grenser som henger sammen")
    return min(ways, key=apart)


def _distance(points: list[NE], line: list[NE]) -> float:
    """Omtrent hvor stort areal som ligger mellom en del av grensen og linjen."""

    def to_line(n: float, e: float) -> float:
        best = float("inf")
        for (a_n, a_e), (b_n, b_e) in pairwise(line):
            d_n, d_e = b_n - a_n, b_e - a_e
            t = min(max(((n - a_n) * d_n + (e - a_e) * d_e) / (d_n * d_n + d_e * d_e), 0), 1)
            best = min(best, hypot(a_n + t * d_n - n, a_e + t * d_e - e))
        return best

    distances = [to_line(*p) for p in points]
    total = 0.0
    for a, b, near, far in zip(points, points[1:], distances, distances[1:]):
        middle = to_line((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        total += hypot(b[0] - a[0], b[1] - a[1]) * (near + 2 * middle + far) / 4
    return total


# Flytte knutepunkt til linjen


def _branches(document: Document, node: NE, along: list[Group]) -> list[Group]:
    """Grensene som ender i knutepunktet, utenom dem som tegnes om."""
    branches = []
    for index in document.groups_at(node):
        group = document.groups[index]
        if group.name == "PUNKT" or any(group is curve for curve in along):
            continue
        points = group.coordinates
        if group.name not in CURVES or group.serial is None or (points[0] == node) == (points[-1] == node):
            raise SosiError(f"{group} møter grensen på delen som tegnes om")
        branches.append(group)
    return branches


def _joint(
    line: list[NE], node: NE, branches: list[Group], latest: tuple[int, Fraction] | None
) -> tuple[tuple[int, Fraction], NE]:
    """Stedet på linjen som knutepunktet flyttes til."""
    crossings = {}
    for branch in branches:
        if found := _crossing_furthest_out(branch, node, line):
            at, where = found
            crossings[where.ne] = at
    if len(crossings) > 1:
        raise SosiError("Linjen krysser flere grenser som møtes i samme punkt")
    for place, at in crossings.items():
        return at, place
    if len(branches) == 1:
        points = branches[0].coordinates
        before = points[-2] if points[-1] == node else points[1]
        if place := _straight_on(line, before, node):
            return place
    if branches:
        return _nearest(line, node)
    # Ingen andre grenser møtes her, så stedet er fritt. Et punkt linjen har fra før er best.
    after = latest or (0, Fraction(0))
    if free := [i for i in range(1, len(line) - 1) if (i, 0) > after and line[i] != line[after[0]]]:
        index = min(free, key=lambda i: hypot(line[i][0] - node[0], line[i][1] - node[1]))
        return (index, Fraction(0)), line[index]
    i, t = after
    if t == 1:
        i, t = i + 1, Fraction(0)
    if i > len(line) - 2:
        return after, line[-1]
    t = (t + 1) / 2
    return (i, t), _between(line[i], line[i + 1], t)


def _crossing_furthest_out(
    branch: Group, node: NE, line: list[NE]
) -> tuple[tuple[int, Fraction], _Place] | None:
    found = [
        (at, _Place(*where))
        for at, where in _meetings(line, branch.coordinates)
        if where[2] not in (line[0], line[-1])
    ]
    pick = min if branch.coordinates[-1] == node else max
    return pick(found, key=lambda item: item[1], default=None)


def _nearest(line: list[NE], node: NE) -> tuple[tuple[int, Fraction], NE]:
    places = []
    for i, (a, b) in enumerate(pairwise(line)):
        t = min(max(Fraction(_dot(a, b, node), _dot(a, b, b)), Fraction(0)), Fraction(1))
        place = _between(a, b, t)
        places.append(((place[0] - node[0]) ** 2 + (place[1] - node[1]) ** 2, (i, t), place))
    _, at, place = min(places)
    return at, place


def _straight_on(line: list[NE], before: NE, node: NE) -> tuple[tuple[int, Fraction], NE] | None:
    """Der linjen møter forlengelsen av en grense, hvis det ikke er en stor omvei."""
    _, nearest = _nearest(line, node)
    limit = 2 * hypot(nearest[0] - node[0], nearest[1] - node[1])
    places = []
    for i, (a, b) in enumerate(pairwise(line)):
        first, second = _cross(before, node, a), _cross(before, node, b)
        if (first > 0) == (second > 0):
            continue
        t = Fraction(first, first - second)
        place = _between(a, b, t)
        distance = hypot(place[0] - node[0], place[1] - node[1])
        if _dot(node, before, place) < 0 and distance <= limit:
            places.append((distance, (i, t), place))
    return min(places)[1:] if places else None


def _between(a: NE, b: NE, t: Fraction) -> NE:
    return round(a[0] + t * (b[0] - a[0])), round(a[1] + t * (b[1] - a[1]))


def _reach(branch: Group, node: NE, line: list[NE], place: NE) -> _Edit | None:
    """Kort inn eller forleng en grense, så den ender på linjen."""
    if place == node:
        return None
    at_end = branch.coordinates[-1] == node
    if crossing := _crossing_furthest_out(branch, node, line):
        return _cut_back(branch, crossing[1], at_end)
    first, last = _ends(branch)
    kept = last.index - 1 if at_end else 1
    before = branch.coordinates[kept]
    # Står stedet på forlengelsen av grensen, trengs ikke knutepunktet lenger.
    straight = _cross(before, node, place) ** 2 <= _dot(before, node, node)
    between = [] if straight and _dot(node, before, place) < 0 else [node]
    stay = _Place(kept, 0, before)
    return _Edit(stay, last, between, last=place) if at_end else _Edit(first, stay, between, first=place)


def _cut_back(curve: Group, where: _Place, at_end: bool) -> _Edit:
    """Ta bort alt fra stedet og ut til enden av kurven."""
    kept = where.index - (where.along == 0) if at_end else where.index + 1
    if not 0 <= kept < len(curve.coordinates):
        raise SosiError(f"Linjen går forbi hele {curve}")
    first, last = _ends(curve)
    stay = _Place(kept, 0, curve.coordinates[kept])
    return _Edit(stay, last, last=where.ne) if at_end else _Edit(first, stay, first=where.ne)


def _with_joints(line: list[NE], joints: dict[NE, tuple[int, Fraction]]) -> list[NE]:
    result = []
    for i, p in enumerate(line):
        result += [p, *(place for place, at in sorted(joints.items(), key=lambda j: j[1]) if at[0] == i)]
    return _without_repeats(result)


def _things_on(document: Document, places: set[NE], changed: Iterable[int]) -> tuple[int, ...]:
    """Punktobjektene på stedene. Gir SosiError når en annen kurve har et punkt der."""
    left: set[int] = set()
    for place in places:
        for number in document.groups_at(place):
            other = document.groups[number]
            if other.name == "PUNKT":
                left |= {other.serial} - {None}
            elif other.serial not in changed:
                raise SosiError(f"{other} møter grensen på delen som tegnes om")
    return tuple(sorted(left))


def _check_directions(before: Document, after: Document, surfaces: Iterable[int]) -> None:
    """En ring som snur, betyr at linjen har gått forbi hele flaten.

    Flaten er da hel, men ligger oppå en annen.
    """
    turned = []
    for index in surfaces:
        for refs in before.groups[index].rings:
            try:
                old, new = (_double_area(ring_coordinates(document, refs)) for document in (before, after))
            except SosiError:
                continue  # flaten var ødelagt fra før
            if old and (old > 0) != (new > 0):
                turned.append(Problem("SNUDD", str(before.groups[index]), "linjen går forbi hele flaten"))
                break
    if turned:
        raise EditRejected(turned)


# Skrive SOSI-tekst


def _covering(document: Document, line: list[NE]) -> Document:
    """Utvid OMRÅDE i filhodet så det dekker linjen."""
    norths, easts = zip(*line)
    extension = [
        change
        for corner in ((min(norths), min(easts)), (max(norths), max(easts)))
        for change in _extend_area(document, corner)
    ]
    if not extension:
        return document
    known, result = document.known_problems, document.replace({0: extension})
    result.known_problems = known
    return result


def _apply(curve: Group, edits: list[_Edit]) -> tuple[str, set[NE]]:
    """Teksten til kurven etter endringene, og punktene som ble borte."""
    names = {token.name for token in curve.tokens if token.kind == "name"}
    if names & COORDINATE_NAMES.keys() != {"NØ"}:
        raise SosiError(f"{curve} har høyder, og kan ikke tegnes om ennå")
    edits = sorted(edits, key=lambda edit: edit.low, reverse=True)
    if any(first.low < second.high for first, second in pairwise(edits)):
        raise SosiError(f"Linjen møter {curve} på en måte som ikke støttes")
    gone: set[NE] = set()
    # Bakfra, så numrene på punktene foran gjelder hele tiden.
    for edit in edits:
        text, replaced = _replace_between(curve, edit.low, edit.high, [edit.low.ne, *edit.between, edit.high.ne])
        gone.update(replaced)
        curve = parse_group(text)
        for index, to in ((-1, edit.last), (0, edit.first)):
            point = curve.points[index]
            # Bare endepunktene til kurven kan flyttes. Andre steder ligger på linjen fra før.
            if to and to != point.ne and (edit.low, edit.high)[index].ne == point.ne:
                gone.add(point.ne)
                changes = [(t.start, t.end, str(v)) for t, v in zip((point.n_token, point.e_token), to)]
                curve = parse_group(_splice(curve.text, changes))
    return curve.text, gone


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


def _keep_points_inside(before: Document, after: Document, curves: Iterable[int]) -> Document:
    """Flytt representasjonspunkt som havnet utenfor flaten sin."""
    changes = {}
    for number in {s for curve in curves for s in before.surfaces_by_curve.get(curve, ())}:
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


Segments = set[tuple[NE, NE]]


def changed_segments(before: Document, after: Document) -> tuple[Segments, Segments]:
    """Linjestykkene i kurvene som er ulike i de to dokumentene."""
    changed = [
        (old, new)
        for old, new in zip(before.groups, after.groups)
        if old is not new and new.name in CURVES
    ]
    return _segments(old for old, _ in changed), _segments(new for _, new in changed)


def _segments(curves: Iterable) -> Segments:
    return {(min(pair), max(pair)) for curve in curves for pair in pairwise(curve.coordinates)}
