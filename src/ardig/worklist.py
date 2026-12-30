"""Arbeidsliste: treffene i et søk, som brukeren blar seg gjennom ett etter ett.

Listen går i striper fram og tilbake over kartet, fra nord mot sør, så det er
kort vei til det neste. Rekkefølgen er bestemt av stedet til objektet, og endres
ikke når andre kommer til eller forsvinner. Å godkjenne et objekt er frivillig,
og det eneste det gjør er at listen hopper over det senere.
"""

from __future__ import annotations

from collections.abc import Mapping
from math import sqrt
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .query import Finder, Query, Record

STRIP = 1.5
"""Høyden på en stripe, målt i den gjennomsnittlige avstanden mellom objektene."""


class Worklist:
    def __init__(self, finder: Finder, query: Query, search: str):
        self.name = query.text
        self.search = search
        """Søket slik brukeren skrev det."""
        self._finder, self._query = finder, query
        self._items: dict[int, Record] = {}
        self.approved: set[int] = set()
        """Serienumrene til objektene som er godkjent."""
        self.current: int | None = None
        """Serienummeret til objektet brukeren er på."""
        self._from: tuple | None = None
        """Plassen i rekkefølgen der objektet er eller var."""
        self._resume: int | None = None
        """Objektet brukeren var på sist filen var åpen."""
        self._top, self._height = 0, 1
        self._read()
        if self._items:
            norths, easts = zip(*(item.place for item in self._items.values()))
            size = (max(norths) - min(norths) + 1) * (max(easts) - min(easts) + 1)
            self._top, self._height = max(norths), max(1, round(STRIP * sqrt(size / len(self._items))))
        self._sort()

    def __contains__(self, serial: int | None) -> bool:
        return serial in self._items

    def __len__(self) -> int:
        return len(self._items)

    def __getitem__(self, serial: int) -> Record:
        return self._items[serial]

    @property
    def order(self) -> list[int]:
        """Serienumrene i den rekkefølgen listen gås gjennom."""
        return self._order

    @property
    def position(self) -> int | None:
        """Nummeret i rekkefølgen, fra 1. None før brukeren har begynt, eller når objektet har gått ut."""
        serial = self._resume if self.current is None else self.current
        return self._order.index(serial) + 1 if serial in self._items else None

    def update(self) -> None:
        """Søk på nytt etter en endring. Et objekt som har gått ut av listen, må godkjennes igjen."""
        self._read()
        self.approved &= self._items.keys()
        self._sort()

    def _read(self) -> None:
        found = self._finder.find(self._query)
        self._items = {r.group.serial: r for r in found if r.group.serial is not None and r.place}

    def _place(self, serial: int) -> tuple[int, int, int]:
        north, east = self._items[serial].place
        strip = (self._top - north) // self._height
        return strip, east if strip % 2 == 0 else -east, serial

    def _sort(self) -> None:
        self._order = sorted(self._items, key=self._place)

    def next(self) -> int | None:
        """Gå til den neste som ikke er godkjent. Etter den siste kommer den første. None når alle er godkjent."""
        left = [serial for serial in self._order if serial not in self.approved]
        if not left:
            return None
        if self.current is None and self._resume in left:
            return self.visit(self._resume)
        return self.visit(next((s for s in left if self._from is None or self._place(s) > self._from), left[0]))

    def previous(self) -> int | None:
        """Gå til den forrige, også når den er godkjent. Før den første kommer den siste."""
        if not self._order:
            return None
        before = [s for s in self._order if self._from is not None and self._place(s) < self._from]
        return self.visit((before or self._order)[-1])

    def visit(self, serial: int) -> int:
        """Fortsett fra dette objektet."""
        self.current, self._from = serial, self._place(serial)
        return serial

    def toggle(self, *serials: int) -> bool:
        """Godkjenn objektene, eller fjern godkjenningen når alle har den. Svaret er om de er godkjent nå."""
        chosen = {serial for serial in serials if serial in self._items}
        if chosen <= self.approved:
            self.approved -= chosen
            return False
        self.approved |= chosen
        return True

    def restart(self) -> None:
        self.approved, self.current, self._from, self._resume = set(), None, None, None

    # Lagre til neste gang

    def state(self) -> dict[str, Any]:
        """Søket, og serienummeret og stedet til objektene som er godkjent og det brukeren er på."""
        here = self._resume if self.current is None else self.current
        return {
            "sok": self.search,
            "godkjent": {str(serial): list(self._items[serial].place) for serial in sorted(self.approved)},
            "her": {str(here): list(self._items[here].place)} if here in self._items else {},
        }

    def restore(self, state: Any) -> None:
        """Hent framdriften. Et objekt som ikke er på samme sted, er et annet objekt."""
        if not isinstance(state, Mapping):
            return
        self.approved = self._same(state.get("godkjent"))
        self._resume = next(iter(self._same(state.get("her"))), None)
        if self._resume is not None:
            self._from = self._place(self._resume)

    def _same(self, places: Any) -> set[int]:
        if not isinstance(places, Mapping):
            return set()
        return {serial for serial, item in self._items.items() if places.get(str(serial)) == list(item.place)}


class SavedLists:
    """Framdriften i alle arbeidslistene i en fil, så brukeren kan bytte liste uten å miste noe."""

    def __init__(self, state: Any = None, old: Any = None, old_name: str = ""):
        """``old`` er godkjenningene fra da filen bare hadde én liste, ``old_name``, som ikke ble søkt fram."""
        self._lists: dict[str, Any] = {}
        self.chosen: str | None = None
        """Navnet på listen som var i bruk sist."""
        if isinstance(state, Mapping) and isinstance(state.get("lister"), Mapping):
            self._lists, self.chosen = dict(state["lister"]), state.get("valgt")
        elif old and isinstance(old, Mapping) and old_name:
            self._lists, self.chosen = {old_name: {"sok": old_name, "godkjent": old}}, old_name

    @property
    def search(self) -> str | None:
        """Søket til listen som var i bruk sist."""
        saved = self._lists.get(self.chosen) if isinstance(self.chosen, str) else None
        search = saved.get("sok") if isinstance(saved, Mapping) else None
        return search if isinstance(search, str) else None

    def open(self, worklist: Worklist) -> None:
        """Gi listen framdriften den hadde sist, og husk at den er i bruk."""
        worklist.restore(self._lists.get(worklist.name))
        self.keep(worklist)

    def keep(self, worklist: Worklist) -> None:
        self._lists[worklist.name], self.chosen = worklist.state(), worklist.name

    def state(self) -> dict[str, Any]:
        return {"valgt": self.chosen, "lister": self._lists} if self._lists else {}
