"""Kontroll av objekter mot regler i en YAML-spesifikasjon.

En spesifikasjon er en liste med regler. Hver regel har en type, og typen
bestemmer hvilke andre felt regelen har. Pluginer kan legge til nye typer, se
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
    alone: Mapping[str, str] = field(default_factory=dict)
    """Egenskaper grensen får når det ikke er noen flate å kopiere fra."""


@dataclass(frozen=True)
class WorklistDefinition:
    """Flatene brukeren skal gå gjennom én etter én."""

    name: str
    property: str
    values: frozenset[str]


@dataclass(frozen=True)
class FreeText:
    """En egenskap brukeren kan skrive hva som helst i, og som ikke trenger å finnes."""

    property: str
    after: str
    """Egenskapen den settes inn etter når den mangler."""
    object_type: str = ""
    """Den eneste objekttypen som kan ha den. Uten kan alle grupper ha den."""


@dataclass(frozen=True)
class Specification:
    name: str
    version: str
    rules: tuple[Rule, ...]
    codes: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    """Navnene på kodene for hver egenskap, til visning."""
    titles: Mapping[str, str] = field(default_factory=dict)
    """Navn på egenskapene som er lettere å lese, til visning og søk."""
    new_boundary: NewBoundary | None = None
    photo_dates: tuple[str, ...] = ()
    """Egenskapene som skal ha fotodatoen når et objekt er tegnet eller vurdert på nytt."""
    registration: tuple[str, ...] = ()
    """Egenskapene som kan få en fast verdi på alt som endres. Verdiene står i ``codes``."""
    redrawn: Mapping[str, str] = field(default_factory=dict)
    """Egenskapene som settes på den nye delen av en grense, sammen med fotodatoen og ``registration``."""
    worklist: WorklistDefinition | None = None
    new_point: Mapping[str, str] = field(default_factory=dict)
    """Egenskapene et nytt punkt skal ha i tillegg til klassen, der flatene ikke er dannet."""
    free_text: FreeText | None = None
    required: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    """Egenskapene hver objekttype må ha i tillegg til klassen. En underegenskap har navnet
    på den den ligger under foran seg, som ``KVALITET.SYNBARHET``."""
    optional: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    """Tekster hver objekttype kan ha. De kan mangle."""
    not_for: frozenset[str] = frozenset()
    """Datasett spesifikasjonen ikke skal velges for, selv om objekttypene er de samme."""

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
    optional = {
        "kilde", "egenskaper", "koder", "ny_grense", "nytt_punkt", "fotodato", "registrering", "arbeidsliste",
        "fritekst", "paakrevd", "valgfri", "tegnet_paa_nytt", "ikke_for",
    }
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
    titles = fields.get("egenskaper", {})
    if not isinstance(titles, dict):
        raise SpecError("egenskaper må ha et navn for hver egenskap")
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
    not_for = fields.get("ikke_for", [])
    if not isinstance(not_for, list):
        raise SpecError("ikke_for må være en liste med datasett")
    return Specification(
        name=str(fields["navn"]),
        version=str(fields["versjon"]),
        rules=tuple(rules),
        codes=codes,
        titles={str(name).upper(): str(title) for name, title in titles.items()},
        new_boundary=_new_boundary(fields.get("ny_grense")),
        photo_dates=tuple(str(name).upper() for name in dates),
        registration=registration,
        redrawn=_simple_values(fields.get("tegnet_paa_nytt", {}), "tegnet_paa_nytt"),
        worklist=_worklist(fields.get("arbeidsliste")),
        new_point=_simple_values(fields.get("nytt_punkt", {}), "nytt_punkt"),
        free_text=_free_text(fields.get("fritekst")),
        required=_by_type(fields.get("paakrevd", {}), "paakrevd"),
        optional=_by_type(fields.get("valgfri", {}), "valgfri"),
        not_for=frozenset(str(name).upper() for name in not_for),
    )


def dataset(document: Document) -> str | None:
    """Datasettet filen sier den er, som «AR50». None når den ikke sier det.

    Filhodet har det under ..OBJEKTKATALOG. Mangler det, sier ARKARTSTD på flatene
    om de er fra AR50. AR50S er snaumark i AR50.
    """
    if name := object_value(document.head, "KORTNAVN"):
        return name.upper()
    standards = (object_value(group, "ARKARTSTD") for group in document.groups)
    return "AR50" if any(value in ("AR50", "AR50S") for value in standards) else None


def _worklist(data: Any) -> WorklistDefinition | None:
    if data is None:
        return None
    fields = _fields(data, "arbeidsliste", {"navn", "egenskap", "verdier"})
    if not isinstance(fields["egenskap"], str):
        raise SpecError("arbeidsliste: egenskap må være et navn")
    values = _value_set(fields["verdier"], "arbeidsliste: verdier")
    return WorklistDefinition(str(fields["navn"]), fields["egenskap"].upper(), values)


def _free_text(data: Any) -> FreeText | None:
    if data is None:
        return None
    fields = _fields(data, "fritekst", {"egenskap", "etter"}, {"objekttype"})
    if not all(isinstance(value, str) for value in fields.values()):
        raise SpecError("fritekst: egenskap, objekttype og etter må være navn")
    return FreeText(fields["egenskap"].upper(), fields["etter"].upper(), fields.get("objekttype", ""))


def _by_type(data: Any, where: str) -> dict[str, tuple[str, ...]]:
    """Egenskapene for hver objekttype."""
    if not isinstance(data, dict) or not all(isinstance(names, list) for names in data.values()):
        raise SpecError(f"{where} må ha en liste med egenskaper for hver objekttype")
    found = {str(kind): tuple(str(name).upper() for name in names) for kind, names in data.items()}
    for kind, names in found.items():
        if len({name.rpartition(".")[2] for name in names}) < len(names):
            raise SpecError(f"{where}: {kind} har en egenskap flere ganger")
        if any(name.count(".") > 1 for name in names):
            raise SpecError(f"{where}: {kind} kan bare ha ett nivå med underegenskaper")
    return found


def _new_boundary(data: Any) -> NewBoundary | None:
    if data is None:
        return None
    fields = _fields(data, "ny_grense", {"egenskaper"}, {"fra_flaten", "uten_flate"})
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

    alone = _simple_values(fields.get("uten_flate", {}), "ny_grense: uten_flate")
    return NewBoundary(values(properties), tuple(str(name).upper() for name in copied), alone)


def _simple_values(data: Any, where: str) -> dict[str, str]:
    if not isinstance(data, dict):
        raise SpecError(f"{where} må ha én verdi for hver egenskap")
    return {str(name).upper(): _code(value, f"{where}: {name}") for name, value in data.items()}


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
    quick: tuple[tuple[str, ...], ...] = ()
    """Kombinasjoner det er lett å velge i kartvinduet, i den rekkefølgen de skal stå."""

    @classmethod
    def from_yaml(cls, rule_id: str, object_type: str, fields: dict[str, Any]) -> AllowedCombinations:
        where = f"Regel {rule_id}"
        fields = _fields(fields, where, {"egenskaper", "lovlige"}, {"hurtigklasser"})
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
        quick = fields.get("hurtigklasser", [])
        if not isinstance(quick, list) or not all(isinstance(row, list) for row in quick):
            raise SpecError(f"{where}: hurtigklasser må være en liste med kombinasjoner")
        quick = [tuple(_code(value, where) for value in row) for row in quick]
        for row in quick:
            if row not in allowed:
                raise SpecError(f"{where}: hurtigklassen {' '.join(row)} er ikke en lovlig kombinasjon")
        return cls(
            rule_id, object_type, tuple(name.upper() for name in names), frozenset(allowed), tuple(quick)
        )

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
class Difference:
    """Minstearealet når flaten og naboen har samme hovedverdi, men ulik verdi av ``property``."""

    values: frozenset[str]
    """Hovedverdiene dette gjelder for."""
    property: str
    limit: Decimal
    own: frozenset[str] | None
    """Verdiene flaten selv må ha. None er alle."""
    other: frozenset[str] | None
    """Verdiene naboen må ha. None er alle."""

    def applies(self, value: str, own: str | None, other: str | None) -> bool:
        return (
            value in self.values
            and own != other
            and (self.own is None or own in self.own)
            and (self.other is None or other in self.other)
        )


@dataclass(frozen=True)
class MinimumArea:
    """Veiledende minsteareal i dekar, etter verdien av en egenskap.

    ``inside`` har egne grenser for flater som ligger inni andre. Den gjelder når
    alle flatene rundt har en av verdiene der, og flaten selv ikke har det.

    ``differences`` gjelder når alle flatene rundt har samme verdi som flaten, så den
    bare er skilt ut på grunn av andre egenskaper. ``passing`` er verdier det da ses
    bort fra, som veger langs flaten. For hver egenskap gjelder den første som passer.

    ``kept`` er flater som aldri er for små: verdien, og det ``kept_property`` må være.
    """

    id: str
    object_type: str
    property: str
    limits: Mapping[str, Decimal]
    inside: Mapping[str, Decimal]
    differences: tuple[Difference, ...] = ()
    passing: frozenset[str] = frozenset()
    kept_property: str = ""
    kept: Mapping[str, frozenset[str]] = field(default_factory=dict)

    @classmethod
    def from_yaml(cls, rule_id: str, object_type: str, fields: dict[str, Any]) -> MinimumArea:
        where = f"Regel {rule_id}"
        fields = _fields(fields, where, {"egenskap", "daa"}, {"inni", "naboer", "unntak"})
        if not isinstance(fields["egenskap"], str):
            raise SpecError(f"{where}: egenskap må være et navn")
        near = _fields(fields.get("naboer", {"grenser": []}), f"{where}: naboer", {"grenser"}, {"se_bort_fra"})
        if not isinstance(near["grenser"], list):
            raise SpecError(f"{where}: grenser må være en liste")
        kept = _fields(fields.get("unntak", {"egenskap": "", "for": {}}), f"{where}: unntak", {"egenskap", "for"})
        if not isinstance(kept["egenskap"], str) or not isinstance(kept["for"], dict):
            raise SpecError(f"{where}: unntak må ha navnet på en egenskap, og verdier under for")
        return cls(
            rule_id,
            object_type,
            fields["egenskap"].upper(),
            _limits(fields["daa"], f"{where}: daa"),
            _limits(fields.get("inni", {}), f"{where}: inni"),
            tuple(_difference(entry, f"{where}: grense {n}") for n, entry in enumerate(near["grenser"], start=1)),
            _value_set(near.get("se_bort_fra", []), f"{where}: se_bort_fra"),
            kept["egenskap"].upper(),
            {_code(v, where): _value_set(codes, f"{where}: unntak") for v, codes in kept["for"].items()},
        )

    def check(self, document: Document, group: Group) -> Iterator[Problem]:
        value = object_value(group, self.property)
        if group.name != "FLATE" or value not in self.limits:
            return
        if value in self.kept and object_value(group, self.kept_property) in self.kept[value]:
            return
        try:
            area = surface_area(document, group) / 1000
        except SosiError:
            return  # Ødelagt geometri blir meldt av kontrollen av flater.
        limit, why = self.limits[value], ""
        possible = [difference.limit for difference in self.differences if value in difference.values]
        if area >= max([limit, *possible]):
            return
        neighbours = _neighbours(document, group)
        around = {object_value(other, self.property) if other else None for other in neighbours}
        if value not in self.inside and around and around <= self.inside.keys():
            limit = min(limit, *(self.inside[other] for other in around))
        elif value in around and around <= {value, *self.passing}:
            same = [other for other in neighbours if other and object_value(other, self.property) == value]
            if limits := [limit for other in same for limit in self._difference_limits(value, group, other)]:
                limit, why = min(limits), f" når flatene rundt har samme {self.property}"
        if area < limit:
            yield Problem(
                self.id,
                str(group),
                f"{_number(area.quantize(Decimal('0.01')))} daa er under minstearealet på {_number(limit)} daa{why}",
                advisory=True,
            )

    def _difference_limits(self, value: str, group: Group, other: Group) -> Iterator[Decimal]:
        """Grensen for hver egenskap som skiller flaten fra naboen."""
        seen = set()
        for difference in self.differences:
            name = difference.property
            if name not in seen and difference.applies(value, object_value(group, name), object_value(other, name)):
                seen.add(name)
                yield difference.limit


def _neighbours(document: Document, surface: Group) -> list[Group | None]:
    """Flatene langs ytre grense. None der det ikke er noen flate."""
    found: dict[int | None, Group | None] = {}
    for ref in surface.rings[0]:
        others = [document.groups[i] for i in document.surfaces_by_curve.get(abs(ref), ())]
        found.update({other.serial: other for other in others if other.serial != surface.serial} or {None: None})
    return list(found.values())


def _difference(data: Any, where: str) -> Difference:
    data = _fields(data, where, {"verdi", "egenskap", "daa"}, {"er", "nabo"})
    if not isinstance(data["egenskap"], str):
        raise SpecError(f"{where}: egenskap må være et navn")
    return Difference(
        _value_set(data["verdi"], f"{where}: verdi"),
        data["egenskap"].upper(),
        _limit(data["daa"], f"{where}: daa"),
        _value_set(data["er"], f"{where}: er") if "er" in data else None,
        _value_set(data["nabo"], f"{where}: nabo") if "nabo" in data else None,
    )


def _value_set(data: Any, where: str) -> frozenset[str]:
    """Én verdi eller en liste med verdier."""
    return frozenset(_code(value, where) for value in (data if isinstance(data, list) else [data]))


def _limits(data: Any, where: str) -> dict[str, Decimal]:
    if not isinstance(data, dict):
        raise SpecError(f"{where} må ha ett tall for hver verdi")
    return {_code(value, where): _limit(limit, where) for value, limit in data.items()}


def _limit(limit: Any, where: str) -> Decimal:
    if isinstance(limit, bool) or not isinstance(limit, (int, float)) or not 0 < limit < float("inf"):
        raise SpecError(f"{where}: {limit!r} må være et tall over 0")
    return Decimal(str(limit))


def _number(value: Decimal) -> str:
    return str(value).replace(".", ",")


BUILT_IN_RULE_TYPES: dict[str, RuleFactory] = {
    "lovlige_kombinasjoner": AllowedCombinations.from_yaml,
    "minsteareal": MinimumArea.from_yaml,
}


def coded(code: str, name: str | None) -> str:
    """Koden slik den står i filen, med navnet bak, som «23 (Innmarksbeite)». Bare koden når den ikke har noe navn."""
    return f"{code} ({name})" if name and name != code else code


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
