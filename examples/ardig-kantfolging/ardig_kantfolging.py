"""Beta: en linje som følger den synlige kanten i flybildet.

Brukeren klikker noen få punkter, og linjen mellom dem legges der fargen skifter
mest. Metoden er vanlig bildebehandling, uten KI-modell. Bildet leses fra
bakgrunnskartet som vises, altså rett fra WMS eller WMTS, og pluginen har det
bare i minnet mens linjen regnes ut.

``følg-kant`` tegner om en del av en grense. ``mål-kanter`` endrer ingenting, men
teller hvor mange klikk grensene i kartutsnittet ville krevd med og uten metoden.
Begge må kjøres i kartvinduet.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from decimal import Decimal
from functools import lru_cache

import numpy as np

from ardig.builtin import number
from ardig.edges import REACH, RESOLUTION, TOLERANCE, Picture, follow_edge, simplify  # noqa: F401
from ardig.edges import distance as _distance
from ardig.extensions import Parameter, Registry, Tool, ToolResult
from ardig.redraw import redraw_boundary
from ardig.sosi import Document, Group, SosiError
from ardig.topology import CURVES

XY = tuple[float, float]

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
            "beta: tegn om grensen langs kanten i bildet",
            redraw_along_edge,
            (Parameter("linje", number, "punkter langs kanten", None, ("NORD ØST",), "ny grense"),),
        )
    )
    registry.add_tool(Tool("mål-kanter", "beta: tell klikk for grensene i kartutsnittet", measure_visible))


# Verktøyene


def redraw_along_edge(document: Document, linje: list[Decimal]) -> ToolResult:
    if len(linje) < 4 or len(linje) % 2:
        raise SosiError("Linjen må ha minst to punkt")
    clicks = [(float(e), float(n)) for n, e in zip(linje[::2], linje[1::2])]
    xs, ys = zip(*clicks)
    picture = fetch(min(xs) - REACH, min(ys) - REACH, max(xs) + REACH, max(ys) + REACH)
    line = follow_edge(picture, clicks)
    places = [document.from_world(Decimal(repr(y)), Decimal(repr(x))) for x, y in line]
    result = redraw_boundary(document, places)
    text = f"Tegnet om kurve {', '.join(map(str, result.curves))} med {len(line)} punkt fra {len(clicks)} klikk"
    return ToolResult(result.document, (text,), result.curves)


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


def _kinds(document: Document, curve: Group) -> str:
    """Arealtypene på hver side, for eksempel «21 mot 30»."""
    surfaces = document.surfaces_by_curve.get(curve.serial, ())
    types = sorted({value for index in surfaces for value in document.groups[index].values("ARTYPE")})
    return " mot ".join(types) if len(types) > 1 else f"innenfor {types[0]}" if types else "uten arealtype"


# Bildet. Pluginer får ikke kartet fra ARDig ennå, så det hentes fra vinduet som er åpent.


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
    from qgis.core import QgsMapRendererParallelJob
    from qgis.PyQt.QtCore import QEventLoop

    from ardig.gui import edge_picture

    canvas = _canvas()
    layer = edge_picture.background(canvas)
    if layer is None:
        raise SosiError("Slå på et flybilde under «Kartlag» først")
    if max(edge_picture.size(left, bottom, right, top)) > LARGEST:
        raise SosiError(f"Området er for stort. Zoom inn til under {LARGEST * RESOLUTION / 1000:.1f} km")
    job = QgsMapRendererParallelJob(edge_picture.settings(canvas, layer, left, bottom, right, top))
    waiting = QEventLoop()
    job.finished.connect(waiting.quit)
    job.start()
    # Brukeren skal ikke kunne endre dokumentet mens bildet hentes.
    waiting.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
    picture = edge_picture.picture(job.renderedImage(), left, top)
    if picture is None:
        raise SosiError("Bakgrunnskartet mangler bilder her")
    return picture
