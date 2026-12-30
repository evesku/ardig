"""Rette topologien i små steg, som kan vises før de utføres.

Et steg finner selv det det skal endre ut fra stedet, og ikke ut fra numre på
punkt. Derfor kan flere rettinger utføres etter hverandre, også når en tidligere
retting har delt den samme grensen.

Stegene vurderer ikke resultatet. Det gjør ``ardig.evaluation``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from .evaluation import affected_groups
from .form import _as_point
from .loose import delete_objects
from .sosi import COORDINATE_NAMES, Document, Group, SosiError, parse_group
from .split import _around, _Cut, _dot, _Editor, _near_segment, _properties
from .topology import CURVES, LEGAL_END, NE, EditRejected, _on_segment, check_surface

NODE, END, DELETE, PIECE = "knutepunkt", "ende", "slett", "del"
DOUBLE, REPEATS, INSIDE, LOOSEN = "dobbel", "gjentatt", "flatepunkt", "løsne"
SNAP, LEGAL = "samle", "lovlig"

COUNTS = {NODE: 2, END: 4, DELETE: 1, PIECE: 6, DOUBLE: 5, REPEATS: 1, INSIDE: 3, LOOSEN: 1, SNAP: 4, LEGAL: 2}
"""Hvor mange tall hvert steg har."""


@dataclass(frozen=True)
class Step:
    """Ett steg i en retting. Steder er oppgitt med nord og øst i filens heltall.

    ==============  ==========================  ==============================================
    knutepunkt      nord øst                    del grensene som går gjennom stedet
    ende            grense 0/1 nord øst         flytt starten (0) eller slutten (1) av grensen
    slett           objekt                      slett en grense eller et punkt
    del             fra, til og via et sted     slett delen av en grense mellom to knutepunkt
    dobbel          fra, til og grense          behold bare denne av grensene som er like
    gjentatt        grense                      fjern punkt som står to ganger etter hverandre
    flatepunkt      flate nord øst              flytt representasjonspunktet
    løsne           flate                       gjør flaten om til punkt
    samle           til, fra et sted            flytt alle punkt på det andre stedet til det første
    lovlig          grense 0/1                  merk starten (0) eller slutten (1) som en lovlig løs ende
    ==============  ==========================  ==============================================
    """

    name: str
    values: tuple[int, ...]

    def __str__(self) -> str:
        return f"{self.name}:{','.join(map(str, self.values))}"


def parse_step(text: str) -> Step:
    """Les et steg skrevet som ``navn:tall,tall``."""
    name, _, numbers = text.partition(":")
    try:
        values = tuple(int(number) for number in numbers.split(","))
    except ValueError:
        values = ()
    if len(values) != COUNTS.get(name):
        raise ValueError(f"Forstår ikke rettingen {text}")
    return Step(name, values)


def apply_steps(document: Document, steps: Iterable[Step]) -> Document:
    for step in steps:
        document = _STEPS[step.name](document, *step.values)
    return document


def workable(document: Document, fixes: Iterable[Sequence[Step]]) -> list[Sequence[Step]]:
    """Rettingene som kan utføres etter hverandre uten å lage en ny feil i en flate."""
    found = []
    for steps in fixes:
        try:
            after = apply_steps(document, steps)
        except (SosiError, EditRejected):
            continue
        if not _harms(document, after):
            document = after
            found.append(steps)
    return found


def _harms(before: Document, after: Document) -> bool:
    for index in affected_groups(before, after) or ():
        if index >= len(after.groups) or after.groups[index].name != "FLATE":
            continue
        known = set()
        if index < len(before.groups) and before.groups[index].name == "FLATE":
            known = {problem.code for problem in check_surface(before, index)}
        if any(problem.code not in known for problem in check_surface(after, index)):
            return True
    return False


# Stegene


def _node(document: Document, *place: int) -> Document:
    editor, changed = _Editor(document), False
    for curve in _curves_at(document, place):
        if cuts := _cuts_at(curve.coordinates, place):
            editor.cut(curve.serial, cuts)
            changed = True
    return editor.finish() if changed else document


def _move_end(document: Document, serial: int, last: int, *to: int) -> Document:
    curve = _curve(document, serial)
    number = len(curve.points) - 1 if last else 0
    if curve.points[number].kp == LEGAL_END:  # Den er ikke løs lenger.
        document = _set_kp(document, curve, number, 1)
        curve = _curve(document, serial)
    point = curve.points[number]
    stop, _, has_kp = _around(curve, number)
    text = curve.text[:stop] + ("" if has_kp else " ...KP 1") + curve.text[stop:]
    # Bakfra, så plassen til det som står foran gjelder.
    for token, value in ((point.e_token, to[1]), (point.n_token, to[0])):
        text = text[: token.start] + str(value) + text[token.end :]
    if not has_kp:
        # Etter en egenskap på punktet må koordinatene begynne på nytt.
        text = _resume(text, number)
    return document.rewrite({document.groups.index(curve): text})


def _resume(text: str, number: int) -> str:
    group = parse_group(text)
    if number == len(group.points) - 1:
        return text
    _, after, _ = _around(group, number)
    if text.startswith("..", after):
        return text
    eol = "\r\n" if "\r\n" in text else "\n"
    return f"{text[:after]}..NØ{eol}{text[after:]}"


def _set_kp(document: Document, curve: Group, number: int, value: int) -> Document:
    point = curve.points[number]
    stop, _, has_kp = _around(curve, number)
    index = document.groups.index(curve)
    if has_kp:
        start = point.e_token.end
        rows = re.sub(r"(\.\.\.KP[ \t]+)\d+", rf"\g<1>{value}", curve.text[start:stop], count=1, flags=re.IGNORECASE)
        return document.rewrite({index: curve.text[:start] + rows + curve.text[stop:]})
    text = f"{curve.text[:stop]} ...KP {value}{curve.text[stop:]}"
    return document.rewrite({index: _resume(text, number)})


def _legal(document: Document, serial: int, last: int) -> Document:
    curve = _curve(document, serial)
    return _set_kp(document, curve, len(curve.points) - 1 if last else 0, LEGAL_END)


def _snap(document: Document, *numbers: int) -> Document:
    to, place = numbers[:2], numbers[2:]
    moved = [curve.serial for curve in _curves_at(document, place) if place in curve.coordinates]
    if not moved:
        raise SosiError("Punktet finnes ikke lenger")
    for serial in moved:
        curve = document.by_serial[serial]
        changes = [
            change
            for point in curve.points
            if point.ne == place
            for change in ((point.n_token, str(to[0])), (point.e_token, str(to[1])))
        ]
        document = document.replace({document.groups.index(curve): changes})
        points = document.by_serial[serial].coordinates
        if len(set(points)) < 2:
            # Ingenting igjen av grensen, så flatene slipper den.
            editor = _Editor(document)
            editor._parts[serial] = ()
            editor.remove(serial)
            document = editor.finish()
        elif any(a == b for a, b in zip(points, points[1:])):
            document = _remove_repeats(document, serial)
    return document


def _delete(document: Document, serial: int) -> Document:
    return delete_objects(document, [serial])


def _remove_piece(document: Document, *numbers: int) -> Document:
    a, b, via = numbers[:2], numbers[2:4], numbers[4:]
    for curve in _curves_at(document, via):
        if curve.serial in document.surfaces_by_curve:
            continue
        curve = _with_points(curve, a, b)
        points = curve.coordinates
        for first, last in _stretches(points, a, b, via):
            if first == 0 and last == len(points) - 1:
                return delete_objects(document, [curve.serial])
            index = document.groups.index(document.by_serial[curve.serial])
            if last == len(points) - 1:
                stop, after, has_kp = _around(curve, first)
                text = curve.text[:stop] + ("" if has_kp else " ...KP 1") + curve.text[stop:after]
                return document.rewrite({index: text})
            if first == 0:
                # Resten beholder objektet, med IDENT.
                start = next(t.start for t in curve.tokens if t.kind == "name" and t.name in COORDINATE_NAMES)
                point = curve.points[last]
                stop, after, _ = _around(curve, last)
                eol = "\r\n" if "\r\n" in curve.text else "\n"
                name = next(t.text for t in curve.tokens if t.kind == "name" and t.name in COORDINATE_NAMES)
                attributes = curve.text[point.n_token.start : stop]
                row = attributes if point.kp is not None else f"{attributes} ...KP 1"
                rest = curve.text[after:]
                resume = "" if rest.startswith("..") else f"{name}{eol}"
                return document.rewrite({index: f"{curve.text[:start]}{name}{eol}{row}{eol}{resume}{rest}"})
            document = document.rewrite({index: curve.text})
            editor = _Editor(document)
            editor.cut(curve.serial, [_Cut(first, points[first]), _Cut(last, points[last])])
            editor.remove(editor.refs((curve.serial,))[1])
            return editor.finish()
    raise SosiError("Delen av grensen finnes ikke lenger, eller den hører til en flate")


def _with_points(curve: Group, *places: NE) -> Group:
    """Grensen med et punkt på hvert av stedene den går gjennom, uten at den deles."""
    for place in places:
        for cut in _cuts_at(curve.coordinates, place)[:1]:
            if not cut.along:
                continue
            if "NØ" not in {t.name for t in curve.tokens if t.kind == "name"}:
                raise SosiError(f"{curve} har høyder, og kan ikke deles ennå")
            eol = "\r\n" if "\r\n" in curve.text else "\n"
            _, after, _ = _around(curve, cut.index)
            rest = curve.text[after:]
            name = "" if rest.startswith("..") else f"..NØ{eol}"
            curve = parse_group(f"{curve.text[:after]}..NØ{eol}{place[0]} {place[1]}{eol}{name}{rest}")
    return curve


def _stretches(points: Sequence[NE], a: NE, b: NE, via: NE) -> Iterable[tuple[int, int]]:
    """Første og siste punktnummer for delene som går mellom stedene, i en av retningene, og innom ``via``."""
    for first, start in enumerate(points):
        if start not in (a, b):
            continue
        end = b if start == a else a
        for last in range(first + 1, len(points)):
            if points[last] == end and via in points[first : last + 1]:
                yield first, last
                break


def _keep_one(document: Document, *numbers: int) -> Document:
    a, b, chosen = numbers[:2], numbers[2:4], numbers[4]
    wanted = _properties(_curve(document, chosen))
    document = _node(_node(document, *a), *b)
    same: dict[tuple[NE, ...], list[Group]] = {}
    for curve in _curves_at(document, a):
        points = _plain(curve.coordinates)
        if {points[0], points[-1]} == {a, b}:
            same.setdefault(min(points, points[::-1]), []).append(curve)
    for curves in same.values():
        if len(curves) < 2:
            continue
        kept = min(curves, key=lambda curve: (_properties(curve) != wanted, curve.serial != chosen))
        editor = _Editor(document)
        for curve in curves:
            if curve is not kept:
                same_way = _plain(curve.coordinates) == _plain(kept.coordinates)
                # Flatene som bruker grensen, viser heretter til den som er igjen.
                editor._parts[curve.serial] = (kept.serial if same_way else -kept.serial,)
                editor.remove(curve.serial)
        return editor.finish()
    raise SosiError("Grensene ligger ikke lenger oppå hverandre")


def _remove_repeats(document: Document, serial: int) -> Document:
    curve = _curve(document, serial)
    points, text = curve.points, curve.text
    if len(set(curve.coordinates)) < 2:
        raise SosiError(f"{curve} har ingen lengde")
    kept, doomed = 0, []
    for number in range(1, len(points)):
        if points[number].ne != points[kept].ne:
            kept = number
        elif points[number].kp is not None and points[kept].kp is None:
            doomed.append(kept)
            kept = number
        else:
            doomed.append(number)
    for number in sorted(doomed, reverse=True):
        stop, _, _ = _around(curve, number)
        end = re.compile(r"[ \t]*(\r?\n)?").match(text, stop).end()
        text = text[: points[number].n_token.start] + text[end:]
    # Et koordinatnavn uten koordinater etter seg skal bort.
    text = re.sub(r"\.\.NØ[HD]?[ \t]*\r?\n\s*(?=\.\.NØ|\Z)", "", text)
    return document.rewrite({document.groups.index(curve): text})


def _move_inside(document: Document, serial: int, north: int, east: int) -> Document:
    surface = document.by_serial.get(serial)
    if surface is None or surface.name != "FLATE" or len(surface.points) != 1:
        raise SosiError(f"Flate {serial} finnes ikke, eller den har ikke ett representasjonspunkt")
    point = surface.points[0]
    index = document.groups.index(surface)
    return document.replace({index: [(point.n_token, str(north)), (point.e_token, str(east))]})


def _loosen(document: Document, serial: int) -> Document:
    group = document.by_serial.get(serial)
    if group is None or group.name not in ("FLATE", "PUNKT"):
        raise SosiError(f"Flate {serial} finnes ikke")
    if group.name == "PUNKT":
        return document  # En annen retting har alt gjort det.
    if len(group.points) != 1:
        raise SosiError(f"{group} har {len(group.points)} representasjonspunkt, skal ha ett")
    return document.rewrite({document.groups.index(group): _as_point(group)}, converted=True)


_STEPS = {
    NODE: _node,
    END: _move_end,
    DELETE: _delete,
    PIECE: _remove_piece,
    DOUBLE: _keep_one,
    REPEATS: _remove_repeats,
    INSIDE: _move_inside,
    LOOSEN: _loosen,
    SNAP: _snap,
    LEGAL: _legal,
}


# Finne fram i dokumentet


def _curve(document: Document, serial: int) -> Group:
    curve = document.by_serial.get(serial)
    if curve is None or curve.name not in CURVES:
        raise SosiError(f"Grense {serial} finnes ikke")
    return curve


def _curves_at(document: Document, place: NE) -> list[Group]:
    """Grensene som har stedet innenfor rektangelet sitt."""
    found = []
    for curve in document.groups:
        if curve.name in CURVES and curve.serial is not None and len(curve.points) > 1:
            (south, west), (north, east) = curve.box
            if south - 1 <= place[0] <= north + 1 and west - 1 <= place[1] <= east + 1:
                found.append(curve)
    return found


def _cuts_at(points: Sequence[NE], place: NE) -> list[_Cut]:
    numbers = [i for i, p in enumerate(points) if p == place]
    if numbers:
        # Et punkt som står to ganger etter hverandre, er ett sted.
        numbers = [i for i in numbers if i - 1 not in numbers]
        return [_Cut(i, place) for i in numbers if any(p != place for p in points[:i]) and any(p != place for p in points[i:])]
    return [
        _Cut(i, place, _dot(a, b, place))
        for i, (a, b) in enumerate(zip(points, points[1:]))
        if a != b and (_on_segment(place, a, b) or _near_segment(place, a, b))
    ]


def _plain(points: Sequence[NE]) -> tuple[NE, ...]:
    return tuple(p for i, p in enumerate(points) if i == 0 or p != points[i - 1])
