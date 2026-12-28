"""Prøve: en linje som følger den synlige kanten i flybildet.

Brukeren klikker noen få punkter, og linjen mellom dem legges der fargen skifter
mest. Metoden er vanlig bildebehandling, uten KI-modell. Bildet leses fra
bakgrunnskartet som vises, altså rett fra WMS eller WMTS, og utvidelsen har det
bare i minnet mens linjen regnes ut.

``følg-kant`` tegner om en del av en grense. ``mål-kanter`` endrer ingenting, men
teller hvor mange klikk grensene i kartutsnittet ville krevd med og uten metoden.
Begge må kjøres i kartvinduet.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from decimal import Decimal
from functools import lru_cache
from typing import NamedTuple

import numpy as np

from ardig.builtin import number
from ardig.extensions import Parameter, Registry, Tool, ToolResult
from ardig.redraw import redraw_boundary
from ardig.sosi import Document, Group, SosiError
from ardig.topology import CURVES

XY = tuple[float, float]

RESOLUTION = 0.4
"""Meter per piksel i bildet som hentes, og mellom stedene som prøves."""
REACH = 25.0
"""Hvor langt fra den rette linjen mellom to klikk kanten kan ligge, i meter."""
BULGE = 0.2
"""Hvor langt fra den rette linjen kanten kan ligge, som del av lengden mellom klikkene."""
SLACK = 3
"""Hvor mange steg et klikk kan bomme på kanten."""
BAND = 1.6
"""Hvor bredt belte som sammenlignes på hver side av kanten, i meter."""
STEEPEST = 1
"""Hvor mange steg linjen kan flytte seg sidelengs for hvert steg framover."""
BEND = 0.8
"""Prisen for å flytte seg ett steg sidelengs. En tydelig kant gir 1 for hvert steg."""
WEAKEST = 12.0
"""Minste fargeforskjell over kanten, fra 0 til 255. Under dette blir linjen rett."""
TOLERANCE = 0.5
"""Hvor mye linjen kan endres når overflødige punkt fjernes, i meter."""
ACCEPTED = 2.0
"""Hvor langt fra grensen linjen kan ligge når klikkene telles, i meter."""
SHORTEST = 30.0
"""Kortere grenser telles ikke, i meter."""
MOST = 100
"""Flere grenser enn dette telles ikke på en gang. Da brukes et jevnt utvalg."""
LARGEST = 4000
"""Største bredde og høyde på bildet som hentes, i piksler."""


def register(registry: Registry) -> None:
    registry.add_tool(
        Tool(
            "følg-kant",
            "tegn om en grense langs kanten i bildet",
            redraw_along_edge,
            (
                Parameter("kurve", int, "grensen som skal tegnes om", pick="kurve"),
                Parameter(
                    "linje", number, "punkter langs kanten, fra grensen og tilbake", None, ("NORD ØST",), "linje"
                ),
            ),
        )
    )
    registry.add_tool(Tool("mål-kanter", "tell klikk for grensene i kartutsnittet", measure_visible))


class Picture(NamedTuple):
    """Et bilde i minnet, med nord opp."""

    pixels: np.ndarray
    """Rad, kolonne og farge."""
    left: float
    top: float
    resolution: float

    def sample(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        """Fargene på stedene. Utenfor bildet brukes den nærmeste pikselen."""
        rows, columns = self.pixels.shape[:2]
        column = np.clip((x - self.left) / self.resolution, 0, columns - 1).astype(int)
        row = np.clip((self.top - y) / self.resolution, 0, rows - 1).astype(int)
        return self.pixels[row, column, :3].astype(np.float32)


def follow_edge(picture: Picture, clicks: Sequence[XY]) -> list[XY]:
    """Linjen gjennom klikkene, lagt langs kanten der den er tydelig."""
    line = [clicks[0]]
    for start, end in zip(clicks, clicks[1:]):
        line += simplify(_between(picture, start, end), TOLERANCE)[1:]
    return line


def _between(picture: Picture, start: XY, end: XY) -> list[XY]:
    """Følg kanten fra et klikk til det neste.

    Bildet rettes ut til en stripe langs den rette linjen. Hver kolonne er et steg
    framover, og hver rad er en avstand til siden.
    """
    a, b = np.array(start), np.array(end)
    length = float(np.hypot(*(b - a)))
    steps = int(length / RESOLUTION)
    if steps < 8:
        return [start, end]
    reach = int(min(REACH, length * BULGE) / RESOLUTION)
    band = round(BAND / RESOLUTION)
    forward = (b - a) / length
    side = np.array([-forward[1], forward[0]])
    along = np.linspace(0, length, steps + 1)
    offsets = np.arange(-reach - band, reach + band + 1) * RESOLUTION
    x = a[0] + forward[0] * along + side[0] * offsets[:, None]
    y = a[1] + forward[1] * along + side[1] * offsets[:, None]
    strip = _smooth(picture.sample(x, y), band)

    # Fargen i beltene på hver side av alle stedene i stripen.
    total = np.cumsum(np.pad(strip, ((1, 0), (0, 0), (0, 0))), axis=0)
    means = (total[band:] - total[:-band]) / band
    below, above = means[:-band], means[band:]
    contrast = above - below
    # Klikkene viser hvilken overgang som skal følges, også når en annen er skarpere.
    near = slice(reach - SLACK, reach + SLACK + 1)
    ends = [(near.start + int(np.linalg.norm(contrast[near, c], axis=1).argmax()), c) for c in (0, steps)]
    change = np.mean([contrast[end] for end in ends], axis=0)
    strength = float(np.linalg.norm(change))
    if strength < WEAKEST:
        return [start, end]
    sides = [(colors, np.mean([colors[end] for end in ends], axis=0)) for colors in (below, above)]
    unlike = sum(np.linalg.norm(colors - wanted, axis=2) for colors, wanted in sides) / (2 * strength)
    weak = 1 - np.clip(contrast @ change / strength**2, 0, 1)
    path = _best_path((weak + np.clip(unlike, 0, 1)) / 2)
    places = a + forward * along[:, None] + side * ((path - reach) * RESOLUTION)[:, None]
    return [start, *map(tuple, places[1:-1].tolist()), end]


def _smooth(strip: np.ndarray, width: int) -> np.ndarray:
    """Gjennomsnittet langs stripen, så enkelttrær og striper betyr mindre."""
    padded = np.pad(strip, ((0, 0), (width + 1, width), (0, 0)), mode="edge")
    total = np.cumsum(padded, axis=1, dtype=np.float64)
    return (total[:, 2 * width + 1 :] - total[:, : -2 * width - 1]) / (2 * width + 1)


def _best_path(cost: np.ndarray) -> np.ndarray:
    """Den billigste raden for hver kolonne, fra midten i den første til midten i den siste."""
    rows, columns = cost.shape
    middle, big = rows // 2, 1e9
    best = np.full(rows, big)
    best[middle] = 0
    moves = range(-STEEPEST, STEEPEST + 1)
    chosen = np.zeros((columns, rows), dtype=np.int8)
    for column in range(1, columns):
        padded = np.pad(best, STEEPEST, constant_values=big)
        options = np.stack([padded[STEEPEST + m : STEEPEST + m + rows] + BEND * abs(m) for m in moves])
        pick = options.argmin(axis=0)
        chosen[column] = pick - STEEPEST
        best = options[pick, np.arange(rows)] + cost[:, column]
    path = np.empty(columns, dtype=int)
    path[-1] = middle
    for column in range(columns - 1, 0, -1):
        path[column - 1] = path[column] + chosen[column, path[column]]
    return path


def simplify(line: Sequence[XY], tolerance: float) -> list[XY]:
    """Fjern punkt som ligger nærmere enn ``tolerance`` fra linjen uten dem (Douglas-Peucker)."""
    points = np.asarray(line, dtype=float)
    keep, waiting = {0, len(points) - 1}, [(0, len(points) - 1)]
    while waiting:
        first, last = waiting.pop()
        if last - first < 2:
            continue
        distance = _distance(points[first + 1 : last], points[[first, last]])
        worst = int(distance.argmax())
        if distance[worst] > tolerance:
            middle = first + 1 + worst
            keep.add(middle)
            waiting += [(first, middle), (middle, last)]
    return [tuple(points[i].tolist()) for i in sorted(keep)]


def _distance(places: np.ndarray, line: np.ndarray) -> np.ndarray:
    """Avstanden fra hvert sted til nærmeste sted på linjen."""
    a, step = line[:-1], np.diff(line, axis=0)
    square = np.maximum((step**2).sum(axis=1), 1e-12)
    along = np.clip(((places[:, None] - a) * step).sum(axis=2) / square, 0, 1)
    return np.linalg.norm(places[:, None] - (a + along[:, :, None] * step), axis=2).min(axis=1)


# Verktøyene


def redraw_along_edge(document: Document, kurve: int, linje: list[Decimal]) -> ToolResult:
    curve = document.by_serial.get(kurve)
    if curve is None or curve.name not in CURVES:
        raise SosiError(f"Kurve {kurve} finnes ikke eller kan ikke redigeres")
    if len(linje) < 4 or len(linje) % 2:
        raise SosiError("Linjen må ha minst to punkt")
    clicks = [(float(e), float(n)) for n, e in zip(linje[::2], linje[1::2])]
    boundary = _world(document, curve)
    clicks[0], clicks[-1] = _nearest(clicks[0], boundary), _nearest(clicks[-1], boundary)
    xs, ys = zip(*clicks)
    picture = fetch(min(xs) - REACH, min(ys) - REACH, max(xs) + REACH, max(ys) + REACH)
    line = follow_edge(picture, clicks)
    places = [document.from_world(Decimal(repr(y)), Decimal(repr(x))) for x, y in line]
    result = redraw_boundary(document, kurve, places)
    text = f"Tegnet om kurve {kurve} med {len(line)} punkt fra {len(clicks)} klikk"
    return ToolResult(result.document, (text,), (kurve,))


def measure_visible(document: Document) -> ToolResult:
    """Tell klikk for grensene som ligger helt inne i kartutsnittet."""
    extent = _canvas().extent()
    left, bottom, right, top = extent.xMinimum(), extent.yMinimum(), extent.xMaximum(), extent.yMaximum()
    boundaries = []
    for curve in document.groups:
        if curve.name in CURVES and len(curve.coordinates) > 1:
            line = _world(document, curve)
            x, y = line.T
            if (
                min(x) > left and max(x) < right and min(y) > bottom and max(y) < top
                and np.hypot(*np.diff(line, axis=0).T).sum() >= SHORTEST
            ):
                boundaries.append((_kinds(document, curve), line))
    if not boundaries:
        raise SosiError(f"Ingen grenser over {SHORTEST:.0f} m ligger helt inne i kartutsnittet")
    boundaries = boundaries[:: -(-len(boundaries) // MOST)]
    picture = fetch(left, bottom, right, top)
    # Et nytt klikk endrer bare linjen på hver side av seg.
    follow = lru_cache(None)(lambda start, end: follow_edge(picture, (start, end)))

    def along_edge(clicks: list[XY]) -> list[XY]:
        return [clicks[0], *(place for pair in zip(clicks, clicks[1:]) for place in follow(*pair)[1:])]

    counts: dict[str, list[tuple[int, int]]] = {}
    for kinds, line in boundaries:
        straight = count_clicks(line, list)
        edge = count_clicks(line, along_edge, straight)
        counts.setdefault(kinds, []).append((straight, edge))
    everything = [pair for pairs in counts.values() for pair in pairs]
    texts = [f"Innenfor {ACCEPTED:.0f} m av grensene slik de er tegnet: {_summary(everything)}"]
    for kinds, pairs in sorted(counts.items(), key=lambda item: -len(item[1])):
        texts.append(f"{kinds}: {_summary(pairs)}")
    return ToolResult(document, tuple(texts))


def _summary(pairs: list[tuple[int, int]]) -> str:
    straight = sum(before for before, _ in pairs)
    # Der kanten ikke hjelper, tegner brukeren rette linjer som før.
    best = sum(min(pair) for pair in pairs)
    fewer = sum(after < before for before, after in pairs)
    return f"{len(pairs)} grenser, {straight} klikk med rette linjer og {best} med kantfølging, færre på {fewer}"


def count_clicks(boundary: np.ndarray, draw: Callable[[list[XY]], Sequence[XY]], limit: int = 200) -> int:
    """Hvor mange klikk på grensen ``draw`` trenger for å treffe den.

    Det begynner med endene. Så legges et nytt klikk der linjen ligger lengst unna.
    Med ``limit`` stopper tellingen der.
    """
    places = _every_meter(boundary)
    chosen = [0, len(places) - 1]
    if np.allclose(places[0], places[-1]):
        chosen.insert(1, len(places) // 2)
    while len(chosen) < limit:
        line = np.array(draw([tuple(places[i].tolist()) for i in chosen]))
        distance = _distance(places, line)
        # Linjen kan også ta en omvei som går forbi alle stedene på grensen.
        detour = _every_meter(line)
        away = _distance(detour, boundary)
        if max(distance.max(), away.max()) <= ACCEPTED:
            break
        if away.max() > distance.max():
            distance = -np.linalg.norm(places - detour[away.argmax()], axis=1)
        distance[chosen] = -np.inf
        worst = int(distance.argmax())
        if distance[worst] == -np.inf:
            return limit
        chosen = sorted([*chosen, worst])
    return len(chosen)


def _every_meter(line: np.ndarray) -> np.ndarray:
    parts = [line[:1]]
    for a, b in zip(line, line[1:]):
        steps = max(1, int(np.hypot(*(b - a))))
        parts.append(a + (b - a) * np.linspace(0, 1, steps + 1)[1:, None])
    return np.concatenate(parts)


def _world(document: Document, curve: Group) -> np.ndarray:
    """Punktene på kurven som øst og nord i meter."""
    return np.array([[float(value) for value in document.to_world(ne)][::-1] for ne in curve.coordinates])


def _nearest(place: XY, line: np.ndarray) -> XY:
    a, step = line[:-1], np.diff(line, axis=0)
    square = np.maximum((step**2).sum(axis=1), 1e-12)
    along = np.clip(((place - a) * step).sum(axis=1) / square, 0, 1)
    on_line = a + along[:, None] * step
    return tuple(on_line[np.linalg.norm(on_line - place, axis=1).argmin()].tolist())


def _kinds(document: Document, curve: Group) -> str:
    """Arealtypene på hver side, for eksempel «21 mot 30»."""
    surfaces = document.surfaces_by_curve.get(curve.serial, ())
    types = sorted({value for index in surfaces for value in document.groups[index].values("ARTYPE")})
    return " mot ".join(types) if len(types) > 1 else f"innenfor {types[0]}" if types else "uten arealtype"


# Bildet. Utvidelser får ikke kartet fra ARDig ennå, så det hentes fra vinduet som er åpent.


def _canvas():
    try:
        from qgis.gui import QgsMapCanvas
        from qgis.PyQt.QtWidgets import QApplication
    except ImportError:
        raise SosiError("Verktøyet må kjøres i kartvinduet") from None
    widgets = QApplication.allWidgets() if QApplication.instance() else []
    canvas = next((w for w in widgets if isinstance(w, QgsMapCanvas) and w.isVisible()), None)
    if canvas is None:
        raise SosiError("Verktøyet må kjøres i kartvinduet")
    return canvas


def fetch(left: float, bottom: float, right: float, top: float) -> Picture:
    """Tegn det øverste bakgrunnskartet i dette området til et bilde i minnet."""
    from qgis.core import QgsMapRendererParallelJob, QgsMapSettings, QgsRasterLayer, QgsRectangle
    from qgis.PyQt.QtCore import QEventLoop, QSize
    from qgis.PyQt.QtGui import QColor, QImage

    canvas = _canvas()
    layer = next((layer for layer in canvas.layers() if isinstance(layer, QgsRasterLayer)), None)
    if layer is None:
        raise SosiError("Slå på et flybilde under «Bakgrunnskart» først")
    columns, rows = (int((high - low) / RESOLUTION) + 1 for low, high in ((left, right), (bottom, top)))
    if max(columns, rows) > LARGEST:
        raise SosiError(f"Området er for stort. Zoom inn til under {LARGEST * RESOLUTION / 1000:.1f} km")
    settings = QgsMapSettings()
    settings.setLayers([layer])
    settings.setDestinationCrs(canvas.mapSettings().destinationCrs())
    settings.setOutputSize(QSize(columns, rows))
    settings.setExtent(QgsRectangle(left, top - rows * RESOLUTION, left + columns * RESOLUTION, top))
    settings.setBackgroundColor(QColor(0, 0, 0, 0))
    settings.setOutputImageFormat(QImage.Format.Format_ARGB32)
    job = QgsMapRendererParallelJob(settings)
    waiting = QEventLoop()
    job.finished.connect(waiting.quit)
    job.start()
    # Brukeren skal ikke kunne endre dokumentet mens bildet hentes.
    waiting.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
    image = job.renderedImage().convertToFormat(QImage.Format.Format_RGBA8888)
    data = image.constBits()
    data.setsize(image.sizeInBytes())
    pixels = np.frombuffer(data, np.uint8).reshape(rows, image.bytesPerLine() // 4, 4)[:, :columns].copy()
    if (pixels[..., 3] == 0).any():
        raise SosiError("Bakgrunnskartet mangler bilder her")
    return Picture(pixels[..., :3], left, top, RESOLUTION)
