"""Høydene til 3D-visningen: nasjonal høydemodell fra Kartverket, som åpen tjeneste uten innlogging."""

from __future__ import annotations

import tempfile
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode

from qgis.core import QgsNetworkAccessManager, QgsPointXY, QgsRasterLayer, QgsRectangle
from qgis.PyQt.QtCore import QObject, pyqtSignal
from qgis.PyQt.QtNetwork import QNetworkReply, QNetworkRequest

from .nib import safe_request

try:
    import numpy as np
except ImportError:  # Følger med QGIS på Windows, men er en egen pakke i noen Linux-utgaver.
    np = None

URL = "https://wcs.geonorge.no/skwms1"
MODELS = {"dtm": "Terreng", "dom": "Overflate"}
"""Terrengmodellen er bakken, og overflatemodellen har også trær og bygninger."""
SYSTEMS = {"EPSG:25832", "EPSG:25833", "EPSG:25835"}
FINEST = 1.0
"""Meter mellom høydene i den nasjonale modellen."""
MOST = 800
"""Flest høyder langs hver side."""
LOWEST, HIGHEST = -1000.0, 3000.0
"""Tall utenfor dette er ikke høyder i Norge, men merker steder uten data."""
KEPT = 6
"""Antall områder som huskes, så det går fort å bytte modell og komme tilbake."""


@dataclass(frozen=True, eq=False)
class Heights:
    """Høydene i et rutenett, med nord øverst. Hver høyde gjelder midten av ruten sin."""

    area: QgsRectangle
    values: np.ndarray

    @property
    def cell(self) -> tuple[float, float]:
        rows, columns = self.values.shape
        return self.area.width() / columns, self.area.height() / rows

    def at(self, east, north):
        """Høyden på stedene, jevnet mellom de fire nærmeste. Utenfor området gjelder kanten."""
        rows, columns = self.values.shape
        width, height = self.cell
        x = np.clip((np.asarray(east) - self.area.xMinimum()) / width - 0.5, 0, columns - 1)
        y = np.clip((self.area.yMaximum() - np.asarray(north)) / height - 0.5, 0, rows - 1)
        left = np.minimum(x.astype(int), columns - 2)
        top = np.minimum(y.astype(int), rows - 2)
        across, down = x - left, y - top
        upper = self.values[top, left] * (1 - across) + self.values[top, left + 1] * across
        lower = self.values[top + 1, left] * (1 - across) + self.values[top + 1, left + 1] * across
        return upper * (1 - down) + lower * down

    def height_of(self, place: QgsPointXY) -> float:
        return float(self.at(place.x(), place.y()))


def request_url(model: str, system: str, area: QgsRectangle) -> str:
    zone = system.split(":")[1]
    columns, rows = (max(min(round(side / FINEST), MOST), 2) for side in (area.width(), area.height()))
    return f"{URL}/wcs.hoyde-{model}-nhm-{zone}?" + urlencode(
        {
            "SERVICE": "WCS",
            "VERSION": "1.0.0",
            "REQUEST": "GetCoverage",
            "COVERAGE": f"nhm_{model}_topo_{zone}",
            "CRS": system,
            "BBOX": f"{area.xMinimum()},{area.yMinimum()},{area.xMaximum()},{area.yMaximum()}",
            "WIDTH": columns,
            "HEIGHT": rows,
            "FORMAT": "GeoTIFF",
            "INTERPOLATION": "bilinear",
        }
    )


def read_heights(body: bytes, area: QgsRectangle) -> Heights | None:
    """Høydene i en GeoTIFF. None når den ikke kan leses, eller ikke har noen høyder."""
    with tempfile.TemporaryDirectory(prefix="ardig-", ignore_cleanup_errors=True) as folder:
        file = Path(folder) / "hoyder.tif"
        file.write_bytes(body)
        layer = QgsRasterLayer(str(file), "høyder", "gdal")
        if not layer.isValid():
            return None
        provider = layer.dataProvider()
        columns, rows = provider.xSize(), provider.ySize()
        block = provider.block(1, provider.extent(), columns, rows)
        data, size = bytes(block.data()), block.dataTypeSize()
        del block, provider, layer  # Ellers er filen i bruk, og Windows kan ikke slette den.
    if size != 4 or min(columns, rows) < 2 or len(data) != 4 * columns * rows:
        return None
    values = np.frombuffer(data, np.float32).reshape(rows, columns).copy()
    known = np.isfinite(values) & (values > LOWEST) & (values < HIGHEST)
    if not known.any():
        return None
    values[~known] = values[known].min()
    return Heights(QgsRectangle(area), values)


class HeightService(QObject):
    """Henter høydene uten at vinduet stopper. En ny forespørsel avbryter den forrige."""

    received = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._reply: QNetworkReply | None = None
        self._kept: OrderedDict[str, Heights] = OrderedDict()

    def fetch(self, model: str, system: str, area: QgsRectangle) -> None:
        self.cancel()
        url = request_url(model, system, area)
        if url in self._kept:
            self._kept.move_to_end(url)
            self.received.emit(self._kept[url])
            return
        reply = self._reply = QgsNetworkAccessManager.instance().get(safe_request(url))

        def finished() -> None:
            reply.deleteLater()
            if self._reply is reply:
                self._reply = None
                self._read(url, area, reply)

        reply.finished.connect(finished)

    def cancel(self) -> None:
        reply, self._reply = self._reply, None
        if reply:
            reply.abort()

    def forget(self) -> None:
        self.cancel()
        self._kept.clear()

    def _read(self, url: str, area: QgsRectangle, reply: QNetworkReply) -> None:
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        if status != 200:
            self.failed.emit(f"Høydene kunne ikke hentes fra Kartverket ({status or 'ingen kontakt'})")
        elif (heights := read_heights(bytes(reply.readAll()), area)) is None:
            self.failed.emit("Kartverket har ingen høyder her")
        else:
            self._kept[url] = heights
            if len(self._kept) > KEPT:
                self._kept.popitem(last=False)
            self.received.emit(heights)
