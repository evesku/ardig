"""Kontroll av objekter mot regler i en YAML-spesifikasjon.

En spesifikasjon er en liste med regler. Hver regel har en type, og typen
bestemmer hvilke andre felt regelen har. En ny regeltype er en klasse som
registreres med ``@rule_type``. Reglene ser på ett objekt om gangen, så etter en
endring er det nok å kontrollere objektet som ble endret.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from importlib import resources
from itertools import product
from pathlib import Path
from typing import Any, Protocol

import yaml

from .sosi import Document, Group
from .topology import Problem


class SpecError(ValueError):
    """Spesifikasjonen er ikke gyldig."""


class Rule(Protocol):
    id: str
    object_type: str

    def check(self, group: Group) -> Iterator[Problem]: ...


RULE_TYPES: dict[str, Callable[[str, str, dict[str, Any]], Rule]] = {}


def rule_type(name: str):
    """Registrer en klasse som regeltype.

    Klassen må ha ``from_yaml(id, objekttype, felt)``, der ``felt`` er resten av
    regelen fra YAML.
    """

    def register(cls):
        if name in RULE_TYPES:
            raise ValueError(f"Regeltypen {name} finnes fra før")
        RULE_TYPES[name] = cls.from_yaml
        return cls

    return register


@dataclass(frozen=True)
class Specification:
    name: str
    version: str
    rules: tuple[Rule, ...]

    def check_group(self, group: Group) -> list[Problem]:
        object_type = _single(group, "OBJTYPE")
        return [
            problem
            for rule in self.rules
            if rule.object_type == object_type
            for problem in rule.check(group)
        ]

    def check(self, document: Document) -> list[Problem]:
        return [problem for group in document.groups for problem in self.check_group(group)]

    def covers(self, group: Group) -> bool:
        """Om minst én regel gjelder for objektet."""
        return _single(group, "OBJTYPE") in {rule.object_type for rule in self.rules}


def load_specification(source: str | Path) -> Specification:
    """Les en spesifikasjon fra en fil, eller en av de innebygde med navn."""
    path = Path(source)
    if path.suffix in (".yaml", ".yml"):
        text = path.read_text(encoding="utf-8")
    else:
        built_in = {
            item.name.removesuffix(".yaml"): item
            for item in resources.files("ardig").joinpath("specs").iterdir()
            if item.name.endswith(".yaml")
        }
        if str(source) not in built_in:
            raise SpecError(
                f"Spesifikasjonen {source} finnes ikke. Innebygde: {', '.join(sorted(built_in))}"
            )
        text = built_in[str(source)].read_text(encoding="utf-8")
    return parse_specification(text)


def parse_specification(text: str) -> Specification:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise SpecError(f"Ugyldig YAML: {error}") from None
    fields = _fields(data, "spesifikasjonen", {"navn", "versjon", "regler"}, {"kilde"})
    if not isinstance(fields["regler"], list) or not fields["regler"]:
        raise SpecError("regler må være en liste med minst én regel")

    rules: list[Rule] = []
    for number, rule in enumerate(fields["regler"], start=1):
        if not isinstance(rule, dict) or not {"id", "type", "objekttype"} <= rule.keys():
            raise SpecError(f"Regel {number} må ha id, type og objekttype")
        rest = dict(rule)
        rule_id, kind, object_type = (str(rest.pop(key)) for key in ("id", "type", "objekttype"))
        if kind not in RULE_TYPES:
            raise SpecError(f"Regel {rule_id}: ukjent type {kind}. Kjente: {', '.join(RULE_TYPES)}")
        if any(rule_id == other.id for other in rules):
            raise SpecError(f"Regel {rule_id} er definert flere ganger")
        rules.append(RULE_TYPES[kind](rule_id, object_type, rest))
    return Specification(str(fields["navn"]), str(fields["versjon"]), tuple(rules))


@rule_type("lovlige_kombinasjoner")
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

    def check(self, group: Group) -> Iterator[Problem]:
        values: list[str] = []
        for name in self.properties:
            value = _single(group, name)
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
            possible = {row[i] for row in self.allowed if row[:i] == before}
            if values[i] not in possible:
                given = " ".join(f"{n} {v}" for n, v in zip(self.properties, before))
                yield Problem(
                    self.id,
                    str(group),
                    f"{name} {values[i]} er ikke lovlig{f' med {given}' if given else ''}. "
                    f"Lovlige verdier: {', '.join(sorted(possible))}",
                )
                return


def _single(group: Group, name: str) -> str | None:
    """Verdien uten anførselstegn, eller None når det ikke er nøyaktig én."""
    values = group.values(name)
    if len(values) != 1:
        return None
    value = values[0]
    if value[0] in "\"'":
        quote = value[0]
        value = value[1:-1].replace(quote * 2, quote)
    return value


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
