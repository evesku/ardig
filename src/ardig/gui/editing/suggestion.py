"""Forslag til hvordan linjen brukeren tegner, går videre langs kanten i flybildet.

Bildet hentes i bakgrunnen, så tegningen går videre mens det kommer. Når et forslag
vises, hentes bildet rundt enden av det på forhånd, så det neste kommer med en gang.
Forslagene vises stiplet: et gult, et blått til ved et veiskille, og et rosa fra nettet som er trent på linjene
brukeren har tegnet før, se ``learner``. Ett av dem er valgt og vises tydeligst. Det godtas med «Godta forslag», og
«Neste forslag» velger et annet. Finnes bildemodellen på maskinen, prøves den der fargene ikke gir noe forslag. Gir
verken bildet eller nettet noe, følges en nabogrense linjen går parallelt med, og til slutt en utydelig kant, i oransje.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from functools import partial
from math import hypot
from pathlib import Path
from typing import TYPE_CHECKING

from qgis.core import Qgis, QgsMapRendererParallelJob, QgsPointXY
from qgis.gui import QgsMapCanvas, QgsMapCanvasItem, QgsRubberBand
from qgis.PyQt.QtCore import QObject, QRectF, QStandardPaths, Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor, QFontMetricsF

from ...edges import (
    AHEAD,
    BEHIND,
    MEET,
    Picture,
    beside,
    choices,
    choices_in_shade,
    other_choices,
    repeats,
    sideways,
    unclear_choice,
    until_boundary,
)
from ...habits import Habits
from ...learned import crop, suggest
from ...shadows import lighten
from ...suggestion_log import append, without_credentials
from .. import edge_picture
from ..journal import build, without_secrets, write
from .pattern_model import PatternModel

if TYPE_CHECKING:
    from ...patterns import Traits
    from .learner import Learner

COLOR = QColor("#ffd400")
OTHER_COLOR = QColor("#33b5ff")
"""Fargen på det andre forslaget ved et veiskille."""
UNCLEAR_COLOR = QColor("#ff7a00")
"""Fargen på et forslag der kanten er utydelig."""
LEARNED_COLOR = QColor("#ff3fa4")
"""Fargen på et forslag som kommer fra det som er lært."""
COLORS = {"gul": COLOR, "blaa": OTHER_COLOR, "rosa": LEARNED_COLOR}
"""Fargene til forslagene, med navnene de har i loggen."""
NEIGHBOURS = 12.0
"""Så nær enden av linjen må en grense gå for å kunne følges, i meter."""
SPARE = 40.0
"""Så langt kan linjen gå videre før det må hentes et nytt bilde, i meter."""
KEPT = 3
"""Så mange bilder holdes i minnet."""


def folder() -> Path:
    """Der loggen over forslagene ligger."""
    data = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
    return Path(data) / "ardig" / "forslag"


class KeyTag(QgsMapCanvasItem):
    """Tasten til et forslag, skrevet i enden av det."""

    def __init__(self, canvas: QgsMapCanvas):
        super().__init__(canvas)
        self._canvas, self._color = canvas, COLOR
        self.text, self._place = "", QgsPointXY()
        self.setZValue(1000)  # Over linjene.
        self.hide()

    def put(self, place: QgsPointXY, text: str, color: QColor) -> None:
        self.prepareGeometryChange()
        self.text, self._place, self._color = text, place, color
        self.updatePosition()
        self.setVisible(bool(text))
        self.update()

    def updatePosition(self) -> None:
        self.setPos(self.toCanvasCoordinates(self._place))

    def boundingRect(self) -> QRectF:
        size = QFontMetricsF(self._canvas.font()).size(0, self.text)
        return QRectF(8, -size.height() / 2 - 3, size.width() + 12, size.height() + 6)

    def paint(self, painter, option=None, widget=None) -> None:
        box = self.boundingRect()
        painter.setFont(self._canvas.font())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._color)
        painter.drawRoundedRect(box, 4, 4)
        painter.setPen(QColor("#000000"))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, self.text)


class Suggestion(QObject):
    changed = pyqtSignal()
    """Et forslag vises, eller er borte."""

    def __init__(
        self,
        canvas: QgsMapCanvas,
        accept: Callable[[list[QgsPointXY]], None],
        boundary: Callable[[QgsPointXY, float], tuple[QgsPointXY, bool]] | None,
        gap: Callable[[QgsPointXY, float], float | None],
        habits: Habits,
        parent: QObject,
        neighbours: Callable[[QgsPointXY, float], list[list[tuple[float, float]]]] | None = None,
    ):
        """``accept`` får punktene brukeren godtar. ``boundary`` finner en grense forslaget skal stoppe på.

        ``gap`` gir avstanden til nærmeste grense innenfor en rekkevidde, og ``neighbours``
        punktene i grensene der, så forslaget kan følge en av dem når bildet ikke gir noe.
        """
        super().__init__(parent)
        self._canvas, self._accept, self._boundary, self._gap = canvas, accept, boundary, gap
        self._habits = habits
        self._neighbours = neighbours
        self.ways: list[tuple[str, QColor, list[QgsPointXY]]] = []
        """Forslagene som vises: navnet, fargen og punktene."""
        self.chosen = 0
        """Hvilket av dem som er valgt."""
        self._line: list[tuple[float, float]] = []
        """Linjen det kan lages nye forslag etter."""
        self._seen_ways: list[list[tuple[float, float]]] = []
        """Alle forslagene som er vist der linjen slutter nå, med stedet den slutter først."""
        self._first: list = []
        """De første forslagene der, så de kan vises igjen."""
        self.key: Callable[[], str] = lambda: ""
        """Tasten som godtar, til å skrive ved det valgte."""
        self._tail: list[tuple[float, float]] = []
        """Slutten på linjen som venter på et bilde."""
        self._end: QgsPointXY | None = None
        """Der linjen sluttet sist det ble spurt om et forslag."""
        self._refused: list[list[tuple[float, float]]] = []
        """Forslagene brukeren klikket i stedet for å godta. De vises ikke en gang til med det samme."""
        self._attempts: list[dict] = []
        """Forsøkene på forslag til linjen som tegnes, til loggen."""
        self._running: dict[QgsMapRendererParallelJob, tuple[tuple, tuple[float, float]]] = {}
        """Bildene som er på vei: hvilket flybilde det er, og midten av området."""
        self._pictures: list[tuple[tuple, Picture]] = []
        """De siste bildene, og hvilket flybilde de er fra."""
        self._lifted: list[tuple[Picture, Picture | None]] = []
        """De samme bildene med skyggene løftet, regnet ut når de trengs."""
        self._model: PatternModel | None = None
        self.learner: Learner | None = None
        """Den som lærer av linjene som tegnes."""
        self._seen_places: dict[tuple[float, float], tuple[list[tuple[float, float]], Picture]] = {}
        """Slutten på linjen og bildet rundt den for hvert forsøk, til læringen."""
        self._traits: list[tuple[tuple, tuple[float, float], Traits | None, bool]] = []
        """Det modellen har sett: i hvilket flybilde, hvor, trekkene, og om bildet var helt."""
        self._looking: set[tuple[tuple, tuple[float, float]]] = set()
        """Stedene modellen ser på nå."""
        self._bands = [QgsRubberBand(canvas, Qgis.GeometryType.Line) for _ in COLORS]
        for band in self._bands:
            band.setLineStyle(Qt.PenStyle.DashLine)
        self._under = self._bands[0].zValue()
        self._tag = KeyTag(canvas)

    @property
    def points(self) -> list[QgsPointXY]:
        """Forslaget som er valgt."""
        return self.ways[self.chosen][2] if self.ways else []

    @property
    def renewable(self) -> bool:
        """Om det kan bes om nye forslag."""
        return bool(self._line)

    def renew(self) -> str:
        """Vis forslag som ikke er vist her før. Svaret er det brukeren skal få vite, eller tomt."""
        layer = edge_picture.background(self._canvas)
        if not self._line or layer is None:
            return ""
        if self._tail:
            return "Forslaget er ikke klart ennå"
        source, end = self._source(layer), self._line[-1]
        picture = self._picture(source, end)
        if picture is None:
            self._fetch(layer, source, end)
            return "Henter flybildet, prøv igjen om litt"
        style = self._habits.near(end)
        ways = self._others(picture, self._line, style)
        if not ways:
            if not self._first or self.ways == self._first:
                return "Fant ingen andre forslag her"
            self._show(self._first)
            return "Ingen flere nye forslag her. Viser de første igjen"
        if self._attempts:
            made = self._attempts[-1].setdefault("nye", [])
            made += [_rounded((point.x(), point.y()) for point in way) for _, _, way in ways]
        self._show(ways)
        self._prepare(layer, source)
        return ""

    def _others(self, picture: Picture, line: list[tuple[float, float]], style) -> list:
        """Inntil to nye forslag fra bildet og nabogrensene, og ett fra det lærte."""
        end = line[-1]
        seen = list(self._seen_ways)

        def new(found: list) -> list[QgsPointXY]:
            way = self._until_boundary(end, found) if found else []
            if not way or any(repeats(_from(end, way), old) for old in seen):
                return []
            seen.append(_from(end, way))
            return way

        def candidates():
            yield from other_choices(picture, self._lighten(picture), line, style)
            if self._neighbours is not None:
                yield beside(line[-round(NEIGHBOURS) :], self._neighbours(QgsPointXY(*end), NEIGHBOURS), style)

        ways: list = []
        for found in candidates():
            if way := new(found):
                ways.append(("ny", COLOR if not ways else OTHER_COLOR, way))
                if len(ways) == 2:
                    break
        net = self.learner.net if self.learner is not None and not picture.relief else None
        if net is not None and (way := new(suggest(net, picture, line, style))):
            ways.append(("ny", LEARNED_COLOR, way))
        return ways

    def _show(self, ways: list) -> None:
        """Vis disse forslagene, med det første valgt."""
        self.ways, self.chosen = list(ways), 0
        for band in self._bands:
            band.reset(Qgis.GeometryType.Line)
        for (_, _, way), band in zip(self.ways, self._bands):
            for point in (QgsPointXY(*self._line[-1]), *way):
                band.addPoint(point)
            self._seen_ways.append(_from(self._line[-1], way))
        self._mark()
        self.changed.emit()

    def select_next(self) -> None:
        """Velg det neste forslaget, og det første etter det siste."""
        if len(self.ways) > 1:
            self.chosen = (self.chosen + 1) % len(self.ways)
            self._mark()

    def _mark(self) -> None:
        """Vis det valgte tydeligst og øverst, med tasten i enden når det er flere å velge mellom."""
        for index, ((_, color, _), band) in enumerate(zip(self.ways, self._bands)):
            chosen = index == self.chosen
            band.setStrokeColor(color)
            band.setWidth(4 if chosen else 2)
            band.setZValue(self._under + (len(self._bands) if chosen else len(self._bands) - index - 1))
            band.update()
        if len(self.ways) > 1:
            _, color, points = self.ways[self.chosen]
            self._tag.put(points[-1], self.key(), color)
        else:
            self._tag.hide()

    def use(self, model: PatternModel | None) -> None:
        """Bruk bildemodellen der fargene ikke gir noe forslag, eller la være når den er None."""
        if model is not self._model:
            self._model = model
            self._traits.clear()
            self._looking.clear()

    def clear(self) -> None:
        """Fjern forslaget, og ikke lag et nytt når bildet kommer."""
        self._tail, self.ways, self.chosen, self._line = [], [], 0, []
        for band in self._bands:
            band.reset(Qgis.GeometryType.Line)
        self._tag.hide()
        self.changed.emit()

    def propose(self, line: list[QgsPointXY]) -> None:
        """Finn et forslag etter denne linjen, når det finnes et flybilde å se i."""
        if len(line) < 2 or line[-2] != self._end:
            self._refused = []  # En ny linje, et godtatt forslag eller et punkt som er tatt bort.
        elif self.ways:
            self._refused = list(self._seen_ways)
        self._seen_ways, self._first = [], []
        self._end = line[-1] if line else None
        self.clear()
        layer = edge_picture.background(self._canvas)
        if len(line) < 2 or layer is None:
            return
        # Bare slutten av linjen brukes, og bildet må dekke den og stedene foran.
        tail, length = [line[-1]], 0.0
        for point in reversed(line[:-1]):
            last = tail[0]
            step = hypot(point.x() - last.x(), point.y() - last.y())
            if length + step > BEHIND:
                share = (BEHIND - length) / step
                tail.insert(0, QgsPointXY(last.x() + (point.x() - last.x()) * share, last.y() + (point.y() - last.y()) * share))
                break
            tail.insert(0, point)
            length += step
        self._tail = [(point.x(), point.y()) for point in tail]
        self._line = [(point.x(), point.y()) for point in line]
        # Med en gang, så stedet kommer med også når brukeren klikker videre før bildet er hentet.
        self._note(layer, self._tail, self._habits.near(self._tail[-1]))
        self._find()
        self.changed.emit()

    def _find(self) -> None:
        """Vis forslaget når det finnes et bilde av stedet, ellers hent bildet."""
        layer = edge_picture.background(self._canvas)
        if not self._tail or layer is None:
            return
        tail, source = self._tail, self._source(layer)
        picture = self._picture(source, tail[-1])
        if picture is None:
            self._fetch(layer, source, tail[-1])
            return
        style = self._habits.near(tail[-1])
        self._remember(picture, tail)
        found, shaded = choices_in_shade(picture, self._lighten(picture), tail, style)
        if not found and self._model is not None and not picture.relief:  # Modellen er laget for flybilder.
            seen = self._seen(source, tail[-1])
            if seen is None:
                self._look(source, picture, tail[-1])
                return
            if seen[2] is not None:
                found = choices(picture, tail, style, seen[2])
        turned = False
        if not found and (way := sideways(picture, tail, style)):
            found, turned = [way], True
        # Det er bare lært av flybilder.
        net = self.learner.net if self.learner is not None and not picture.relief else None
        pink = suggest(net, picture, tail, style) if net is not None else []
        parallel = False
        if not found and not pink and self._neighbours is not None:
            near = self._neighbours(QgsPointXY(*tail[-1]), NEIGHBOURS)
            if way := beside(tail, near, style):
                found, parallel = [way], True
        unclear = False
        if not found and not pink and (way := unclear_choice(picture, tail, style)):
            found, unclear = [way], True
        self._tail = []
        ways = [self._until_boundary(tail[-1], line) for line in found]
        pink = self._until_boundary(tail[-1], pink) if pink else []
        # Det som mangler, kan være på vei fra nettet, så et bilde med hull brukes bare én gang.
        self._pictures = [kept for kept in self._pictures if kept[1].missing() is None]
        self._traits = [kept for kept in self._traits if kept[3]]
        if (any(ways) or pink) and self._refused:
            refused, self._refused = self._refused, []
            # Bare én gang, så det kommer igjen om brukeren likevel følger kanten.
            ways = [way for way in ways if way and not any(repeats(_from(tail[-1], way), old) for old in refused)]
            if pink and any(repeats(_from(tail[-1], pink), old) for old in refused):
                pink = []
        ways = [way for way in ways if way]
        if len(ways) == 2 and ways[0] == ways[1]:
            del ways[1]  # Begge stoppet på den samme grensen før de skilte lag.
        named = list(zip(("gul", "blaa"), ways))
        # Er det rosa nesten likt et av de andre, vises bare det andre, men loggen får med begge.
        alike = next((name for name, way in named if pink and repeats(_from(tail[-1], pink), _from(tail[-1], way))), None)
        self.ways = [(name, UNCLEAR_COLOR if unclear else COLORS[name], way) for name, way in named]
        if pink and alike is None:
            self.ways.append(("rosa", LEARNED_COLOR, pink))
        made = dict(named) | ({"rosa": pink} if pink else {})
        self._note(layer, tail, style, made, alike, turned, shaded, unclear, parallel, net is not None)
        if not self.ways:
            return
        self._first = list(self.ways)
        # Det rosa som ikke vises fordi det er nesten likt, skal heller ikke komme som nytt.
        if pink and alike is not None:
            self._seen_ways.append(_from(tail[-1], pink))
        self._show(self.ways)
        self._prepare(layer, source)

    def _note(
        self, layer, tail: list[tuple[float, float]], style, made: dict[str, list[QgsPointXY]] | None = None,
        alike: str | None = None, turned: bool = False, shaded: bool = False, unclear: bool = False,
        parallel: bool = False, learned: bool = False,
    ) -> None:
        """Husk forsøket, også når det ikke ble noe forslag."""
        attempt = {
            "hale": _rounded(tail),
            "vist": _rounded((point.x(), point.y()) for point in self.points),
            "godtatt": False,
            "stil": None if style is None else list(style),
            "modell": self._model is not None,
            "lag": {
                "navn": layer.name(),
                "type": layer.providerType(),
                "kilde": without_secrets(without_credentials(layer.source())),
                "relieff": bool(layer.customProperty(edge_picture.RELIEF_PROPERTY)),
            },
        }
        if turned:
            attempt["til_siden"] = True  # Fra søket til siden, så det kan måles for seg.
        if shaded:
            attempt["skygge"] = True  # Fra bildet uten skygger.
        if unclear:
            attempt["utydelig"] = True
        if parallel:
            attempt["nabo"] = True  # Fra en nabogrense, ikke fra bildet.
        if learned:
            attempt["laert"] = True  # Nettet var klart, også når det ikke ga noe.
        if made:
            attempt["valg"] = {name: _rounded((point.x(), point.y()) for point in way) for name, way in made.items()}
        if alike:
            attempt["lik"] = alike  # Det rosa ble ikke vist, for det var nesten likt dette.
        if self._attempts and self._attempts[-1]["hale"] == attempt["hale"]:
            del self._attempts[-1]  # Det samme stedet en gang til.
        self._attempts.append(attempt)

    def save(self, line: list[QgsPointXY]) -> None:
        """Skriv forsøkene til loggen, sammen med linjen slik den ble."""
        attempts, self._attempts = self._attempts, []
        places, self._seen_places = [*self._seen_places.values()], {}
        if self.learner is not None and places:
            self.learner.add([(point.x(), point.y()) for point in line], places)
        if not attempts:
            return
        record = {
            "tid": datetime.now().isoformat(timespec="seconds"),
            "ardig": build(),
            "crs": self._canvas.mapSettings().destinationCrs().authid(),
            "linje": _rounded((point.x(), point.y()) for point in line),
            "forsok": attempts,
        }
        try:
            append(folder(), record)
        except OSError as error:
            write(f"Fikk ikke skrevet loggen over forslag: {error}")

    def forget(self) -> None:
        """Linjen ble ikke brukt."""
        self._attempts, self._seen_places = [], {}

    def _remember(self, picture: Picture, tail: list[tuple[float, float]]) -> None:
        """Ta vare på bildet rundt slutten av linjen til den er ferdig, så det kan læres av den."""
        if self.learner is not None and not picture.relief and (part := crop(picture, tail)) is not None:
            self._seen_places[tail[-1]] = tail, part

    def _prepare(self, layer, source: tuple) -> None:
        """Hent bildet rundt enden av forslaget som vises, og la modellen se på det."""
        # Det valgte sist, så det bildet ligger fremst i minnet.
        for _, _, way in sorted(self.ways, key=lambda kept: kept[2] is self.points):
            self._prepare_at(layer, source, (way[-1].x(), way[-1].y()))

    def _prepare_at(self, layer, source: tuple, end: tuple[float, float]) -> None:
        picture = self._picture(source, end)
        if picture is None:
            self._fetch(layer, source, end)
        elif self._model is not None and not picture.relief and self._seen(source, end) is None:
            self._look(source, picture, end)

    def _lighten(self, picture: Picture) -> Picture | None:
        """Bildet med skyggene løftet, til forslagene. Kartet vises som før."""
        if picture.relief:  # Skyggen i et skyggerelieff er ikke sol og skygge.
            return None
        for own, lifted in self._lifted:
            if own is picture:
                return lifted
        lifted = lighten(picture)
        self._lifted = [(picture, lifted), *self._lifted][:KEPT]
        return lifted

    def _seen(self, source: tuple, place: tuple[float, float]) -> tuple | None:
        """Det modellen har sett på stedet, eller None når den ikke har sett der."""
        return next((kept for kept in self._traits if kept[:2] == (source, place)), None)

    def _look(self, source: tuple, picture: Picture, place: tuple[float, float]) -> None:
        """La modellen se på stedet i bakgrunnen, om den ikke alt gjør det."""
        if (source, place) in self._looking:
            return
        self._looking.add((source, place))
        model = self._model

        def done(traits: Traits | None) -> None:
            if model is not self._model:
                return
            self._looking.discard((source, place))
            self._traits = [(source, place, traits, picture.missing() is None), *self._traits][:KEPT]
            if self._tail and self._tail[-1] == place:
                self._find()

        model.look(picture, place, done)

    def _source(self, layer) -> tuple:
        """Det som skiller bildene fra et flybilde fra bildene fra et annet."""
        return layer.id(), layer.source(), self._canvas.mapSettings().destinationCrs().authid()

    def _picture(self, source: tuple, place: tuple[float, float]) -> Picture | None:
        """Et bilde i minnet som dekker alt et forslag fra stedet kan nå."""
        return next((picture for own, picture in self._pictures if own == source and picture.covers(place, AHEAD)), None)

    def _fetch(self, layer, source: tuple, place: tuple[float, float]) -> None:
        """Hent bildet rundt stedet, om det ikke alt er på vei."""
        if any(
            own == source and max(abs(x - place[0]), abs(y - place[1])) <= SPARE
            for own, (x, y) in self._running.values()
        ):
            return
        around = AHEAD + SPARE
        left, top = place[0] - around, place[1] + around
        settings = edge_picture.settings(self._canvas, layer, left, place[1] - around, place[0] + around, top)
        job = QgsMapRendererParallelJob(settings)
        self._running[job] = source, place
        relief = bool(layer.customProperty(edge_picture.RELIEF_PROPERTY))
        job.finished.connect(partial(self._arrived, job, left, top, relief))
        job.start()

    def take(self) -> None:
        if not self.ways:
            return
        name, _, points = self.ways[self.chosen]
        if self._attempts:
            # «vist» er det som ble valgt, så loggen kan måles som før.
            attempt = self._attempts[-1]
            attempt["vist"] = _rounded((point.x(), point.y()) for point in points)
            attempt["godtatt"], attempt["valgt"] = True, name
        self.clear()
        self._end = None  # Det neste punktet er godtatt, ikke klikket.
        self._accept(points)

    def dispose(self) -> None:
        self.clear()
        self.use(None)
        for job in list(self._running):
            job.finished.disconnect()
            job.cancel()
        self._running.clear()
        self._pictures.clear()
        self._lifted.clear()
        for item in (*self._bands, self._tag):
            self._canvas.scene().removeItem(item)

    def _arrived(self, job: QgsMapRendererParallelJob, left: float, top: float, relief: bool) -> None:
        # Holdes til den er ferdig. En jobb som slippes mens den tegner, tar med seg programmet.
        source, place = self._running.pop(job)
        job.deleteLater()
        picture = edge_picture.picture(job.renderedImage(), left, top, holes=True, relief=relief)
        if picture is not None:
            self._pictures = [(source, picture), *self._pictures][:KEPT]
        elif self._tail and max(abs(a - b) for a, b in zip(self._tail[-1], place)) <= SPARE:
            self._tail = []  # Flybildet mangler her. Neste punkt prøver på nytt.
        self._find()
        layer = edge_picture.background(self._canvas)
        if picture is not None and self._model is not None and self.points and layer is not None:
            own = self._source(layer)
            end = (self.points[-1].x(), self.points[-1].y())
            if own == source and self._picture(source, end) is not None:
                self._prepare(layer, source)

    def _until_boundary(self, start: tuple[float, float], line: list) -> list[QgsPointXY]:
        """Forslaget som kartpunkter, kuttet ved den første grensen det møter."""
        if self._boundary is None:
            return [QgsPointXY(*place) for place in line]
        kept, meeting = until_boundary(start, line, lambda place, reach: self._gap(QgsPointXY(*place), reach))
        result = [QgsPointXY(*place) for place in kept]
        return result if meeting is None else [*result, self._boundary(QgsPointXY(*meeting), MEET)[0]]


def _from(start: tuple[float, float], way: list[QgsPointXY]) -> list[tuple[float, float]]:
    """Forslaget med stedet linjen slutter først."""
    return [start, *((point.x(), point.y()) for point in way)]


def _rounded(places) -> list[list[float]]:
    return [[round(float(x), 2), round(float(y), 2)] for x, y in places]
