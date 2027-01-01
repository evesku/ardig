"""Beta: forslag til hvordan linjen brukeren tegner, går videre langs kanten i flybildet.

Bildet hentes i bakgrunnen, så tegningen går videre mens det kommer. Når et forslag
vises, hentes bildet rundt enden av det på forhånd, så det neste kommer med en gang.
Forslaget vises stiplet, og godtas med hurtigtasten til «Godta forslag». Er bildemodellen slått på, prøves den der
fargene ikke gir noe forslag.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from functools import partial
from math import hypot
from pathlib import Path
from typing import TYPE_CHECKING

from qgis.core import Qgis, QgsMapRendererParallelJob, QgsPointXY
from qgis.gui import QgsMapCanvas, QgsRubberBand
from qgis.PyQt.QtCore import QObject, QStandardPaths, Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor

from ...edges import AHEAD, BEHIND, MEET, Picture, ahead, repeats, until_boundary
from ...habits import Habits
from ...suggestion_log import append, without_credentials
from .. import edge_picture
from ..journal import build, without_secrets, write
from .pattern_model import PatternModel

if TYPE_CHECKING:
    from ...patterns import Traits

COLOR = QColor("#ffd400")
SPARE = 40.0
"""Så langt kan linjen gå videre før det må hentes et nytt bilde, i meter."""
KEPT = 3
"""Så mange bilder holdes i minnet."""


def folder() -> Path:
    """Der loggen over forslagene ligger."""
    data = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
    return Path(data) / "ardig" / "forslag"


class Suggestion(QObject):
    changed = pyqtSignal()
    """Et forslag vises, eller er borte."""

    def __init__(
        self,
        canvas: QgsMapCanvas,
        accept: Callable[[list[QgsPointXY]], None],
        boundary: Callable[[QgsPointXY, float], tuple[QgsPointXY, bool]] | None,
        gap: Callable[[QgsPointXY, float], float | None],
        habits: Habits,
        parent: QObject,
    ):
        """``accept`` får punktene brukeren godtar. ``boundary`` finner en grense forslaget skal stoppe på.

        ``gap`` gir avstanden til nærmeste grense innenfor en rekkevidde.
        """
        super().__init__(parent)
        self._canvas, self._accept, self._boundary, self._gap = canvas, accept, boundary, gap
        self._habits = habits
        self.points: list[QgsPointXY] = []
        """Forslaget som vises."""
        self._tail: list[tuple[float, float]] = []
        """Slutten på linjen som venter på et bilde."""
        self._end: QgsPointXY | None = None
        """Der linjen sluttet sist det ble spurt om et forslag."""
        self._refused: list[tuple[float, float]] = []
        """Forslaget brukeren klikket i stedet for å godta. Det vises ikke en gang til med det samme."""
        self._attempts: list[dict] = []
        """Forsøkene på forslag til linjen som tegnes, til loggen."""
        self._running: dict[QgsMapRendererParallelJob, tuple[tuple, tuple[float, float]]] = {}
        """Bildene som er på vei: hvilket flybilde det er, og midten av området."""
        self._pictures: list[tuple[tuple, Picture]] = []
        """De siste bildene, og hvilket flybilde de er fra."""
        self._model: PatternModel | None = None
        self._traits: list[tuple[tuple, tuple[float, float], Traits | None, bool]] = []
        """Det modellen har sett: i hvilket flybilde, hvor, trekkene, og om bildet var helt."""
        self._looking: set[tuple[tuple, tuple[float, float]]] = set()
        """Stedene modellen ser på nå."""
        self._band = QgsRubberBand(canvas, Qgis.GeometryType.Line)
        self._band.setStrokeColor(COLOR)
        self._band.setWidth(3)
        self._band.setLineStyle(Qt.PenStyle.DashLine)

    def use(self, model: PatternModel | None) -> None:
        """Bruk bildemodellen der fargene ikke gir noe forslag, eller la være når den er None."""
        if model is not self._model:
            self._model = model
            self._traits.clear()
            self._looking.clear()

    def clear(self) -> None:
        """Fjern forslaget, og ikke lag et nytt når bildet kommer."""
        self._tail, self.points = [], []
        self._band.reset(Qgis.GeometryType.Line)
        self.changed.emit()

    def propose(self, line: list[QgsPointXY]) -> None:
        """Finn et forslag etter denne linjen, når det finnes et flybilde å se i."""
        if len(line) < 2 or line[-2] != self._end:
            self._refused = []  # En ny linje, et godtatt forslag eller et punkt som er tatt bort.
        elif self.points:
            self._refused = [(point.x(), point.y()) for point in (self._end, *self.points)]
        self._end = line[-1] if line else None
        self.clear()
        layer = edge_picture.background(self._canvas)
        if len(line) < 2 or layer is None:
            return
        # Bare slutten av linjen brukes, og bildet må dekke den og stedene foran.
        tail, length = [line[-1]], 0.0
        for point in reversed(line[:-1]):
            last = tail[0]
            step = hypot(point.x() - last.x(), point.y() - last.y())
            if length + step > BEHIND:
                share = (BEHIND - length) / step
                tail.insert(0, QgsPointXY(last.x() + (point.x() - last.x()) * share, last.y() + (point.y() - last.y()) * share))
                break
            tail.insert(0, point)
            length += step
        self._tail = [(point.x(), point.y()) for point in tail]
        # Med en gang, så stedet kommer med også når brukeren klikker videre før bildet er hentet.
        self._note(layer, self._tail, self._habits.near(self._tail[-1]))
        self._find()

    def _find(self) -> None:
        """Vis forslaget når det finnes et bilde av stedet, ellers hent bildet."""
        layer = edge_picture.background(self._canvas)
        if not self._tail or layer is None:
            return
        tail, source = self._tail, self._source(layer)
        picture = self._picture(source, tail[-1])
        if picture is None:
            self._fetch(layer, source, tail[-1])
            return
        style = self._habits.near(tail[-1])
        line = ahead(picture, tail, style)
        if not line and self._model is not None and not picture.relief:  # Modellen er laget for flybilder.
            seen = self._seen(source, tail[-1])
            if seen is None:
                self._look(source, picture, tail[-1])
                return
            if seen[2] is not None:
                line = ahead(picture, tail, style, seen[2])
        self._tail = []
        self.points = self._until_boundary(tail[-1], line)
        # Det som mangler, kan være på vei fra nettet, så et bilde med hull brukes bare én gang.
        self._pictures = [kept for kept in self._pictures if kept[1].missing() is None]
        self._traits = [kept for kept in self._traits if kept[3]]
        if self.points and self._refused:
            suggested = [tail[-1], *((point.x(), point.y()) for point in self.points)]
            refused, self._refused = self._refused, []
            if repeats(suggested, refused):
                self.points = []  # Bare én gang, så det kommer igjen om brukeren likevel følger kanten.
        self._note(layer, tail, style)
        if not self.points:
            return
        for point in (QgsPointXY(*tail[-1]), *self.points):
            self._band.addPoint(point)
        self.changed.emit()
        self._prepare(layer, source)

    def _note(self, layer, tail: list[tuple[float, float]], style) -> None:
        """Husk forsøket, også når det ikke ble noe forslag."""
        attempt = {
            "hale": _rounded(tail),
            "vist": _rounded((point.x(), point.y()) for point in self.points),
            "godtatt": False,
            "stil": None if style is None else list(style),
            "modell": self._model is not None,
            "lag": {
                "navn": layer.name(),
                "type": layer.providerType(),
                "kilde": without_secrets(without_credentials(layer.source())),
                "relieff": bool(layer.customProperty(edge_picture.RELIEF_PROPERTY)),
            },
        }
        if self._attempts and self._attempts[-1]["hale"] == attempt["hale"]:
            del self._attempts[-1]  # Det samme stedet en gang til.
        self._attempts.append(attempt)

    def save(self, line: list[QgsPointXY]) -> None:
        """Skriv forsøkene til loggen, sammen med linjen slik den ble."""
        attempts, self._attempts = self._attempts, []
        if not attempts:
            return
        record = {
            "tid": datetime.now().isoformat(timespec="seconds"),
            "ardig": build(),
            "crs": self._canvas.mapSettings().destinationCrs().authid(),
            "linje": _rounded((point.x(), point.y()) for point in line),
            "forsok": attempts,
        }
        try:
            append(folder(), record)
        except OSError as error:
            write(f"Fikk ikke skrevet loggen over forslag: {error}")

    def forget(self) -> None:
        """Linjen ble ikke brukt."""
        self._attempts = []

    def _prepare(self, layer, source: tuple) -> None:
        """Hent bildet rundt enden av forslaget som vises, og la modellen se på det."""
        end = (self.points[-1].x(), self.points[-1].y())
        picture = self._picture(source, end)
        if picture is None:
            self._fetch(layer, source, end)
        elif self._model is not None and not picture.relief and self._seen(source, end) is None:
            self._look(source, picture, end)

    def _seen(self, source: tuple, place: tuple[float, float]) -> tuple | None:
        """Det modellen har sett på stedet, eller None når den ikke har sett der."""
        return next((kept for kept in self._traits if kept[:2] == (source, place)), None)

    def _look(self, source: tuple, picture: Picture, place: tuple[float, float]) -> None:
        """La modellen se på stedet i bakgrunnen, om den ikke alt gjør det."""
        if (source, place) in self._looking:
            return
        self._looking.add((source, place))
        model = self._model

        def done(traits: Traits | None) -> None:
            if model is not self._model:
                return
            self._looking.discard((source, place))
            self._traits = [(source, place, traits, picture.missing() is None), *self._traits][:KEPT]
            if self._tail and self._tail[-1] == place:
                self._find()

        model.look(picture, place, done)

    def _source(self, layer) -> tuple:
        """Det som skiller bildene fra et flybilde fra bildene fra et annet."""
        return layer.id(), layer.source(), self._canvas.mapSettings().destinationCrs().authid()

    def _picture(self, source: tuple, place: tuple[float, float]) -> Picture | None:
        """Et bilde i minnet som dekker alt et forslag fra stedet kan nå."""
        return next((picture for own, picture in self._pictures if own == source and picture.covers(place, AHEAD)), None)

    def _fetch(self, layer, source: tuple, place: tuple[float, float]) -> None:
        """Hent bildet rundt stedet, om det ikke alt er på vei."""
        if any(
            own == source and max(abs(x - place[0]), abs(y - place[1])) <= SPARE
            for own, (x, y) in self._running.values()
        ):
            return
        around = AHEAD + SPARE
        left, top = place[0] - around, place[1] + around
        settings = edge_picture.settings(self._canvas, layer, left, place[1] - around, place[0] + around, top)
        job = QgsMapRendererParallelJob(settings)
        self._running[job] = source, place
        relief = bool(layer.customProperty(edge_picture.RELIEF_PROPERTY))
        job.finished.connect(partial(self._arrived, job, left, top, relief))
        job.start()

    def take(self) -> None:
        points = self.points
        if points:
            self.clear()
            self._end = None  # Det neste punktet er godtatt, ikke klikket.
            if self._attempts:
                self._attempts[-1]["godtatt"] = True
            self._accept(points)

    def dispose(self) -> None:
        self.clear()
        self.use(None)
        for job in list(self._running):
            job.finished.disconnect()
            job.cancel()
        self._running.clear()
        self._pictures.clear()
        self._canvas.scene().removeItem(self._band)

    def _arrived(self, job: QgsMapRendererParallelJob, left: float, top: float, relief: bool) -> None:
        # Holdes til den er ferdig. En jobb som slippes mens den tegner, tar med seg programmet.
        source, place = self._running.pop(job)
        job.deleteLater()
        picture = edge_picture.picture(job.renderedImage(), left, top, holes=True, relief=relief)
        if picture is not None:
            self._pictures = [(source, picture), *self._pictures][:KEPT]
        elif self._tail and max(abs(a - b) for a, b in zip(self._tail[-1], place)) <= SPARE:
            self._tail = []  # Flybildet mangler her. Neste punkt prøver på nytt.
        self._find()
        layer = edge_picture.background(self._canvas)
        if picture is not None and self._model is not None and self.points and layer is not None:
            own = self._source(layer)
            end = (self.points[-1].x(), self.points[-1].y())
            if own == source and self._picture(source, end) is not None:
                self._prepare(layer, source)

    def _until_boundary(self, start: tuple[float, float], line: list) -> list[QgsPointXY]:
        """Forslaget som kartpunkter, kuttet ved den første grensen det møter."""
        if self._boundary is None:
            return [QgsPointXY(*place) for place in line]
        kept, meeting = until_boundary(start, line, lambda place, reach: self._gap(QgsPointXY(*place), reach))
        result = [QgsPointXY(*place) for place in kept]
        return result if meeting is None else [*result, self._boundary(QgsPointXY(*meeting), MEET)[0]]


def _rounded(places) -> list[list[float]]:
    return [[round(float(x), 2), round(float(y), 2)] for x, y in places]
