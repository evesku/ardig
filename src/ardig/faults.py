"""Finne feil i topologien: det som hindrer at flatene kan dannes, eller som er galt i dem.

Kontrollen deler grensene der de møtes, uten å endre dokumentet, og følger
kantene rundt hvert område. Hver feil har et sted, og de rettingene som er
mulige. En retting er en liste med steg fra ``ardig.repair``, så den kan vises
før den utføres.

Feiltypene svarer til kontrollene i FYSAK, både i Kp- og Flate-menyen.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from math import acos, degrees, dist

from .form import _areas, _cuts, _Finder, _inside, _size, _unmapped
from .repair import DELETE, DOUBLE, END, INSIDE, LEGAL, LOOSEN, NODE, PIECE, REPEATS, SNAP, Step, apply_steps, workable
from .sosi import Document, Group, SosiError, unquote
from .split import _Cut, _cycles, _double_area, _Editor, _interior_point, _joined, _Part, _properties, _without_repeats
from .topology import CURVES, LEGAL_END, NE, _Ring, _touch, check_surface, is_area_point, ring_coordinates

TOLERANCE = Decimal(1)
"""Hvor langt fra en annen grense en løs ende kan ligge for å bli knyttet til den, i meter."""
NEARBY = Decimal("0.10")
"""To punkt på en grense som er nærmere hverandre enn dette, meldes. I meter."""
SPIKE_ANGLE = 10
"""En grense som snur skarpere enn dette i et punkt, går ut i en spiss. I grader."""
SMALL = 10
"""Et område uten punkt som er mindre enn dette, er en rest mellom to grenser. I kvadratmeter."""
CHOICES = 5
"""Så mange rettinger en feil kan ha å velge mellom."""


@dataclass(frozen=True)
class Kind:
    name: str
    """Overskriften i listen."""
    help: str


CROSSING = Kind("Grenser krysser hverandre", "To grenser krysser uten et knutepunkt der de møtes")
MISSING_NODE = Kind("Mangler knutepunkt", "En grense treffer en annen midt på, uten at den er delt der")
GAP = Kind("Glippe", "Enden på en grense når nesten bort til en annen")
OVERSHOOT = Kind("Stikker forbi", "Enden på en grense går litt forbi den den møter")
LOOSE = Kind("Løs ende", "Grensen slutter uten å møte en annen")
SPIKE = Kind("Spiss", "Grensen går ut i en spiss og tilbake")
CLOSE = Kind("Tette punkt", "To punkt på en grense ligger svært nær hverandre")
OVERLAP = Kind("Dobbel grense", "To grenser ligger oppå hverandre")
REPEATED = Kind("Gjentatte punkt", "Det samme punktet står flere ganger etter hverandre")
EMPTY = Kind("Grense uten lengde", "Alle punktene på grensen ligger på samme sted")
SLIVER = Kind("Smal rest", "Et lite eller smalt område mellom to grenser, uten punkt")
SAME_SIDE = Kind("Skiller ingenting", "Grensen har det samme området på begge sider")
NO_POINT = Kind("Område uten punkt", "Et lukket område uten punkt med arealtype")
MANY_POINTS = Kind("Flere punkt i området", "Et lukket område kan bare ha ett punkt")
LOST_POINT = Kind("Punkt utenfor område", "Punktet ligger ikke i et område der det kan bli til en flate")
SHARED = Kind("Flater overlapper", "To flater bruker den samme siden av en grense")
SURFACE = Kind("Feil i flate", "Avgrensningen eller representasjonspunktet til flaten er feil")

KINDS = (
    OVERSHOOT, GAP, CROSSING, MISSING_NODE, LOOSE, SPIKE, CLOSE, OVERLAP, REPEATED, EMPTY,
    SLIVER, SAME_SIDE, SURFACE, SHARED, MANY_POINTS, LOST_POINT, NO_POINT,
)  # fmt: skip
"""Rekkefølgen feilene bør rettes i. Grensene kommer før områdene, for de avgjør hvilke områder det blir."""


@dataclass(frozen=True)
class Fix:
    label: str
    steps: tuple[Step, ...]
    safe: bool = False
    """Om rettingen er gitt av feilen, så alle av samme slag kan rettes samlet."""


@dataclass(frozen=True)
class Fault:
    kind: Kind
    ne: NE
    message: str
    fixes: tuple[Fix, ...] = ()
    lines: tuple[tuple[NE, ...], ...] = ()
    """Grensene feilen gjelder."""

    @property
    def safe(self) -> Fix | None:
        """Rettingen som kan utføres sammen med de andre av samme slag."""
        return self.fixes[0] if self.fixes and self.fixes[0].safe else None


def find_faults(
    document: Document, tolerance: Decimal | float = TOLERANCE, nearby: Decimal | float = NEARBY
) -> list[Fault]:
    """Alle feilene, i den rekkefølgen de bør rettes, og fra nord mot sør."""
    faults = _Search(document, Decimal(str(tolerance)), Decimal(str(nearby))).run()
    order = {kind: number for number, kind in enumerate(KINDS)}
    return sorted(faults, key=lambda fault: (order[fault.kind], -fault.ne[0], fault.ne[1]))


ROUNDS = 10
"""Så mange ganger ``fix_all`` leter opp feilene på nytt."""


def fix_all(
    document: Document, tolerance: Decimal | float = TOLERANCE, nearby: Decimal | float = NEARBY
) -> tuple[list[Step], int]:
    """Stegene som retter alle feilene der rettingen er gitt, og hvor mange rettinger det er.

    En retting kan gjøre at en ny feil kan rettes, så feilene letes opp på nytt til ingen flere kan
    rettes. Feil der brukeren må velge, står igjen.
    """
    steps: list[Step] = []
    count = 0
    for _ in range(ROUNDS):
        fixes = [fault.safe.steps for fault in find_faults(document, tolerance, nearby) if fault.safe]
        found = workable(document, fixes)
        if not found:
            break
        round_steps = [step for fix in found for step in fix]
        document = apply_steps(document, round_steps)
        steps += round_steps
        count += len(found)
    return steps, count


class _Search:
    def __init__(self, document: Document, tolerance: Decimal, nearby: Decimal):
        self._document = document
        self._nearby = float(nearby / document.unit)
        self._reach = float(tolerance / document.unit)
        self._used = document.surfaces_by_curve
        self._faults: list[Fault] = []

    def run(self) -> list[Fault]:
        curves = self._read_curves()
        self._shapes(curves)
        self._cut(curves)
        self._edges_of_pieces()
        self._ends()
        self._find_areas()
        self._surfaces()
        self._points()
        return self._faults

    def _add(self, kind: Kind, ne: NE, message: str, fixes: Iterable[Fix] = (), lines: Iterable[Sequence[NE]] = ()):
        self._faults.append(Fault(kind, ne, message, tuple(fixes), tuple(tuple(line) for line in lines)))

    # Grensene

    def _read_curves(self) -> dict[int, Group]:
        curves = {}
        self._legal: set[NE] = set()
        """Endene som er merket som lovlige løse ender."""
        for group in self._document.groups:
            if group.name not in CURVES or group.serial is None or not group.coordinates:
                continue
            points = group.coordinates
            if len(set(points)) < 2:
                fixes = [Fix("Slett grensen", (Step(DELETE, (group.serial,)),), True)]
                self._add(
                    EMPTY, points[0], f"Grense {group.serial} har ingen lengde", () if group.serial in self._used else fixes
                )
                continue
            curves[group.serial] = group
            self._legal |= {p.ne for p in (group.points[0], group.points[-1]) if p.kp == LEGAL_END}
            if repeated := [a for a, b in zip(points, points[1:]) if a == b]:
                self._add(
                    REPEATED,
                    repeated[0],
                    f"Grense {group.serial} har {len(repeated)} punkt for mye",
                    [Fix("Fjern gjentakelsene", (Step(REPEATS, (group.serial,)),), True)],
                )
        return curves

    def _shapes(self, curves: Mapping[int, Group]) -> None:
        """Punkt som ligger tett, og spisser."""
        uses: dict[NE, int] = {}
        ends: set[NE] = set()
        for curve in curves.values():
            ends |= {curve.coordinates[0], curve.coordinates[-1]}
            for ne in _without_repeats(curve.coordinates):
                uses[ne] = uses.get(ne, 0) + 1
        nodes = ends | {ne for ne, count in uses.items() if count > 1}
        seen: set[frozenset[NE]] = set()
        for serial, curve in curves.items():
            points = _without_repeats(curve.coordinates)
            for a, b in zip(points, points[1:]):
                pair = frozenset((a, b))
                # En løs ende hører til glippene og endene som stikker forbi.
                if pair in seen or dist(a, b) > self._nearby or any(p in ends and uses[p] == 1 for p in pair):
                    continue
                seen.add(pair)
                keep, drop = (b, a) if (b in nodes, uses[b]) > (a in nodes, uses[a]) else (a, b)
                both = keep in nodes and drop in nodes
                if both:
                    fixes = [
                        Fix(f"Samle i punktet mot {way}", (Step(SNAP, (*to, *other)), Step(NODE, to)))
                        for way, to, other in ((_heading(a, b), a, b), (_heading(b, a), b, a))
                    ]
                else:
                    fixes = [Fix("Fjern det ene punktet", (Step(SNAP, (*keep, *drop)),), True)]
                what = "To knutepunkt" if both else "To punkt"
                message = f"{what} på grense {serial} ligger {self._metres(dist(a, b))} fra hverandre"
                self._add(CLOSE, keep, message, fixes, [points])
            for a, p, b in zip(points, points[1:], points[2:]):
                if p in nodes or min(dist(a, p), dist(p, b)) <= self._nearby or _angle(a, p, b) >= SPIKE_ANGLE:
                    continue
                fix = Fix("Fjern spissen", (Step(SNAP, (*a, *p)),), True)
                self._add(SPIKE, p, f"Grense {serial} går ut i en spiss", [fix], [(a, p, b)])

    def _cut(self, curves: Mapping[int, Group]) -> None:
        """Del grensene der de møtes, og meld stedene som mangler et knutepunkt."""
        editor, cuts = _Editor(self._document), _junctions(curves, _cuts(curves))
        places: dict[NE, set[int]] = {}
        for serial, found in cuts.items():
            editor.cut(serial, sorted(found, key=lambda cut: (cut.index, cut.along)))
            for cut in found:
                places.setdefault(cut.place, set()).add(serial)
        known = {ne for curve in curves.values() for ne in curve.coordinates} if places else set()
        for place, serials in places.items():
            fixes = [Fix("Lag knutepunkt", (Step(NODE, place),), True)]
            names = " og ".join(map(str, sorted(serials)))
            if place in known:
                self._add(MISSING_NODE, place, f"Grense {names} er ikke delt her", fixes)
            else:
                self._add(CROSSING, place, f"Grense {names} krysser her", fixes)
        self._pieces: dict[int, list[NE]] = {}
        self._origin: dict[int, int] = {}
        for serial in curves:
            for piece in editor.refs((serial,)):
                self._pieces[piece] = _without_repeats(editor.coordinates(piece))
                self._origin[piece] = serial
        self._parts = {serial: editor.refs((serial,)) for serial in curves}

    def _edges_of_pieces(self) -> None:
        self._edges: dict[int, list[NE]] = {}
        self._alias: dict[int, int] = {}
        """Fra en grense som ligger oppå en annen, til den andre."""
        known: dict[tuple[NE, ...], int] = {}
        for piece, points in self._pieces.items():
            if len(points) < 2:
                continue
            shape = min(tuple(points), tuple(reversed(points)))
            if shape in known:
                first = known[shape]
                self._alias[piece] = first if points == self._pieces[first] else -first
                self._overlap(first, piece)
                continue
            known[shape] = piece
            self._edges[piece], self._edges[-piece] = points, points[::-1]

    def _overlap(self, first: int, second: int) -> None:
        points = self._pieces[first]
        serials = self._origin[first], self._origin[second]
        ends = (*points[0], *points[-1])
        groups = [self._document.by_serial[serial] for serial in serials]
        message = f"Grense {serials[0]} og {serials[1]} ligger oppå hverandre ({self._length(points)})"
        if serials[0] == serials[1]:
            message = f"Grense {serials[0]} går fram og tilbake ({self._length(points)})"
        if _properties(groups[0]) == _properties(groups[1]):
            fixes = [Fix("Behold bare den ene", (Step(DOUBLE, (*ends, serials[0])),), True)]
        else:
            fixes = [
                Fix(f"Behold {serial}{_differences(group, other)}", (Step(DOUBLE, (*ends, serial)),))
                for serial, group, other in zip(serials, groups, reversed(groups))
            ]
        self._add(OVERLAP, points[len(points) // 2], message, fixes, [points])

    # Løse ender

    def _ends(self) -> None:
        self._meeting: dict[NE, int] = {}
        for points in self._edges.values():
            self._meeting[points[0]] = self._meeting.get(points[0], 0) + 1
        ends = [
            edge
            for edge, points in self._edges.items()
            if self._meeting[points[0]] == 1 and points[0] not in self._legal
        ]
        if not ends:
            return
        boxes = _Boxes(self._pieces, self._edges, self._reach)
        moved: dict[NE, NE] = {}
        done: set[NE] = set()
        cut: set[NE] = set()
        loose = []
        free = [self._edges[edge][0] for edge in ends]
        for edge in ends:
            points = self._edges[edge]
            end, other = points[0], points[-1]
            piece, serial = abs(edge), self._origin[abs(edge)]
            if end in done:
                continue
            # En kort grense kan også mangle fortsettelsen sin, og da skal den ikke kuttes.
            short = _length(points) <= self._reach and self._meeting[other] > 2
            facing = [p for p in free if short and p not in (end, other) and dist(p, end) <= self._reach]
            if short and not facing:
                removal = self._removal(piece, "Kutt enden", safe=True)
                fixes = [Fix(fix.label, (*fix.steps, Step(NODE, other)), fix.safe) for fix in removal]
                if fixes:
                    cut.add(other)
                message = f"Grense {serial} stikker {self._length(points)} forbi"
                self._add(OVERSHOOT, end, message, fixes, [points])
                continue
            target = min(facing, key=lambda p: dist(p, end)) if facing else self._target(edge, boxes)
            target = moved.get(target, target)
            if target is None or target == end:
                loose.append(edge)
                continue
            moved[end] = target
            if self._meeting.get(target) == 1:
                done.add(target)  # Den andre enden er også løs, så de to er samme feil.
            last = int(self._document.by_serial[serial].coordinates[0] != end)
            self._add(
                GAP,
                end,
                f"Grense {serial} mangler {self._metres(dist(end, target))} på å møte en annen",
                [Fix("Knytt sammen", (Step(END, (serial, last, *target)), Step(NODE, target)), True)],
                [points],
            )
        # Knutepunktet kommer når enden kuttes, så det er ikke en egen feil.
        self._faults = [fault for fault in self._faults if fault.kind is not CROSSING or fault.ne not in cut]
        for edge in loose:
            points = self._edges[edge]
            end, other, serial = points[0], points[-1], self._origin[abs(edge)]
            if end in done:
                continue
            alone = self._meeting[other] == 1 and other not in moved and other not in done
            if alone:
                done.add(other)
            text = "møter ingen andre grenser" if alone else "har en løs ende"
            fixes = self._removal(abs(edge), f"Slett den løse delen ({self._length(points)})")
            fixes.append(self._accept(serial, end))
            self._add(LOOSE, end, f"Grense {serial} {text}", fixes, [points])

    def _accept(self, serial: int, end: NE) -> Fix:
        last = int(self._document.by_serial[serial].coordinates[0] != end)
        return Fix("Merk enden som lovlig (KP 999)", (Step(LEGAL, (serial, last)),))

    def _target(self, edge: int, boxes: _Boxes) -> NE | None:
        """Stedet en løs ende bør knyttes til. Et punkt som finnes, går foran et nytt midt på en grense."""
        points = self._edges[edge]
        end, piece = points[0], abs(edge)
        corner = foot = None
        segments = []
        # Den andre enden av den samme grensen kan være den som mangler for at ringen skal lukkes.
        if self._meeting[points[-1]] == 1 and _length(points) > 3 * self._reach and dist(end, points[-1]) <= self._reach:
            corner = points[-1]
        for number in boxes.near(end):
            if number == piece:
                continue
            line = self._edges[number]
            for a, b in zip(line, line[1:]):
                place = _closest(end, a, b)
                if dist(end, place) > self._reach + 1:
                    continue
                segments.append((a, b))
                for p in (a, b):
                    if dist(end, p) <= self._reach and (corner is None or dist(end, p) < dist(end, corner)):
                        corner = p
                place = round(place[0]), round(place[1])
                if dist(end, place) <= self._reach and (foot is None or dist(end, place) < dist(end, foot)):
                    foot = place
        if corner and foot and dist(end, corner) > 2 * dist(end, foot):
            corner = None  # Enden ligger tett på linjen, og ville blitt trukket langs den.
        target = corner or foot
        if target is None or target == points[1]:
            return None
        for a, b in segments:
            # Ikke knytt sammen tvers over en annen grense.
            if target not in (a, b) and dist(target, _closest(target, a, b)) > 1 and _touch(end, target, a, b):
                return foot
        return target

    def _removal(self, piece: int, label: str, safe: bool = False) -> list[Fix]:
        """Slett denne delen av en grense. Flater som bruker den, blir først til punkt."""
        serial, points = self._origin[piece], self._pieces[piece]
        users = [self._document.groups[index] for index in self._used.get(serial, ())]
        if any(len(user.points) != 1 for user in users):
            return []
        via = points[1] if len(points) > 2 else points[0]
        steps = [Step(LOOSEN, (user.serial,)) for user in users]
        if self._parts[serial] == (piece,):
            steps.append(Step(DELETE, (serial,)))
        else:
            steps.append(Step(PIECE, (*points[0], *points[-1], *via)))
        if users:
            names = " og ".join(str(user.serial) for user in users)
            label += f". Flate {names} blir til punkt"
        return [Fix(label, tuple(steps), safe and not users)]

    # Områdene

    def _find_areas(self) -> None:
        self._areas: list[_Part] = _areas(self._edges)
        dangling = self._dangling()
        for cycle in _cycles(self._edges):
            around = set(cycle)
            for edge in cycle:
                if edge > 0 and -edge in around and edge not in dangling:
                    points = self._pieces[edge]
                    self._add(
                        SAME_SIDE,
                        points[len(points) // 2],
                        f"Grense {self._origin[edge]} har samme område på begge sider",
                        self._removal(edge, f"Slett grensen ({self._length(points)})"),
                        [points],
                    )

    def _dangling(self) -> set[int]:
        """Grensene som henger i en løs ende. De er meldt der."""
        meeting = dict(self._meeting)
        leaving: dict[NE, list[int]] = {}
        for edge, points in self._edges.items():
            leaving.setdefault(points[0], []).append(edge)
        found: set[int] = set()
        queue = [ne for ne, count in meeting.items() if count == 1]
        while queue:
            for edge in leaving[queue.pop()]:
                if abs(edge) in found:
                    continue
                found.add(abs(edge))
                other = self._edges[edge][-1]
                meeting[other] -= 1
                if meeting[other] == 1:
                    queue.append(other)
        return found

    def _surfaces(self) -> None:
        """Feil i flatene, og hvilke områder de dekker."""
        document = self._document
        sides: dict[int, int] = {}
        """Flaten som bruker hver side av en grense."""
        reported: set[tuple[int, int]] = set()
        doubled = {abs(piece) for piece in self._alias.values()}
        for index, surface in enumerate(document.groups):
            if surface.name != "FLATE":
                continue
            if problems := check_surface(document, index):
                self._broken(surface, problems)
            for edge in self._sides(surface):
                other = sides.setdefault(edge, surface.serial)
                if abs(edge) in doubled:
                    continue  # Meldt som en dobbel grense.
                if other != surface.serial and (other, surface.serial) not in reported:
                    reported.add((other, surface.serial))
                    self._overlapping(document.by_serial[other], surface, edge)
        self._claimed: dict[int, int] = {}
        """Flaten som dekker hvert område."""
        covering: dict[int, set[int]] = {}
        for number, area in enumerate(self._areas):
            for ring in area.rings:
                for edge in ring:
                    if edge in sides:
                        self._claimed.setdefault(number, sides[edge])
                    covering.setdefault(abs(edge), set()).add(number)
        for piece, numbers in covering.items():
            surfaces = {self._claimed.get(number) for number in numbers}
            if len(numbers) == 2 and len(surfaces) == 1 and None not in surfaces and piece not in sides:
                if -piece not in sides:
                    points = self._pieces[piece]
                    self._add(
                        SAME_SIDE,
                        points[len(points) // 2],
                        f"Grense {self._origin[piece]} går gjennom flate {surfaces.pop()}",
                        self._removal(piece, f"Slett grensen ({self._length(points)})"),
                        [points],
                    )

    def _broken(self, surface: Group, problems: Sequence) -> None:
        points = surface.coordinates
        fixes = []
        if [problem.code for problem in problems] == ["REPRESENTASJONSPUNKT"] and len(points) == 1:
            try:
                outer, *holes = (_Ring(ring_coordinates(self._document, ring)) for ring in surface.rings)
                place = _interior_point(_Part(surface.rings, 0, outer, tuple(holes)))
                fixes.append(Fix("Flytt punktet inn i flaten", (Step(INSIDE, (surface.serial, *place)),), True))
            except SosiError:
                pass
        if len(points) == 1:
            fixes.append(Fix("Gjør om til punkt, og dann flaten på nytt", (Step(LOOSEN, (surface.serial,)),)))
        message = ". ".join(problem.message for problem in problems)
        self._add(SURFACE, self._somewhere(surface), f"Flate {surface.serial}: {message}", fixes)

    def _overlapping(self, first: Group, second: Group, edge: int) -> None:
        points = self._pieces[abs(edge)]
        fixes = [
            Fix(f"Gjør flate {group.serial} om til punkt", (Step(LOOSEN, (group.serial,)),))
            for group in (first, second)
            if len(group.points) == 1
        ]
        message = f"Flate {first.serial} og {second.serial} bruker samme side av grensen"
        self._add(SHARED, points[len(points) // 2], message, fixes, [points])

    def _sides(self, surface: Group) -> Iterable[int]:
        """Kantene rundt flaten, snudd så den ligger til venstre."""
        try:
            rings = [(refs, _double_area(ring_coordinates(self._document, refs))) for refs in surface.rings]
        except SosiError:
            return
        for number, (refs, area) in enumerate(rings):
            turn = 1 if (area > 0) == (number == 0) else -1
            for ref in refs:
                for piece in self._parts.get(abs(ref), ()):
                    sign = turn if ref > 0 else -turn
                    yield sign * self._alias.get(piece, piece)

    def _points(self) -> None:
        find = _Finder(self._areas)
        inside: dict[int, list[Group]] = {}
        for point in self._document.groups:
            if not is_area_point(point):
                continue
            delete = Fix("Slett punktet", (Step(DELETE, (point.serial,)),)) if point.serial is not None else None
            fixes = [delete] if delete else []
            place = self._somewhere(point)
            if len(point.coordinates) != 1:
                self._add(LOST_POINT, place, f"{point} har {len(point.coordinates)} punkt, skal ha ett", fixes)
            elif (area := find(place)) is None:
                self._add(LOST_POINT, place, f"Punkt {point.serial} ligger ikke inne i et lukket område", fixes)
            elif area in self._claimed:
                self._add(LOST_POINT, place, f"Punkt {point.serial} ligger i flate {self._claimed[area]}", fixes)
            else:
                inside.setdefault(area, []).append(point)
        whole = {piece: self._document.by_serial[serial] for piece, serial in self._origin.items()}
        for number, part in enumerate(self._areas):
            if number in self._claimed:
                continue
            found = inside.get(number, [])
            if not found:
                if not _unmapped(part, whole):
                    self._without_point(part)
            elif len(found) > 1:
                self._too_many(found)

    def _too_many(self, points: list[Group]) -> None:
        names = ", ".join(str(point.serial) for point in points)

        def keep(point: Group, label: str, safe: bool = False) -> Fix:
            return Fix(label, tuple(Step(DELETE, (p.serial,)) for p in points if p is not point), safe)

        if len({_properties(point) for point in points}) == 1:
            fixes = [keep(points[0], "Behold bare det ene, for de er like", True)]
        else:
            fixes = [keep(point, f"Behold {point.serial}{_differences(point, *points)}") for point in points[:CHOICES]]
        lines = [[point.coordinates[0]] for point in points]
        self._add(MANY_POINTS, points[0].coordinates[0], f"Området har {len(points)} punkt: {names}", fixes, lines)

    def _without_point(self, part: _Part) -> None:
        size = _size(self._document, part)
        around = sum(_length(ring.points) for ring in (part.outer, *part.holes))
        small = Decimal(part.area) / 2 * self._document.unit**2 < SMALL
        if not small and part.area / around >= self._reach:
            self._add(NO_POINT, _inside(part), f"Området på {size} mangler punkt")
            return
        # Den lengste grensen er oftest den ene av to som skulle vært den samme.
        pieces = sorted({abs(edge) for edge in part.rings[0]}, key=lambda piece: -_length(self._pieces[piece]))
        fixes = [
            fix
            for piece in pieces[:CHOICES]
            for fix in self._removal(piece, f"Slett {self._origin[piece]} ({self._length(self._pieces[piece])})")
        ]
        self._add(SLIVER, _inside(part), f"Smal rest på {size}", fixes, [part.outer.points])

    # Tall og tekst

    def _somewhere(self, group: Group) -> NE:
        if group.coordinates:
            return group.coordinates[0]
        for ring in group.rings if group.name == "FLATE" else ():
            for ref in ring:
                if (curve := self._document.by_serial.get(abs(ref))) and curve.coordinates:
                    return curve.coordinates[0]
        return 0, 0

    def _length(self, points: Sequence[NE]) -> str:
        return self._metres(_length(points))

    def _metres(self, units: float) -> str:
        metres = units * float(self._document.unit)
        if metres < 0.01:
            return "under 1 cm"
        return f"{metres:.{0 if metres >= 10 else 2}f} m".replace(".", ",")


def join_ends(document: Document, place: tuple[float, float], reach: Decimal | float = TOLERANCE) -> list[Step]:
    """Stegene som knytter sammen de løse endene innenfor avstanden fra stedet, i filens enheter.

    Endene flyttes til et knutepunkt som finnes der, ellers til et punkt, en grense eller midt
    mellom dem. Gir SosiError når det ikke er noe å knytte sammen.
    """
    radius = float(Decimal(str(reach)) / document.unit)
    curves = [
        group
        for group in document.groups
        if group.name in CURVES and group.serial is not None and len(set(group.coordinates)) > 1
    ]
    uses: dict[NE, int] = {}
    for curve in curves:
        for ne in _without_repeats(curve.coordinates):
            uses[ne] = uses.get(ne, 0) + 1
    loose = [
        (curve, last, curve.coordinates[-last])
        for curve in curves
        for last in (0, 1)
        if uses[curve.coordinates[-last]] == 1 and dist(curve.coordinates[-last], place) <= radius
    ]
    if not loose:
        raise SosiError(f"Ingen løse ender innenfor {str(reach).replace('.', ',')} m")
    joined = {curve.serial for curve, _, _ in loose}
    others = [curve for curve in curves if curve.serial not in joined]
    vertices = [ne for curve in others for ne in curve.coordinates if dist(ne, place) <= radius]
    if vertices:
        target = min(vertices, key=lambda ne: (uses[ne] < 2, dist(ne, place)))
    else:
        ends = [ne for _, _, ne in loose]
        middle = sum(n for n, _ in ends) / len(ends), sum(e for _, e in ends) / len(ends)
        feet = [_closest(middle, a, b) for curve in others for a, b in zip(curve.coordinates, curve.coordinates[1:])]
        foot = min(feet, key=lambda p: dist(p, middle), default=None)
        if foot and dist(foot, middle) <= radius:
            target = round(foot[0]), round(foot[1])
        elif len(ends) > 1:
            target = round(middle[0]), round(middle[1])
        else:
            raise SosiError("Det er bare én løs ende her, og ingen grense å knytte den til")
    # En grense som er så kort at den ville blitt uten lengde, får stå.
    moving: dict[int, set[int]] = {}
    for curve, last, _ in loose:
        moving.setdefault(curve.serial, set()).add(len(curve.points) - 1 if last else 0)
    short = {
        curve.serial
        for curve, _, _ in loose
        if {target if i in moving[curve.serial] else ne for i, ne in enumerate(curve.coordinates)} == {target}
    }
    loose = [end for end in loose if end[0].serial not in short]
    if not loose:
        raise SosiError("Grensen er så kort at den ville blitt borte. Slett den i stedet")
    steps = [Step(END, (curve.serial, last, *target)) for curve, last, ne in loose]
    return [*steps, Step(NODE, target)]


def _junctions(curves: Mapping[int, Group], cuts: Mapping[int, set[_Cut]]) -> dict[int, set[_Cut]]:
    """Kuttene uten dem der to grenser bare følger hverandre gjennom et punkt. Da er det én dobbel grense, ikke mange."""
    ends = {ne for curve in curves.values() for ne in (curve.coordinates[0], curve.coordinates[-1])} if cuts else set()
    through: dict[NE, set[frozenset[NE] | None]] = {}
    for serial, found in cuts.items():
        points = curves[serial].coordinates
        for cut in found:
            way = None
            if not cut.along and cut.place not in ends:
                after = next((p for p in points[cut.index :] if p != cut.place), cut.place)
                way = frozenset((points[cut.index - 1], after))
            through.setdefault(cut.place, set()).add(way)
    kept = {
        serial: {cut for cut in found if len(through[cut.place]) > 1 or None in through[cut.place]}
        for serial, found in cuts.items()
    }
    return {serial: found for serial, found in kept.items() if found}


def _angle(a: NE, p: NE, b: NE) -> float:
    """Vinkelen i p mellom linjene til a og b, i grader."""
    first, second = (a[0] - p[0], a[1] - p[1]), (b[0] - p[0], b[1] - p[1])
    cosine = (first[0] * second[0] + first[1] * second[1]) / (dist(a, p) * dist(b, p))
    return degrees(acos(max(-1.0, min(1.0, cosine))))


def _heading(to: NE, other: NE) -> str:
    """Himmelretningen punktet ``to`` ligger i, sett fra det andre."""
    north, east = to[0] - other[0], to[1] - other[1]
    if abs(north) >= abs(east):
        return "nord" if north > 0 else "sør"
    return "øst" if east > 0 else "vest"


class _Boxes:
    """Grensene som har noe nær et sted."""

    CELLS = 128

    def __init__(self, pieces: Mapping[int, list[NE]], edges: Mapping[int, list[NE]], reach: float):
        self._reach = int(reach) + 2
        boxes = {}
        for number in pieces:
            if number in edges:
                norths, easts = zip(*pieces[number])
                boxes[number] = min(norths), min(easts), max(norths), max(easts)
        self._low = min(box[0] for box in boxes.values()), min(box[1] for box in boxes.values())
        high = max(box[2] for box in boxes.values()), max(box[3] for box in boxes.values())
        self._size = max(high[0] - self._low[0], high[1] - self._low[1]) // self.CELLS + self._reach
        self._cells: dict[tuple[int, int], list[int]] = {}
        for number, (south, west, north, east) in boxes.items():
            for row in range(self._row(south - self._reach, 0), self._row(north + self._reach, 0) + 1):
                for column in range(self._row(west - self._reach, 1), self._row(east + self._reach, 1) + 1):
                    self._cells.setdefault((row, column), []).append(number)

    def _row(self, value: int, axis: int) -> int:
        return (value - self._low[axis]) // self._size

    def near(self, p: NE) -> list[int]:
        return self._cells.get((self._row(p[0], 0), self._row(p[1], 1)), [])


def _closest(p: NE, a: NE, b: NE) -> tuple[float, float]:
    dn, de = b[0] - a[0], b[1] - a[1]
    length = dn * dn + de * de
    along = min(max(((p[0] - a[0]) * dn + (p[1] - a[1]) * de) / length, 0), 1) if length else 0
    return a[0] + along * dn, a[1] + along * de


def _length(points: Sequence[NE]) -> float:
    return sum(dist(a, b) for a, b in zip(points, points[1:]))


def _differences(group: Group, *others: Group) -> str:
    """Egenskapene som skiller objektet fra de andre, til å velge etter."""
    names = [t.name for t in group.tokens[1:] if t.kind == "name" and t.name not in ("IDENT", "NØ", "NØH", "KP")]
    found = []
    for name in dict.fromkeys(names):
        values = group.values(name)
        if values and any(other.values(name) != values for other in others):
            found.append(f"{name} {' '.join(map(unquote, values))}")
    return f" ({', '.join(found[:2])})" if found else ""
