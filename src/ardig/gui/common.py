"""Det flere av modulene i vinduet bruker, og som ikke hører til én av dem."""

from __future__ import annotations

from qgis.PyQt.QtCore import QEvent, QRectF, QSize, Qt
from qgis.PyQt.QtGui import QColor, QPainter, QPen
from qgis.PyQt.QtWidgets import QComboBox, QLabel, QListWidget, QWidget

from ..topology import EditRejected

REACH = 10
"""Avstanden i piksler der pekeren treffer et punkt eller en grense."""
ADDING = Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier
"""Taster som legger flaten til dem som er valgt."""
ALLOWED, REJECTED = QColor(0, 90, 200), QColor(200, 30, 30)
MISSING_COLOR = QColor("#e5484d")
"""Rammen rundt et påkrevd felt uten verdi. Fargen synes både i lyst og mørkt utseende."""

INITIALS = "ardig/initialer"
"""Innstillingen med initialene som settes foran friteksten."""
DETAIL_TITLES = {
    "KLASSIFISERINGSMETODE": "Metode",
    "ARAVGRTYPE": "Avgrensning",
    "DATAFANGSTDATO": "Datafangst",
    "VERIFISERINGSDATO": "Verifisert",
    "DATAFANGSTMETODE": "Målemetode",
}


def reason(error: Exception) -> str:
    """Årsaken til at en endring ble avvist."""
    return str(error.problems[0]) if isinstance(error, EditRejected) else str(error)


def named_label(name: str, text: str = "") -> QLabel:
    """En tekst med utseendet som hører til navnet i stilarket."""
    result = QLabel(text)
    result.setObjectName(name)
    return result


def frame_missing(field: QWidget) -> None:
    """Tegn rød ramme oppå feltet. En ramme i stilarket ville endret resten av listen også."""
    painter = QPainter(field)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(MISSING_COLOR, 2))
    painter.drawRoundedRect(QRectF(field.rect()).adjusted(1, 1, -1, -1), 5, 5)
    painter.end()


class Choice(QComboBox):
    """``missing`` er sann når egenskapen er påkrevd, og minst ett av objektene ikke har den."""

    missing = False

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self.missing:
            frame_missing(self)

    def wheelEvent(self, event) -> None:
        # Hjulet skal rulle panelet, ikke endre egenskaper.
        event.ignore()


class FittedList(QListWidget):
    """En liste som er så høy som innholdet, så hele panelet ruller under ett."""

    def __init__(self):
        super().__init__()
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.model().rowsInserted.connect(self._fit)
        self.model().rowsRemoved.connect(self._fit)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.StyleChange, QEvent.Type.FontChange):
            self._fit()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._fit()

    def _fit(self, *_args) -> None:
        self.setFixedHeight(sum(self.sizeHintForRow(row) for row in range(self.count())) + 4)


class ElidedLabel(QLabel):
    """Høyrestilt tekst som forkortes når den ikke får plass."""

    def minimumSizeHint(self) -> QSize:
        return QSize(20, super().minimumSizeHint().height())

    def paintEvent(self, event) -> None:
        text = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, self.width())
        painter = QPainter(self)
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, text)
        painter.end()
