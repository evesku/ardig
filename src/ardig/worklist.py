"""Arbeidsliste: flatene som skal gås gjennom, og hvilke som er godkjent.

Listen går i striper fram og tilbake over kartet, fra nord mot sør, så det er
kort vei til den neste. Rekkefølgen er bestemt av stedet til flaten, og endres
ikke når andre flater kommer til eller forsvinner.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from math import sqrt
from typing import Any

from .rules import WorklistDefinition, object_value
from .sosi import Document, Group
from .topology import NE, is_area_point

STRIP = 1.5
"""Høyden på en stripe, målt i den gjennomsnittlige avstanden mellom flatene."""


@dataclass(frozen=True)
class _Item:
    serial: int
    index: int
    """Gruppenummeret i dokumentet."""
    place: NE
    """Representasjonspunktet."""


class Worklist:
    def __init__(self, definition: WorklistDefinition, document: Document):
        self.name = definition.name
        self._definition = definition
        self._known: dict[int, tuple[Group, _Item | None]] = {}
        self._items: dict[int, _Item] = {}
        self.approved: set[int] = set()
        """Serienumrene til flatene som er godkjent."""
        self.current: int | None = None
        """Serienummeret til flaten som er til vurdering."""
        self._from: tuple | None = None
        """Plassen i rekkefølgen der flaten til vurdering er eller var."""
        self._history: list[tuple[int, set[int]]] = []
        self._top, self._height = 0, 1
        self._read(document)
        if self._items:
            norths, easts = zip(*(item.place for item in self._items.values()))
            size = (max(norths) - min(norths) + 1) * (max(easts) - min(easts) + 1)
            self._top, self._height = max(norths), max(1, round(STRIP * sqrt(size / len(self._items))))
        self._sort()

    def __contains__(self, serial: int | None) -> bool:
        return serial in self._items

    def __len__(self) -> int:
        return len(self._items)

    def index(self, serial: int) -> int:
        return self._items[serial].index

    def update(self, document: Document) -> None:
        """Les listen på nytt etter en endring. En flate som har gått ut av den, må godkjennes igjen."""
        self._read(document)
        self.approved &= self._items.keys()
        self._sort()

    def _read(self, document: Document) -> None:
        items, known = {}, {}
        for index, group in enumerate(document.groups):
            if group.name != "FLATE" and not is_area_point(group):
                continue
            before = self._known.get(index)
            item = before[1] if before and before[0] is group else self._item(index, group)
            known[index] = group, item
            if item:
                items[item.serial] = item
        self._items, self._known = items, known

    def _item(self, index: int, group: Group) -> _Item | None:
        if object_value(group, self._definition.property) not in self._definition.values:
            return None
        if group.serial is None or not group.points:
            return None
        return _Item(group.serial, index, group.points[0].ne)

    def _place(self, item: _Item) -> tuple[int, int, int]:
        strip = (self._top - item.place[0]) // self._height
        return strip, item.place[1] if strip % 2 == 0 else -item.place[1], item.serial

    def _sort(self) -> None:
        self._order = sorted(self._items, key=lambda serial: self._place(self._items[serial]))

    def approve(self, *serials: int | None) -> int | None:
        """Godkjenn flatene, og gå til den neste som ikke er godkjent. None når alle er det."""
        new = {serial for serial in serials if serial in self._items} - self.approved
        if self.current is not None:
            self._history.append((self.current, new))
        self.approved |= new
        return self.skip()

    def skip(self) -> int | None:
        """Gå til den neste uten å godkjenne. Etter den siste kommer den første."""
        left = [serial for serial in self._order if serial not in self.approved]
        if not left:
            self.current = None
            return None
        later = [s for s in left if self._from is None or self._place(self._items[s]) > self._from]
        self.visit((later or left)[0])
        return self.current

    def visit(self, serial: int) -> None:
        """Fortsett fra denne flaten."""
        self.current, self._from = serial, self._place(self._items[serial])

    def back(self) -> int | None:
        """Angre den siste godkjenningen, og gå tilbake til flaten."""
        while self._history:
            serial, new = self._history.pop()
            self.approved -= new
            if serial in self._items:
                self.visit(serial)
                return serial
        return None

    def restart(self) -> None:
        self.approved, self.current, self._from, self._history = set(), None, None, []

    # Lagre til neste gang

    def state(self) -> dict[str, list[int]]:
        """Serienummeret og stedet til flatene som er godkjent."""
        return {str(serial): list(self._items[serial].place) for serial in sorted(self.approved)}

    def restore(self, state: Any) -> None:
        """Hent godkjenningene. En flate som ikke er på samme sted, er en annen flate."""
        if not isinstance(state, Mapping):
            return
        self.approved = {
            serial for serial, item in self._items.items() if state.get(str(serial)) == list(item.place)
        }
