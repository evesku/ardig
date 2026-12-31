"""Tegn grenser og sett punkt der flatene ikke er dannet."""

from __future__ import annotations

from math import hypot

from qgis.core import Qgis, QgsPointXY, QgsRenderContext
from qgis.gui import QgsMapCanvas, QgsMapCanvasItem
from qgis.PyQt.QtCore import QPointF, QRectF, Qt
from qgis.PyQt.QtGui import QColor, QPainter

from ... import fysak
from ...evaluation import FAILURES, ToolRun
from ...extensions import ToolResult
from ...session import Session
from ..common import REACH, reason
from ..vertices import VertexFinder
from ..view.layers import DocumentLayers
from ..view.style import FYSAK_CANVAS, point_symbol, sign_places
from .line_tool import LineTool, SurfaceTool, line_values


LARGER = 1.5
"""Hvor mye større signaturen ved pekeren er enn den i kartet."""
ASIDE = 14
"""Avstanden fra pekeren til signaturen, i piksler. Trådkorset skal ikke dekke den."""


class BoundaryTool(LineTool):
    HELP = "Klikk ut den nye grensen. Høyreklikk der den skal slutte, eller klikk på startpunktet. Esc avslutter"
    REFUSED = "Ingen ny grense"

    def _start_near(self, point: QgsPointXY, reach: float) -> QgsPointXY | None:
        """Linjens eget startpunkt, når den kan lukkes til en ring og stedet er like ved."""
        if len(self._points) < 3:
            return None
        start = self._points[0]
        return start if hypot(point.x() - start.x(), point.y() - start.y()) < reach else None

    @property
    def closed(self) -> bool:
        return len(self._points) > 3 and self._points[0] == self._points[-1]

    def snap(self, point: QgsPointXY) -> tuple[QgsPointXY, bool]:
        start = self._start_near(point, REACH * self.canvas().mapUnitsPerPixel())
        return (start, True) if start is not None else super().snap(point)

    def stops_at(self, point: QgsPointXY, reach: float) -> tuple[QgsPointXY, bool]:
        start = self._start_near(point, reach)
        return (start, True) if start is not None else super().stops_at(point, reach)

    def gap(self, point: QgsPointXY, reach: float) -> float | None:
        start = self._start_near(point, reach)
        found = [super().gap(point, reach), None if start is None else point.distance(start)]
        return min((distance for distance in found if distance is not None), default=None)

    def add(self, point: QgsPointXY) -> None:
        before = len(self._points)
        super().add(point)
        self._use_ring(before)

    def _accept(self, points: list[QgsPointXY]) -> None:
        before = len(self._points)
        super()._accept(points)
        self._use_ring(before)

    def _use_ring(self, before: int) -> None:
        """En ring kan ikke tegnes videre, så den brukes med en gang."""
        if not self.closed:
            return
        super().finish()
        if self._points:  # ringen kunne ikke brukes, så det siste tas tilbake
            del self._points[before:]
            self._accepted = [span for span in self._accepted if span[1] <= before]
            self._preview(self.path())
            self.propose()

    def finish(self, last: QgsPointXY | None = None) -> None:
        # Ellers ville et høyreklikk på startpunktet brukt linjen uten å lukke den.
        if last is not None and self._points and self.snap(last)[0] == self._points[0] and len(self._points) > 2:
            self.add(last)
        else:
            super().finish(last)

    def sketch(self, line: list[QgsPointXY]) -> ToolResult:
        return self._session.sketch("ny-grense", {"linje": line_values(line)})

    def run(self, line: list[QgsPointXY]) -> ToolRun:
        return self._session.run("ny-grense", {"linje": line_values(line)})


class PointerSign(QgsMapCanvasItem):
    """Signaturen ved siden av pekeren. Den har samme bunn som FYSAK, så fargene synes på alle flybilder."""

    def __init__(self, canvas: QgsMapCanvas):
        super().__init__(canvas)
        self._canvas = canvas
        self.place: QgsPointXY | None = None
        self._signs: tuple[fysak.Sign, ...] = ()
        self.hide()

    def show_at(self, place: QgsPointXY | None, signs: tuple[fysak.Sign, ...]) -> None:
        """Flytt signaturen hit. Uten et sted eller en signatur er den skjult."""
        if signs != self._signs:
            self.prepareGeometryChange()
            self._signs = signs
            self.update()
        self.place = place
        self.updatePosition()
        self.setVisible(place is not None and bool(signs))

    def updatePosition(self) -> None:
        if self.place is not None:
            self.setPos(self.toCanvasCoordinates(self.place))

    def _millimetre(self) -> float:
        return self._canvas.mapSettings().outputDpi() / 25.4 * LARGER

    def _plate(self) -> QRectF:
        """Bunnen signaturen står på, til høyre for trådkorset."""
        unit, half = self._millimetre(), max(sign.size for sign in self._signs) / 2 + 0.5
        return QRectF(ASIDE, -half * unit, (sign_places(self._signs)[-1] + 2 * half) * unit, 2 * half * unit)

    def boundingRect(self) -> QRectF:
        return self._plate().adjusted(-1, -1, 1, 1) if self._signs else QRectF()

    def paint(self, painter, _option=None, _widget=None) -> None:
        if not self._signs:
            return
        plate = self._plate()
        context = QgsRenderContext.fromMapSettings(self._canvas.mapSettings())
        context.setPainter(painter)
        context.setFlag(Qgis.RenderContextFlag.Antialiasing, True)
        symbol = point_symbol(self._signs)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(FYSAK_CANVAS))
        painter.drawRoundedRect(plate, 4, 4)
        painter.translate(plate.left() + plate.height() / 2, 0)
        painter.scale(LARGER, LARGER)
        symbol.startRender(context)
        symbol.renderPoint(QPointF(0, 0), None, context)
        symbol.stopRender(context)
        painter.restore()


class PointTool(SurfaceTool):
    """Hvert klikk setter et punkt med klassen som er valgt."""

    HELP = "Klikk i området punktet gjelder. Alt+1 til Alt+9, C og V velger klassen. Esc avslutter"
    REFUSED = "Ikke noe nytt punkt"
    SUGGESTS = False

    def __init__(self, canvas: QgsMapCanvas, session: Session, finder: VertexFinder, layers: DocumentLayers):
        super().__init__(canvas, session, finder, layers)
        self._sign = PointerSign(canvas)
        """Signaturen til klassen som er valgt, ved siden av pekeren."""

    @property
    def signs(self) -> tuple[fysak.Sign, ...]:
        """Signaturen det neste punktet får. Den er tom når ingen klasse er valgt."""
        if not self.new_class:
            return ()
        specification = self._session.specification
        fixed = specification.new_point if specification else {}
        return fysak.signs_for({**fixed, **self._session.registration, **self.new_class})

    def point_at(self, place: QgsPointXY | None) -> None:
        """Vis signaturen her, eller skjul den når pekeren er utenfor kartet."""
        self._pointer = place
        self.refresh()

    def refresh(self) -> None:
        self._sign.show_at(self._pointer if self.isActive() else None, self.signs)

    def cancel(self) -> None:
        super().cancel()
        self._sign.show_at(None, ())

    def dispose(self) -> None:
        self.canvas().scene().removeItem(self._sign)
        super().dispose()

    def snap(self, point: QgsPointXY) -> tuple[QgsPointXY, bool]:
        return point, False

    def add(self, point: QgsPointXY) -> None:
        if not self.new_class:
            self.message.emit("Velg klassen til punktet først, med Alt+1 til Alt+9, C eller V")
            return
        values = [f"{name}={value}" for name, value in self.new_class.items()]
        try:
            result = self._session.run("nytt-punkt", {"sted": line_values([point]), "sett": values})
        except FAILURES as error:
            self.message.emit(f"{self.REFUSED}. {reason(error)}")
        else:
            self.finished.emit(result)


class FormTool(LineTool):
    """Hvert klikk danner flaten rundt stedet. Resten av grensene og punktene står som de er."""

    HELP = "Klikk på et punkt, eller inne i området, for å danne flaten. Ctrl+Z angrer. Esc avslutter"
    REFUSED = "Ingen flate dannet"
    SUGGESTS = False

    def snap(self, point: QgsPointXY) -> tuple[QgsPointXY, bool]:
        return point, False

    def add(self, point: QgsPointXY) -> None:
        # Signaturen står ved siden av punktet, og kan ligge over grensen til et annet område.
        millimetre = self.canvas().mapUnitsPerPixel() * self.canvas().mapSettings().outputDpi() / 25.4
        index = self._layers.area_point_at(point, millimetre)
        if index is not None:
            n, e = self._session.document.to_world(self._session.document.groups[index].coordinates[0])
            point = QgsPointXY(float(e), float(n))
        try:
            result = self._session.run("dann-flate", {"sted": line_values([point])})
        except FAILURES as error:
            self.message.emit(f"{self.REFUSED}. {reason(error)}")
        else:
            self.finished.emit(result)
