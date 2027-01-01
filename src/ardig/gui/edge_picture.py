"""Bakgrunnskartet tegnet til et bilde i minnet, så kanten kan følges i det."""

from __future__ import annotations

import numpy as np
from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsMapRendererParallelJob,
    QgsMapSettings,
    QgsRasterLayer,
    QgsRectangle,
)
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


BLOCK = 1024
"""Bredden og høyden på hver bit av et bilde langs en linje, i piksler."""
LONGEST = 3000.0
"""Så bred eller høy kan rammen rundt en linje være for at den skal vurderes, i meter."""


def along(system: QgsCoordinateReferenceSystem, layer: QgsRasterLayer, line: list[tuple[float, float]], margin: float) -> Picture | None:
    """Ett bilde rundt hele linjen, hentet mens det ventes. Bare bitene linjen går gjennom, hentes.

    Det som mangler, har 0 i den fjerde fargen. None når linjen er for stor.
    """
    xs, ys = zip(*line)
    left, top = min(xs) - margin, max(ys) + margin
    width, height = max(xs) + margin - left, top - (min(ys) - margin)
    if max(width, height) > LONGEST:
        return None
    columns, rows = int(width / RESOLUTION) + 1, int(height / RESOLUTION) + 1
    result = np.zeros((rows, columns, 4), np.uint8)
    size_ = BLOCK * RESOLUTION
    wanted = set()
    for (ax, ay), (bx, by) in zip(line, line[1:]):
        steps = int(np.hypot(bx - ax, by - ay) / margin) + 1
        for share in np.linspace(0, 1, steps + 1):
            x, y = ax + (bx - ax) * share, ay + (by - ay) * share
            for dx in (-margin, margin):
                for dy in (-margin, margin):
                    wanted.add((int((x + dx - left) / size_), int((top - y - dy) / size_)))
    relief = bool(layer.customProperty(RELIEF_PROPERTY))
    jobs = []
    for column, row in sorted(wanted):
        x, y = left + column * size_, top - row * size_
        last = (BLOCK - 1) * RESOLUTION
        job = QgsMapRendererParallelJob(settings_for(system, layer, x, y - last, x + last, y))
        job.start()
        jobs.append((job, column, row))
    for job, column, row in jobs:
        job.waitForFinished()
        image = job.renderedImage().convertToFormat(QImage.Format.Format_RGBA8888)
        data = image.constBits()
        data.setsize(image.sizeInBytes())
        pixels = np.frombuffer(data, np.uint8).reshape((image.height(), image.bytesPerLine() // 4, 4))
        x, y = column * BLOCK, row * BLOCK
        if x < 0 or y < 0 or x >= columns or y >= rows:
            continue
        part = result[y : y + BLOCK, x : x + BLOCK]
        part[:] = pixels[: part.shape[0], : part.shape[1]]
    found = Picture(result, left, top, RESOLUTION)
    return textured(found) if relief else found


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
