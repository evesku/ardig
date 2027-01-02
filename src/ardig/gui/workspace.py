"""Arbeidsflaten modulene deler: filen som er åpen, kartet, og det som er valgt.

Modulene kjenner ikke hverandre. De leser og endrer det som står her, og får
vite om endringer gjennom signalene og ``Module``.
"""

from __future__ import annotations

from typing import Protocol

from qgis.core import Qgis, QgsGeometry, QgsPointXY, QgsRectangle
from qgis.gui import QgsMapCanvas, QgsRubberBand, QgsVertexMarker
from qgis.PyQt.QtCore import QEvent, QObject, pyqtSignal
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import QWidget

from ..evaluation import affected_groups
from ..session import Session
from ..sosi import Document
from ..topology import CURVES, is_point
from .view.layers import DocumentLayers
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

    def stop_tool(self) -> None:
        """Avslutt verktøyet, og gå tilbake til å velge og flytte."""

    def release_tools(self) -> None:
        """Et verktøy fra en annen modul tar over kartet."""

    def click(self, place: QgsPointXY, adding: bool) -> bool:
        """Velg det samme som et klikk på stedet i kartet ville gjort. False når et verktøy er i bruk."""


class Workspace(QObject):
    message = pyqtSignal(str)
    """Tekst til linjen nederst i vinduet."""
    leaving = pyqtSignal()
    """Noe annet blir valgt nå, så det som er skrevet må lagres på det som er valgt."""
    chosen_changed = pyqtSignal()
    """Andre flater eller punkt er valgt. Da er ingen grense valgt."""
    curve_changed = pyqtSignal()
    """Andre grenser er valgt, eller ingen."""
    description_outdated = pyqtSignal()
    """Panelet må vise det som er valgt eller under pekeren på nytt."""
    actions_outdated = pyqtSignal()
    """Hvilke funksjoner som kan brukes, kan være endret."""
    edited = pyqtSignal(object)
    """Filen er endret. Verdien er dokumentet slik det var før."""
    pointer_left = pyqtSignal()
    """Pekeren er ikke over kartet lenger."""
    tool_changed = pyqtSignal()
    """Et av verktøyene som tegner tas i bruk eller avsluttes, så andre må slippe kartet."""
    faults_wanted = pyqtSignal()
    """Noe må rettes, så topologien skal kontrolleres."""
    layer_keys_ended = pyqtSignal()
    """Talltastene skal ikke lenger gjelde kartlagene."""
    comparing = pyqtSignal(bool)
    """«Sammenlign» slås på eller av."""
    renewing = pyqtSignal(bool)
    """«Nye forslag» kan brukes eller ikke, så tasten er opptatt eller ledig."""
    photo_date_chosen = pyqtSignal(object)
    """Datoen til flybildet brukeren vil registrere med."""
    photo_dates_wanted = pyqtSignal(bool)
    """Om forslagene til fotodato vises nå, så de må hentes."""
    photo_dates_found = pyqtSignal(object, str)
    """Flybildene her som har dato, og hvorfor listen er tom når den er det."""

    def __init__(self, canvas: QgsMapCanvas, parent: QObject):
        super().__init__(parent)
        self.canvas = canvas
        self.tools: Drawing | None = None
        """Verktøyene som tegner. Redigering setter dem."""
        self.pages: Pages | None = None
        """Panelene. Vinduet setter dem når alle modulene er laget."""
        self.session: Session | None = None
        self.layers: DocumentLayers | None = None
        self.finder: VertexFinder | None = None
        self.pointer: QgsPointXY | None = None
        """Stedet i kartet pekeren er over."""
        self.chosen: list[int] = []
        """Gruppenumrene til flatene og punktene som er valgt."""
        self.curves: list[int] = []
        """Serienumrene til grensene som er valgt."""
        self.hidden = ""
        """Hvorfor filen ikke kan endres nå, når den er skjult. Tom når den vises."""
        self.layer_keys = False
        """Om talltastene slår kartlag av og på, i stedet for å åpne modulene."""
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
        canvas.xyCoordinates.connect(self.point_at)
        canvas.installEventFilter(self)

    def open(self, session: Session, layers: DocumentLayers, finder: VertexFinder) -> None:
        self.session, self.layers, self.finder = session, layers, finder

    def close(self) -> None:
        self.session = self.layers = self.finder = None

    def update(self, before: Document) -> set[int]:
        """Tegn det som er endret. Svaret er numrene til gruppene det gjelder."""
        document = self.session.document
        changed = affected_groups(before, document)
        if changed is None:
            # Et verktøy fra en plugin har byttet om objekter, så alt må tegnes på nytt. En gruppe
            # som har gått fra grense til flate fjernes i første runde og legges til i den andre.
            changed = set(range(max(len(before.groups), len(document.groups))))
            self.select(None)
            self.layers.update(document, changed)
        self.layers.update(document, changed)
        self.finder.update(document, changed)
        return changed

    def keep_chosen(self, changed: set[int]) -> None:
        """Vis det som er valgt slik det er nå, og slipp det som ikke finnes lenger."""
        document = self.session.document
        if changed.intersection(self.chosen):
            groups = document.groups
            kept = [i for i in self.chosen if i < len(groups) and (groups[i].name == "FLATE" or is_point(groups[i]))]
            self.choose(kept, self.curves)
        if self.curves:
            found = ((serial, document.by_serial.get(serial)) for serial in self.curves)
            self._show_curves([serial for serial, curve in found if curve and curve.name in CURVES])
            self.curve_changed.emit()

    # Pekeren

    def point_at(self, place: QgsPointXY | None) -> None:
        """Pekeren er over dette stedet, i kartet eller i et bilde ved siden av."""
        self.pointer = place
        self.description_outdated.emit()

    def eventFilter(self, watched, event) -> bool:
        if watched is self.canvas and event.type() == QEvent.Type.Leave:
            self.pointer = None  # Ellers virker tastene på flaten pekeren var over sist.
            self.pointer_left.emit()
        return False

    # Det som er valgt

    @property
    def selected(self) -> int | None:
        """Gruppenummeret til den valgte flaten. None når ingen eller flere er valgt."""
        return self.chosen[0] if len(self.chosen) == 1 else None

    @property
    def curve(self) -> int | None:
        """Serienummeret til den valgte grensen. None når noe annet også er valgt."""
        return self.curves[0] if len(self.curves) == 1 and not self.chosen else None

    def select(self, index: int | None) -> None:
        """Velg flaten som skal kunne endres. None fjerner valget."""
        self.choose([] if index is None else [index])

    def choose(self, indexes: list[int], curves: list[int] | None = None) -> None:
        """Velg flatene og punktene som skal kunne endres samlet, og grensene sammen med dem."""
        curves = curves or []
        if indexes != self.chosen or curves != self.curves:
            self.leaving.emit()
        changed = curves != self.curves
        self.chosen = indexes
        self._show_curves(curves)
        self.outline.reset(Qgis.GeometryType.Polygon)
        for mark in self._marks:
            self.canvas.scene().removeItem(mark)
        self._marks = []
        for index in indexes:
            if index in self.layers.areas:
                self.outline.addGeometry(self.layers.outline(index), self.layers.surfaces)
            elif is_point(self.session.document.groups[index]):
                self._marks.append(self._mark(self.layers.outline(index).asPoint()))
        self.chosen_changed.emit()
        if changed:
            self.curve_changed.emit()

    def choose_curve(self, serial: int | None) -> None:
        self._show_curves([] if serial is None else [serial])
        self.curve_changed.emit()

    def _show_curves(self, serials: list[int]) -> None:
        self.curves = serials
        self.curve_band.reset(Qgis.GeometryType.Line)
        if serials:
            lines = [[self._place(ne) for ne in self.session.document.by_serial[serial].coordinates] for serial in serials]
            self.curve_band.setToGeometry(QgsGeometry.fromMultiPolylineXY(lines), None)

    def _place(self, ne) -> QgsPointXY:
        north, east = self.finder.world(ne)
        return QgsPointXY(east, north)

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
        return self.tools.drawing

    def keep_drawing(self) -> None:
        self.tools.keep_drawing()

    def stop_tool(self) -> None:
        self.tools.stop_tool()

    def click(self, place: QgsPointXY, adding: bool) -> bool:
        return self.tools.click(place, adding)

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
