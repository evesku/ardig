"""Kontroll av objekter mot regler i en YAML-spesifikasjon.

En spesifikasjon er en liste med regler. Hver regel har en type, og typen
bestemmer hvilke andre felt regelen har. Utvidelser kan legge til nye typer, se
``ardig.extensions``. Reglene vurderer ett objekt om gangen, men kan slå opp i
dokumentet. En regel for en flate kan bruke kurvene rundt den og naboflatene.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from importlib import resources
from itertools import product
from pathlib import Path
from typing import Any, Protocol

import yaml

from .sosi import Document, Group, SosiError, unquote
from .topology import Problem, surface_area


class SpecError(ValueError):
    """Spesifikasjonen er ikke gyldig."""


class Rule(Protocol):
    id: str
    object_type: str

    def check(self, document: Document, group: Group) -> Iterator[Problem]: ...


RuleFactory = Callable[[str, str, dict[str, Any]], Rule]
"""Lager en regel av id, objekttype og resten av feltene fra YAML."""


class SpecSource(Protocol):
    """En fil med en spesifikasjon: en ``Path`` eller en ressurs i en pakke."""

    def read_text(self, encoding: str | None = None) -> str: ...


@dataclass(frozen=True)
class NewBoundary:
    """Egenskapene en ny grense skal ha når en flate deles."""

    properties: Mapping[str, str | Mapping[str, str]]
    from_surface: tuple[str, ...] = ()
    """Egenskaper som kopieres fra flaten som deles."""


@dataclass(frozen=True)
class Specification:
    name: str
    version: str
    rules: tuple[Rule, ...]
    codes: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    """Navnene på kodene for hver egenskap, til visning."""
    new_boundary: NewBoundary | None = None
    photo_dates: tuple[str, ...] = ()
    """Egenskapene som skal ha fotodatoen når et objekt er tegnet eller vurdert på nytt."""
    registration: tuple[str, ...] = ()
    """Egenskapene som kan få en fast verdi på alt som endres. Verdiene står i ``codes``."""

    def combinations_for(self, group: Group) -> AllowedCombinations | None:
        """Regelen som sier hvilke verdier objektet kan ha sammen."""
        object_type = object_value(group, "OBJTYPE")
        for rule in self.rules:
            if isinstance(rule, AllowedCombinations) and rule.object_type == object_type:
                return rule
        return None

    def check_group(self, document: Document, group: Group) -> list[Problem]:
        object_type = object_value(group, "OBJTYPE")
        return [
            problem
            for rule in self.rules
            if rule.object_type == object_type
            for problem in rule.check(document, group)
        ]

    def check(self, document: Document) -> list[Problem]:
        return [problem for group in document.groups for problem in self.check_group(document, group)]

    def covers(self, group: Group) -> bool:
        """Om minst én regel gjelder for objektet."""
        return object_value(group, "OBJTYPE") in {rule.object_type for rule in self.rules}


def load_specification(
    source: str | Path,
    rule_types: Mapping[str, RuleFactory] | None = None,
    named: Mapping[str, SpecSource] | None = None,
) -> Specification:
    """Les en spesifikasjon fra en YAML-fil, eller en av dem med navn.

    Uten de to siste argumentene brukes bare det som følger med ARDig.
    """
    named = built_in_specifications() if named is None else named
    if Path(source).suffix in (".yaml", ".yml"):
        file: SpecSource = Path(source)
    elif str(source) in named:
        file = named[str(source)]
    else:
        raise SpecError(f"Spesifikasjonen {source} finnes ikke. Kjente: {', '.join(sorted(named))}")
    return parse_specification(file.read_text(encoding="utf-8"), rule_types)


def built_in_specifications() -> dict[str, SpecSource]:
    return {
        item.name.removesuffix(".yaml"): item
        for item in resources.files("ardig").joinpath("specs").iterdir()
        if item.name.endswith(".yaml")
    }


def parse_specification(
    text: str, rule_types: Mapping[str, RuleFactory] | None = None
) -> Specification:
    rule_types = BUILT_IN_RULE_TYPES if rule_types is None else rule_types
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise SpecError(f"Ugyldig YAML: {error}") from None
    optional = {"kilde", "koder", "ny_grense", "fotodato", "registrering"}
    fields = _fields(data, "spesifikasjonen", {"navn", "versjon", "regler"}, optional)
    if not isinstance(fields["regler"], list) or not fields["regler"]:
        raise SpecError("regler må være en liste med minst én regel")

    rules: list[Rule] = []
    for number, rule in enumerate(fields["regler"], start=1):
        if not isinstance(rule, dict) or not {"id", "type", "objekttype"} <= rule.keys():
            raise SpecError(f"Regel {number} må ha id, type og objekttype")
        rest = dict(rule)
        rule_id, kind, object_type = (str(rest.pop(key)) for key in ("id", "type", "objekttype"))
        if kind not in rule_types:
            raise SpecError(f"Regel {rule_id}: ukjent type {kind}. Kjente: {', '.join(rule_types)}")
        if any(rule_id == other.id for other in rules):
            raise SpecError(f"Regel {rule_id} er definert flere ganger")
        rules.append(rule_types[kind](rule_id, object_type, rest))
    codes = _codes(fields.get("koder", {}))
    dates = fields.get("fotodato", [])
    if not isinstance(dates, list):
        raise SpecError("fotodato må være en liste med egenskaper")
    registration = fields.get("registrering", [])
    if not isinstance(registration, list):
        raise SpecError("registrering må være en liste med egenskaper")
    registration = tuple(str(name).upper() for name in registration)
    for name in registration:
        if not codes.get(name):
            raise SpecError(f"registrering: {name} må ha verdier under koder")
    return Specification(
        name=str(fields["navn"]),
        version=str(fields["versjon"]),
        rules=tuple(rules),
        codes=codes,
        new_boundary=_new_boundary(fields.get("ny_grense")),
        photo_dates=tuple(str(name).upper() for name in dates),
        registration=registration,
    )


def _new_boundary(data: Any) -> NewBoundary | None:
    if data is None:
        return None
    fields = _fields(data, "ny_grense", {"egenskaper"}, {"fra_flaten"})
    properties, copied = fields["egenskaper"], fields.get("fra_flaten", [])
    if not isinstance(properties, dict) or not isinstance(copied, list):
        raise SpecError("ny_grense må ha egenskaper med verdier, og fra_flaten må være en liste")

    def values(part: dict, inner: bool = False) -> dict:
        return {
            str(name).upper(): values(value, True)
            if isinstance(value, dict) and not inner
            else _code(value, f"ny_grense: {name}")
            for name, value in part.items()
        }

    return NewBoundary(values(properties), tuple(str(name).upper() for name in copied))


def _codes(data: Any) -> dict[str, dict[str, str]]:
    if not isinstance(data, dict) or not all(isinstance(names, dict) for names in data.values()):
        raise SpecError("koder må ha navn på kodene for hver egenskap")
    return {
        str(name).upper(): {_code(code, f"koder: {name}"): str(label) for code, label in names.items()}
        for name, names in data.items()
    }


@dataclass(frozen=True)
class AllowedCombinations:
    """Verdiene i et sett egenskaper må sammen utgjøre en lovlig kombinasjon."""

    id: str
    object_type: str
    properties: tuple[str, ...]
    allowed: frozenset[tuple[str, ...]]

    @classmethod
    def from_yaml(cls, rule_id: str, object_type: str, fields: dict[str, Any]) -> AllowedCombinations:
        where = f"Regel {rule_id}"
        fields = _fields(fields, where, {"egenskaper", "lovlige"})
        names, rows = fields["egenskaper"], fields["lovlige"]
        if not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names):
            raise SpecError(f"{where}: egenskaper må være en liste med navn")
        if not isinstance(rows, list) or not rows:
            raise SpecError(f"{where}: lovlige må være en liste med kombinasjoner")
        allowed: set[tuple[str, ...]] = set()
        for row in rows:
            if not isinstance(row, list) or len(row) != len(names):
                raise SpecError(f"{where}: {row} må ha én verdi for hver av {', '.join(names)}")
            options = [
                [_code(value, where) for value in (cell if isinstance(cell, list) else [cell])]
                for cell in row
            ]
            for combination in product(*options):
                if combination in allowed:
                    raise SpecError(f"{where}: {' '.join(combination)} er ført opp flere ganger")
                allowed.add(combination)
        return cls(rule_id, object_type, tuple(name.upper() for name in names), frozenset(allowed))

    def check(self, document: Document, group: Group) -> Iterator[Problem]:
        values: list[str] = []
        for name in self.properties:
            value = object_value(group, name)
            if value is None:
                count = len(group.values(name))
                found = "mangler" if count == 0 else f"har {count} verdier, skal ha én"
                yield Problem(self.id, str(group), f"{name} {found}")
            else:
                values.append(value)
        if len(values) < len(self.properties) or tuple(values) in self.allowed:
            return

        # Finn den første egenskapen som ikke passer med dem foran.
        for i, name in enumerate(self.properties):
            before = tuple(values[:i])
            possible = self.options(before)
            if values[i] not in possible:
                given = " ".join(f"{n} {v}" for n, v in zip(self.properties, before))
                yield Problem(
                    self.id,
                    str(group),
                    f"{name} {values[i]} er ikke lovlig{f' med {given}' if given else ''}. "
                    f"Lovlige verdier: {', '.join(possible)}",
                )
                return

    def options(self, before: Sequence[str]) -> list[str]:
        """Lovlige verdier for den neste egenskapen, når de foran har disse verdiene."""
        count = len(before)
        return sorted({row[count] for row in self.allowed if row[:count] == tuple(before)})

    def complete(self, chosen: Sequence[str], wanted: Sequence[str | None]) -> list[str | None]:
        """Fyll ut verdiene etter ``chosen``, som må være lovlige sammen.

        En verdi i ``wanted`` beholdes når den er lovlig, og når bare én verdi er
        mulig blir den valgt. Resten blir None fra den første som må velges.
        """
        values: list[str | None] = list(chosen)
        while len(values) < len(self.properties):
            options = self.options(values)
            if wanted[len(values)] in options:
                values.append(wanted[len(values)])
            elif len(options) == 1:
                values += options
            else:
                values += [None] * (len(self.properties) - len(values))
        return values


@dataclass(frozen=True)
class MinimumArea:
    """Veiledende minsteareal i dekar, etter verdien av en egenskap.

    ``inside`` har egne grenser for flater som ligger inni andre. Den gjelder når
    alle flatene rundt har en av verdiene der, og flaten selv ikke har det.
    """

    id: str
    object_type: str
    property: str
    limits: Mapping[str, Decimal]
    inside: Mapping[str, Decimal]

    @classmethod
    def from_yaml(cls, rule_id: str, object_type: str, fields: dict[str, Any]) -> MinimumArea:
        where = f"Regel {rule_id}"
        fields = _fields(fields, where, {"egenskap", "daa"}, {"inni"})
        if not isinstance(fields["egenskap"], str):
            raise SpecError(f"{where}: egenskap må være et navn")
        return cls(
            rule_id,
            object_type,
            fields["egenskap"].upper(),
            _limits(fields["daa"], f"{where}: daa"),
            _limits(fields.get("inni", {}), f"{where}: inni"),
        )

    def check(self, document: Document, group: Group) -> Iterator[Problem]:
        value = object_value(group, self.property)
        if group.name != "FLATE" or value not in self.limits:
            return
        try:
            area = surface_area(document, group) / 1000
        except SosiError:
            return  # Ødelagt geometri blir meldt av kontrollen av flater.
        if area >= max(self.limits[value], *self.inside.values(), 0):
            return
        limit = self.limits[value]
        around = _values_around(document, group, self.property) if value not in self.inside else set()
        if around and around <= self.inside.keys():
            limit = min(self.inside[other] for other in around)
        if area < limit:
            yield Problem(
                self.id,
                str(group),
                f"{_number(area.quantize(Decimal('0.01')))} daa er under minstearealet på {_number(limit)} daa",
                advisory=True,
            )


def _values_around(document: Document, surface: Group, name: str) -> set[str | None]:
    """Verdiene til flatene langs ytre grense. None der det ikke er noen flate."""
    values: set[str | None] = set()
    for ref in surface.rings[0]:
        others = [document.groups[i] for i in document.surfaces_by_curve.get(abs(ref), ())]
        found = {object_value(other, name) for other in others if other.serial != surface.serial}
        values |= found or {None}
    return values


def _limits(data: Any, where: str) -> dict[str, Decimal]:
    if not isinstance(data, dict):
        raise SpecError(f"{where} må ha ett tall for hver verdi")
    limits = {}
    for value, limit in data.items():
        if isinstance(limit, bool) or not isinstance(limit, (int, float)) or not 0 < limit < float("inf"):
            raise SpecError(f"{where}: {limit!r} må være et tall over 0")
        limits[_code(value, where)] = Decimal(str(limit))
    return limits


def _number(value: Decimal) -> str:
    return str(value).replace(".", ",")


BUILT_IN_RULE_TYPES: dict[str, RuleFactory] = {
    "lovlige_kombinasjoner": AllowedCombinations.from_yaml,
    "minsteareal": MinimumArea.from_yaml,
}


def object_value(group: Group, name: str) -> str | None:
    """Verdien uten anførselstegn, eller None når det ikke er nøyaktig én."""
    values = group.values(name)
    return unquote(values[0]) if len(values) == 1 else None


def _code(value: Any, where: str) -> str:
    # Desimaltall, ja/nei og datoer tolkes av YAML og ville mistet skrivemåten.
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise SpecError(f"{where}: verdien {value!r} må være et heltall eller stå i anførselstegn")
    return str(value)


def _fields(data: Any, where: str, required: set[str], optional: set[str] = frozenset()) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise SpecError(f"{where}: ventet navngitte felt")
    if missing := required - data.keys():
        raise SpecError(f"{where}: mangler {', '.join(sorted(missing))}")
    if unknown := data.keys() - required - optional:
        raise SpecError(f"{where}: ukjente felt {', '.join(sorted(map(str, unknown)))}")
    return data
