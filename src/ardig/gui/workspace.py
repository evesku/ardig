"""Arbeidsflaten modulene deler: filen som er åpen, kartet, og det som er valgt.

Modulene kjenner ikke hverandre. De leser og endrer det som står her, og får
vite om endringer gjennom signalene og ``Module``.
"""

from __future__ import annotations

from typing import Protocol

from qgis.core import Qgis, QgsPointXY, QgsRectangle
from qgis.gui import QgsMapCanvas, QgsRubberBand, QgsVertexMarker
from qgis.PyQt.QtCore import QObject, pyqtSignal
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import QWidget

from ..session import Session
from ..topology import is_area_point
from .layers import DocumentLayers
from .vertices import VertexFinder

CHOSEN, AROUND = QColor(0, 90, 200), QColor(255, 255, 255)
"""Fargen på det som er valgt, og kanten rundt."""
CLOSEST = 1000
"""Nærmeste målestokk når kartet går til en flate."""
FAR = 5000
"""Fjerneste målestokk når kartet går til et punkt."""
FIT, SMALLEST = 1.3, 0.2
"""Plassen rundt en flate, og hvor lite av kartet den kan fylle før det zoomer inn."""


class Pages(Protocol):
    """Det modulene trenger av panelene rundt kartet."""

    def show_page(self, content: QWidget) -> None: ...

    def bring_forward(self, content: QWidget) -> None: ...

    def set_status(self, content: QWidget, status: str, active: bool = False) -> None: ...


class Drawing(Protocol):
    """Det modulene trenger å vite om verktøyene som tegner."""

    @property
    def drawing(self) -> bool:
        """Om brukeren holder på med en linje eller drar et punkt."""

    def keep_drawing(self) -> None:
        """La verktøyet stå på når kartet går videre, og avslutt det som ikke kan det."""


class Workspace(QObject):
    message = pyqtSignal(str)
    """Tekst til linjen nederst i vinduet."""
    leaving = pyqtSignal()
    """Noe annet blir valgt nå, så det som er skrevet må lagres på det som er valgt."""
    chosen_changed = pyqtSignal()
    """Andre flater eller punkt er valgt. Da er ingen grense valgt."""
    curve_changed = pyqtSignal()
    """En annen grense er valgt, eller ingen."""
    description_outdated = pyqtSignal()
    """Panelet må vise det som er valgt eller under pekeren på nytt."""
    actions_outdated = pyqtSignal()
    """Hvilke funksjoner som kan brukes, kan være endret."""

    def __init__(self, canvas: QgsMapCanvas, tools: Drawing, parent: QObject):
        super().__init__(parent)
        self.canvas = canvas
        self._tools = tools
        self.pages: Pages | None = None
        """Panelene. Vinduet setter dem når alle modulene er laget."""
        self.session: Session | None = None
        self.layers: DocumentLayers | None = None
        self.finder: VertexFinder | None = None
        self.pointer: QgsPointXY | None = None
        """Stedet i kartet pekeren er over."""
        self.chosen: list[int] = []
        """Gruppenumrene til flatene og punktene som er valgt."""
        self.curve: int | None = None
        """Serienummeret til grensen som er valgt."""
        self.outline = QgsRubberBand(canvas, Qgis.GeometryType.Polygon)
        self.outline.setFillColor(QColor(0, 0, 0, 0))
        self.outline.setWidth(3)
        self.curve_band = QgsRubberBand(canvas, Qgis.GeometryType.Line)
        self.curve_band.setWidth(4)
        for band in (self.outline, self.curve_band):
            band.setStrokeColor(CHOSEN)
            band.setSecondaryStrokeColor(AROUND)
        self._marks: list[QgsVertexMarker] = []
        """Ringene rundt punktene som er valgt."""

    def open(self, session: Session, layers: DocumentLayers, finder: VertexFinder) -> None:
        self.session, self.layers, self.finder = session, layers, finder

    def close(self) -> None:
        self.session = self.layers = self.finder = None

    # Det som er valgt

    @property
    def selected(self) -> int | None:
        """Gruppenummeret til den valgte flaten. None når ingen eller flere er valgt."""
        return self.chosen[0] if len(self.chosen) == 1 else None

    def select(self, index: int | None) -> None:
        """Velg flaten som skal kunne endres. None fjerner valget."""
        self.choose([] if index is None else [index])

    def choose(self, indexes: list[int]) -> None:
        """Velg flatene som skal kunne endres samlet."""
        if indexes != self.chosen or self.curve is not None:
            self.leaving.emit()
        self.chosen = indexes
        self._show_curve(None)
        self.outline.reset(Qgis.GeometryType.Polygon)
        for mark in self._marks:
            self.canvas.scene().removeItem(mark)
        self._marks = []
        for index in indexes:
            if index in self.layers.areas:
                self.outline.addGeometry(self.layers.outline(index), self.layers.surfaces)
            elif is_area_point(self.session.document.groups[index]):
                self._marks.append(self._mark(self.layers.outline(index).asPoint()))
        self.chosen_changed.emit()

    def choose_curve(self, serial: int | None) -> None:
        self._show_curve(serial)
        self.curve_changed.emit()

    def _show_curve(self, serial: int | None) -> None:
        self.curve = serial
        self.curve_band.reset(Qgis.GeometryType.Line)
        if serial is not None:
            for ne in self.session.document.by_serial[serial].coordinates:
                north, east = self.finder.world(ne)
                self.curve_band.addPoint(QgsPointXY(east, north))

    def _mark(self, place: QgsPointXY) -> QgsVertexMarker:
        mark = QgsVertexMarker(self.canvas)
        mark.setIconType(QgsVertexMarker.IconType.ICON_CIRCLE)
        mark.setIconSize(26)
        mark.setPenWidth(3)
        mark.setColor(CHOSEN)
        mark.setCenter(place)
        return mark

    # Tegning

    @property
    def drawing(self) -> bool:
        return self._tools.drawing

    def keep_drawing(self) -> None:
        self._tools.keep_drawing()

    def ready_to_move(self) -> bool:
        """Om kartet kan gå til et annet sted nå. Ellers får brukeren vite hvorfor ikke."""
        if self.drawing:
            self.message.emit("Gjør ferdig det du tegner først, eller avbryt med Esc")
            return False
        return True

    # Stedet i kartet

    def show_extent(self, extent: QgsRectangle) -> None:
        """Vis hele utsnittet, i den målestokken brukeren har når det passer."""
        extent.scale(FIT)
        view = self.canvas.extent()
        filled = max(extent.width() / view.width(), extent.height() / view.height())
        if SMALLEST <= filled <= 1 or (filled < SMALLEST and self.canvas.scale() <= CLOSEST * 1.01):
            self.canvas.setCenter(extent.center())
        else:
            self.canvas.setExtent(extent)
            if self.canvas.scale() < CLOSEST:
                self.canvas.zoomScale(CLOSEST)
        self.canvas.refresh()

    def show_spot(self, place: QgsPointXY, farthest: float = FAR) -> None:
        """Vis et sted som ikke har noen utstrekning, i den målestokken brukeren har når den er nær nok."""
        self.canvas.setCenter(place)
        if self.canvas.scale() > farthest * 1.01:
            self.canvas.zoomScale(farthest)
        self.canvas.refresh()

    def center_on(self, place: QgsPointXY) -> None:
        self.canvas.setCenter(place)
        self.canvas.refresh()
