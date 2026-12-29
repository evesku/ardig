"""Kartet i 3D ved siden av kartet, på samme sted og med de samme lagene."""

from __future__ import annotations

from collections.abc import Iterable
from math import cos, radians, sin

from qgis.core import Qgis, QgsGeometry, QgsMapLayer, QgsMapRendererParallelJob, QgsPointXY, QgsRectangle, QgsSettings
from qgis.gui import QgsMapCanvas, QgsVertexMarker
from qgis.PyQt.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from qgis.PyQt.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPolygonF, QTransform
from qgis.PyQt.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from .heights import MODELS, SYSTEMS, Heights, HeightService, np
from .move_tool import ADDING
from .properties_panel import Choice
from .scene import Camera, Scene, SceneError, distance_for, place_at, project

WAIT = 250
"""Millisekunder kartet skal ligge i ro før det hentes noe nytt."""
ROOM = 1.6
"""Hvor mye større området i 3D er enn kartet, så det er noe å se rundt kanten."""
SMALLEST, LARGEST = 200.0, 30_000.0
"""Sidene i området, i meter."""
SHARPEST = 4096
"""Største bredde og høyde på kartet som legges over terrenget, i piksler."""
STRETCHES = (1.0, 1.5, 2.0, 3.0)
FLATTEST, STEEPEST = 8.0, 90.0
"""Hvor lavt og hvor høyt det kan ses fra, i grader."""
START = 0.0, 45.0
"""Retningen og vinkelen 3D begynner med."""
CHOSEN = QColor(0, 90, 200)
MODEL, STRETCH = "ardig/hoydemodell", "ardig/hoydeoverdrivelse"
HELP = "Dra for å flytte. Høyreklikk og dra for å snu og vippe"


class ReliefView(QWidget):
    """Terrenget med kartet over. Midten og målestokken følger kartet, og et drag her flytter kartet."""

    settled = pyqtSignal()
    """Kartet har ligget i ro en stund."""
    pointed = pyqtSignal(object)
    """Stedet pekeren er over, eller None."""
    clicked = pyqtSignal(object, bool)
    failed = pyqtSignal(str)

    def __init__(self, canvas: QgsMapCanvas):
        super().__init__()
        self._canvas = canvas
        self._scene: Scene | None = None
        self.heights: Heights | None = None
        self.turn, self.tilt = START
        self.stretch = 1.0
        self._drawn: QImage | None = None
        """Bildet som vises. None når det må tegnes på nytt."""
        self._sky = QColor()
        self._pointer: QgsPointXY | None = None
        self._marker: QgsVertexMarker | None = None
        """Korset i kartet, der pekeren er i 3D."""
        self._pressed: QPointF | None = None
        self._last = QPointF()
        self._turning = self._moved = False
        self.setMinimumSize(200, 150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.compass = Compass(self)
        self.compass.clicked.connect(lambda: self.look(*START))
        self._still = QTimer(self)
        self._still.setSingleShot(True)
        self._still.setInterval(WAIT)
        self._still.timeout.connect(self.settled)
        canvas.extentsChanged.connect(self._follow)
        canvas.xyCoordinates.connect(self._point)
        canvas.installEventFilter(self)

    @property
    def camera(self) -> Camera:
        view = self._canvas.extent()
        center = view.center()
        height = self.heights.height_of(center) if self.heights else 0.0
        distance = distance_for(max(view.width(), view.height()))
        return Camera(center, height, distance, self.turn, self.tilt, self.stretch)

    def start(self) -> None:
        """Gjør klar skjermkortet. Gir SceneError når det ikke går."""
        if self._scene is None:
            self._scene = Scene()
        self._still.start()

    def stop(self) -> None:
        self._still.stop()
        self._point_at(None)

    def show_heights(self, heights: Heights) -> None:
        self.heights = heights
        self._try(lambda: self._scene.set_heights(heights))
        self.redraw()

    def show_map(self, image: QImage, area: QgsRectangle) -> None:
        self._try(lambda: self._scene.set_map(image, area))
        self.redraw()

    def clear(self) -> None:
        """Glem terrenget, og slipp minnet hos skjermkortet."""
        self.stop()
        if self._scene:
            self._scene.dispose()
        self._scene = self.heights = self._pointer = None
        self.redraw()

    def redraw(self) -> None:
        self._drawn = None
        self.update()

    def look(self, turn: float, tilt: float) -> None:
        self.turn, self.tilt = turn % 360, min(max(tilt, FLATTEST), STEEPEST)
        self.compass.show_turn(self.turn)
        self.redraw()

    def place_at(self, at: QPointF) -> QgsPointXY | None:
        return place_at(self.camera, self.size(), self.heights, at) if self.heights else None

    def position_of(self, place: QgsPointXY) -> QPointF | None:
        if not self.heights or not self.heights.area.contains(place):
            return None
        return project(self.camera, self.size(), place, self.heights.height_of(place))

    def _try(self, action) -> None:
        if self._scene is None:
            return
        try:
            action()
        except SceneError as error:
            self.failed.emit(str(error))

    def _follow(self) -> None:
        if self.isVisible():
            self._still.start()
            self.redraw()

    def _point(self, place: QgsPointXY | None) -> None:
        self._pointer = place
        if self.isVisible():
            self.update()

    def _point_at(self, place: QgsPointXY | None) -> None:
        """Vis i kartet hvor pekeren er i 3D."""
        if place and self._marker is None:
            marker = self._marker = QgsVertexMarker(self._canvas)
            marker.setIconType(QgsVertexMarker.IconType.ICON_CROSS)
            marker.setIconSize(18)
            marker.setPenWidth(3)
            marker.setColor(QColor(255, 255, 255))
            marker.setFillColor(QColor(0, 0, 0))
        if place:
            self._marker.setCenter(place)
        elif self._marker:
            self._canvas.scene().removeItem(self._marker)
            self._marker = None
        self.pointed.emit(place)

    def paintEvent(self, event) -> None:
        sky = self._canvas.canvasColor()
        if self._drawn is None or self._sky != sky:
            self._sky = sky
            ratio = self.devicePixelRatioF()
            size = QSize(max(round(self.width() * ratio), 1), max(round(self.height() * ratio), 1))
            self._drawn = QImage()
            self._try(lambda: self._draw(size, sky))
        painter = QPainter(self)
        painter.fillRect(self.rect(), sky)
        if self._drawn.isNull():
            return
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(QRectF(self.rect()), self._drawn)
        at = self.position_of(self._pointer) if self._pointer else None
        if at:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            for color, width in ((QColor(0, 0, 0, 170), 4), (QColor(255, 255, 255), 2)):
                painter.setPen(QPen(color, width))
                for x, y in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    painter.drawLine(at + QPointF(4 * x, 4 * y), at + QPointF(12 * x, 12 * y))

    def _draw(self, size: QSize, sky: QColor) -> None:
        self._drawn = self._scene.draw(self.camera, size, sky) or QImage()

    def eventFilter(self, watched, event) -> bool:
        if watched is self._canvas and event.type() == QEvent.Type.Leave:
            self._point(None)
        return False

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.compass.move(self.width() - self.compass.width() - 10, 10)
        self.redraw()

    def leaveEvent(self, event) -> None:
        if self.heights:
            self._point_at(None)

    def mousePressEvent(self, event) -> None:
        buttons = Qt.MouseButton
        if self.heights and event.button() in (buttons.LeftButton, buttons.RightButton, buttons.MiddleButton):
            self._pressed = self._last = QPointF(event.pos())
            self._turning, self._moved = event.button() != buttons.LeftButton, False

    def mouseMoveEvent(self, event) -> None:
        at = QPointF(event.pos())
        if not self.heights:
            return
        if self._pressed is None:
            self._point_at(self.place_at(at))
            return
        if not self._moved and (at - self._pressed).manhattanLength() < 4:
            return
        self._moved = True
        step, self._last = at - self._last, at
        if self._turning:
            self.look(self.turn + step.x() * 0.4, self.tilt + step.y() * 0.3)
        else:
            self._move(step)

    def _move(self, step: QPointF) -> None:
        """Flytt kartet så bakken midt i bildet følger pekeren."""
        view = self._canvas.extent()
        per_pixel = max(view.width(), view.height()) / max(self.height(), 1)
        right, ahead = -step.x() * per_pixel, step.y() * per_pixel / max(sin(radians(self.tilt)), 0.2)
        turn, center = radians(self.turn), view.center()
        self._canvas.setCenter(
            QgsPointXY(
                center.x() + right * cos(turn) + ahead * sin(turn),
                center.y() - right * sin(turn) + ahead * cos(turn),
            )
        )

    def mouseReleaseEvent(self, event) -> None:
        if self._pressed is None:
            return
        self._pressed = None
        if self._moved:
            if not self._turning:
                self._canvas.refresh()
        elif not self._turning and (place := self.place_at(QPointF(event.pos()))):
            self.clicked.emit(place, bool(event.modifiers() & ADDING))

    def wheelEvent(self, event) -> None:
        if self.heights and event.angleDelta().y():
            self._canvas.zoomByFactor(0.8 ** (event.angleDelta().y() / 120))
        event.accept()


class Compass(QToolButton):
    """Pilen mot nord. Et klikk ser mot nord igjen."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self._turn = 0.0
        self.setObjectName("compass")
        self.setFixedSize(34, 34)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setToolTip("Se mot nord igjen")

    def show_turn(self, turn: float) -> None:
        self._turn = turn
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(self.width() / 2, self.height() / 2)
        painter.rotate(-self._turn)
        painter.setPen(Qt.PenStyle.NoPen)
        for color, end in ((QColor(200, 50, 40), -11), (self.palette().color(self.foregroundRole()), 11)):
            painter.setBrush(color)
            painter.drawPolygon(QPolygonF([QPointF(-4.5, 0), QPointF(0, end), QPointF(4.5, 0)]))


class ReliefPanel(QWidget):
    message = pyqtSignal(str)

    def __init__(self, canvas: QgsMapCanvas):
        super().__init__()
        self.setObjectName("relief")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self._canvas = canvas
        self._system = ""
        self._area: QgsRectangle | None = None
        """Området som er hentet, eller er på vei."""
        self._followed: list[QgsMapLayer] = []
        self._flat: set[str] = set()
        """Lagene med signaturer og tekst. De blir uleselige når de ligger på skrå, og er ikke med."""
        self._image: tuple[QImage, QgsRectangle] | None = None
        """Kartet uten det som er valgt."""
        self._waiting: Heights | None = None
        """Høyder som venter på at kartet for samme område blir tegnet."""
        self._chosen: list[QgsGeometry] = []
        self._job: QgsMapRendererParallelJob | None = None
        self._again = False
        """Om kartet må tegnes en gang til, fordi noe endret seg underveis."""
        self._service = HeightService(self)
        self._service.received.connect(self._show_heights)
        self._service.failed.connect(self.show_failure)

        settings = QgsSettings()
        self.view = ReliefView(canvas)
        self.view.settled.connect(self._update)
        self.view.failed.connect(self.show_failure)
        self.model = self._choice("Terreng er bakken. Overflate har også trær og bygninger")
        for key, name in MODELS.items():
            self.model.addItem(name, key)
        self.model.setCurrentIndex(max(self.model.findData(settings.value(MODEL, "dtm")), 0))
        self.model.activated.connect(self._model_changed)
        self.stretch = self._choice("Hvor mye høydene er overdrevet")
        for stretch in STRETCHES:
            self.stretch.addItem(f"Høyde ×{stretch:g}".replace(".", ","), stretch)
        self.stretch.setCurrentIndex(max(self.stretch.findData(settings.value(STRETCH, 1.0, type=float)), 0))
        self.stretch.activated.connect(self._stretch_changed)
        self.view.stretch = self.stretch.currentData()
        self.status = QLabel()
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)

        top = QHBoxLayout()
        top.setContentsMargins(10, 6, 6, 6)
        top.setSpacing(6)
        top.addWidget(self.model, 1)
        top.addWidget(self.stretch, 1)
        below = QHBoxLayout()
        below.setContentsMargins(10, 6, 10, 6)
        below.addWidget(self.status, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 1, 0)
        layout.setSpacing(0)
        layout.addLayout(top)
        layout.addWidget(self.view, 1)
        layout.addLayout(below)
        canvas.layersChanged.connect(self._layers_changed)

    @staticmethod
    def _choice(tip: str) -> Choice:
        choice = Choice()
        choice.setToolTip(tip)
        # Panelet ligger først i vinduet, men tastene skal gå til kartet når det åpnes.
        choice.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        return choice

    def turn(self, on: bool) -> bool:
        """Vis eller skjul panelet. Svaret er om det vises."""
        if on:
            try:
                if not self._system:
                    raise SceneError("Åpne en fil med EUREF89 UTM 32, 33 eller 35 for å se kartet i 3D")
                if np is None:
                    raise SceneError("3D krever NumPy. Installer pakken python-numpy")
                self.view.start()
            except SceneError as error:
                self.message.emit(str(error))
                on = False
        self.setVisible(on)
        if on:
            self._layers_changed()
        else:
            self._stop()
            self.view.clear()
        return on

    def open(self, system: str, flat: Iterable[QgsMapLayer] = ()) -> None:
        """``flat`` er lagene som bare vises i kartet."""
        self._system = system if system in SYSTEMS else ""
        self._flat = {layer.id() for layer in flat}

    def close_document(self) -> None:
        self._stop()
        self._service.forget()
        self.view.clear()
        self.view.look(*START)
        self._system, self._chosen = "", []

    def show_chosen(self, shapes: list[QgsGeometry]) -> None:
        """Omrissene av det som er valgt i kartet."""
        self._chosen = [shape for shape in shapes if not shape.isEmpty()]
        if self.isVisible():
            self._lay_map()

    def show_failure(self, reason: str) -> None:
        self._area = None  # Prøv igjen neste gang kartet flyttes.
        self.status.setText(reason)

    def _stop(self) -> None:
        self._service.cancel()
        self._follow([])
        self._area = self._image = self._waiting = None
        if job := self._job:
            self._job = None
            job.cancel()

    def _model_changed(self, _row: int = 0) -> None:
        QgsSettings().setValue(MODEL, self.model.currentData())
        self._fetch()

    def _stretch_changed(self, _row: int = 0) -> None:
        self.view.stretch = self.stretch.currentData()
        QgsSettings().setValue(STRETCH, self.view.stretch)
        self.view.redraw()

    # Området følger kartet, men hentes bare på nytt når kartet er flyttet eller zoomet et stykke.

    def _update(self) -> None:
        if not self._system or not self.isVisible():
            return
        view = self._canvas.extent()
        needed = max(view.width(), view.height())
        if needed > LARGEST:
            self.status.setText("Zoom inn for å hente høydene her")
            return
        side = round(min(max(needed * ROOM, SMALLEST), LARGEST))
        if self._area and self._area.contains(view) and self._area.width() < 2 * side:
            return
        center = view.center()
        x, y = round(center.x() - side / 2), round(center.y() - side / 2)
        self._area = QgsRectangle(x, y, x + side, y + side)
        self._waiting = None
        self._fetch()
        self._draw_map()

    def _fetch(self) -> None:
        if self._area:
            self.status.setText("Henter høydene fra Kartverket …")
            self._service.fetch(self.model.currentData(), self._system, self._area)

    def _show_heights(self, heights: Heights) -> None:
        self._waiting = heights
        self.status.setText("Tegner kartet over terrenget …")
        self._combine()

    def _combine(self) -> None:
        """Vis høydene og kartet når begge dekker det samme området."""
        if self._waiting and self._image and self._image[1] == self._waiting.area:
            heights, self._waiting = self._waiting, None
            self.status.setText(HELP)
            self.view.show_heights(heights)
            self._lay_map()

    # Kartet tegnes av QGIS i bakgrunnen, med de samme lagene som i kartvinduet.

    @property
    def _layers(self) -> list[QgsMapLayer]:
        return [layer for layer in self._canvas.layers() if layer.id() not in self._flat]

    def _layers_changed(self) -> None:
        if self.isVisible():
            self._follow(self._layers)
            self._draw_map()

    def _follow(self, layers: list[QgsMapLayer]) -> None:
        for layer in self._followed:
            try:
                layer.repaintRequested.disconnect(self._draw_map)
            except (RuntimeError, TypeError):
                pass  # Laget er slettet.
        self._followed = layers
        for layer in layers:
            layer.repaintRequested.connect(self._draw_map)

    def _draw_map(self, *_args) -> None:
        if not self._area or not self.isVisible():
            return
        if self._job:
            self._job.cancelWithoutBlocking()  # Den neste begynner når denne har stoppet.
            self._again = True
            return
        area = QgsRectangle(self._area)
        settings = self._canvas.mapSettings()
        pixels = area.width() / self._canvas.mapUnitsPerPixel() * self.devicePixelRatioF()
        side = round(min(max(pixels, 1024), SHARPEST))
        # Strekene skal være like brede som i kartet.
        settings.setOutputDpi(settings.outputDpi() * side * self._canvas.mapUnitsPerPixel() / area.width())
        settings.setDevicePixelRatio(1)
        settings.setOutputSize(QSize(side, side))
        settings.setRotation(0)
        settings.setExtent(area)
        settings.setLayers(self._layers)
        settings.setFlag(Qgis.MapSettingsFlag.DrawLabeling, False)  # Tekst blir uleselig når den ligger på skrå.
        self._again = False
        job = self._job = QgsMapRendererParallelJob(settings)
        job.finished.connect(lambda: self._map_drawn(job, area))
        job.start()

    def _map_drawn(self, job: QgsMapRendererParallelJob, area: QgsRectangle) -> None:
        if self._job is not job:
            return
        self._job = None
        if self._again:
            self._draw_map()
            return
        self._image = job.renderedImage(), area
        if self._waiting:
            self._combine()
        else:
            self._lay_map()

    def _lay_map(self) -> None:
        """Legg kartet over terrenget, med omrisset av det som er valgt."""
        heights = self.view.heights
        if not self._image or not heights or self._image[1] != heights.area:
            return
        image, area = self._image
        if self._chosen:
            image = QImage(image)
            scale = image.width() / area.width()
            place = QTransform(scale, 0, 0, -scale, -area.xMinimum() * scale, area.yMaximum() * scale)
            painter = QPainter(image)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            for color, width in ((QColor(255, 255, 255), 7), (CHOSEN, 4)):
                painter.setPen(QPen(color, width * max(image.width() / 2048, 1)))
                for shape in self._chosen:
                    painter.drawPath(place.map(_outline(shape)))
            painter.end()
        self.view.show_map(image, area)


def _outline(shape: QgsGeometry) -> QPainterPath:
    path = QPainterPath()
    for part in shape.constParts():
        lines = [part.exteriorRing(), *map(part.interiorRing, range(part.numInteriorRings()))] if hasattr(part, "exteriorRing") else [part]
        for line in lines:
            path.addPolygon(line.asQPolygonF())
    return path
