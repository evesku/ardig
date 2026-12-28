"""Tapsfri lesing og redigering av SOSI-filer.

Teksten i filen er fasiten. Leseren deler den i symboler og husker hvor hvert
symbol står. En endring bytter bare ut de symbolene som faktisk endres, så
kommentarer, ukjente egenskaper, rekkefølge og linjeskift blir stående urørt.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from functools import cached_property
from pathlib import Path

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


class SosiError(ValueError):
    """Filen kan ikke tolkes sikkert."""


@dataclass(frozen=True)
class Token:
    kind: str
    text: str
    start: int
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


@dataclass(frozen=True)
class Point:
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
                points[-1] = Point(*last.ne, last.n_token, last.e_token, int(token.text))
        if pending:
            raise SosiError(f"{self}: ufullstendig koordinat")
        return tuple(points)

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


class Document:
    """En SOSI-fil. Uforanderlig: hver endring gir et nytt dokument."""

    def __init__(self, text: str, encoding: str = "utf-8"):
        self.text = text
        self.encoding = encoding
        self.groups = _parse_groups(text)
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
        return self._head_numbers("ENHET", 1)[0]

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
        if len(numbers) != count:
            raise SosiError(f"{name} i filhodet mangler eller er ugyldig")
        return numbers

    def to_world(self, ne: tuple[int, int]) -> tuple[Decimal, Decimal]:
        """Fra filens heltall til koordinater i koordinatsystemet."""
        return self.origin[0] + ne[0] * self.unit, self.origin[1] + ne[1] * self.unit

    def from_world(self, n: Decimal | str, e: Decimal | str) -> tuple[int, int]:
        """Til filens heltall. Avrunder til nærmeste enhet."""
        return (
            int(((Decimal(n) - self.origin[0]) / self.unit).to_integral_value()),
            int(((Decimal(e) - self.origin[1]) / self.unit).to_integral_value()),
        )

    def replace(self, changes: Iterable[tuple[Token, str]]) -> Document:
        """Bytt ut enkeltsymboler. All annen tekst beholdes tegn for tegn."""
        parts: list[str] = []
        position = 0
        for token, new_text in sorted(changes, key=lambda change: change[0].start):
            parts += [self.text[position:token.start], new_text]
            position = token.end
        parts.append(self.text[position:])
        return Document("".join(parts), self.encoding)


def _tokens(text: str) -> Iterator[Token]:
    position = 1 if text.startswith("\ufeff") else 0
    line = 1
    while position < len(text):
        match = _TOKEN.match(text, position)
        assert match and match.lastgroup
        kind = match.lastgroup
        if kind == "bad":
            raise SosiError(f"Linje {line}: tekst uten avsluttende anførselstegn")
        if kind not in ("space", "comment"):
            yield Token(kind, match[0], position, line)
        line += match[0].count("\n")
        position = match.end()


def _parse_groups(text: str) -> tuple[Group, ...]:
    groups: list[list[Token]] = []
    for token in _tokens(text):
        if token.level == 1:
            groups.append([token])
        elif groups:
            groups[-1].append(token)
        else:
            raise SosiError(f"Linje {token.line}: innhold før .HODE")
    result = []
    for tokens in groups:
        serial = re.fullmatch(r"(\d+):", tokens[1].text) if len(tokens) > 1 else None
        result.append(Group(tokens[0].name, int(serial[1]) if serial else None, tuple(tokens)))
    return tuple(result)
