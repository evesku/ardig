"""Skanning av hele kartet, rute for rute, og hva som er sett.

Kartet er delt i små celler, og en celle er sett når den har vært i en rute.
Derfor kan målestokken byttes underveis. Bare cellene som ligger inne i flatene
er med, så tomme steder i ytterkanten hoppes over. Er ikke alle flatene dannet,
regnes alt mellom de ytterste grensene i hver rad med.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from math import ceil, floor
from typing import Any

from .sosi import Document
from .topology import CURVES, is_area_point

CELLS = 250
"""Antall celler langs den lengste siden av kartet."""
OVERLAP = 0.05
"""Så stor del av en rute som også er med i den neste."""

Cell = tuple[int, int]
"""Rad fra nord og kolonne fra vest."""


@dataclass(frozen=True)
class Tile:
    north: float
    east: float
    """Midten av ruten."""
    height: float
    width: float


class Scan:
    def __init__(self, document: Document):
        frame = _frame(document)
        self.north, self.west, self.size, self.rows, self.columns = frame
        self.cells = _covered(document, *frame)
        self.seen: set[Cell] = set()
        self.current: Tile | None = None
        self._history: list[tuple[Tile, set[Cell]]] = []

    @property
    def share(self) -> float:
        """Hvor stor del av kartet som er sett."""
        return len(self.seen) / len(self.cells) if self.cells else 1.0

    def move(self, height: float, width: float) -> Tile | None:
        """Gå til den neste ruten som ikke er sett, med en rute av denne størrelsen.

        Rutene går i striper fram og tilbake fra nord. Søket begynner der den
        forrige ruten var. None når alt er sett.
        """
        left = self.cells - self.seen
        if not left:
            self.current = None
            return None
        step_n, step_e = height * (1 - OVERLAP), width * (1 - OVERLAP)
        # Samme rekkefølge som en liste over alle rutene, men bare for dem som mangler noe.
        columns = max(1, ceil(self.columns * self.size / step_e))

        def tile_of(north: float, east: float) -> tuple[int, int]:
            row = max(0, floor((self.north - north) / step_n))
            column = min(max(0, floor((east - self.west) / step_e)), columns - 1)
            return row, column if row % 2 == 0 else columns - 1 - column

        tiles = {tile_of(*self._center(cell)) for cell in left}
        at = tile_of(self.current.north, self.current.east) if self.current else (0, 0)
        row, order = min((tile for tile in tiles if tile >= at), default=min(tiles))
        column = order if row % 2 == 0 else columns - 1 - order
        self.current = Tile(
            self.north - (row + 0.5) * step_n, self.west + (column + 0.5) * step_e, height, width
        )
        return self.current

    def approve(self, *views: Tile) -> None:
        """Merk cellene i ruten, og i det brukeren ser nå, som sett."""
        new: set[Cell] = set()
        for view in (*views, *([self.current] if self.current else [])):
            first_row = ceil((self.north - view.north - view.height / 2) / self.size - 0.5)
            last_row = floor((self.north - view.north + view.height / 2) / self.size - 0.5)
            first = ceil((view.east - view.width / 2 - self.west) / self.size - 0.5)
            last = floor((view.east + view.width / 2 - self.west) / self.size - 0.5)
            new |= {
                (row, column)
                for row in range(max(first_row, 0), min(last_row, self.rows - 1) + 1)
                for column in range(max(first, 0), min(last, self.columns - 1) + 1)
            }
        new = (new & self.cells) - self.seen
        self.seen |= new
        if self.current:
            self._history.append((self.current, new))

    def back(self) -> Tile | None:
        """Gå tilbake til den forrige ruten, som da ikke er sett likevel."""
        if not self._history:
            return None
        self.current, new = self._history.pop()
        self.seen -= new
        return self.current

    def restart(self) -> None:
        self.seen, self.current, self._history = set(), None, []

    def _center(self, cell: Cell) -> tuple[float, float]:
        return self.north - (cell[0] + 0.5) * self.size, self.west + (cell[1] + 0.5) * self.size

    # Lagre til neste gang

    def state(self) -> dict[str, Any]:
        """Hver rad er kolonnene der det skifter mellom sett og ikke sett."""
        rows: dict[str, list[int]] = {}
        for row, column in sorted(self.seen):
            changes = rows.setdefault(str(row), [])
            if changes and changes[-1] == column:
                changes[-1] = column + 1
            else:
                changes += [column, column + 1]
        return {"ramme": self._shape(), "sett": rows}

    def restore(self, state: Any) -> None:
        """Gjelder bare når kartet har samme utstrekning som sist."""
        if not isinstance(state, Mapping) or state.get("ramme") != self._shape():
            return
        try:
            self.seen = self.cells & {
                (int(row), column)
                for row, changes in state["sett"].items()
                for start, stop in zip(changes[::2], changes[1::2])
                for column in range(start, stop)
            }
        except (AttributeError, KeyError, TypeError, ValueError):
            self.seen = set()

    def _shape(self) -> list[float]:
        return [self.north, self.west, self.size, self.rows, self.columns]


def _frame(document: Document) -> tuple[float, float, float, int, int]:
    """Nordkanten, vestkanten, størrelsen på en celle, og antall rader og kolonner."""
    boxes = [group.box for group in document.groups if group.name in CURVES and group.points]
    if not boxes:
        return 0.0, 0.0, 1.0, 0, 0
    low = min(box[0][0] for box in boxes), min(box[0][1] for box in boxes)
    high = max(box[1][0] for box in boxes), max(box[1][1] for box in boxes)
    (south, west), (north, east) = (tuple(map(float, document.to_world(p))) for p in (low, high))
    size = max(north - south, east - west, float(document.unit)) / CELLS
    return north, west, size, max(1, ceil((north - south) / size)), max(1, ceil((east - west) / size))


def _covered(
    document: Document, north: float, west: float, size: float, rows: int, columns: int
) -> frozenset[Cell]:
    """Cellene med midten inne i en flate, eller mellom grensene når flater mangler.

    Kurvene med flate på bare én side er ytterkanten av det kartlagte området.
    """
    loose = any(is_area_point(group) for group in document.groups)
    if loose:
        curves = [group for group in document.groups if group.name in CURVES]
    else:
        edges = [serial for serial, surfaces in document.surfaces_by_curve.items() if len(surfaces) == 1]
        curves = [document.by_serial[serial] for serial in edges if serial in document.by_serial]
    unit = float(document.unit)
    origin_n, origin_e = map(float, document.origin)
    crossings: list[list[float]] = [[] for _ in range(rows)]
    for curve in curves:
        points = [(origin_n + n * unit, origin_e + e * unit) for n, e in curve.coordinates]
        for (a_n, a_e), (b_n, b_e) in zip(points, points[1:]):
            if a_n > b_n:
                a_n, a_e, b_n, b_e = b_n, b_e, a_n, a_e
            for row in range(max(0, floor((north - b_n) / size - 0.5)), rows):
                n = north - (row + 0.5) * size
                if n < a_n:
                    break
                if n < b_n:
                    crossings[row].append(a_e + (n - a_n) * (b_e - a_e) / (b_n - a_n))
    cells = set()
    for row, places in enumerate(crossings):
        places.sort()
        if loose:
            places = places[:1] + places[-1:]
        for start, stop in zip(places[::2], places[1::2]):
            first, last = ceil((start - west) / size - 0.5), floor((stop - west) / size - 0.5)
            cells |= {(row, column) for column in range(max(first, 0), min(last, columns - 1) + 1)}
    return frozenset(cells)
