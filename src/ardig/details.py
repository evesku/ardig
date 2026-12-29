"""Egenskapene et objekt må ha i tillegg til klassen: datoer, opphav, metode og kvalitet.

Spesifikasjonen sier hvilke som er påkrevd for hver objekttype. En som mangler
kan settes inn, også en underegenskap, som skrives ``KVALITET.SYNBARHET``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from datetime import date, datetime

from .properties import _place_after, _quoted
from .rules import Specification, object_value
from .sosi import COORDINATE_NAMES, Document, Group, SosiError, Token, unquote

NUMBER, DATE, CODE = "tall", "dato", "kode"


def required_properties(specification: Specification | None, group: Group) -> tuple[str, ...]:
    return specification.required.get(object_value(group, "OBJTYPE") or "", ()) if specification else ()


def leaf(path: str) -> str:
    """Navnet på egenskapen, uten den den ligger under."""
    return path.rpartition(".")[2]


def kind_of(specification: Specification, path: str) -> str:
    name = leaf(path)
    return CODE if name in specification.codes else DATE if name in specification.photo_dates else NUMBER


def detail(group: Group, path: str) -> str:
    """Verdien slik den står i filen, eller tom tekst når egenskapen mangler."""
    _, _, values = _find(group, path)
    return unquote(values[0].text) if len(values) == 1 else " ".join(token.text for token in values)


def shown(kind: str, value: str) -> str:
    """Verdien slik brukeren leser og skriver den. En dato er 31.12.2026."""
    if kind == DATE and (found := re.fullmatch(r"(\d{4})(\d\d)(\d\d)(\d{6})?", value)):
        return f"{found[3]}.{found[2]}.{found[1]}"
    return value


def parsed(specification: Specification, path: str, text: str) -> str:
    """Verdien slik den skal stå i filen. Gir SosiError når den ikke er lovlig."""
    name, kind, text = leaf(path), kind_of(specification, path), text.strip()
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


def set_details(
    document: Document, serials: Iterable[int], values: Mapping[str, str], specification: Specification
) -> Document:
    """Sett påkrevde egenskaper på objektene, og sett inn dem som mangler. Dokumentet inn endres aldri."""
    wanted = set(serials)
    if missing := sorted(wanted - document.by_serial.keys()):
        raise SosiError(f"Objekt {missing[0]} finnes ikke")
    result = document
    for given, text in values.items():
        name = given.upper()
        texts: dict[int, str] = {}
        for index, group in enumerate(result.groups):
            if group.serial not in wanted:
                continue
            paths = required_properties(specification, group)
            path = next((path for path in paths if name in (path, leaf(path))), None)
            if path is None:
                raise SosiError(f"{name} er ikke en påkrevd egenskap på {group}")
            value = parsed(specification, path, text)
            if detail(group, path) != value:
                before = paths[: paths.index(path)]
                texts[index] = _with_detail(result, group, path, _quoted(result, leaf(path), value), before)
        if texts:
            result = result.rewrite(texts)
    if result is not document:
        # Egenskaper påvirker ikke geometrien, så kontrollen av flatene gjelder fortsatt.
        result.known_problems = dict(document.known_problems)
        if "surfaces_by_curve" in document.__dict__:
            result.surfaces_by_curve = document.surfaces_by_curve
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
