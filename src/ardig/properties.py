"""Endring av egenskaper, med reglene i en spesifikasjon kontrollert samtidig.

En endring som bryter en regel blir ikke avvist. Den som redigerer må ofte
innom en ulovlig mellomtilstand, for eksempel når arealtypen endres før
treslaget. Derfor følger regelbruddene med i svaret, og den som kaller
bestemmer hva som skal skje.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date

from .rules import Specification
from .sosi import COORDINATE_NAMES, Document, Group, SosiError, Token, quote
from .topology import Problem

PROTECTED = {"REF", "OBJTYPE", "KP", *COORDINATE_NAMES}


@dataclass(frozen=True)
class PropertyResult:
    document: Document
    problems: tuple[Problem, ...]
    """Alle regelbrudd objektet har etter endringen."""
    new_problems: tuple[Problem, ...]
    """De av dem som ikke var der fra før."""


def set_properties(
    document: Document,
    serial: int,
    values: Mapping[str, str],
    specification: Specification | None = None,
) -> PropertyResult:
    """Gi egenskaper på et objekt nye verdier. Dokumentet inn endres aldri.

    Alle verdiene settes samlet, så reglene ser bare det ferdige resultatet.
    Egenskapene må finnes på objektet fra før og ha nøyaktig én verdi.
    """
    old = document.by_serial.get(serial)
    if old is None:
        raise SosiError(f"Objekt {serial} finnes ikke")
    index = document.groups.index(old)
    changes: dict[str, tuple[Token, str]] = {}
    for given, value in values.items():
        name = given.lstrip(".").upper()
        if name in PROTECTED:
            raise SosiError(f"{name} kan ikke endres som egenskap")
        if name in changes:
            raise SosiError(f"{name} er oppgitt flere ganger")
        text = quote(value)
        try:
            text.encode(document.encoding)
        except UnicodeEncodeError:
            raise SosiError(f"{name}: «{value}» kan ikke skrives i tegnsettet til filen") from None
        changes[name] = (_value_token(old, name), text)

    result = document.replace({index: changes.values()})
    # Egenskaper påvirker ikke geometrien, så kontrollen av flatene gjelder fortsatt.
    result.known_problems = dict(document.known_problems)

    before = after = []
    if specification:
        before = [p for p in specification.check_group(document, old) if not p.advisory]
        after = [p for p in specification.check_group(result, result.groups[index]) if not p.advisory]
    return PropertyResult(
        document=result,
        problems=tuple(after),
        new_problems=tuple(problem for problem in after if problem not in before),
    )


def set_photo_date(
    before: Document, after: Document, serials: Iterable[int], names: Iterable[str], photo_date: date
) -> Document:
    """Sett fotodatoen på objektene som er registrert på nytt.

    Bare egenskaper objektet har fra før får ny verdi. En dato som selve
    endringen har satt, blir stående.
    """
    if photo_date > date.today():
        raise SosiError("Fotodatoen kan ikke være frem i tid")
    names, wanted, text = tuple(names), set(serials), photo_date.strftime("%Y%m%d")
    changes: dict[int, list[tuple[Token, str]]] = {}
    for index, group in enumerate(after.groups):
        if group.serial not in wanted:
            continue
        old = before.by_serial.get(group.serial)
        for name in names:
            values = group.values(name)
            if len(values) == 1 and values != [text] and (old is None or old.values(name) == values):
                changes.setdefault(index, []).append((_value_token(group, name), text))
    if not changes:
        return after
    result = after.replace(changes)
    result.known_problems = dict(after.known_problems)
    return result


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
