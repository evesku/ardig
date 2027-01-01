"""Spørringer: finn objektene som passer med det brukeren skriver.

En spørring er vilkår etter hverandre, for eksempel ``fulldyrka jord under 2 daa``
eller ``synbarhet > 0 og lengde < 5``. Ordene kommer fra egenskapene i filen og
navnene på kodene i spesifikasjonen, så det er ingen faste navn fra FKB-AR5 her.

Et vilkår er sant, usant, eller gjelder ikke objektet. Det siste er svaret når
objektet mangler egenskapen, og ``ikke`` endrer det ikke. Derfor gir ``ikke skog``
de andre flatene, og ikke alle grensene.
"""

from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from functools import cached_property
from math import hypot, sqrt
from typing import NamedTuple

from .details import missing_required
from .properties import group_values
from .rules import Specification, coded
from .sosi import Document, Group, SosiError
from .topology import CURVES, NE, POINTS, surface_area
from .worklist import STRIP

KINDS = {
    "flater": ("flate", "flater"),
    "grenser": ("grense", "grenser", "kurve", "kurver"),
    "punkter": ("punkt", "punkter"),
}
OPERATORS = {"=": "=", "<": "<", ">": ">", "<=": "<=", ">=": ">=", "!=": "!=", "<>": "!=", "under": "<", "over": ">"}
UNITS = {"daa": Decimal(1000), "dekar": Decimal(1000), "ha": Decimal(10000), "m2": Decimal(1), "m²": Decimal(1)}
UNORDERED = {"ikke relevant", "ikke registrert"}
"""Koder som ikke er trinn på en skala, og derfor ikke er større eller mindre enn andre."""
MOST_VALUES = 40
"""Har en egenskap flere ulike verdier enn dette, blir de ikke foreslått."""

_WORD = re.compile(r'\s*(?:(?P<quoted>"[^"]*"?)|(?P<sign><=|>=|!=|<>|[=<>()])|(?P<comma>,)|(?P<word>(?:[^\s=<>()!",]|(?<=\d),(?=\d))+)|(?P<bad>.))')
_DATE = re.compile(r"(\d{4})-(\d\d)-(\d\d)")
_NORWEGIAN_DATE = re.compile(r"(\d\d?)\.(\d\d?)\.(\d{4})")


class QueryError(ValueError):
    """Spørringen kan ikke forstås."""


@dataclass(eq=False)
class Record:
    """Det en spørring kan se på i ett objekt."""

    index: int
    """Gruppenummeret i dokumentet."""
    group: Group
    kind: str
    values: dict[str, tuple[str, ...]]
    area: Decimal | None = None
    """Kvadratmeter. None når objektet ikke er en hel flate."""

    @property
    def object_type(self) -> str:
        return next(iter(self.values.get("OBJTYPE", ())), self.group.name)

    @cached_property
    def place(self) -> NE | None:
        """Representasjonspunktet, eller midt på en grense."""
        try:
            points = self.group.coordinates
        except SosiError:
            return None
        return points[len(points) // 2] if points else None

    @cached_property
    def length(self) -> float | None:
        """Lengden av en grense, i filens enheter."""
        if self.group.name not in CURVES:
            return None
        points = self.group.coordinates
        return sum(hypot(a[0] - b[0], a[1] - b[1]) for a, b in zip(points, points[1:]))


Test = Callable[[Record], "bool | None"]


@dataclass(frozen=True)
class Query:
    text: str
    """Slik spørringen ble forstått."""
    test: Test
    same: tuple[str, frozenset[str]] | None = None
    """Egenskapen og verdiene, når spørringen bare er det."""
    mixed: bool = False
    """Om teksten trenger parenteser ved siden av andre vilkår."""


class _Word(NamedTuple):
    text: str
    kind: str
    start: int

    @property
    def key(self) -> str:
        return self.text.casefold()


class _Label(NamedTuple):
    words: tuple[str, ...]
    property: str
    codes: frozenset[str]
    text: str

    @property
    def shown(self) -> str:
        """Koden med navnet bak. Et navn på flere koder står alene."""
        return coded(*self.codes, self.text) if len(self.codes) == 1 else self.text


class Finder:
    """Objektene i et dokument, klare til å søkes i. Etter en endring leses bare det som er nytt."""

    def __init__(self, document: Document, specification: Specification | None = None):
        self.specification = specification
        self._records: dict[int, Record] = {}
        self.codes: Mapping[str, Mapping[str, str]] = specification.codes if specification else {}
        self.titles: Mapping[str, str] = specification.titles if specification else {}
        self._labels = list(self._all_labels())
        self.update(document)

    def update(self, document: Document, areas: Mapping[int, Decimal] | None = None) -> None:
        """Les dokumentet på nytt. ``areas`` er arealene i kvadratmeter, når de alt er regnet ut."""
        records = {}
        for index, group in enumerate(document.groups):
            if group.name in ("", "HODE", "SLUTT", "DEF", "OBJDEF"):
                continue
            record = self._records.get(index)
            if record is None or record.group is not group:
                record = Record(index, group, _kind(group), dict(group_values(group)))
            # Arealet avhenger av grensene også, så det må hentes selv om flaten er den samme.
            record.area = _area(document, record) if areas is None else areas.get(index)
            records[index] = record
        self._records, self.unit = records, float(document.unit)
        # Leses på nytt først når noen søker. Ellers ville hver endring i kartet ventet på det.
        for name in ("_types", "_found", "properties"):
            self.__dict__.pop(name, None)

    @cached_property
    def _types(self) -> dict[str, set[str]]:
        """Objekttypene som har hver egenskap."""
        types: dict[str, set[str]] = {}
        for record in self._records.values():
            for name in record.values:
                types.setdefault(name, set()).add(record.object_type)
        return types

    @cached_property
    def _found(self) -> dict[str, set[str]]:
        """Verdiene som finnes av hver egenskap."""
        found: dict[str, set[str]] = {}
        for record in self._records.values():
            for name, values in record.values.items():
                found.setdefault(name, set()).update(values)
        return found

    @cached_property
    def properties(self) -> dict[str, str]:
        """Egenskapene etter navnene brukeren kan skrive, med små bokstaver."""
        names = {name.casefold(): name for name in (*self.codes, *self._found)}
        return names | {title.casefold(): name for name, title in self.titles.items()}

    def __getitem__(self, index: int) -> Record:
        return self._records[index]

    def find(self, query: Query) -> list[Record]:
        return [record for record in self._records.values() if query.test(record) is True]

    def parse(self, text: str) -> Query:
        return _Parser(self, text).query()

    def title(self, name: str) -> str:
        return self.titles.get(name, name.capitalize())

    def label(self, name: str, value: str) -> str:
        """Koden med navnet bak."""
        return coded(value, self.codes.get(name, {}).get(value))

    def types_with(self, name: str) -> set[str]:
        return self._types.get(name, set())

    # Ordene brukeren kan skrive

    def _all_labels(self) -> Iterator[_Label]:
        worklist = self.specification.worklist if self.specification else None
        if worklist:
            yield _Label(_split(worklist.name), worklist.property, worklist.values, worklist.name)
        for name, codes in self.codes.items():
            for code, label in codes.items():
                yield _Label(_split(label), name, frozenset([code]), label)

    def labels(self, name: str | None = None) -> list[_Label]:
        return [label for label in self._labels if name in (None, label.property)]

    def suggest(self, text: str) -> tuple[int, list[str]]:
        """Forslag til det siste i teksten, og hvor i teksten de skal stå."""
        words = _words(text)
        ended = not text or text[-1].isspace()
        for count in range(min(3, len(words)), -1, -1):
            tail, before = words[len(words) - count :], words[: len(words) - count]
            if any(word.kind != "word" for word in tail) or (count == 0 and not ended):
                continue
            name = self._property_before(before)
            if count == 0 and not name and words and not _connects(words[-1]):
                break
            typed = " ".join(word.key for word in tail)
            options = self._value_options(name) if name else self._options()
            first = [option for option in options if option.casefold().startswith(typed)]
            inside = [option for option in options if option not in first and f" {typed}" in option.casefold()]
            found = first + inside if typed else options
            if found and [option.casefold() for option in found] != [typed]:
                return tail[0].start if tail else len(text), found
        return len(text), []

    def shown(self, option: str, before: str = "") -> str:
        """Forslaget slik det skal stå i listen, med koden foran. ``before`` er teksten foran det."""
        labels = [label for label in self.labels(self._property_before(_words(before))) if label.text == option]
        first = next(iter(self.codes), None)
        if len({label.codes for label in labels}) > 1:
            labels = [label for label in labels if label.property == first]
        return labels[0].shown if labels else option

    def _property_before(self, words: list[_Word]) -> str | None:
        words = words[:-1] if words and words[-1].key in OPERATORS else words
        return self.properties.get(words[-1].key) if words else None

    def _options(self) -> list[str]:
        titles = [self.title(name) for name in dict.fromkeys(self.properties.values()) if name in self._found]
        required = ["mangler påkrevd"] if self.specification and self.specification.required else []
        options = [*(label.text for label in self._labels), *KINDS, "areal", "lengde", *required, *titles]
        return list(dict.fromkeys(options))

    def _value_options(self, name: str) -> list[str]:
        if labels := self.labels(name):
            return [label.text for label in labels]
        found = self._found.get(name, set())
        return sorted(found) if len(found) <= MOST_VALUES else []


class Hits:
    """Treffene, i striper fram og tilbake over kartet, så det er kort vei til den neste."""

    def __init__(self, records: Iterable[Record] = ()):
        records = list(records)
        places = [record.place for record in records if record.place]
        self._top, self._height = 0, 1
        if places:
            norths, easts = zip(*places)
            size = (max(norths) - min(norths) + 1) * (max(easts) - min(easts) + 1)
            self._top, self._height = max(norths), max(1, round(STRIP * sqrt(size / len(places))))
        self._current: tuple | None = None
        """Plassen til objektet brukeren sist var på, også når det ikke er et treff lenger."""
        self.replace(records)

    def replace(self, records: Iterable[Record]) -> None:
        """Nye treff for samme spørring, etter en endring. Rekkefølgen og stedet beholdes."""
        ordered = sorted((self._key(record), record) for record in records)
        self._keys = [key for key, _ in ordered]
        self.records = [record for _, record in ordered]

    def _key(self, record: Record) -> tuple:
        north, east = record.place or (self._top, 0)
        strip = (self._top - north) // self._height
        return strip, east if strip % 2 == 0 else -east, record.index

    def __len__(self) -> int:
        return len(self.records)

    @property
    def row(self) -> int | None:
        """Plassen i listen til treffet brukeren er på."""
        if self._current is None:
            return None
        row = bisect_left(self._keys, self._current)
        return row if row < len(self._keys) and self._keys[row] == self._current else None

    def visit(self, record: Record) -> None:
        self._current = self._key(record)

    def step(self, forward: bool = True) -> Record | None:
        """Den neste eller forrige. Etter den siste kommer den første."""
        if not self.records:
            return None
        if self._current is None:
            row = 0 if forward else -1
        elif forward:
            row = bisect_right(self._keys, self._current) % len(self._keys)
        else:
            row = bisect_left(self._keys, self._current) - 1
        self.visit(self.records[row])
        return self.records[row]

    @property
    def area(self) -> Decimal:
        return sum((record.area for record in self.records if record.area is not None), Decimal(0))


# Tolking


class _Parser:
    """Leser spørringen fra venstre. «og» binder sterkere enn «eller», og kan utelates."""

    def __init__(self, finder: Finder, text: str):
        self._finder = finder
        self._words = _words(text)
        self._at = 0

    def query(self) -> Query:
        if not self._words:
            raise QueryError("Spørringen er tom")
        result = self._either()
        if self._more:
            raise QueryError("Det er en parentes for mye")
        return result

    @property
    def _more(self) -> bool:
        return self._at < len(self._words)

    def _peek(self, ahead: int = 0) -> _Word:
        place = self._at + ahead
        return self._words[place] if place < len(self._words) else _Word("", "end", -1)

    def _take(self, *keys: str) -> bool:
        found = self._peek().kind != "quoted" and self._peek().key in keys
        self._at += found
        return found

    def _either(self) -> Query:
        parts = [self._together()]
        while self._take("eller"):
            parts.append(self._together())
        if len(parts) == 1:
            return parts[0]
        tests = [part.test for part in parts]
        return Query(" eller ".join(part.text for part in parts), lambda record: _any(tests, record), mixed=True)

    def _together(self) -> Query:
        parts = [self._one()]
        while self._more and self._peek().key not in ("eller", ")"):
            self._take("og", ",")
            parts.append(self._one())
        if len(parts) == 1:
            return parts[0]
        seen: dict[str, Query] = {}
        for part in parts:
            if part.same:
                name, values = part.same
                if name in seen and not values & seen[name].same[1]:
                    raise QueryError(f"Et objekt kan ikke være både «{seen[name].text}» og «{part.text}». Skriv «eller» mellom dem")
                seen[name] = part
        tests = [part.test for part in parts]
        text = " og ".join(f"({part.text})" if part.mixed else part.text for part in parts)
        return Query(text, lambda record: _all(tests, record))

    def _one(self) -> Query:
        word = self._peek()
        if word.kind == "end":
            raise QueryError("Skriv et vilkår til")
        if self._take("("):
            inner = self._either()
            if not self._take(")"):
                raise QueryError("Det mangler en sluttparentes")
            return inner
        # «Ikke tresatt» er navnet på en kode, og ikke en nekting.
        if word.key == "ikke" and not self._label_here():
            self._at += 1
            inner = self._one()
            text = f"ikke ({inner.text})" if inner.mixed or " og " in inner.text else f"ikke {inner.text}"
            return Query(text, lambda record: None if (found := inner.test(record)) is None else not found)
        if self._take("mangler", "uten"):
            if self._take("påkrevd"):
                return self._missing_required()
            return self._missing(self._property())
        for kind, names in KINDS.items():
            if self._take(*names):
                return Query(kind, lambda record: record.kind == kind)
        if self._take("areal"):
            return self._area_or_length("areal")
        if self._take("lengde"):
            return self._area_or_length("lengde")
        if word.key in OPERATORS:
            return self._area_or_length(None)
        if self._take("nr", "nummer"):
            return self._serial()
        if word.key in self._finder.properties and word.kind == "word":
            return self._property_condition(self._property())
        if label := self._label_here():
            self._at += self._starts(label)
            return self._equal(label.property, [(label.codes, label.shown)], "=", titled=False)
        if re.fullmatch(r"\d+", word.text):
            raise QueryError(f"Skriv «nr {word.text}» for å finne objektet med det nummeret")
        raise QueryError(f"Forstår ikke «{word.text}»")

    def _property(self) -> str:
        word = self._peek()
        if word.kind == "end":
            raise QueryError("Skriv navnet på en egenskap")
        if word.key not in self._finder.properties:
            raise QueryError(f"Ingen objekter har egenskapen «{word.text}»")
        self._at += 1
        return self._finder.properties[word.key]

    def _property_condition(self, name: str) -> Query:
        if self._take("mangler"):
            return self._missing(name)
        operator = OPERATORS[self._words[self._at - 1].key] if self._take(*OPERATORS) else "="
        if self._peek().kind not in ("word", "quoted"):
            raise QueryError(f"Skriv en verdi for {self._finder.title(name)}")
        values = [self._value(name)]
        if operator in ("=", "!="):
            while self._peek().key in ("eller", ",") and self._another_value(name):
                self._at += 1
                values.append(self._value(name))
            return self._equal(name, values, operator)
        return self._compare(name, operator, *values[0])

    def _another_value(self, name: str) -> bool:
        """Om det etter «eller» er en verdi til, og ikke et nytt vilkår."""
        after = self._peek(1)
        if self._label_here(name, ahead=1):
            return True
        return after.kind == "quoted" or after.kind == "word" and after.key in self._finder.codes.get(name, ()) or after.text.isdecimal()

    def _value(self, name: str) -> tuple[frozenset[str], str]:
        """Kodene som passer med verdien, og hvordan den vises."""
        word = self._peek()
        codes = self._finder.codes.get(name, {})
        if word.kind == "word":
            if label := self._label_here(name):
                self._at += self._starts(label)
                return label.codes, label.shown
            for code in codes:
                if word.key == code.casefold():
                    self._at += 1
                    return frozenset([code]), self._finder.label(name, code)
        self._at += 1
        text = word.text.strip('"')
        parts = frozenset(text.split(",")) if word.kind == "word" else frozenset([text])
        if codes and word.kind == "word" and not re.fullmatch(r"[\d,*]+", text):
            raise QueryError(f"{self._finder.title(name)} har ikke verdien «{text}»")
        return parts, " eller ".join(self._finder.label(name, part) for part in text.split(",")) if codes else text

    def _label_here(self, name: str | None = None, ahead: int = 0) -> _Label | None:
        """Navnet på en kode som står her. Holder med de første ordene når bare ett navn begynner slik."""
        labels = [(self._starts(label, ahead), label) for label in self._finder.labels(name)]
        whole = [(count, label) for count, label in labels if count == len(label.words)]
        if whole:
            most = max(count for count, _ in whole)
            found = [label for count, label in whole if count == most]
            first = next(iter(self._finder.codes), None)
            if len({label.property for label in found}) > 1 and found[0].property != first:
                titles = ", ".join(self._finder.title(label.property) for label in found)
                example = f"{self._finder.title(found[0].property)} {found[0].text}".lower()
                raise QueryError(f"«{found[0].text}» finnes i {titles}. Skriv for eksempel «{example}»")
            return found[0]
        if not self._peek(ahead).key or self._peek(ahead).key == "ikke":
            return None
        most = max((count for count, _ in labels), default=0)
        partial = [label for count, label in labels if count == most > 0]
        return partial[0] if len(partial) == 1 else None

    def _starts(self, label: _Label, ahead: int = 0) -> int:
        """Hvor mange av ordene i navnet som står her, fra det første."""
        count = 0
        for number, expected in enumerate(label.words):
            word = self._peek(ahead + number)
            if word.kind == "quoted" or word.key != expected:
                break
            count += 1
        return count

    # Vilkårene

    def _missing(self, name: str) -> Query:
        types = self._finder.types_with(name)
        return Query(
            f"mangler {self._finder.title(name)}",
            # En grense skal ikke ha bonitet, så den mangler den heller ikke.
            lambda record: name not in record.values if not types or record.object_type in types else None,
        )

    def _missing_required(self) -> Query:
        specification = self._finder.specification
        if not specification or not specification.required:
            raise QueryError("Ingen egenskaper er påkrevd uten en spesifikasjon")
        return Query("mangler påkrevd", lambda record: missing_required(specification, record.group))

    def _equal(self, name: str, values: list[tuple[frozenset[str], str]], operator: str, titled: bool = True) -> Query:
        while not titled and self._peek().key in ("eller", ",") and self._label_here(name, ahead=1):
            self._at += 1
            values.append(self._value(name))
        wanted = frozenset(code for codes, _ in values for code in codes)
        matches = [_matcher(name, value) for value in wanted]

        def test(record: Record) -> bool | None:
            found = record.values.get(name)
            if not found:
                return None
            return any(match(value) for match in matches for value in found) == (operator == "=")

        shown = " eller ".join(text for _, text in values)
        text = f"{self._finder.title(name)} {'' if operator == '=' else 'ikke '}{shown}" if titled else shown
        exact = operator == "=" and not any("*" in value for value in wanted) and not _is_date_name(name)
        return Query(text, test, (name, wanted) if exact else None, mixed=len(values) > 1)

    def _compare(self, name: str, operator: str, codes: frozenset[str], shown: str) -> Query:
        if len(codes) != 1:
            raise QueryError(f"Skriv én verdi etter {operator}")
        (limit,) = codes
        date = _date(name, limit)
        number = None if date else _number(limit)
        if not date and number is None:
            raise QueryError(f"«{shown}» er ikke et tall, så det kan ikke brukes med {operator}")
        labels = self._finder.codes.get(name, {})

        def one(value: str) -> bool:
            if labels.get(value, "").casefold() in UNORDERED:
                return False
            if date:
                # «> 2015» er etter 2015, og «< 2015» er før, uansett måned.
                found = _date(name, value)
                return found is not None and _ordered(found[: len(date)], operator, date)
            found = _number(value)
            return found is not None and _ordered(found, operator, number)

        def test(record: Record) -> bool | None:
            found = record.values.get(name)
            return any(map(one, found)) if found else None

        return Query(f"{self._finder.title(name)} {operator} {shown}", test)

    def _serial(self) -> Query:
        serials: list[str] = []
        while self._peek().kind == "word" and re.fullmatch(r"\d+(,\d+)*", self._peek().text):
            serials += self._peek().text.split(",")
            self._at += 1
            if not (self._peek().key in ("eller", ",") and self._peek(1).text.isdecimal()):
                break
            self._at += 1
        if not serials:
            raise QueryError("Skriv nummeret til objektet etter «nr»")
        wanted = set(map(int, serials))
        return Query(f"nr {', '.join(serials)}", lambda record: record.group.serial in wanted)

    def _area_or_length(self, kind: str | None) -> Query:
        if not self._take(*OPERATORS):
            raise QueryError(f"Skriv for eksempel «{kind} < {'2 daa' if kind == 'areal' else '5 m'}»")
        operator = OPERATORS[self._words[self._at - 1].key]
        match = re.fullmatch(r"(\d+(?:[.,]\d+)?)(\D.*)?", self._peek().key) if self._peek().kind == "word" else None
        if not match:
            raise QueryError(f"Skriv et tall etter {operator}")
        self._at += 1
        unit = match[2] or next((name for name in (*UNITS, "m") if self._take(name)), None)
        if unit and unit not in UNITS and unit != "m":
            raise QueryError(f"Kjenner ikke enheten «{unit}». Bruk daa, m² eller ha for areal, og m for lengde")
        kind = kind or ("lengde" if unit == "m" else "areal")
        unit = unit or ("m" if kind == "lengde" else "daa")
        if (unit == "m") != (kind == "lengde"):
            raise QueryError("Bruk daa, m² eller ha for areal, og m for lengde")
        number, size = Decimal(match[1].replace(",", ".")), self._finder.unit
        text = f"{kind} {operator} {match[1].replace('.', ',')} {unit}"
        if kind == "areal":
            limit = number * UNITS[unit]
            return Query(text, lambda record: None if record.area is None else _ordered(record.area, operator, limit))
        meters = float(number)
        return Query(text, lambda record: None if record.length is None else _ordered(record.length * size, operator, meters))


def _any(tests: list[Test], record: Record) -> bool | None:
    found = [test(record) for test in tests]
    return True if True in found else None if None in found else False


def _all(tests: list[Test], record: Record) -> bool | None:
    found = [test(record) for test in tests]
    return False if False in found else None if None in found else True


def _ordered(a, operator: str, b) -> bool:
    return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b, "=": a == b, "!=": a != b}[operator]


def _matcher(name: str, wanted: str) -> Callable[[str], bool]:
    if "*" in wanted:
        pattern = re.compile(".*".join(map(re.escape, wanted.split("*"))), re.IGNORECASE | re.DOTALL)
        return lambda value: pattern.fullmatch(value) is not None
    if date := _date(name, wanted):
        return lambda value: (_date(name, value) or "").startswith(date)
    number, key = _number(wanted), wanted.casefold()
    return lambda value: value.casefold() == key or number is not None and _number(value) == number


def _number(text: str) -> Decimal | None:
    try:
        number = Decimal(text.replace(",", "."))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def _is_date_name(name: str) -> bool:
    return name.endswith("DATO")


def _date(name: str, text: str) -> str | None:
    """Datoen som ÅÅÅÅMMDD, eller begynnelsen av den. Gjelder egenskaper som heter noe med dato."""
    if match := _DATE.match(text):
        return "".join(match.groups())
    if not _is_date_name(name):
        return None
    if match := _NORWEGIAN_DATE.fullmatch(text):
        return f"{match[3]}{int(match[2]):02}{int(match[1]):02}"
    return text[:8] if text.isdecimal() and len(text) in (4, 6, 8, 14) else None


def _split(text: str) -> tuple[str, ...]:
    return tuple(word.key for word in _words(text))


def _words(text: str) -> list[_Word]:
    words = []
    for match in _WORD.finditer(text.rstrip()):
        kind = match.lastgroup
        if kind == "bad":
            raise QueryError(f"Forstår ikke «{match[kind]}»")
        words.append(_Word(match[kind], kind, match.start(kind)))
    return words


def _connects(word: _Word) -> bool:
    return word.kind != "quoted" and word.key in ("og", "eller", "ikke", "mangler", "uten", ",", "(")


# Lesing


def _kind(group: Group) -> str:
    if group.name == "FLATE":
        return "flater"
    if group.name in CURVES:
        return "grenser"
    return "punkter" if group.name in POINTS else ""


def _area(document: Document, record: Record) -> Decimal | None:
    if record.group.name != "FLATE":
        return None
    try:
        return surface_area(document, record.group)
    except SosiError:
        return None
