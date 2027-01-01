"""Egenskapene et objekt har i tillegg til klassen: datoer, opphav, metode, kvalitet og informasjon.

Spesifikasjonen sier hvilke som er påkrevd for hver objekttype, og hvilke tekster
som er valgfrie. En som mangler kan settes inn, også en underegenskap, som skrives ``KVALITET.SYNBARHET``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import NamedTuple

from .properties import _place_after, _quoted, free_text, group_values, set_free_text
from .rules import Specification, object_value
from .sosi import COORDINATE_NAMES, Document, Group, SosiError, Token, quote, unquote

NUMBER, DATE, CODE, TEXT = "tall", "dato", "kode", "tekst"
LONGEST = 255
"""Så mange tegn kan en tekst ha i FKB (T255)."""


def required_properties(specification: Specification | None, group: Group) -> tuple[str, ...]:
    return specification.required.get(object_value(group, "OBJTYPE") or "", ()) if specification else ()


def optional_properties(specification: Specification | None, group: Group) -> tuple[str, ...]:
    return specification.optional.get(object_value(group, "OBJTYPE") or "", ()) if specification else ()


def leaf(path: str) -> str:
    """Navnet på egenskapen, uten den den ligger under."""
    return path.rpartition(".")[2]


def kind_of(specification: Specification, path: str) -> str:
    name = leaf(path)
    if any(path in names for names in specification.optional.values()):
        return TEXT
    return CODE if name in specification.codes else DATE if name in specification.photo_dates else NUMBER


def detail(group: Group, path: str) -> str:
    """Verdien slik den står i filen, eller tom tekst når egenskapen mangler.

    Står alt på én linje, som ``..KVALITET 24 200``, leses verdien etter plassen.
    """
    _, row, values = _find(group, path)
    if not row and (line := _one_line(group, path)) is not None:
        return line
    if len(values) == 1:
        return unquote(values[0].text)
    return group.text[values[0].start : values[-1].end] if values else ""


class _Row(NamedTuple):
    key: str
    """Stien til egenskapen, med nummer bak når den står flere ganger: ``INFORMASJON#2``."""
    above: Token | None
    """Egenskapen den ligger under."""
    name: Token
    values: list[Token]


def other_properties(group: Group, menu: Iterable[str]) -> dict[str, str]:
    """Egenskapene i filen som ikke er i menyen, i samme rekkefølge som der.

    En egenskap i ``menu`` er likevel med når den står flere ganger, for da viser ikke
    menyen den. Geometrien, altså ..REF og koordinatene, er ikke med.
    """
    rows, menu = _rows(group), set(menu)
    several = {row.key.partition("#")[0] for row in rows if "#" in row.key}
    return {row.key: _plain(row.values) for row in rows if row.key.partition("#")[0] not in menu - several}


def edit_properties(document: Document, serials: Iterable[int], values: Mapping[str, str]) -> Document:
    """Gi egenskaper som står i filen nye verdier, med nøklene fra ``other_properties``. Dokumentet inn endres aldri.

    Verdien skrives som den er, uten kontroll. En egenskap uten tekst fjernes. Objekter
    som ikke har egenskapen, er urørt, men minst ett av dem må ha den.
    """
    wanted = set(serials)
    if missing := sorted(wanted - document.by_serial.keys()):
        raise SosiError(f"Objekt {missing[0]} finnes ikke")
    result = document
    for key, text in values.items():
        key, text, texts, found = key.upper(), text.strip(), {}, False
        if key == "OBJTYPE" and not text:
            raise SosiError("OBJTYPE kan ikke være tom")
        for index, group in enumerate(result.groups):
            row = next((row for row in _rows(group) if row.key == key), None) if group.serial in wanted else None
            if row:
                found = True
                if text != _plain(row.values):
                    texts[index] = _with_text(result, group, row, text) if text else _without_row(group, row)
        if not found:
            raise SosiError(f"Ingen av objektene har egenskapen {key}")
        if texts:
            result = result.rewrite(texts)
    if result is not document:
        _keep_geometry(document, result)
    return result


def add_property(document: Document, serials: Iterable[int], name: str, text: str) -> Document:
    """Sett inn en egenskap objektene ikke har, med et hvilket som helst navn. Dokumentet inn endres aldri.

    ``KVALITET.SYNBARHET`` blir en underegenskap. Objekter som har egenskapen fra før, er urørt.
    """
    path, text = name.strip().lstrip(".").upper(), text.strip()
    if not path:
        raise SosiError("Skriv navnet på egenskapen")
    if not re.fullmatch(r"[^\W\d][\w-]*(\.[^\W\d][\w-]*)?", path):
        raise SosiError(f"«{name.strip()}» kan ikke være navn på en egenskap. Bruk bokstaver, tall, _ og -")
    if {"REF", "KP", *COORDINATE_NAMES} & set(path.split(".")):
        raise SosiError(f"{path} hører til geometrien, og kan ikke legges til her")
    if not text:
        raise SosiError(f"Skriv en verdi for {path}")
    wanted = set(serials)
    if missing := sorted(wanted - document.by_serial.keys()):
        raise SosiError(f"Objekt {missing[0]} finnes ikke")
    value = _quoted(document, leaf(path), text)
    texts = {}
    for index, group in enumerate(document.groups):
        if group.serial in wanted:
            if not _find(group, path)[1]:
                texts[index] = _with_detail(document, group, path, value, ())
    if not texts:
        raise SosiError(f"{path} finnes fra før. Endre verdien i feltet i stedet")
    result = document.rewrite(texts)
    _keep_geometry(document, result)
    return result


def _rows(group: Group) -> list[_Row]:
    """Egenskapene til objektet, uten geometrien. En som bare samler andre under seg, er ikke med."""
    path: list[Token] = []
    rows: list[_Row] = []
    count: dict[str, int] = {}
    parents: set[Token] = set()
    inside = False
    for token in group.tokens[1:]:
        if token.kind == "name":
            if token.level <= 2:
                inside = token.name in COORDINATE_NAMES or token.name == "REF"
            path = [*path[: token.level - 2], token]
            if not inside:
                key = ".".join(part.name for part in path)
                count[key] = count.get(key, 0) + 1
                above = path[-2] if len(path) > 1 else None
                parents |= {above} if above else set()
                rows.append(_Row(key if count[key] == 1 else f"{key}#{count[key]}", above, token, []))
        elif not inside and rows:
            rows[-1].values.append(token)
    return [row for row in rows if row.values or row.name not in parents]


def _plain(values: list[Token]) -> str:
    """Én verdi uten anførselstegn. Flere på samme egenskap står som i filen."""
    return unquote(values[0].text) if len(values) == 1 else " ".join(token.text for token in values)


def _with_text(document: Document, group: Group, row: _Row, text: str) -> str:
    old = group.text
    # Bare en egenskap som har flere verdier fra før, som ..KVALITET dig 200 0, deles ved mellomrom.
    parts = re.findall(r'"(?:[^"]|"")*"|\S+', text) if len(row.values) > 1 else [quote(text)]
    value = " ".join(_quoted(document, row.name.name, unquote(part)) for part in parts)
    start, end = (row.values[0].start, row.values[-1].end) if row.values else (row.name.end, row.name.end)
    return f"{old[:start]}{'' if row.values else ' '}{value}{old[end:]}"


def _without_row(group: Group, row: _Row) -> str:
    """Er den alene under en annen egenskap, fjernes den også."""
    tokens, first = group.tokens, row.name
    if row.above and not any(other.above == row.above for other in _rows(group) if other.key != row.key):
        at = tokens.index(row.above)
        first = row.above if tokens[at + 1] == row.name else first
    return _cut(group.text, first.start, row.values[-1].end)


def _cut(text: str, start: int, end: int) -> str:
    # Linjeskiftet hører til egenskapen, men ikke en kommentar etter den.
    blank = re.match(r"[ \t]*\r?\n", text[end:])
    return text[:start] + text[end + (blank.end() if blank else 0) :]


def _keep_geometry(before: Document, after: Document) -> None:
    """Egenskaper påvirker ikke geometrien, så kontrollen av flatene gjelder fortsatt."""
    after.known_problems = dict(before.known_problems)
    if "surfaces_by_curve" in before.__dict__:
        after.surfaces_by_curve = before.surfaces_by_curve


def shown(kind: str, value: str) -> str:
    """Verdien slik brukeren leser og skriver den. En dato er 31.12.2026."""
    if kind == DATE and (found := re.fullmatch(r"(\d{4})(\d\d)(\d\d)(\d{6})?", value)):
        return f"{found[3]}.{found[2]}.{found[1]}"
    return value


def parsed(specification: Specification, path: str, text: str) -> str:
    """Verdien slik den skal stå i filen. Gir SosiError når den ikke er lovlig."""
    name, kind, text = leaf(path), kind_of(specification, path), text.strip()
    if kind == TEXT:
        if len(text) > LONGEST:
            raise SosiError(f"{name} kan ha høyst {LONGEST} tegn, og har {len(text)}")
        return text
    if not text:
        raise SosiError(f"{name} er påkrevd og kan ikke være tom")
    if kind == CODE:
        if text not in specification.codes[name]:
            raise SosiError(f"{name} kan ikke være {text}. Lovlige verdier: {', '.join(specification.codes[name])}")
        return text
    if kind == NUMBER:
        if not re.fullmatch(r"[0-9]{1,6}", text) or not int(text):
            raise SosiError(f"{name} må være et helt tall over 0")
        return str(int(text))
    for pattern, form in ((r"\d{1,2}\.\d{1,2}\.\d{4}", "%d.%m.%Y"), (r"\d{8}", "%Y%m%d")):
        if re.fullmatch(pattern, text, re.ASCII):
            try:
                day = datetime.strptime(text, form).date()
            except ValueError:
                break
            if day > date.today():
                raise SosiError(f"{name} kan ikke være frem i tid")
            return f"{day:%Y%m%d}".zfill(8)
    raise SosiError(f"{name} må være en dato, som 31.12.2026")


def editable_properties(specification: Specification | None, group: Group) -> tuple[str, ...]:
    """Alt som kan fylles ut på objektet: de påkrevde, friteksten og de valgfrie."""
    text = specification.free_text if specification else None
    own = (text.property,) if text and text.object_type in ("", object_value(group, "OBJTYPE")) else ()
    return required_properties(specification, group) + own + optional_properties(specification, group)


def missing_required(specification: Specification, group: Group) -> bool | None:
    """Om en påkrevd egenskap mangler, også i klassen. None når ingenting er påkrevd for objektet."""
    rule = specification.combinations_for(group)
    paths = (*(rule.properties if rule else ()), *required_properties(specification, group))
    return any(not detail(group, path) for path in paths) if paths else None


def _one_line(group: Group, path: str) -> str | None:
    """Verdien når egenskapen over har alt på én linje, som ``..KVALITET 24 200``. Ellers None.

    Da kan underegenskapen verken settes inn eller endres.
    """
    above, _, _ = _find(group, path)
    if above is None:
        return None
    after = group.tokens[group.tokens.index(above) + 1 :]
    if not after or after[0].kind == "name":
        return None
    return " ".join(dict(group_values(group)).get(leaf(path), ()))


@dataclass(frozen=True)
class Filling:
    """Hva som skjer med én egenskap når mange objekter fylles ut samtidig."""

    path: str
    value: str
    change: tuple[int, ...]
    """Serienumrene til objektene som får verdien."""
    kept: int = 0
    """Antall som har en annen verdi, og beholder den."""
    replaced: int = 0
    """Antall av ``change`` som hadde en annen verdi fra før."""
    locked: int = 0
    """Antall som ikke kan endres, fordi egenskapene står på én linje i filen."""


def plan_details(
    document: Document,
    serials: Iterable[int],
    values: Mapping[str, str],
    specification: Specification,
    overwrite: bool = False,
) -> list[Filling]:
    """Hvem som får hver verdi. Objekter som ikke kan ha egenskapen, hoppes over.

    Uten ``overwrite`` får bare de som mangler en verdi. Gir SosiError når en verdi ikke er lovlig.
    """
    groups = [document.by_serial[serial] for serial in serials]
    free = specification.free_text.property if specification.free_text else None
    plan = []
    for path, text in values.items():
        value = text.strip() if path == free else parsed(specification, path, text)
        change, kept, replaced, locked = [], 0, 0, 0
        for group in groups:
            if path not in editable_properties(specification, group):
                continue
            old = free_text(group, path) if path == free else detail(group, path)
            if old == value:
                continue
            if old and not overwrite:
                kept += 1
                continue
            if path != free and _one_line(group, path) is not None:
                locked += 1
                continue
            change.append(group.serial)
            replaced += bool(old)
        plan.append(Filling(path, value, tuple(change), kept, replaced, locked))
    return plan


def set_details(
    document: Document, serials: Iterable[int], values: Mapping[str, str], specification: Specification
) -> Document:
    """Sett egenskapene på objektene, og sett inn dem som mangler. Dokumentet inn endres aldri.

    En valgfri tekst fjernes når den er tom.
    """
    wanted = set(serials)
    if missing := sorted(wanted - document.by_serial.keys()):
        raise SosiError(f"Objekt {missing[0]} finnes ikke")
    result = document
    free = specification.free_text
    for given, text in values.items():
        name = given.upper()
        if free and name == free.property:
            result = set_free_text(result, wanted, free, text)
            continue
        texts: dict[int, str] = {}
        for index, group in enumerate(result.groups):
            if group.serial not in wanted:
                continue
            paths = required_properties(specification, group) + optional_properties(specification, group)
            path = next((path for path in paths if name in (path, leaf(path))), None)
            if path is None:
                raise SosiError(f"{name} kan ikke settes på {group}")
            value = parsed(specification, path, text)
            if detail(group, path) != value:
                before = paths[: paths.index(path)]
                texts[index] = (
                    _with_detail(result, group, path, _quoted(result, leaf(path), value), before)
                    if value
                    else _without_detail(group, path)
                )
        if texts:
            result = result.rewrite(texts)
    if result is not document:
        _keep_geometry(document, result)
    return result


def _find(group: Group, path: str) -> tuple[Token | None, Token | None, list[Token]]:
    """Egenskapen den ligger under, selve navnet og verdiene. Egenskaper på enkeltpunkt regnes ikke med."""
    parent, _, name = path.rpartition(".")
    above = row = None
    inside, active, values = not parent, False, []
    for token in group.tokens[1:]:
        if token.kind != "name":
            if active:
                values.append(token)
            continue
        if token.name in COORDINATE_NAMES:
            break
        if parent and token.level == 2:
            inside = token.name == parent
            above = token if inside else above
        active = inside and token.name == name and token.level == (3 if parent else 2)
        if active and row:
            raise SosiError(f"{group} har {name} flere ganger, så den kan ikke endres")
        row = token if active else row
    return above, row, values


def _with_detail(document: Document, group: Group, path: str, value: str, before: tuple[str, ...]) -> str:
    """Teksten til objektet med den nye verdien. ``before`` er egenskapene den skal stå etter."""
    old, eol = group.text, "\r\n" if "\r\n" in document.head.text else "\n"
    above, row, values = _find(group, path)
    if row:
        start, end = (values[0].start, values[-1].end) if values else (row.end, row.end)
        return f"{old[:start]}{'' if values else ' '}{value}{old[end:]}"
    parent, _, name = path.rpartition(".")
    if above is None:
        # Etter den nærmeste foran som finnes, og ellers foran ..REF eller koordinatene.
        names = [other.partition(".")[0] for other in before]
        known = {token.name for token in group.tokens[1:] if token.kind == "name" and token.level == 2}
        start = _place_after(group, next((other for other in reversed(names) if other in known), ""))
        text = f"..{parent}{eol}...{name} {value}{eol}" if parent else f"..{name} {value}{eol}"
        return f"{old[:start]}{text}{old[start:]}"
    after = group.tokens[group.tokens.index(above) + 1 :]
    if after and after[0].kind != "name":
        raise SosiError(f"{group} har {parent} på én linje, så {name} kan ikke settes inn")
    start = next(token.start for token in after if token.kind == "name" and token.level <= 2)
    return f"{old[:start]}...{name} {value}{eol}{old[start:]}"


def _without_detail(group: Group, path: str) -> str:
    _, row, values = _find(group, path)
    return _cut(group.text, row.start, values[-1].end)
