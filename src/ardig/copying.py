"""Kopier egenskaper fra en gruppe til andre, også mellom punkt, kurver og flater.

Verdiene kopieres slik de står i filen, og egenskaper som mangler på målet settes inn.
Unntaket er dem spesifikasjonen bare har for andre objekttyper, som ARTYPE på en grense.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from .details import _find, _with_detail, leaf, optional_properties, required_properties
from .properties import PROTECTED
from .rules import Specification, coded, object_value
from .sosi import COORDINATE_NAMES, Document, Group, SosiError, Token, unquote

OWN = {*PROTECTED, "IDENT", "LOKALID", "NAVNEROM", "VERSJONID", "OPPDATERINGSDATO", "LTEMA", "AREAL"}
"""Det som sier hvilken gruppe det er, og som aldri kan være likt på to av dem."""


@dataclass(frozen=True)
class Copyable:
    """En egenskap på gruppen det kopieres fra."""

    path: str
    value: str
    """Slik brukeren leser den, med koden først."""
    now: tuple[str, ...]
    """Verdiene på hver av gruppene det kopieres til. Tom tekst der egenskapen mangler."""
    obstacle: str
    """Hvorfor den ikke kan kopieres. Tom når den kan."""
    usual: bool
    """Om den er en del av klassen eller påkrevd, og ikke en tekst som gjelder bare ett sted."""


def copyable(
    document: Document, source: int, targets: Iterable[int], specification: Specification | None
) -> list[Copyable]:
    """Alle egenskapene på gruppen, i samme rekkefølge som i filen."""
    group, others = _group(document, source), [_group(document, serial) for serial in targets]
    found = []
    for path, rows in _properties(group).items():
        obstacles = (_obstacle(group, path, rows, other, specification) for other in others)
        found.append(
            Copyable(
                path,
                _shown(path, rows, specification),
                tuple(_shown(path, _properties(other).get(path, []), specification) for other in others),
                next(filter(None, obstacles), ""),
                all(path in _usual(specification, other) for other in others),
            )
        )
    return found


def copy_properties(
    document: Document, source: int, targets: Iterable[int], paths: Iterable[str], specification: Specification | None
) -> Document:
    """Gi gruppene de samme verdiene som kilden. Dokumentet inn endres aldri."""
    group, wanted = _group(document, source), set(targets) - {source}
    if not wanted:
        raise SosiError("Velg en annen gruppe å kopiere til enn den det kopieres fra")
    for serial in sorted(wanted):
        _group(document, serial)
    rows = _properties(group)
    names = list(rows)
    chosen = {_path(path, group, names) for path in paths}
    result = document
    for place, path in enumerate(names):
        if path not in chosen:
            continue
        text = " ".join(token.text for token in rows[path][0])
        texts: dict[int, str] = {}
        for index, target in enumerate(result.groups):
            if target.serial not in wanted:
                continue
            if obstacle := _obstacle(group, path, rows[path], target, specification):
                raise SosiError(f"{path} kan ikke kopieres til .{target.name} {target.serial}: {obstacle}")
            old = _properties(target).get(path)
            if not old or [token.text for token in old[0]] != [token.text for token in rows[path][0]]:
                texts[index] = _with_detail(result, target, path, text, tuple(names[:place]))
        if texts:
            result = result.rewrite(texts)
    if result is not document:
        # Egenskaper påvirker ikke geometrien, så kontrollen av flatene gjelder fortsatt.
        result.known_problems = dict(document.known_problems)
        if "surfaces_by_curve" in document.__dict__:
            result.surfaces_by_curve = document.surfaces_by_curve
    return result


def _group(document: Document, serial: int) -> Group:
    if serial not in document.by_serial:
        raise SosiError(f"Objekt {serial} finnes ikke")
    return document.by_serial[serial]


def _path(given: str, group: Group, names: Sequence[str]) -> str:
    """Hele navnet på egenskapen, som ``KVALITET.SYNBARHET`` for ``synbarhet``."""
    name = given.lstrip(".").upper()
    found = [path for path in names if path == name] or [path for path in names if leaf(path) == name]
    if len(found) != 1:
        raise SosiError(f".{group.name} {group.serial} har {'flere' if found else 'ikke'} {name}")
    return found[0]


def _properties(group: Group) -> dict[str, list[list[Token]]]:
    """Verdiene til hver egenskap, én liste for hver gang den står der. Uten geometrien."""
    rows: list[tuple[str, list[Token]]] = []
    path: list[str] = []
    inside = False
    for token in group.tokens[1:]:
        if token.kind == "name":
            if token.level <= 2:
                inside = token.name in COORDINATE_NAMES or token.name == "REF"
            path = [*path[: token.level - 2], token.name]
            if not inside:
                rows.append((".".join(path), []))
        elif not inside and rows:
            rows[-1][1].append(token)
    parents = {name.rpartition(".")[0] for name, _ in rows}
    found: dict[str, list[list[Token]]] = {}
    for name, values in rows:
        # ..KVALITET har bare underegenskaper, og de står for seg.
        if values or name not in parents:
            found.setdefault(name, []).append(values)
    return found


def _shown(path: str, rows: list[list[Token]], specification: Specification | None) -> str:
    codes = specification.codes.get(leaf(path), {}) if specification else {}
    texts = [" ".join(unquote(token.text) for token in values) for values in rows]
    return ", ".join(coded(text, codes.get(text)) for text in texts)


def _usual(specification: Specification | None, group: Group) -> tuple[str, ...]:
    rule = specification.combinations_for(group) if specification else None
    return (*(rule.properties if rule else ()), *required_properties(specification, group))


def _known(specification: Specification | None, group: Group) -> set[str]:
    """Egenskapene spesifikasjonen har for objekttypen."""
    names = {*_usual(specification, group), *optional_properties(specification, group)}
    text = specification.free_text if specification else None
    if text and object_value(group, "OBJTYPE") == text.object_type:
        names.add(text.property)
    return names


def _obstacle(
    source: Group, path: str, rows: list[list[Token]], target: Group, specification: Specification | None
) -> str:
    """Hvorfor egenskapen ikke kan kopieres til gruppen, eller tom tekst."""
    top, _, below = path.partition(".")
    if top in OWN:
        return "gjelder bare denne gruppen"
    if len(rows) > 1:
        return "står flere ganger"
    if not rows[0]:
        return "har ingen verdi"
    if "." in below:
        return "ligger for dypt"
    codes = specification.codes.get(leaf(path)) if specification else None
    value = " ".join(unquote(token.text) for token in rows[0])
    known = path in _known(specification, target)
    if codes and known and value not in codes:
        return "koden er ikke i kodelisten"
    old = _properties(target)
    if path not in old and not known and path in _known(specification, source):
        return f"finnes ikke på {object_value(target, 'OBJTYPE') or f'.{target.name}'}"
    if len(old.get(path, ())) > 1:
        return "står flere ganger på målet"
    if any(name.startswith(f"{path}.") for name in old) or below and top in old:
        return f"{top} er skrevet på en annen måte på målet"
    try:
        _find(target, path)
    except SosiError:
        return "står flere ganger på målet"
    return ""
