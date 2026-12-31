"""Beta: forslag til hvordan linjen brukeren tegner, går videre langs kanten i flybildet.

Bildet hentes i bakgrunnen, så tegningen går videre mens det kommer. Forslaget
vises stiplet, og Tab godtar det.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from math import hypot

from qgis.core import Qgis, QgsMapRendererParallelJob, QgsPointXY
from qgis.gui import QgsMapCanvas, QgsRubberBand
from qgis.PyQt.QtCore import QObject, Qt
from qgis.PyQt.QtGui import QColor, QKeySequence
from qgis.PyQt.QtWidgets import QShortcut

from ...edges import AHEAD, TAIL, WIDTH, ahead
from ...habits import Habits
from .. import edge_picture

COLOR = QColor("#ffd400")
AROUND = AHEAD + WIDTH / 2
"""Hvor langt fra det siste punktet bildet hentes, i meter."""
MEET = 1.5
"""Kommer forslaget så nær en grense, i meter, slutter det på den."""
CLEAR = 4.0
"""Så langt fra det siste punktet kan forslaget møte en grense. Nærmere er det trolig den det begynte på."""


class Suggestion(QObject):
    def __init__(
        self,
        canvas: QgsMapCanvas,
        accept: Callable[[list[QgsPointXY]], None],
        boundary: Callable[[QgsPointXY, float], tuple[QgsPointXY, bool]] | None,
        habits: Habits,
        parent: QObject,
    ):
        """``accept`` får punktene brukeren godtar. ``boundary`` finner en grense forslaget skal stoppe på."""
        super().__init__(parent)
        self._canvas, self._accept, self._boundary = canvas, accept, boundary
        self._habits = habits
        self.points: list[QgsPointXY] = []
        """Forslaget som vises."""
        self._job: QgsMapRendererParallelJob | None = None
        self._running: set[QgsMapRendererParallelJob] = set()
        self._band = QgsRubberBand(canvas, Qgis.GeometryType.Line)
        self._band.setStrokeColor(COLOR)
        self._band.setWidth(3)
        self._band.setLineStyle(Qt.PenStyle.DashLine)
        # Tab flytter ellers fokuset bort fra kartet, så den tas bare mens et forslag vises.
        self._key = QShortcut(QKeySequence(Qt.Key.Key_Tab), canvas)
        self._key.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._key.activated.connect(self.take)
        self._key.setEnabled(False)

    def clear(self) -> None:
        """Fjern forslaget, og se bort fra bildet som er på vei."""
        self._job, self.points = None, []
        self._band.reset(Qgis.GeometryType.Line)
        self._key.setEnabled(False)

    def propose(self, line: list[QgsPointXY]) -> None:
        """Finn et forslag etter denne linjen, når det finnes et flybilde å se i."""
        self.clear()
        layer = edge_picture.background(self._canvas)
        if len(line) < 2 or layer is None:
            return
        # Bare slutten av linjen brukes, og bildet må dekke den og stedene foran.
        tail, length = [line[-1]], 0.0
        for point in reversed(line[:-1]):
            last = tail[0]
            step = hypot(point.x() - last.x(), point.y() - last.y())
            if length + step > TAIL:
                share = (TAIL - length) / step
                tail.insert(0, QgsPointXY(last.x() + (point.x() - last.x()) * share, last.y() + (point.y() - last.y()) * share))
                break
            tail.insert(0, point)
            length += step
        end = line[-1]
        left = min(end.x() - AROUND, *(point.x() for point in tail))
        bottom = min(end.y() - AROUND, *(point.y() for point in tail))
        right = max(end.x() + AROUND, *(point.x() for point in tail))
        top = max(end.y() + AROUND, *(point.y() for point in tail))
        job = QgsMapRendererParallelJob(edge_picture.settings(self._canvas, layer, left, bottom, right, top))
        self._job = job
        self._running.add(job)
        job.finished.connect(partial(self._arrived, job, [(point.x(), point.y()) for point in tail], left, top))
        job.start()

    def take(self) -> None:
        points = self.points
        if points:
            self.clear()
            self._accept(points)

    def dispose(self) -> None:
        self.clear()
        for job in list(self._running):
            job.finished.disconnect()
            job.cancel()
        self._running.clear()
        self._canvas.scene().removeItem(self._band)
        self._key.setEnabled(False)
        self._key.deleteLater()

    def _arrived(self, job: QgsMapRendererParallelJob, tail: list, left: float, top: float) -> None:
        # Holdes til den er ferdig. En jobb som slippes mens den tegner, tar med seg programmet.
        self._running.discard(job)
        job.deleteLater()
        if job is not self._job:
            return
        self._job = None
        picture = edge_picture.picture(job.renderedImage(), left, top)
        if picture is None:
            return
        self.points = self._until_boundary(tail[-1], ahead(picture, tail, self._habits.near(tail[-1])))
        if not self.points:
            return
        for point in (QgsPointXY(*tail[-1]), *self.points):
            self._band.addPoint(point)
        self._key.setEnabled(True)

    def _until_boundary(self, start: tuple[float, float], line: list) -> list[QgsPointXY]:
        """Forslaget som kartpunkter, kuttet ved den første grensen det møter."""
        result: list[QgsPointXY] = []
        previous, gone = start, 0.0
        for place in line:
            length = hypot(place[0] - previous[0], place[1] - previous[1])
            for step in range(1, int(length) + 2) if self._boundary else ():
                share = min(step / max(length, 1e-9), 1)
                point = QgsPointXY(*(a + (b - a) * share for a, b in zip(previous, place)))
                if gone + share * length < CLEAR:
                    continue
                found, on_boundary = self._boundary(point, MEET)
                if on_boundary:
                    return [*result, found]
            result.append(QgsPointXY(*place))
            previous, gone = place, gone + length
        return result
