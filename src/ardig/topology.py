"""Felles grenser: kontroll av flater, og flytting og fjerning av punkt.

En flate i SOSI eier ikke grensen sin, den viser til kurver med ..REF. Når to
flater viser til samme kurve, følger begge med når kurven endres. Det som kan
gå galt, er at kurver som møtes i et knutepunkt skiller lag, eller at en flate
blir ugyldig. Derfor flyttes hele knutepunktet, og resultatet kontrolleres før
endringen godtas.

En flate som var gyldig før flyttingen kontrolleres bare rundt det som flyttes.
Alle nye linjestykker ender i et nytt punkt, og bare punkt i området mellom
gammel og ny grense kan ha byttet side.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from functools import cached_property
from itertools import islice, pairwise, repeat
from operator import eq, itemgetter

from .sosi import COORDINATE_NAMES, Document, Group, SosiError, Token, parse_group

CURVES = {"KURVE", "LINJE"}
POINTS = {"PUNKT", "SYMBOL", "TEKST"}
UNSUPPORTED_CURVES = {"BUE", "BUEP", "SIRKEL", "SIRKELP", "KLOTOIDE", "BEZIER", "TRASE", "SVERM"}

NE = tuple[int, int]
LEGAL_END = 999
"""KP-verdien FYSAK gir en løs ende som er lovlig."""


@dataclass(frozen=True)
class Problem:
    code: str
    group: str
    message: str
    advisory: bool = False
    """Til opplysning. En veiledende grense er ikke et brudd på en regel."""

    def __str__(self) -> str:
        return f"{self.group}: {self.message}"


class EditRejected(ValueError):
    """Endringen ville gjort dataene ugyldige."""

    def __init__(self, problems: list[Problem]):
        self.problems = problems
        super().__init__("; ".join(map(str, problems)))


@dataclass(frozen=True)
class MoveResult:
    document: Document
    curves: tuple[int, ...]
    """Kurvene som fikk flyttet et punkt."""
    surfaces: tuple[int, ...]
    """Flatene som bruker minst én av kurvene."""
    points_left: tuple[int, ...]
    """.PUNKT som lå på samme sted, og som ikke ble flyttet."""
    area_extended: bool
    """Om OMRÅDE i filhodet måtte utvides."""


def is_area_point(group: Group) -> bool:
    """Om gruppen er et punkt med egenskapene til en flate som ikke er dannet."""
    return group.name == "PUNKT" and bool(group.values("ARTYPE"))


def is_point(group: Group) -> bool:
    """Om gruppen er tegnet på ett sted, med eller uten egenskapene til en flate."""
    return group.name in POINTS and bool(group.coordinates)


def ring_coordinates(document: Document, refs: tuple[int, ...]) -> list[NE]:
    """Koordinatene rundt en ring. Første og siste punkt er like.

    Gir SosiError når en kurve mangler, eller når ringen ikke henger sammen.
    """
    ring: list[NE] = []
    for ref in refs:
        curve = document.by_serial.get(abs(ref))
        if curve is None:
            raise SosiError(f"viser til {abs(ref)}, som ikke finnes")
        if curve.name in UNSUPPORTED_CURVES:
            raise SosiError(f"viser til {curve}, og den kurvetypen støttes ikke ennå")
        if curve.name not in CURVES:
            raise SosiError(f"viser til {curve}, som ikke er en kurve")
        points = curve.coordinates
        if len(points) < 2:
            raise SosiError(f"{curve} har færre enn to punkt")
        if ref < 0:
            points = points[::-1]
        if ring and ring[-1] != points[0]:
            raise SosiError(f"ringen har brudd før kurve {abs(ref)}")
        ring += points[1:] if ring else points
    if not ring:
        raise SosiError("mangler avgrensning")
    if ring[0] != ring[-1]:
        raise SosiError("ringen er ikke lukket")
    return ring


def surface_area(document: Document, surface: Group) -> Decimal:
    """Arealet av flaten i kvadratmeter, uten øyene.

    Arealet regnes i kartplanet, så målestokksfaktoren i UTM er ikke trukket fra.
    Gir SosiError når avgrensningen ikke er hel.
    """
    rings = surface.rings
    if not rings:
        raise SosiError("mangler avgrensning")
    outer, *holes = (_double_area(ring_coordinates(document, ring)) for ring in rings)
    return Decimal(outer - sum(holes)) / 2 * document.unit**2


def _double_area(ring: list[NE]) -> int:
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, islice(ring, 1, None))))


def check(document: Document) -> list[Problem]:
    """Kontroller alle flatene i dokumentet."""
    return [
        problem
        for index, group in enumerate(document.groups)
        if group.name == "FLATE"
        for problem in check_surface(document, index)
    ]


def check_surface(document: Document, surface: int) -> tuple[Problem, ...]:
    """Feilene i flaten med dette gruppenummeret. Svaret huskes, for dokumentet endrer seg ikke."""
    if surface not in document.known_problems:
        found = tuple(_check_surface(document, document.groups[surface]))
        document.known_problems[surface] = found
    return document.known_problems[surface]


def same_outline(before: Document, after: Document, surface: int) -> bool:
    """Om flaten med dette gruppenummeret har de samme punktene i begge dokumentene. Da har den de samme feilene."""
    if surface >= min(len(before.groups), len(after.groups)):
        return False
    old, new = before.groups[surface], after.groups[surface]
    try:
        if old is not new and (old.name != new.name or old.rings != new.rings or old.coordinates != new.coordinates):
            return False
        for serial in {abs(ref) for ring in old.rings for ref in ring}:
            a, b = before.by_serial.get(serial), after.by_serial.get(serial)
            if a is not b and (a is None or b is None or a.name != b.name or a.coordinates != b.coordinates):
                return False
    except SosiError:
        return False  # Uleselige grupper kontrolleres alltid på nytt.
    return True


def _check_surface(document: Document, surface: Group, moved: _Moved | None = None) -> Iterator[Problem]:
    """Finn feil i en flate.

    Med ``moved`` kontrolleres bare det flyttingen kan ha endret. Det forutsetter
    at flaten var uten feil før flyttingen.
    """
    name = str(surface)
    try:
        refs = surface.rings
        if not refs:
            raise SosiError("mangler avgrensning")
        rings = [ring_coordinates(document, ring) for ring in refs]
        points = list(surface.coordinates)
    except SosiError as error:
        yield Problem("AVGRENSNING", name, str(error))
        return

    if crossing := _first_crossing(rings, moved and moved.new):
        n, e = document.to_world(crossing)
        yield Problem("KRYSSING", name, f"grensen krysser eller berører seg selv ved {n} {e}")
        return

    outer, *holes = map(_Ring, rings)

    def to_check(hole: _Ring, other: _Ring) -> Iterable[NE]:
        if moved is None:
            return other.one_per_side(hole.points)
        return filter(moved.near, hole.points) if moved.meets(hole) else ()

    if any(outer.locate(p) < 0 for hole in holes for p in to_check(hole, outer)):
        yield Problem("ØY", name, "en øy ligger utenfor flaten")
    if any(
        any(other.locate(p) > 0 for p in to_check(holes[i], other))
        for i in range(len(holes))
        for j, other in enumerate(holes)
        if i != j
    ):
        yield Problem("ØY", name, "en øy ligger inni en annen øy")
    if len(points) != 1:
        yield Problem("REPRESENTASJONSPUNKT", name, f"har {len(points)} representasjonspunkt, skal ha ett")
    elif (moved is None or moved.near(points[0])) and (
        outer.locate(points[0]) <= 0 or any(hole.locate(points[0]) >= 0 for hole in holes)
    ):
        yield Problem("REPRESENTASJONSPUNKT", name, "representasjonspunktet ligger ikke inne i flaten")


@dataclass(frozen=True)
class _Moved:
    """De nye punktene, og rektangelet som rommer alle endrede linjestykker."""

    new: frozenset[NE]
    low: NE
    high: NE

    def near(self, p: NE) -> bool:
        return self.low[0] <= p[0] <= self.high[0] and self.low[1] <= p[1] <= self.high[1]

    def meets(self, ring: _Ring) -> bool:
        """Om rektanglene overlapper. Ellers er ingen av punktene i ringen nær."""
        return (
            self.low[0] <= ring._high[0]
            and ring._low[0] <= self.high[0]
            and self.low[1] <= ring._high[1]
            and ring._low[1] <= self.high[1]
        )


def is_loose_end(document: Document, number: int, index: int) -> bool:
    """Om punktet er en løs ende (KP 999) på en grense uten flate. Den henger ikke sammen med noe."""
    group = document.groups[number]
    return (
        index in (0, len(group.points) - 1)
        and group.points[index].kp == LEGAL_END
        and group.serial not in document.surfaces_by_curve
    )


def moving_points(document: Document, number: int, index: int) -> list[tuple[int, int]]:
    """Gruppenummer og punktnummer for alt som følger med når punktet på kurve ``number`` flyttes."""
    if is_loose_end(document, number, index):
        return [(number, index)]
    old = document.groups[number].coordinates[index]
    return [
        (other, i)
        for other in document.groups_at(old)
        if document.groups[other].name in CURVES
        for i, ne in enumerate(document.groups[other].coordinates)
        if ne == old and not is_loose_end(document, other, i)
    ]


def _kp_token(group: Group, index: int) -> Token:
    """Verdien til ...KP på punktet."""
    first, last, _ = _point_span(group, index)
    tokens = group.tokens[first : last + 1]
    return next(value for name, value in zip(tokens, tokens[1:]) if name.kind == "name" and name.name == "KP")


def move_point(document: Document, curve: int, index: int, to: NE) -> MoveResult:
    """Flytt punkt nummer ``index`` (fra 0) på en kurve til ``to``.

    Alle kurver som har et punkt på nøyaktig samme sted flyttes sammen, slik at
    knutepunkt holder. En løs ende (KP 999) flyttes for seg selv, og får knutepunkt
    igjen når den slippes på en annen grense. Høyder endres ikke. Gir EditRejected hvis flyttingen
    skaper en feil som ikke var der fra før. Dokumentet inn endres aldri.
    """
    group = document.by_serial.get(curve)
    if group is None or group.name not in CURVES:
        raise SosiError(f"Kurve {curve} finnes ikke eller kan ikke redigeres")
    if not 0 <= index < len(group.points):
        raise SosiError(f"{group} har {len(group.points)} punkt, og punkt {index} finnes ikke")
    old = group.points[index].ne

    changes: dict[int, list[tuple[Token, str]]] = {}
    left: list[int] = []
    swept = {old, to}
    own = document.groups.index(group)
    for number in document.groups_at(old):
        other = document.groups[number]
        if other.name in UNSUPPORTED_CURVES:
            raise SosiError(f"{other} møter punktet, og den kurvetypen kan ikke flyttes ennå")
        if other.name not in CURVES and other.serial is not None:
            left.append(other.serial)
    for number, i in moving_points(document, own, index):
        other = document.groups[number]
        point = other.points[i]
        changes.setdefault(number, []).extend([(point.n_token, str(to[0])), (point.e_token, str(to[1]))])
        swept.update(other.coordinates[max(i - 1, 0) : i + 2])

    if is_loose_end(document, own, index):
        met = [n for n in document.groups_at(to) if n != own and document.groups[n].name in CURVES]
        if met:  # Den er ikke løs lenger, og det er heller ikke endene den møter.
            changes[own].append((_kp_token(group, index), "1"))
            for number in met:
                other = document.groups[number]
                for i, ne in enumerate(other.coordinates):
                    if ne == to and is_loose_end(document, number, i):
                        changes.setdefault(number, []).append((_kp_token(other, i), "1"))

    curves = {document.groups[number].serial for number in changes} - {None}
    extension = _extend_area(document, to)
    result = document.replace(changes | ({0: extension} if extension else {}))
    if any(_doubled(result.groups[n]) > _doubled(document.groups[n]) for n in changes):
        raise SosiError("Punktet havner oppå nabopunktet på grensen. Bruk «Fjern punkt» for å få det bort")

    surfaces = check_change(document, result, curves, {to}, swept)
    serials = (result.groups[surface].serial for surface in surfaces)
    return MoveResult(
        document=result,
        curves=tuple(sorted(curves)),
        surfaces=tuple(sorted(serial for serial in serials if serial is not None)),
        points_left=tuple(left),
        area_extended=bool(extension),
    )


def _doubled(group: Group) -> int:
    """Hvor mange ganger et punkt står to ganger etter hverandre."""
    return sum(a == b for a, b in pairwise(group.coordinates))


def remove_point(document: Document, curve: int, index: int) -> MoveResult:
    """Fjern punkt nummer ``index`` (fra 0) på en kurve, så linjen går rett mellom naboene.

    Møtes to kurver ende mot ende i punktet, fjernes det fra den med flest punkt,
    og den andre flyttes til nabopunktet, som blir den nye skjøten. Møtes flere
    grenser der, fjernes det ikke. Gir EditRejected når den nye linjen krysser en
    grense, eller skaper en feil i en flate. Dokumentet inn endres aldri.
    """
    group = document.by_serial.get(curve)
    if group is None or group.name not in CURVES:
        raise SosiError(f"Kurve {curve} finnes ikke eller kan ikke redigeres")
    if not 0 <= index < len(group.points):
        raise SosiError(f"{group} har {len(group.points)} punkt, og punkt {index} finnes ikke")
    old = group.coordinates[index]

    visits: list[tuple[int, list[int]]] = []  # gruppenummer og punktene etter hverandre på stedet
    left: list[int] = []
    for number in document.groups_at(old):
        other = document.groups[number]
        if other.name in UNSUPPORTED_CURVES:
            raise SosiError(f"{other} møter punktet, og den kurvetypen kan ikke endres ennå")
        if other.name not in CURVES:
            if other.serial is not None:
                left.append(other.serial)
            continue
        for i, ne in enumerate(other.coordinates):
            if ne != old:
                continue
            if visits and visits[-1][0] == number and visits[-1][1][-1] == i - 1:
                visits[-1][1].append(i)
            else:
                visits.append((number, [i]))

    own = document.groups.index(group)
    if is_loose_end(document, own, index):
        visits = [(own, [index])]
    else:
        visits = [v for v in visits if not any(is_loose_end(document, v[0], i) for i in v[1])]

    def at_start(visit) -> bool:
        return visit[1][0] == 0

    def at_end(visit) -> bool:
        return visit[1][-1] == len(document.groups[visit[0]].points) - 1

    def too_short(number: int) -> SosiError:
        return SosiError(f"{document.groups[number]} har for få punkt til at ett kan fjernes")

    texts: dict[int, str] = {}
    new: set[NE] = set()
    swept = {old}
    one_curve = len({number for number, _ in visits}) == 1
    if len(visits) == 1:  # inne på en grense, eller en løs ende
        number, run = visits[0]
        points = document.groups[number].coordinates
        closed = points[0] == points[-1]
        if len(points) - len(run) < (4 if closed else 2):
            raise too_short(number)
        texts[number] = _without_points(document.groups[number], run)
        around = [points[i] for i in (run[0] - 1, run[-1] + 1) if 0 <= i < len(points)]
        new.update(around)
    elif len(visits) == 2 and one_curve and at_start(visits[0]) and at_end(visits[1]):  # skjøten i en ring
        (number, first), (_, last) = visits
        ring = document.groups[number]
        points = ring.coordinates
        if len(points) - len(first) < 4:
            raise too_short(number)
        to = points[len(first)]
        shorter = parse_group(_without_points(ring, first))
        texts[number] = _moved_points(shorter, [i - len(first) for i in last], to)
        new.update((points[last[0] - 1], to))
    elif len(visits) == 2 and not one_curve and all(at_start(v) != at_end(v) for v in visits):
        # To kurver møtes ende mot ende, og den med flest punkt gir fra seg punktet.
        donor, receiver = sorted(
            visits, key=lambda v: (-len(document.groups[v[0]].points), document.groups[v[0]].serial != curve)
        )
        number, run = donor
        points = document.groups[number].coordinates
        if len(points) - len(run) < 2:
            raise too_short(number)
        to = points[run[-1] + 1] if at_start(donor) else points[run[0] - 1]
        texts[number] = _without_points(document.groups[number], run)
        other, run = receiver
        texts[other] = _moved_points(document.groups[other], run, to)
        points = document.groups[other].coordinates
        inner = points[run[-1] + 1] if at_start(receiver) else points[run[0] - 1]
        new.update((to, inner))
    else:
        raise SosiError("Her møtes flere grenser, så punktet kan ikke fjernes")

    # Var naboene på samme sted, som i en spiss, skal det ikke bli stående to like punkt.
    for number, text in texts.items():
        shorter = parse_group(text)
        points = shorter.coordinates
        if _doubled(shorter) > _doubled(document.groups[number]):
            repeated = [i for i in range(1, len(points)) if points[i] == points[i - 1]]
            if len(points) - len(repeated) < 2:
                raise too_short(number)
            texts[number] = _without_points(shorter, [i if i < len(points) - 1 else i - 1 for i in repeated])

    swept |= new
    curves = {document.groups[number].serial for number in texts} - {None}
    result = document.rewrite(texts)
    _check_crossings(result, texts, document, old)
    surfaces = check_change(document, result, curves, new, swept)
    serials = (result.groups[surface].serial for surface in surfaces)
    return MoveResult(
        document=result,
        curves=tuple(sorted(curves)),
        surfaces=tuple(sorted(serial for serial in serials if serial is not None)),
        points_left=tuple(left),
        area_extended=False,
    )


def _check_crossings(result: Document, changed: Iterable[int], before: Document, old: NE) -> None:
    """De nye linjestykkene må ikke krysse noen grense, heller ikke der flatene ikke er dannet."""
    new: list[tuple[int, NE, NE]] = []
    for number in changed:
        known = {frozenset(pair) for pair in zip(before.groups[number].coordinates, before.groups[number].coordinates[1:])}
        points = result.groups[number].coordinates
        new += [(number, a, b) for a, b in zip(points, points[1:]) if a != b and frozenset((a, b)) not in known]
    if not new:
        return
    for number, group in enumerate(result.groups):
        if group.name not in CURVES or len(group.points) < 2:
            continue
        (south, west), (north, east) = group.box
        for owner, a, b in new:
            if max(a[0], b[0]) < south or min(a[0], b[0]) > north or max(a[1], b[1]) < west or min(a[1], b[1]) > east:
                continue
            own = number == owner
            for c, d in zip(group.coordinates, group.coordinates[1:]):
                if c == d or own and {a, b} == {c, d}:
                    continue
                if common := {a, b} & {c, d}:
                    shared = next(iter(common))
                    end, other_end = (b if a == shared else a), (d if c == shared else c)
                    crossed = len(common) == 2 or _on_segment(end, c, d) or _on_segment(other_end, a, b)
                else:
                    crossed = _touch(a, b, c, d)
                if crossed:
                    message = f"linjen ville krysset eller lagt seg oppå {group}"
                    raise EditRejected([Problem("KRYSSING", str(result.groups[owner]), message)])


def _point_span(group: Group, index: int) -> tuple[int, int, int]:
    """Plassen til punktet i ``group.tokens``: første og siste symbol, og symbolet etter det siste tallet."""
    tokens = group.tokens
    first = next(i for i, token in enumerate(tokens) if token.start == group.points[index].n_token.start)
    header = next(t for t in reversed(tokens[:first]) if t.kind == "name" and t.level <= 2)
    last = first + COORDINATE_NAMES[header.name] - 1
    numbers, attribute, line = last + 1, False, tokens[last].line
    for i in range(last + 1, len(tokens)):
        token = tokens[i]
        if token.kind == "name" and token.level > 2:
            attribute, line, last = True, token.line, i
        elif token.kind != "name" and attribute and token.line == line:
            last = i
        else:
            break
    return first, last, numbers


def _cut_out(text: str, start: int, end: int) -> str:
    """Teksten uten det som står mellom start og slutt. En linje som blir tom fjernes, kommentarer beholdes."""
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    line_end = len(text) if line_end < 0 else line_end + 1
    before, after = text[line_start:start], text[end:line_end]
    if not before.strip() and not after.strip():
        return text[:line_start] + text[line_end:]
    if not before.strip():  # det står en kommentar eller et punkt til på linjen
        return text[:start] + after.lstrip(" \t") + text[line_end:]
    if not after.strip() or after.lstrip().startswith("!"):
        return text[:start].rstrip(" \t") + after + text[line_end:]
    return text[:start] + after.lstrip(" \t") + text[line_end:]


def _without_points(group: Group, indexes: list[int]) -> str:
    """Teksten til kurven uten disse punktene. Var et av dem en ende med KP, får den nye enden den."""
    count = len(group.points)
    ends = {}
    if indexes[0] == 0 and group.points[0].kp is not None:
        ends[0] = group.points[0].kp
    if indexes[-1] == count - 1 and group.points[-1].kp is not None:
        ends[-1] = group.points[-1].kp
    for index in reversed(indexes):
        first, last, _ = _point_span(group, index)
        tokens = group.tokens
        start = tokens[first].start
        header = tokens[first - 1]
        following = tokens[last + 1] if last + 1 < len(tokens) else None
        if header.kind == "name" and header.level <= 2 and (
            following is None or following.kind == "name" and following.level <= 2
        ):
            start = header.start  # ..NØ uten punkt igjen
        group = parse_group(_cut_out(group.text, start, tokens[last].end))
    for end, kp in ends.items():
        if group.points[end].kp is None:
            _, _, numbers = _point_span(group, end % len(group.points))
            place = group.tokens[numbers - 1].end
            rest = group.text[place:].split("\n", 1)[0].strip()
            eol = "\r\n" if "\r\n" in group.text else "\n"
            tail = eol if rest and not rest.startswith(("!", "...")) else ""
            group = parse_group(f"{group.text[:place]} ...KP {kp}{tail}{group.text[place:].lstrip(' ') if tail else group.text[place:]}")
    return group.text


def _moved_points(group: Group, indexes: list[int], to: NE) -> str:
    """Teksten til kurven med disse punktene flyttet til ``to``."""
    text = group.text
    for index in reversed(indexes):
        point = group.points[index]
        for token, value in ((point.e_token, to[1]), (point.n_token, to[0])):
            text = f"{text[:token.start]}{value}{text[token.end:]}"
    return text


def check_change(
    document: Document, result: Document, curves: Iterable[int], new: set[NE], swept: set[NE]
) -> list[int]:
    """Kontroller flatene rundt kurver som er endret, og gi gruppenumrene deres.

    ``new`` er de nye punktene på kurvene, og hvert nytt linjestykke må ende i et
    av dem. ``swept`` er punktene rundt alt som er endret, før og etter. Gir
    EditRejected ved feil som ikke var der fra før.
    """
    surfaces = sorted({s for curve in curves for s in document.surfaces_by_curve.get(curve, ())})
    norths, easts = zip(*swept)
    moved = _Moved(frozenset(new), (min(norths), min(easts)), (max(norths), max(easts)))
    known = dict(document.known_problems)
    found: list[Problem] = []
    for surface in surfaces:
        before = check_surface(document, surface)
        after = tuple(_check_surface(result, result.groups[surface], None if before else moved))
        known[surface] = after
        codes = {problem.code for problem in before}
        found += [problem for problem in after if problem.code not in codes]
    if found:
        raise EditRejected(found)
    result.known_problems = known
    return surfaces


def _extend_area(document: Document, to: NE) -> list[tuple[Token, str]]:
    """OMRÅDE i filhodet skal dekke alle data, og oppgis i hele meter."""
    world = document.to_world(to)
    changes = []
    for name, sign, rounding in (("MIN-NØ", -1, ROUND_FLOOR), ("MAX-NØ", 1, ROUND_CEILING)):
        tokens = document.head.value_tokens(name)
        limits = document._head_numbers(name, 2)
        for token, limit, value in zip(tokens, limits, world):
            if (value - limit) * sign > 0:
                changes.append((token, str(int(value.to_integral_value(rounding)))))
    return changes


# Geometri med heltall, så svarene er eksakte.


def _side(a: NE, b: NE, p: NE) -> int:
    value = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
    return (value > 0) - (value < 0)


def _on_segment(p: NE, a: NE, b: NE) -> bool:
    return (
        _side(a, b, p) == 0
        and min(a[0], b[0]) <= p[0] <= max(a[0], b[0])
        and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])
    )


class _Ring:
    """En lukket ring, delt i bånd langs nord slik at oppslag går raskt.

    Et punkt trenger bare å sammenlignes med linjestykkene i sitt eget bånd.
    De første oppslagene går gjennom hele ringen, for det er raskere enn å lage båndene.
    """

    LOOKUPS_BEFORE_BANDS = 3

    def __init__(self, points: list[NE]):
        self.points = points
        norths, easts = zip(*points)
        self._low, self._high = (min(norths), min(easts)), (max(norths), max(easts))
        self._height = (self._high[0] - self._low[0]) // len(points) + 1
        self._lookups = 0

    @cached_property
    def _bands(self) -> dict[int, list[tuple[NE, NE]]]:
        bands: dict[int, list[tuple[NE, NE]]] = {}
        for a, b in zip(self.points, self.points[1:]):
            for band in range(self._band(min(a[0], b[0])), self._band(max(a[0], b[0])) + 1):
                bands.setdefault(band, []).append((a, b))
        return bands

    def _band(self, n: int) -> int:
        return (n - self._low[0]) // self._height

    def _segments_at(self, n: int) -> Iterable[tuple[NE, NE]]:
        """Linjestykkene som kan nå denne nordkoordinaten."""
        self._lookups += 1
        if self._lookups > self.LOOKUPS_BEFORE_BANDS:
            return self._bands.get(self._band(n), ())
        pairs = zip(self.points, islice(self.points, 1, None))
        return [(a, b) for a, b in pairs if (a[0] >= n or b[0] >= n) and (a[0] <= n or b[0] <= n)]

    @cached_property
    def _corners(self) -> frozenset[NE]:
        return frozenset(self.points)

    def one_per_side(self, points: list[NE]) -> Iterator[NE]:
        """Ett punkt fra hver del av en annen ring, delt der ringene møtes.

        Ringer uten kryssinger møtes bare i felles punkt, så hele delen ligger
        på samme side av denne ringen.
        """
        before = True
        for p in points:
            meets = p in self._corners
            if before and not meets:
                yield p
            before = meets

    def locate(self, p: NE) -> int:
        """1 når punktet er inne i ringen, 0 på selve grensen og -1 utenfor."""
        if any(not low <= x <= high for low, x, high in zip(self._low, p, self._high)):
            return -1
        inside = False
        for a, b in self._segments_at(p[0]):
            if _on_segment(p, a, b):
                return 0
            if (a[0] > p[0]) != (b[0] > p[0]):
                low, high = (a, b) if a[0] < b[0] else (b, a)
                if _side(low, high, p) > 0:
                    inside = not inside
        return 1 if inside else -1


# To endepunkt, ringnummer, plass i ringen og antall linjestykker i ringen.
Segment = tuple[NE, NE, int, int, int]


def _first_crossing(rings: list[list[NE]], ends: frozenset[NE] | None = None) -> NE | None:
    """Et punkt nær den første ulovlige kontakten mellom linjestykker.

    Med ``ends`` prøves bare linjestykker som ender i et av dem, mot alle de andre.
    """
    segments: list[Segment] = []
    for r, ring in enumerate(rings):
        # Gjentatte punkt gir ingen linjestykker og er ikke en kryssing.
        if any(map(eq, ring, islice(ring, 1, None))):
            ring = [p for i, p in enumerate(ring) if i == 0 or p != ring[i - 1]]
        count = len(ring) - 1
        if count < 3:
            return ring[0]
        segments += zip(ring, islice(ring, 1, None), repeat(r), range(count), repeat(count))

    if ends is not None:
        for segment in [s for s in segments if s[0] in ends or s[1] in ends]:
            (a_n, a_e), (b_n, b_e) = segment[:2]
            low_n, high_n = (a_n, b_n) if a_n < b_n else (b_n, a_n)
            low_e, high_e = (a_e, b_e) if a_e < b_e else (b_e, a_e)
            for other in segments:
                (c_n, c_e), (d_n, d_e) = other[0], other[1]
                if (
                    (c_n <= high_n or d_n <= high_n)
                    and (c_n >= low_n or d_n >= low_n)
                    and (c_e <= high_e or d_e <= high_e)
                    and (c_e >= low_e or d_e >= low_e)
                    and other != segment
                    and (contact := _illegal_contact(segment, other))
                ):
                    return contact
        return None

    # Hvert linjestykke med rektangelet rundt, sortert mot øst.
    spans = sorted((_span(segment) for segment in segments), key=itemgetter(0))
    active: list[tuple[int, int, int, int, Segment]] = []
    for span in spans:
        west, _, south, north, segment = span
        active = [other for other in active if other[1] >= west]
        for other in active:
            if other[2] <= north and other[3] >= south and (contact := _illegal_contact(segment, other[4])):
                return contact
        active.append(span)
    return None


def _span(segment: Segment) -> tuple[int, int, int, int, Segment]:
    """Vest, øst, sør og nord for linjestykket, og linjestykket selv."""
    (a_n, a_e), (b_n, b_e) = segment[:2]
    west, east = (a_e, b_e) if a_e < b_e else (b_e, a_e)
    south, north = (a_n, b_n) if a_n < b_n else (b_n, a_n)
    return west, east, south, north, segment


def _illegal_contact(first: Segment, second: Segment) -> NE | None:
    a, b, r, i, count = first
    c, d, other_r, j, _ = second
    neighbours = r == other_r and (i - j) % count in (1, count - 1)
    if (neighbours or r != other_r) and (common := {a, b} & {c, d}):
        # Felles endepunkt er lov, men linjene må ikke ligge oppå hverandre.
        shared = common.pop()
        end, other_end = (b if a == shared else a), (d if c == shared else c)
        if common or _on_segment(end, c, d) or _on_segment(other_end, a, b):
            return shared
        return None
    return a if _touch(a, b, c, d) else None


def _touch(a: NE, b: NE, c: NE, d: NE) -> bool:
    if _side(a, b, c) * _side(a, b, d) < 0 and _side(c, d, a) * _side(c, d, b) < 0:
        return True
    return _on_segment(a, c, d) or _on_segment(b, c, d) or _on_segment(c, a, b) or _on_segment(d, a, b)
