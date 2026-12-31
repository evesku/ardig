"""Tapsfri lesing og redigering av SOSI-filer.

Teksten i filen er fasiten. Leseren deler den i symboler og husker hvor hvert
symbol står. En endring bytter bare ut de symbolene som faktisk endres, så
kommentarer, ukjente egenskaper, rekkefølge og linjeskift blir stående urørt.

Hver gruppe har sin egen del av teksten. En endring tolker bare de gruppene på
nytt som endres, og resten deles med dokumentet før endringen.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from functools import cached_property
from pathlib import Path
from typing import NamedTuple

ENCODINGS = {
    "UTF-8": "utf-8",
    "ISO8859-1": "iso8859-1",
    "ISO8859-10": "iso8859-10",
    "ANSI": "cp1252",
    "DOSN8": "cp865",
}
COORDINATE_NAMES = {"NØ": 2, "NØH": 3, "NØD": 3}

_TOKEN = re.compile(
    r"""(?P<space>\s+)
      | (?P<comment>![^\n]*)
      | (?P<string>"(?:[^"\n]|"")*"|'(?:[^'\n]|'')*')
      | (?P<bad>["'])
      | (?P<name>\.+[^\W\d][^\s!]*)
      | (?P<value>[^\s!]+)""",
    re.VERBOSE,
)
_REF = re.compile(r"\s+|(?P<open>\()|(?P<close>\))|:(?P<ref>-?\d+)(?!\d)")


FARTHEST = 100_000_000
"""Meter fra origo i koordinatsystemet."""


class SosiError(ValueError):
    """Filen kan ikke tolkes sikkert."""


def unquote(text: str) -> str:
    """Verdien uten anførselstegn rundt."""
    mark = text[0]
    return text[1:-1].replace(mark * 2, mark) if mark in "\"'" else text


def quote(value: str) -> str:
    """Verdien slik den skal stå i filen, med anførselstegn bare når det trengs."""
    if re.search(r"[\x00-\x1f\x85\u2028\u2029]", value):
        raise SosiError("En verdi kan ikke ha linjeskift eller andre styretegn")
    if re.fullmatch(r"[^\s!.:&()\"'][^\s!&\"']*", value):
        return value
    return '"' + value.replace('"', '""') + '"'


# Token og Point lages i hundretusener når en fil leses. NamedTuple er mye raskere enn dataclass.


class Token(NamedTuple):
    kind: str
    text: str
    start: int
    """Plassen i teksten til gruppen."""
    line: int

    @property
    def end(self) -> int:
        return self.start + len(self.text)

    @property
    def level(self) -> int:
        """Antall prikker foran navnet, 0 for verdier."""
        return len(self.text) - len(self.text.lstrip(".")) if self.kind == "name" else 0

    @property
    def name(self) -> str:
        return self.text.lstrip(".").upper()


class Point(NamedTuple):
    """Ett koordinatpunkt, i filens egne heltall (før ENHET og ORIGO-NØ)."""

    n: int
    e: int
    n_token: Token
    e_token: Token
    kp: int | None = None

    @property
    def ne(self) -> tuple[int, int]:
        return self.n, self.e


@dataclass(frozen=True)
class Group:
    """En SOSI-gruppe, for eksempel ``.KURVE 1:``."""

    name: str
    serial: int | None
    tokens: tuple[Token, ...]
    text: str
    """Alt fra gruppenavnet til neste gruppe, også kommentarer."""

    def _values(self, name: str) -> Iterator[Token]:
        active = False
        for token in self.tokens[1:]:
            if token.kind == "name":
                active = token.name == name
            elif active:
                yield token

    def values(self, name: str) -> list[str]:
        """Verdiene til en egenskap, slik de står i filen."""
        return [token.text for token in self._values(name)]

    def value_tokens(self, name: str) -> list[Token]:
        return list(self._values(name))

    @cached_property
    def points(self) -> tuple[Point, ...]:
        if self.name != "HODE" and self.values("ENHET"):
            raise SosiError(f"{self}: egen ENHET på gruppenivå støttes ikke")
        points: list[Point] = []
        size = 0  # antall tall per punkt i det aktive koordinatelementet
        pending: list[Token] = []
        attribute: str | None = None  # egenskap på punktet, gjelder ut linjen
        line = 0
        for token in self.tokens[1:]:
            if token.line != line:
                line, attribute = token.line, None
            if token.kind == "name":
                if pending:
                    raise SosiError(f"{self}: ufullstendig koordinat")
                if token.level <= 2:
                    size = COORDINATE_NAMES.get(token.name, 0)
                    attribute = None
                else:
                    attribute = token.name
            elif size and attribute is None:
                pending.append(token)
                if len(pending) == size:
                    points.append(self._point(pending))
                    pending = []
            elif size and attribute == "KP" and points:
                last = points[-1]
                try:
                    points[-1] = Point(*last.ne, last.n_token, last.e_token, int(token.text))
                except ValueError:
                    raise SosiError(f"{self}: ...KP {token.text} er ikke et heltall") from None
        if pending:
            raise SosiError(f"{self}: ufullstendig koordinat")
        return tuple(points)

    @cached_property
    def coordinates(self) -> tuple[tuple[int, int], ...]:
        return tuple(point.ne for point in self.points)

    @cached_property
    def box(self) -> tuple[tuple[int, int], tuple[int, int]]:
        """Det sørvestre og det nordøstre hjørnet av rektangelet rundt punktene."""
        norths, easts = zip(*self.coordinates)
        return (min(norths), min(easts)), (max(norths), max(easts))

    def _point(self, tokens: list[Token]) -> Point:
        try:
            return Point(int(tokens[0].text), int(tokens[1].text), tokens[0], tokens[1])
        except ValueError:
            raise SosiError(f"{self}: koordinaten {tokens[0].text} {tokens[1].text} er ikke heltall") from None

    @cached_property
    def rings(self) -> tuple[tuple[int, ...], ...]:
        """Referansene i ..REF: ytre avgrensning først, deretter én liste per øy.

        Negativt tall betyr at kurven brukes mot sin egen retning.
        """
        text = " ".join(self.values("REF"))
        outer: list[int] = []
        holes: list[list[int]] = []
        inside = False
        position = 0
        while position < len(text):
            match = _REF.match(text, position)
            if not match:
                raise SosiError(f"{self}: forstår ikke ..REF ved «{text[position:position + 20]}»")
            if match["open"] or match["close"]:
                if inside == bool(match["open"]):
                    raise SosiError(f"{self}: ubalanserte parenteser i ..REF")
                inside = not inside
                if inside:
                    holes.append([])
            elif match["ref"]:
                (holes[-1] if inside else outer).append(int(match["ref"]))
            position = match.end()
        if inside:
            raise SosiError(f"{self}: ubalanserte parenteser i ..REF")
        return tuple(tuple(ring) for ring in (outer, *holes) if ring or holes)

    def __str__(self) -> str:
        return f".{self.name}" + ("" if self.serial is None else f" {self.serial}")


def _curves_around(group: Group) -> set[int]:
    """Serienumrene til kurvene rundt en flate. Andre grupper har ingen."""
    return {abs(ref) for ring in group.rings for ref in ring} if group.name == "FLATE" else set()


REMOVED = Group("", None, (), "")
"""Står på plassen til en gruppe som er fjernet, så de andre beholder numrene sine."""


class Document:
    """En SOSI-fil. Uforanderlig: hver endring gir et nytt dokument."""

    def __init__(self, text: str, encoding: str = "utf-8"):
        self.encoding = encoding
        self._prefix, self.groups = _parse_groups(text)
        if not self.groups or self.groups[0].name != "HODE":
            raise SosiError("Filen starter ikke med .HODE")
        if self.groups[-1].name != "SLUTT":
            raise SosiError("Filen mangler .SLUTT og kan være avkortet")
        self.by_serial: dict[int, Group] = {}
        for group in self.groups[1:]:
            if group.serial is None:
                continue
            if group.serial in self.by_serial:
                raise SosiError(f"Serienummer {group.serial} er brukt flere ganger")
            self.by_serial[group.serial] = group
        self._places = _Places(self.groups)
        self._earlier_surfaces: tuple[dict[int, tuple[int, ...]], dict[int, Group]] = {}, {}
        """``surfaces_by_curve`` fra et tidligere dokument, og gruppene som var annerledes der."""
        # Kjente feil per flate (gruppenummer), fylt ut av ardig.topology.
        self.known_problems: dict[int, tuple] = {}

    @cached_property
    def text(self) -> str:
        return self._prefix + "".join(group.text for group in self.groups)

    @classmethod
    def from_bytes(cls, data: bytes) -> Document:
        match = re.search(rb"^[ \t]*\.\.TEGNSETT[ \t]+([^\s!]+)", data, re.MULTILINE)
        if not match:
            raise SosiError("..TEGNSETT mangler i filhodet")
        name = match[1].decode("ascii", "replace").strip("\"'").upper()
        if name not in ENCODINGS:
            raise SosiError(f"Tegnsettet {name} støttes ikke")
        try:
            return cls(data.decode(ENCODINGS[name]), ENCODINGS[name])
        except UnicodeDecodeError as error:
            raise SosiError(f"Filen er ikke gyldig {name}: {error}") from None

    @classmethod
    def read(cls, path: str | Path) -> Document:
        return cls.from_bytes(Path(path).read_bytes())

    def to_bytes(self) -> bytes:
        return self.text.encode(self.encoding)

    def write(self, path: str | Path) -> None:
        Path(path).write_bytes(self.to_bytes())

    @property
    def head(self) -> Group:
        return self.groups[0]

    @cached_property
    def unit(self) -> Decimal:
        unit = self._head_numbers("ENHET", 1)[0]
        if unit <= 0:
            raise SosiError("ENHET i filhodet mangler eller er ugyldig")
        return unit

    @cached_property
    def origin(self) -> tuple[Decimal, Decimal]:
        if not self.head.values("ORIGO-NØ"):
            return Decimal(0), Decimal(0)
        n, e = self._head_numbers("ORIGO-NØ", 2)
        return n, e

    def _head_numbers(self, name: str, count: int) -> list[Decimal]:
        values = self.head.values(name)
        try:
            numbers = [Decimal(value) for value in values]
        except InvalidOperation:
            numbers = []
        if len(numbers) != count or not all(number.is_finite() for number in numbers):
            raise SosiError(f"{name} i filhodet mangler eller er ugyldig")
        return numbers

    def check(self) -> None:
        """Les koordinatene og referansene i hele filen. Ellers leses de først når de trengs,
        og en feil i filen dukker opp midt i arbeidet."""
        # Ingen koordinatsystemer går så langt. Et slikt tall er en skade, og det går tom for minne på det.
        farthest = int((FARTHEST + max(map(abs, self.origin))) / self.unit)
        for group in self.groups[1:]:
            if any(abs(point.n) > farthest or abs(point.e) > farthest for point in group.points):
                raise SosiError(f"{group}: en koordinat ligger langt utenfor kartet")
            if group.name == "FLATE":
                _ = group.rings

    def to_world(self, ne: tuple[int, int]) -> tuple[Decimal, Decimal]:
        """Fra filens heltall til koordinater i koordinatsystemet."""
        return self.origin[0] + ne[0] * self.unit, self.origin[1] + ne[1] * self.unit

    def from_world(self, n: Decimal | str, e: Decimal | str) -> tuple[int, int]:
        """Til filens heltall. Avrunder til nærmeste enhet."""
        return (
            int(((Decimal(n) - self.origin[0]) / self.unit).to_integral_value()),
            int(((Decimal(e) - self.origin[1]) / self.unit).to_integral_value()),
        )

    def groups_at(self, ne: tuple[int, int]) -> list[int]:
        """Numrene på gruppene som har et punkt på nøyaktig dette stedet.

        Representasjonspunkt i flater regnes ikke med.
        """
        return self._places.find(self.groups, ne)

    @cached_property
    def surfaces_by_curve(self) -> dict[int, tuple[int, ...]]:
        """Fra serienummeret til en kurve til gruppenumrene på flatene som bruker den."""
        known, old = self._earlier_surfaces
        result, new = dict(known), dict(enumerate(self.groups))
        if known:
            # Bare gruppene som er endret siden da, må leses.
            new = {index: self.groups[index] for index in sorted(old)}
            for index, group in old.items():
                for serial in _curves_around(group):
                    result[serial] = tuple(i for i in result[serial] if i != index)
        for index, group in new.items():
            for serial in _curves_around(group):
                result[serial] = tuple(sorted((*result.get(serial, ()), index)))
        for group in old.values():
            for serial in _curves_around(group):
                if not result.get(serial, True):
                    del result[serial]
        self._earlier_surfaces = {}, {}
        return result

    def replace(self, changes: Mapping[int, Iterable[tuple[Token, str]]]) -> Document:
        """Bytt ut verdier i gruppene med disse numrene. Resten beholdes tegn for tegn.

        Navn, serienummer og ..REF kan ikke endres på denne måten.
        """
        groups = list(self.groups)
        for index, group_changes in changes.items():
            old = groups[index]
            parts: list[str] = []
            position = 0
            for token, new_text in sorted(group_changes, key=lambda change: change[0].start):
                parts += [old.text[position:token.start], new_text]
                position = token.end
            parts.append(old.text[position:])
            new = _same_group(old, "".join(parts))
            if new.values("REF") != old.values("REF"):
                raise SosiError(f"{old}: endringen gjelder mer enn verdier")
            groups[index] = new
        result = self._changed(groups, changes)
        if "surfaces_by_curve" in self.__dict__:
            result.surfaces_by_curve = self.surfaces_by_curve
        return result

    def rewrite(
        self,
        texts: Mapping[int, str],
        added: Iterable[str] = (),
        removed: Iterable[int] = (),
        converted: bool = False,
    ) -> Document:
        """Bytt ut hele teksten til grupper, legg til nye rett før .SLUTT, og fjern andre.

        Navn og serienummer på gruppene som finnes kan ikke endres. Med
        ``converted`` kan et punkt likevel bli en flate, eller omvendt. De beholder
        også gruppenummeret sitt, og derfor blir REMOVED stående der en gruppe
        er fjernet, til filen leses på nytt.
        """
        groups = list(self.groups)
        for index, text in texts.items():
            groups[index] = _same_group(groups[index], text, converted)
        removed = set(removed)
        for index in removed:
            if groups[index].serial is None:
                raise SosiError(f"{groups[index]} kan ikke fjernes")
            groups[index] = REMOVED
        first = len(groups) - 1
        new = [parse_group(text) for text in added]
        groups[first:first] = new
        if any(not group.text.endswith("\n") for group in groups[first:-1]) or (
            new and not "".join(group.text for group in groups[:first]).endswith("\n")
        ):
            raise SosiError("En gruppe må slutte med linjeskift")
        serials = {group.serial for group in new}
        if None in serials or len(serials) < len(new) or serials & self.by_serial.keys():
            raise SosiError("Nye grupper må ha egne serienumre")
        result = self._changed(groups, {*texts, *removed, *range(first, first + len(new))})
        if converted:
            # Punkt i flater er ikke med i registeret, så det må bygges på nytt.
            result._places = _Places(result.groups)
        return result

    def _changed(self, groups: list[Group], changed: Iterable[int]) -> Document:
        """Et dokument der bare gruppene med disse numrene er nye."""
        result = object.__new__(Document)
        result.encoding = self.encoding
        result._prefix = self._prefix
        result.groups = tuple(groups)
        result.by_serial = self.by_serial | {
            groups[i].serial: groups[i] for i in changed if groups[i].serial is not None
        }
        for i in changed:
            if groups[i] is REMOVED:
                result.by_serial.pop(self.groups[i].serial, None)
        result._places = self._places.after_change(result.groups, changed)
        result.known_problems = {}
        known, old = self._earlier_surfaces
        if "surfaces_by_curve" in self.__dict__:
            known, old = self.surfaces_by_curve, {}
        # En ny gruppe står der .SLUTT sto før, og den hadde ingen kurver.
        before = {i: self.groups[i] if i < len(self.groups) else REMOVED for i in changed}
        result._earlier_surfaces = (known, before | old) if known else ({}, {})
        return result


class _Places:
    """Oppslag fra koordinat til gruppe.

    Selve registeret bygges sjelden og deles mellom dokumenter. Grupper som er
    endret siden det ble bygget, undersøkes i tillegg ved hvert oppslag.
    """

    MAX_CHANGED = 200

    def __init__(self, groups: tuple[Group, ...]):
        self._source: tuple[Group, ...] = groups
        self._changed: frozenset[int] = frozenset()

    @cached_property
    def _register(self) -> dict[tuple[int, int], tuple[int, ...]]:
        register: dict[tuple[int, int], tuple[int, ...]] = {}
        for index, group in enumerate(self._source):
            if group.name not in ("HODE", "FLATE"):
                for ne in set(group.coordinates):
                    register[ne] = (*register.get(ne, ()), index)
        return register

    def after_change(self, groups: tuple[Group, ...], changed: Iterable[int]) -> _Places:
        relevant = {i for i in changed if groups[i].name not in ("HODE", "FLATE")}
        result = _Places(self._source)
        result._changed = self._changed | relevant
        if "_register" not in self.__dict__ or len(result._changed) > self.MAX_CHANGED:
            return _Places(groups)
        result._register = self._register
        return result

    def find(self, groups: tuple[Group, ...], ne: tuple[int, int]) -> list[int]:
        candidates = self._changed.union(self._register.get(ne, ()))
        return [i for i in sorted(candidates) if ne in groups[i].coordinates]


def _tokens(text: str, line: int = 1) -> Iterator[tuple[int, Token]]:
    """Symbolene i teksten, hver med startplassen til gruppen den står i."""
    base = 0
    for match in _TOKEN.finditer(text, 1 if text.startswith("\ufeff") else 0):
        kind = match.lastgroup
        if kind == "space":
            line += match[0].count("\n")
        elif kind == "bad":
            raise SosiError(f"Linje {line}: tekst uten avsluttende anførselstegn")
        elif kind != "comment":
            word, position = match[0], match.start()
            if kind == "name" and not word.startswith(".."):
                base = position
            yield base, Token(kind, word, position - base, line)


def _parse_groups(text: str, line: int = 1) -> tuple[str, tuple[Group, ...]]:
    """Del teksten i det som står før første gruppe, og gruppene."""
    found: list[tuple[int, list[Token]]] = []
    for base, token in _tokens(text, line):
        if token.kind == "name" and token.level == 1:
            found.append((base, [token]))
        elif found:
            found[-1][1].append(token)
        else:
            raise SosiError(f"Linje {token.line}: innhold før .HODE")
    ends = [base for base, _ in found[1:]] + [len(text)]
    groups = []
    for (base, tokens), end in zip(found, ends):
        serial = re.fullmatch(r"(\d+):", tokens[1].text) if len(tokens) > 1 else None
        groups.append(
            Group(tokens[0].name, int(serial[1]) if serial else None, tuple(tokens), text[base:end])
        )
    return text[: found[0][0]] if found else text, tuple(groups)


def parse_group(text: str, line: int = 1) -> Group:
    """Les teksten til én gruppe."""
    prefix, groups = _parse_groups(text, line)
    if prefix or len(groups) != 1:
        raise SosiError("Teksten er ikke nøyaktig én gruppe")
    return groups[0]


def _same_group(old: Group, text: str, converted: bool = False) -> Group:
    """Den nye utgaven av en gruppe. Navn og serienummer må være som før.

    Med ``converted`` kan et punkt bli en flate, og en flate et punkt.
    """
    try:
        new = parse_group(text, old.tokens[0].line)
    except SosiError as error:
        raise SosiError(f"{old}: endringen bryter opp gruppen. {error}") from None
    same_kind = new.name == old.name or converted and {new.name, old.name} == {"PUNKT", "FLATE"}
    if not same_kind or new.serial != old.serial:
        raise SosiError(f"{old}: endringen gjelder mer enn verdier")
    return new
