"""Raskt oppslag av punktet på en grense som er nærmest musepekeren."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from math import floor, hypot

from ..sosi import Document
from ..topology import CURVES

CELL = 50.0  # i koordinatsystemets enhet, altså meter i UTM


class VertexFinder:
    def __init__(self, document: Document):
        self._scale = float(document.unit)
        self._origin = tuple(map(float, document.origin))
        self._cells: dict[tuple[int, int], set[int]] = {}
        self._by_curve: dict[int, set[tuple[int, int]]] = {}
        self.update(document, range(len(document.groups)))

    def update(self, document: Document, groups: Iterable[int]) -> None:
        """Les på nytt kurvene blant gruppene med disse numrene. Noen av dem kan være nye eller fjernet."""
        self._document = document
        for index in groups:
            for cell in self._by_curve.pop(index, ()):
                self._cells[cell].discard(index)
            group = document.groups[index] if index < len(document.groups) else None
            if group is None or group.name not in CURVES or group.serial is None:
                continue
            cells = {self._cell(*self.world(ne)) for ne in group.coordinates}
            self._by_curve[index] = cells
            for cell in cells:
                self._cells.setdefault(cell, set()).add(index)

    def world(self, ne: tuple[int, int]) -> tuple[float, float]:
        return self._origin[0] + ne[0] * self._scale, self._origin[1] + ne[1] * self._scale

    def nearest(
        self, n: float, e: float, reach: float, allow: Callable[[int, tuple[int, int]], bool] | None = None
    ) -> tuple[int, int] | None:
        """Serienummeret til kurven og punktnummeret fra 0, eller None utenfor ``reach``.

        Med ``allow`` telles bare punktene den sier ja til, gitt gruppenummeret til kurven og stedet.
        """
        low, high = self._cell(n - reach, e - reach), self._cell(n + reach, e + reach)
        curves: set[int] = set()
        for row in range(low[0], high[0] + 1):
            for column in range(low[1], high[1] + 1):
                curves |= self._cells.get((row, column), set())
        best, found = reach, None
        for index in sorted(curves):
            group = self._document.groups[index]
            for i, ne in enumerate(group.coordinates):
                pn, pe = self.world(ne)
                distance = hypot(pn - n, pe - e)
                if distance < best and (allow is None or allow(index, ne)):
                    best, found = distance, (group.serial, i)
        return found

    @staticmethod
    def _cell(n: float, e: float) -> tuple[int, int]:
        return floor(n / CELL), floor(e / CELL)
