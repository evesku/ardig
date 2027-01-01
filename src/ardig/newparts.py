"""Gi bare den nye delen av en grense nye verdier.

Når en grense er flyttet eller tegnet om, er ofte bare en liten del av den ny.
Grensen deles der den nye linjen skiller lag med den gamle. Den nye delen får
fotodatoen og de andre verdiene, og resten beholder sine. IDENT følger den
lengste delen som er som før.

Nye deler som ligger inntil hverandre slås sammen når egenskapene er like, så
grensen ikke blir stykket opp mer for hver justering.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from itertools import pairwise
from math import hypot

from .details import _find
from .properties import set_registration
from .sosi import COORDINATE_NAMES, Document, Group, SosiError, quote
from .split import _Cut, _Editor, _identity, _near_segment, _properties, _splice, set_kp
from .topology import CURVES, LEGAL_END, NE


def register_changes(
    before: Document,
    after: Document,
    serials: Iterable[int],
    values: Mapping[str, str],
    drawn: Mapping[str, str],
) -> Document:
    """Sett verdiene på objektene som er registrert på nytt, men bare på den nye delen av en grense.

    ``drawn`` er egenskaper som i tillegg settes på den nye delen, for eksempel målemetoden.
    """
    whole, new = [], []
    editor, cut = _Editor(after), {}
    for serial in dict.fromkeys(serials):
        old, curve = before.by_serial.get(serial), after.by_serial.get(serial)
        if curve is None:
            continue
        if old is None or curve.name not in CURVES or old.coordinates == curve.coordinates:
            whole.append(serial)
            continue
        runs = _runs(old.coordinates, curve.coordinates)
        if not any(is_new for _, is_new in runs) or not any(curve.values(name) for name in values):
            continue
        if len(runs) == 1 or _has_heights(curve):
            new.append(serial)
        elif not _has_values(curve, values, drawn):
            editor.cut(serial, [_Cut(start, curve.coordinates[start]) for start, _ in runs[1:]])
            parts = editor.refs((serial,))
            cut[serial] = [part for part, (_, is_new) in zip(parts, runs) if not is_new]
            new += [part for part, (_, is_new) in zip(parts, runs) if is_new]
    result = after
    if cut:
        result = _move_identity(editor.finish(), cut)
    result = set_registration(before, result, [*whole, *new], values)
    texts = {}
    if drawn and new:
        wanted = set(new)
        for index, group in enumerate(result.groups):
            if group.serial in wanted and (text := _with_values(group, drawn)) != group.text:
                texts[index] = text
    if texts:
        known, result = result.known_problems, result.rewrite(texts)
        result.known_problems = known
    for serial in new:
        result = _join(result, serial)
    return result


def _runs(old: Sequence[NE], new: Sequence[NE]) -> list[tuple[int, bool]]:
    """Strekningene av den nye linjen som er nye eller som før, med nummeret på det første punktet."""
    segments = list(pairwise(old))
    known = {*segments, *((b, a) for a, b in segments)}
    runs: list[tuple[int, bool]] = []
    for i, (a, b) in enumerate(pairwise(new)):
        if a == b:
            continue
        is_new = (a, b) not in known and not any(
            all(p in (c, d) or _near_segment(p, c, d) for p in (a, b)) for c, d in segments
        )
        if not runs or runs[-1][1] != is_new:
            runs.append((i if runs else 0, is_new))
    return runs


def _has_heights(curve: Group) -> bool:
    """En kurve med høyder kan ikke deles ennå, så da får hele kurven verdiene."""
    return {token.name for token in curve.tokens if token.kind == "name"} & COORDINATE_NAMES.keys() != {"NØ"}


def _has_values(curve: Group, values: Mapping[str, str], drawn: Mapping[str, str]) -> bool:
    """Om grensen har alle verdiene fra før. Da er det ingen grunn til å dele den."""
    return _with_values(curve, drawn) == curve.text and all(
        curve.values(name) in ([], [quote(value)]) for name, value in values.items()
    )


def _with_values(curve: Group, values: Mapping[str, str]) -> str:
    """Teksten med nye verdier for egenskapene grensen har fra før."""
    changes = []
    for path, value in values.items():
        _, _, tokens = _find(curve, path)
        if len(tokens) == 1:
            changes.append((tokens[0].start, tokens[0].end, quote(value)))
    return _splice(curve.text, changes)


def _move_identity(document: Document, cut: Mapping[int, list[int]]) -> Document:
    """La den lengste delen som er som før, ta over IDENT."""
    texts = {}
    for first, kept in cut.items():
        source = document.by_serial[first]
        longest = document.by_serial[max(kept, key=lambda s: _length(document.by_serial[s].coordinates))]
        found = list(_identity(source))
        if longest is source or not found:
            continue
        texts[document.groups.index(source)] = _splice(source.text, found)
        # Egenskapene er ellers de samme, så IDENT skal stå like langt fra den første av dem.
        start = longest.tokens[2].start + found[0][0] - source.tokens[2].start
        rows = "".join(source.text[a:b] for a, b, _ in found)
        texts[document.groups.index(longest)] = longest.text[:start] + rows + longest.text[start:]
    return document.rewrite(texts) if texts else document


def _length(points: Sequence[NE]) -> float:
    return sum(hypot(b[0] - a[0], b[1] - a[1]) for a, b in pairwise(points))


# Slå sammen nye deler


def _join(document: Document, serial: int) -> Document:
    """Slå grensen sammen med like grenser i endene, når ingen andre møtes der."""
    while found := _joinable(document, serial):
        document = _absorb(document, serial, *found)
    return document


def join_boundaries(document: Document, place: NE) -> tuple[Document, int]:
    """Slå sammen de to grensene som møtes ende mot ende på stedet. Gir også serienummeret til grensen.

    Den motsatte av å splitte en grense. Grensene må ha de samme egenskapene og gå rundt de samme flatene.
    Den med IDENT beholder objektet, ellers den med lavest serienummer.
    """
    curves = [document.groups[i] for i in document.groups_at(place) if document.groups[i].name in CURVES]
    if len(curves) != 2 or any(place not in (c.coordinates[0], c.coordinates[-1]) for c in curves):
        raise SosiError("Her møtes ikke to grenser ende mot ende")
    return join_ends_at(document, curves[0].serial, curves[1].serial, place)


def join_ends_at(document: Document, first: int, second: int, place: NE, drop: bool = False) -> tuple[Document, int]:
    """Slå sammen de to grensene som ender på stedet, og gi serienummeret til den som blir igjen.

    Med ``drop`` fjernes punktet på stedet når linjen går rett gjennom det likevel.
    """
    if first == second:
        raise SosiError("Grensen går i ring gjennom punktet, og kan ikke slås sammen ennå")
    curves = [document.by_serial[first], document.by_serial[second]]
    keep, other = sorted(curves, key=lambda c: (not list(_identity(c)), c.serial or 0))
    if not (_is_plain(keep) and _is_plain(other)):
        raise SosiError("Grensene har høyder, kommentarer eller opplysninger på punktene, og kan ikke slås sammen ennå")
    if keep.name != other.name or _properties(keep) != _properties(other):
        raise SosiError("Grensene har ulike egenskaper. Gi dem de samme først")
    users = document.surfaces_by_curve
    if set(users.get(keep.serial, ())) != set(users.get(other.serial, ())):
        raise SosiError("Grensene går rundt ulike flater")
    if any(_many_refs(document.groups[i]) for i in users.get(keep.serial, ())):
        raise SosiError("Flaten har avgrensningen i flere deler, så grensene kan ikke slås sammen ennå")
    points, along = list(keep.coordinates), list(other.coordinates)
    if points[0] == points[-1] or along[0] == along[-1]:
        raise SosiError("En lukket grense kan ikke slås sammen med en annen")
    at_end = points[-1] == place
    if (along[0] == place) != at_end:
        along.reverse()
    joined = points + along[1:] if at_end else along[:-1] + points
    at = joined.index(place, 1)
    if drop and _near_segment(place, joined[at - 1], joined[at + 1]):
        del joined[at]
    loose = {
        curve.coordinates[end]
        for curve in (keep, other)
        for end in (0, -1)
        if curve.points[end].kp == LEGAL_END and curve.coordinates[end] != place
    }
    result = _absorb(document, keep.serial, other.serial, joined)
    for end in (0, -1):
        curve = result.by_serial[keep.serial]
        if curve.coordinates[end] in loose:
            result = set_kp(result, curve, end % len(curve.points), LEGAL_END)
    return result, keep.serial


def _absorb(document: Document, serial: int, other: int, points: list[NE]) -> Document:
    """Skriv grensen med disse punktene, og fjern ``other``, også fra flatene."""
    curve = document.by_serial[serial]
    editor = _Editor(document)
    # Skriv kurven på nytt under det gamle nummeret.
    number = editor.add_curve(points, curve.text[curve.tokens[2].start : _first_coordinate(curve)])
    text = editor._added.pop(number)
    editor._texts[document.groups.index(curve)] = text.replace(f" {number}:", f" {serial}:", 1).replace(
        ".KURVE", f".{curve.name}", 1
    )
    for index in document.surfaces_by_curve.get(serial, ()):
        surface = document.groups[index]
        refs = surface.value_tokens("REF")
        rings = tuple(tuple(ref for ref in ring if abs(ref) != other) for ring in surface.rings)
        editor._texts[index] = _splice(
            surface.text, [(refs[0].start, refs[-1].end, editor._ref_text(rings))]
        )
    editor.remove(other)
    return editor.finish()


def _joinable(document: Document, serial: int) -> tuple[int, list[NE]] | None:
    """En grense som kan slås sammen med denne, og punktene langs begge i retningen til denne."""
    curve = document.by_serial.get(serial)
    if curve is None or not _is_plain(curve):
        return None
    points = list(curve.coordinates)
    if points[0] == points[-1]:
        return None
    for node, at_end in ((points[-1], True), (points[0], False)):
        if curve.points[-1 if at_end else 0].kp == LEGAL_END:
            continue  # Delt uten knutepunkt, så den skal ikke slås sammen.
        others = [document.groups[i] for i in document.groups_at(node) if document.groups[i] is not curve]
        if len(others) != 1:
            continue
        other = others[0]
        if other.serial is None or other.name != curve.name or not _is_plain(other) or list(_identity(other)):
            continue
        along = list(other.coordinates)
        if along[0] == along[-1] or node not in (along[0], along[-1]) or _properties(other) != _properties(curve):
            continue
        users = document.surfaces_by_curve
        if set(users.get(serial, ())) != set(users.get(other.serial, ())):
            continue
        if any(_many_refs(document.groups[i]) for i in users.get(serial, ())):
            continue
        if (along[0] == node) != at_end:
            along.reverse()
        return other.serial, points + along[1:] if at_end else along[:-1] + points
    return None


def _is_plain(curve: Group) -> bool:
    """Om punktene bare er koordinater, med KP i endene. Ellers ville noe gå tapt når kurven skrives på nytt."""
    if curve.name not in CURVES or curve.serial is None or len(curve.points) < 2 or _has_heights(curve):
        return False
    text = curve.text[_first_coordinate(curve) :]
    names = [token for token in curve.tokens if token.kind == "name" and token.start >= _first_coordinate(curve)]
    return "!" not in text and all(token.name in ("NØ", "KP") for token in names) and all(
        point.kp is None for point in curve.points[1:-1]
    )


def _first_coordinate(curve: Group) -> int:
    return next(t.start for t in curve.tokens if t.kind == "name" and t.name in COORDINATE_NAMES)


def _many_refs(surface: Group) -> bool:
    return len([t for t in surface.tokens if t.kind == "name" and t.name == "REF"]) != 1
