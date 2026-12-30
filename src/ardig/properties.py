"""Endring av egenskaper, med reglene i en spesifikasjon kontrollert samtidig.

En endring som bryter en regel blir ikke avvist. Den som redigerer må ofte
innom en ulovlig mellomtilstand, for eksempel når arealtypen endres før
treslaget. Derfor følger regelbruddene med i svaret, og den som kaller
bestemmer hva som skal skje.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date

from .rules import FreeText, Specification, object_value
from .sosi import COORDINATE_NAMES, Document, Group, SosiError, Token, quote, unquote
from .topology import Problem

QUALITY = ("DATAFANGSTMETODE", "NØYAKTIGHET", "SYNBARHET")
"""Rekkefølgen når verdiene står rett etter ..KVALITET, som i eldre filer."""

PROTECTED = {"REF", "OBJTYPE", "KP", *COORDINATE_NAMES}


@dataclass(frozen=True)
class PropertyResult:
    document: Document
    problems: tuple[Problem, ...]
    """Alle regelbrudd objektene har etter endringen."""
    new_problems: tuple[Problem, ...]
    """De av dem som ikke var der fra før."""


def set_properties(
    document: Document,
    serials: int | Iterable[int],
    values: Mapping[str, str],
    specification: Specification | None = None,
) -> PropertyResult:
    """Gi egenskaper på ett eller flere objekter nye verdier. Dokumentet inn endres aldri.

    Alle verdiene settes samlet, så reglene ser bare det ferdige resultatet.
    Egenskapene må finnes på hvert objekt fra før og ha nøyaktig én verdi. Unntaket er
    egenskapene i klassen, som settes inn der de mangler når spesifikasjonen er med.
    """
    wanted = {serials} if isinstance(serials, int) else set(serials)
    if missing := sorted(wanted - document.by_serial.keys()):
        raise SosiError(f"Objekt {missing[0]} finnes ikke")
    indexes = [index for index, group in enumerate(document.groups) if group.serial in wanted]
    texts: dict[str, str] = {}
    for given, value in values.items():
        name = given.lstrip(".").upper()
        if name in PROTECTED:
            raise SosiError(f"{name} kan ikke endres som egenskap")
        if name in texts:
            raise SosiError(f"{name} er oppgitt flere ganger")
        texts[name] = _quoted(document, name, value)

    whole = _with_missing(document, indexes, texts, specification) if specification else document
    result = whole.replace(
        {
            index: [(_value_token(whole.groups[index], name), text) for name, text in texts.items()]
            for index in indexes
        }
    )
    # Egenskaper påvirker ikke geometrien, så kontrollen av flatene gjelder fortsatt.
    result.known_problems = dict(document.known_problems)

    before = after = []
    if specification:
        before, after = (
            [p for i in indexes for p in specification.check_group(d, d.groups[i]) if not p.advisory]
            for d in (document, result)
        )
    return PropertyResult(
        document=result,
        problems=tuple(after),
        new_problems=tuple(problem for problem in after if problem not in before),
    )


def _with_missing(
    document: Document, indexes: Iterable[int], texts: Mapping[str, str], specification: Specification
) -> Document:
    """Sett inn egenskapene i klassen som mangler på objektene, hver etter den som står foran i regelen."""
    eol = "\r\n" if "\r\n" in document.head.text else "\n"
    whole: dict[int, str] = {}
    for index in indexes:
        group = document.groups[index]
        rule = specification.combinations_for(group)
        known = {token.name for token in group.tokens[1:] if token.kind == "name" and token.level == 2}
        rows: dict[int, str] = {}
        before = ""
        for name in rule.properties if rule else ():
            if name in known:
                before = name
            elif name in texts:
                start = _place_after(group, before)
                rows[start] = rows.get(start, "") + f"..{name} {texts[name]}{eol}"
        if rows:
            text = group.text
            for start in sorted(rows, reverse=True):
                text = text[:start] + rows[start] + text[start:]
            whole[index] = text
    return document.rewrite(whole) if whole else document


def free_text(group: Group, name: str) -> str:
    """Friteksten på objektet, eller tom tekst. Den kan være skrevet uten anførselstegn."""
    _, tokens = _text_tokens(group, name)
    if len(tokens) == 1:
        return unquote(tokens[0].text)
    return group.text[tokens[0].start : tokens[-1].end] if tokens else ""


def set_free_text(document: Document, serials: Iterable[int], definition: FreeText, text: str) -> Document:
    """Gi objektene denne friteksten. Egenskapen settes inn der den mangler, og fjernes når teksten er tom."""
    name, text = definition.property, text.strip()
    quoted = _quoted(document, name, text) if text else ""
    eol = "\r\n" if "\r\n" in document.head.text else "\n"
    wanted = set(serials)
    if missing := sorted(wanted - document.by_serial.keys()):
        raise SosiError(f"Objekt {missing[0]} finnes ikke")
    texts: dict[int, str] = {}
    for index, group in enumerate(document.groups):
        if group.serial not in wanted:
            continue
        if definition.object_type and object_value(group, "OBJTYPE") != definition.object_type:
            raise SosiError(f"{group} kan ikke ha {name}. Bare {definition.object_type} kan ha det")
        if free_text(group, name) == text:
            continue
        old = group.text
        row, values = _text_tokens(group, name)
        if row and quoted:
            start, end = (values[0].start, values[-1].end) if values else (row.end, row.end)
            texts[index] = f"{old[:start]}{'' if values else ' '}{quoted}{old[end:]}"
        elif row:
            # Linjeskiftet hører til egenskapen, men ikke en kommentar etter den.
            end = values[-1].end
            blank = re.match(r"[ \t]*\r?\n", old[end:])
            texts[index] = old[: row.start] + old[end + (blank.end() if blank else 0) :]
        else:
            start = _place_after(group, definition.after)
            texts[index] = f"{old[:start]}..{name} {quoted}{eol}{old[start:]}"
    if not texts:
        return document
    result = document.rewrite(texts)
    # Teksten påvirker ikke geometrien, så kontrollen av flatene gjelder fortsatt.
    result.known_problems = dict(document.known_problems)
    if "surfaces_by_curve" in document.__dict__:
        result.surfaces_by_curve = document.surfaces_by_curve
    return result


def with_initials(text: str, initials: str, old: str = "") -> str:
    """Friteksten med initialene til den som skriver foran.

    Har teksten initialer fra før, beholdes de når den bare rettes.
    """
    text = text.strip()
    if not initials or not text:
        return text
    if text == initials:
        return ""  # Bare initialene står igjen.
    before = re.match(r"[A-ZÆØÅ]{2,3} ", old)
    if text.startswith(f"{initials} ") or before and text.startswith(before[0]):
        return text
    return f"{initials} {text}"


def registration_values(
    specification: Specification | None, photo_date: date | None, chosen: Mapping[str, str]
) -> dict[str, str]:
    """Verdiene som skal settes på alt som registreres på nytt. Gir SosiError når en ikke er lovlig."""
    values: dict[str, str] = {}
    if photo_date:
        if not (specification and specification.photo_dates):
            raise SosiError("Fotodato krever en spesifikasjon som sier hvilke datoer som skal settes")
        if photo_date > date.today():
            raise SosiError("Fotodatoen kan ikke være frem i tid")
        values = dict.fromkeys(specification.photo_dates, photo_date.strftime("%Y%m%d"))
    for name, value in chosen.items():
        if not specification or name not in specification.registration:
            raise SosiError(f"{name} står ikke under registrering i spesifikasjonen")
        if value not in specification.codes[name]:
            known = ", ".join(specification.codes[name])
            raise SosiError(f"{name} kan ikke være {value}. Lovlige verdier: {known}")
        values[name] = value
    return values


def set_registration(
    before: Document, after: Document, serials: Iterable[int], new: Mapping[str, str]
) -> Document:
    """Sett verdiene på objektene som er registrert på nytt.

    Bare egenskaper objektet har fra før får ny verdi. En verdi som selve
    endringen har satt, blir stående.
    """
    wanted = set(serials)
    changes: dict[int, list[tuple[Token, str]]] = {}
    for index, group in enumerate(after.groups):
        if group.serial not in wanted:
            continue
        old = before.by_serial.get(group.serial)
        for name, value in new.items():
            values = group.values(name)
            if len(values) == 1 and values != [value] and (old is None or old.values(name) == values):
                changes.setdefault(index, []).append((_value_token(group, name), quote(value)))
    if not changes:
        return after
    result = after.replace(changes)
    result.known_problems = dict(after.known_problems)
    return result


def _quoted(document: Document, name: str, value: str) -> str:
    text = quote(value)
    try:
        text.encode(document.encoding)
    except UnicodeEncodeError:
        raise SosiError(f"{name}: «{value}» kan ikke skrives i tegnsettet til filen") from None
    return text


def _text_tokens(group: Group, name: str) -> tuple[Token | None, list[Token]]:
    """Navnet på egenskapen og verdiene etter det, foran koordinatene."""
    row, values, active = None, [], False
    for token in group.tokens[1:]:
        if token.kind == "name":
            if token.name in COORDINATE_NAMES:
                break
            active = token.level == 2 and token.name == name
            if active and row:
                raise SosiError(f"{group} har {name} flere ganger, så den kan ikke endres")
            row = token if active else row
        elif active:
            values.append(token)
    return row, values


def _place_after(group: Group, name: str) -> int:
    """Der en ny egenskap skal stå: etter denne, og ellers foran ..REF eller koordinatene."""
    names = [token for token in group.tokens[1:] if token.kind == "name" and token.level == 2]
    for token, following in zip(names, names[1:]):
        if token.name == name and token.name not in COORDINATE_NAMES:
            return following.start
    end = next((token for token in names if token.name == "REF" or token.name in COORDINATE_NAMES), None)
    if end is None:
        raise SosiError(f"{group} mangler koordinater")
    return end.start


def _value_token(group: Group, name: str) -> Token:
    """Symbolet med verdien. Egenskaper på enkeltpunkt regnes ikke med."""
    found: list[Token] = []
    names = 0
    active = False
    for token in group.tokens[1:]:
        if token.kind == "name":
            if token.name in COORDINATE_NAMES:
                break
            active = token.name == name
            names += active
        elif active:
            found.append(token)
    if not names:
        raise SosiError(f"{group} har ikke egenskapen {name}")
    if names > 1 or len(found) != 1:
        raise SosiError(f"{group}: {name} må ha nøyaktig én verdi for å kunne endres")
    return found[0]


def group_values(group: Group) -> Iterator[tuple[str, tuple[str, ...]]]:
    """Egenskapene til objektet, uten koordinater og det som står på hvert punkt."""
    found: dict[str, list[str]] = {}
    name, inside = "", False
    for token in group.tokens[1:]:
        if token.kind == "name":
            level = token.level
            if level <= 2:
                inside = token.name in COORDINATE_NAMES or token.name == "REF"
            name = "" if inside else token.name
            if name:
                found.setdefault(name, [])  # ..IDENT har bare underegenskaper, men finnes likevel
        elif name:
            found[name].append(unquote(token.text))
    for part, value in zip(QUALITY, found.get("KVALITET", ())):
        found.setdefault(part, [value])
    for name, values in found.items():
        yield name, tuple(values)
