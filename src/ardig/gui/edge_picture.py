"""Bakgrunnskartet tegnet til et bilde i minnet, så kanten kan følges i det."""

from __future__ import annotations

import numpy as np
from qgis.core import QgsCoordinateReferenceSystem, QgsMapSettings, QgsRasterLayer, QgsRectangle
from qgis.gui import QgsMapCanvas
from qgis.PyQt.QtCore import QSize
from qgis.PyQt.QtGui import QColor, QImage

from ..edges import RESOLUTION, Picture, textured


RELIEF_PROPERTY = "ardig/relieff"
"""Merker et kartlag som skyggerelieff, så forslagene ser på mønsteret i det og ikke bare gråtonen."""


def background(canvas: QgsMapCanvas) -> QgsRasterLayer | None:
    """Det øverste flybildet i kartet. Høydemodeller og temakart fra filer har ett bånd, og viser ingen kanter."""
    return next(
        (
            layer
            for layer in canvas.layers()
            if isinstance(layer, QgsRasterLayer) and (layer.providerType() == "wms" or layer.bandCount() >= 3)
        ),
        None,
    )


def size(left: float, bottom: float, right: float, top: float) -> tuple[int, int]:
    """Bredden og høyden på bildet av området, i piksler."""
    columns, rows = (int((high - low) / RESOLUTION) + 1 for low, high in ((left, right), (bottom, top)))
    return columns, rows


def settings(canvas: QgsMapCanvas, layer: QgsRasterLayer, left: float, bottom: float, right: float, top: float) -> QgsMapSettings:
    """Tegn laget i området, i koordinatsystemet til kartet."""
    return settings_for(canvas.mapSettings().destinationCrs(), layer, left, bottom, right, top)


def settings_for(
    system: QgsCoordinateReferenceSystem, layer: QgsRasterLayer, left: float, bottom: float, right: float, top: float
) -> QgsMapSettings:
    columns, rows = size(left, bottom, right, top)
    result = QgsMapSettings()
    result.setLayers([layer])
    result.setDestinationCrs(system)
    result.setOutputSize(QSize(columns, rows))
    result.setExtent(QgsRectangle(left, top - rows * RESOLUTION, left + columns * RESOLUTION, top))
    result.setBackgroundColor(QColor(0, 0, 0, 0))
    result.setOutputImageFormat(QImage.Format.Format_ARGB32)
    return result


def picture(image: QImage, left: float, top: float, holes: bool = False, relief: bool = False) -> Picture | None:
    """Bildet som tall, eller None når kartet mangler bilder i noe av det.

    Med ``holes`` kan noe mangle, bare ikke i midten. Da er den fjerde fargen 0 der.
    """
    image = image.convertToFormat(QImage.Format.Format_RGBA8888)
    data = image.constBits()
    data.setsize(image.sizeInBytes())
    shape = (image.height(), image.bytesPerLine() // 4, 4)
    pixels = np.frombuffer(data, np.uint8).reshape(shape)[:, : image.width()].copy()
    if (pixels[..., 3] == 0).any():
        if holes and pixels[pixels.shape[0] // 2, pixels.shape[1] // 2, 3]:
            result = Picture(pixels, left, top, RESOLUTION)
            return textured(result) if relief else result
        return None
    result = Picture(pixels[..., :3], left, top, RESOLUTION)
    return textured(result) if relief else result
