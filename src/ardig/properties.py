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
    Egenskapene må finnes på hvert objekt fra før og ha nøyaktig én verdi.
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
        text = quote(value)
        try:
            text.encode(document.encoding)
        except UnicodeEncodeError:
            raise SosiError(f"{name}: «{value}» kan ikke skrives i tegnsettet til filen") from None
        texts[name] = text

    result = document.replace(
        {
            index: [(_value_token(document.groups[index], name), text) for name, text in texts.items()]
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
