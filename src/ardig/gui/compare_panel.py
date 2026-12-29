"""Flybilder fra andre år ved siden av kartet, på samme sted og i samme målestokk."""

from __future__ import annotations

from collections.abc import Callable

from qgis.core import QgsMapRendererParallelJob, QgsMapSettings, QgsPointXY, QgsRectangle, QgsVectorLayer
from qgis.gui import QgsMapCanvas
from qgis.PyQt.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from qgis.PyQt.QtGui import QColor, QImage, QPainter, QPen
from qgis.PyQt.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from .nib import NibLogin
from .projects import Project, ProjectService, pick
from .properties_panel import Choice

WAIT = 250
"""Millisekunder kartet skal ligge i ro før det hentes noe nytt."""
LARGEST = 2048
"""Største bredde og høyde på bildene det spørs etter."""
LINES, HALO = QColor(255, 225, 60), QColor(0, 0, 0, 150)


class ImageView(QWidget):
    """Bildet med grensene over. Midten og målestokken følger kartet, og et drag her flytter kartet."""

    moved = pyqtSignal()
    """Kartet har ligget i ro en stund på et nytt sted."""
    clicked = pyqtSignal()

    def __init__(self, canvas: QgsMapCanvas):
        super().__init__()
        self._canvas = canvas
        self._curves: QgsVectorLayer | None = None
        self._shown = True
        """Om grensene skal vises."""
        self._image: tuple[QImage, QgsRectangle] | None = None
        self._lines: tuple[QImage, QImage, QgsRectangle] | None = None
        self._job: QgsMapRendererParallelJob | None = None
        self._again = False
        """Om grensene må tegnes en gang til, fordi noe endret seg underveis."""
        self._pointer: QgsPointXY | None = None
        self._grabbed: QPointF | None = None
        self._pressed = QPointF()
        self.setMinimumSize(200, 150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._still = QTimer(self)
        self._still.setSingleShot(True)
        self._still.setInterval(WAIT)
        self._still.timeout.connect(self._settled)
        canvas.extentsChanged.connect(self._follow)
        canvas.xyCoordinates.connect(self.point)
        canvas.installEventFilter(self)

    @property
    def extent(self) -> QgsRectangle:
        """Utsnittet med samme midte og målestokk som kartet."""
        view = self._canvas.extent()
        per_pixel = view.width() / max(self._canvas.width(), 1)
        center = view.center()
        width, height = self.width() * per_pixel / 2, self.height() * per_pixel / 2
        return QgsRectangle(center.x() - width, center.y() - height, center.x() + width, center.y() + height)

    @property
    def pixels(self) -> QSize:
        ratio = min(self.devicePixelRatioF(), LARGEST / max(self.width(), self.height(), 1))
        return QSize(max(round(self.width() * ratio), 1), max(round(self.height() * ratio), 1))

    def open(self, curves: QgsVectorLayer) -> None:
        self._curves = curves
        curves.repaintRequested.connect(self._draw_lines)

    def show_lines(self, on: bool) -> None:
        self._shown = on
        self._draw_lines()
        self.update()

    def close_document(self) -> None:
        self._still.stop()
        self._shown = True
        if self._curves:
            self._curves.repaintRequested.disconnect(self._draw_lines)
        self._curves = None
        if job := self._job:
            self._job = None
            job.cancel()
        self._image = self._lines = self._pointer = None
        self.update()

    def refresh(self) -> None:
        self._still.start()

    def show_image(self, image: QImage | None, extent: QgsRectangle | None = None) -> None:
        self._image = (image, extent) if image else None
        self.update()

    def _follow(self) -> None:
        if self.isVisible():
            self._still.start()
            self.update()

    def _settled(self) -> None:
        self._draw_lines()
        self.moved.emit()

    def point(self, place: QgsPointXY | None) -> None:
        self._pointer = place
        if self.isVisible():
            self.update()

    # Grensene tegnes av QGIS i bakgrunnen, for det kan være mange av dem.

    def _draw_lines(self) -> None:
        if not self._curves or not self.isVisible():
            return
        if self._job:
            self._job.cancelWithoutBlocking()  # Den neste begynner når denne har stoppet.
            self._again = True
            return
        settings = QgsMapSettings()
        settings.setLayers([self._curves])
        settings.setDestinationCrs(self._curves.crs())
        settings.setOutputSize(self.pixels)
        settings.setOutputDpi(self.logicalDpiX() * self.pixels.width() / max(self.width(), 1))
        settings.setExtent(self.extent)
        settings.setBackgroundColor(QColor(0, 0, 0, 0))
        self._again = False
        job = self._job = QgsMapRendererParallelJob(settings)
        job.finished.connect(lambda: self._lines_drawn(job))
        job.start()

    def _lines_drawn(self, job: QgsMapRendererParallelJob) -> None:
        if self._job is not job:
            return
        self._job = None
        if self._again:
            self._draw_lines()
            return
        drawn = job.renderedImage()
        self._lines = (_tinted(drawn, HALO), _tinted(drawn, LINES), job.mapSettings().visibleExtent())
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._canvas.canvasColor())
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if not self._curves:
            return
        view = self.extent
        if self._image:
            painter.drawImage(self._place(self._image[1], view), self._image[0])
        if self._lines and self._shown:
            halo, lines, extent = self._lines
            place = self._place(extent, view)
            for x, y in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                painter.drawImage(place.translated(x, y), halo)
            painter.drawImage(place, lines)
        if self._pointer:
            x = (self._pointer.x() - view.xMinimum()) / view.width() * self.width()
            y = (view.yMaximum() - self._pointer.y()) / view.height() * self.height()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            for color, width in ((QColor(0, 0, 0, 170), 4), (QColor(255, 255, 255), 2)):
                painter.setPen(QPen(color, width))
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    painter.drawLine(QPointF(x + 4 * dx, y + 4 * dy), QPointF(x + 12 * dx, y + 12 * dy))

    def _place(self, extent: QgsRectangle, view: QgsRectangle) -> QRectF:
        """Hvor i vinduet et utsnitt ligger nå. Det gamle bildet følger med til det nye er hentet."""
        across, down = self.width() / view.width(), self.height() / view.height()
        return QRectF(
            (extent.xMinimum() - view.xMinimum()) * across,
            (view.yMaximum() - extent.yMaximum()) * down,
            extent.width() * across,
            extent.height() * down,
        )

    def eventFilter(self, watched, event) -> bool:
        if watched is self._canvas and event.type() == QEvent.Type.Leave:
            self._pointer = None
            self.update()
        return False

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._still.start()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._grabbed = self._pressed = QPointF(event.pos())

    def mouseMoveEvent(self, event) -> None:
        if self._grabbed is None or not self._curves:
            return
        at, view = QPointF(event.pos()), self.extent
        per_pixel, center = view.width() / self.width(), view.center()
        moved = at - self._grabbed
        self._grabbed = at
        self._canvas.setCenter(QgsPointXY(center.x() - moved.x() * per_pixel, center.y() + moved.y() * per_pixel))

    def mouseReleaseEvent(self, event) -> None:
        if self._grabbed is None:
            return
        self._grabbed = None
        if (QPointF(event.pos()) - self._pressed).manhattanLength() < 4:
            self.clicked.emit()
        else:
            self._canvas.refresh()

    def wheelEvent(self, event) -> None:
        if self._curves and event.angleDelta().y():
            self._canvas.zoomByFactor(0.5 if event.angleDelta().y() > 0 else 2)
        event.accept()


class ComparePanel(QWidget):
    message = pyqtSignal(str)
    date_chosen = pyqtSignal(object)
    """Fotodatoen til bildet, når brukeren vil sette den på det som endres."""

    def __init__(self, canvas: QgsMapCanvas, login: NibLogin, log_in: Callable[[], bool]):
        super().__init__()
        self.setObjectName("compare")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self._login, self._log_in = login, log_in
        self._system = ""
        self._projects: list[Project] = []
        self._wanted: Project | None = None
        """Bildet brukeren valgte. Dekker det ikke stedet, vises det som er nærmest i tid."""
        self._listed_at: QgsPointXY | None = None
        self._failed = False
        self._service = ProjectService(login, self)
        self._service.listed.connect(self._show_list)
        self._service.received.connect(self._show_image)
        self._service.failed.connect(self._show_failure)

        self.view = ImageView(canvas)
        self.view.moved.connect(self._update)
        self.view.clicked.connect(self._try_again)
        self.choice = Choice()
        self.choice.setToolTip("Flybildene som dekker midten av kartet")
        # Panelet ligger først i vinduet, men tastene skal gå til kartet når det åpnes.
        self.choice.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.choice.setMinimumContentsLength(12)
        self.choice.setSizeAdjustPolicy(Choice.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.choice.activated.connect(self._choose)
        self.status = QLabel()
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        self.use_date = QPushButton("Bruk fotodatoen")
        self.use_date.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.use_date.setToolTip("Sett datoen til dette bildet på det du endrer, under «Registrering»")
        self.use_date.clicked.connect(lambda: self.date_chosen.emit(self.shown.date))

        self._top = QHBoxLayout()
        self._top.setContentsMargins(10, 6, 6, 6)
        self._top.addWidget(self.choice, 1)
        below = QHBoxLayout()
        below.setContentsMargins(10, 6, 10, 6)
        below.addWidget(self.status, 1)
        below.addWidget(self.use_date)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 1, 0)
        layout.setSpacing(0)
        layout.addLayout(self._top)
        layout.addWidget(self.view, 1)
        layout.addLayout(below)
        self._fill()

    @property
    def shown(self) -> Project | None:
        return self.choice.currentData()

    def add_button(self, action) -> None:
        button = QToolButton()
        button.setDefaultAction(action)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._top.addWidget(button)

    def turn(self, on: bool) -> bool:
        """Vis eller skjul panelet. Svaret er om det vises."""
        if on and not self._system:
            self.message.emit("Åpne en fil med EUREF89 UTM for å sammenligne flybilder")
            on = False
        elif on and not self._login.known:
            on = self._log_in()
        self.setVisible(on)
        if on:
            self.view.refresh()
        else:
            self._service.cancel()
        return on

    def open(self, curves: QgsVectorLayer) -> None:
        self._system = curves.crs().authid()
        self.view.open(curves)
        self.view.refresh()
        self.status.setText("" if self._system else "Flybilder krever at filen oppgir EUREF89 UTM")

    def close_document(self) -> None:
        self._service.forget()
        self.view.close_document()
        self._system, self._wanted, self._listed_at = "", None, None
        self._projects = []
        self._fill()

    def step(self, places: int) -> None:
        """Gå til et eldre bilde med 1, eller et nyere med -1."""
        if not self.isVisible():
            self.message.emit("Slå på «Sammenlign» for å bla i flybildene")
        elif self._projects:
            row = self.choice.currentIndex() + places
            if 0 <= row < len(self._projects):
                self.choice.setCurrentIndex(row)
                self._choose()
            else:
                self.message.emit(f"Dette er det {'eldste' if places > 0 else 'nyeste'} bildet her")

    def _choose(self, _row: int = 0) -> None:
        self._wanted = self.shown
        self.view.show_image(None)
        self._fetch()

    def _update(self) -> None:
        """Hent det som trengs når kartet har flyttet seg. Listen gjelder midten av kartet."""
        if not self._system or not self.isVisible():
            return
        extent = self.view.extent
        center = extent.center()
        if self._listed_at is None or self._listed_at.distance(center) > extent.width() / 4:
            self._listed_at = center
            self.status.setText("Leter etter flybilder …")
            self._service.list_projects(center, int(self._system.split(":")[1]))
        if self.shown:
            self._fetch()

    def _show_list(self, projects: list[Project]) -> None:
        before, self._projects = self.shown, projects
        self._fill()
        if self.shown is None:
            self._service.cancel()
            self.view.show_image(None)
            self.status.setText("Ingen flybilder dekker dette stedet")
        elif self.shown != before:
            self.view.show_image(None)
            self._fetch()
        elif self.status.text().startswith("Leter"):
            self.status.clear()

    def _fill(self) -> None:
        self.choice.clear()
        for project in self._projects:
            self.choice.addItem(project.label, project)
        chosen = pick(self._projects, self._wanted)
        self.choice.setCurrentIndex(self._projects.index(chosen) if chosen else -1)
        self.choice.setEnabled(bool(self._projects))
        self.use_date.setEnabled(bool(chosen and chosen.date))

    def _fetch(self) -> None:
        self._failed = False
        self.use_date.setEnabled(self.shown.date is not None)
        self.status.setText("Henter bildet …")
        self._service.fetch_image(self.shown, self.view.extent, self.view.pixels, self._system)

    def _show_image(self, image, extent: QgsRectangle) -> None:
        self._failed = False
        self.view.show_image(image, extent)
        self.status.clear()

    def _show_failure(self, reason: str) -> None:
        self._failed = True
        self.view.show_image(None)
        self.status.setText(f"{reason}. Klikk i bildet for å prøve igjen")

    def _try_again(self) -> None:
        if self._failed and (self._login.known or self._log_in()):
            self._failed, self._listed_at = False, None
            self._update()


def _tinted(image: QImage, color: QColor) -> QImage:
    """Det samme bildet i én farge. Det gjennomsiktige forblir gjennomsiktig."""
    result = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    painter = QPainter(result)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(result.rect(), color)
    painter.end()
    return result
