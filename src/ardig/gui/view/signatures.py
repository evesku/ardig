"""Signaturene og fritekstene til flatene.

Mellom fargene står signaturen midt i flaten, med arealtallet og friteksten under. I
visningen uten flater står den der FYSAK tegner den, i representasjonspunktet.

Friteksten skal aldri stå utenfor flaten den hører til. Får den ikke plass sammen med
signaturen, står den alene. Får den ikke plass da heller, er signaturen eller en prikk
i samme farge til flaten er stor nok i kartet.
"""

from __future__ import annotations

import html
import textwrap
from collections.abc import Callable, Iterable
from typing import NamedTuple

from qgis.core import (
    QgsAbstractVectorLayerLabeling,
    QgsFeature,
    QgsFeatureRenderer,
    QgsFeatureRequest,
    QgsGeometry,
    QgsPointXY,
    QgsRectangle,
    QgsVectorLayer,
)
from qgis.PyQt.QtGui import QTransform

from ... import fysak
from ...details import other_properties
from ...properties import free_text
from ...sosi import Document, Group, SosiError
from ...topology import CURVES, is_area_point, is_point
from .style import (
    AREA_SIZE,
    HALF_SIGN,
    Shown,
    area_room,
    centered_sign_renderer,
    dot_renderer,
    note_labeling,
    obstacle_labeling,
    point_renderer,
    raised_key,
    sign_places,
    text_labeling,
    text_renderer,
    text_size,
)

CENTRAL = 0.6
"""Hvor mye plass tyngdepunktet må ha for å bli brukt, som andel av stedet med mest plass."""
WIDTHS = (8, 12, 16, 22, 30, 45)
"""Linjelengdene som prøves når en fritekst deles, i tegn."""
MARGIN = 0.6
"""Luften rundt en tekst, i millimeter."""
PLACE_FIELDS = ("midt_x:double", "midt_y:double", "plass:double", "opp:double", "samlet:double", "alene:double")
"""Midten av flaten og hvor langt ut kartet kan zoomes før det ikke er plass, som 5000 for 1:5000.

``plass`` gjelder signaturen med arealtallet, ``samlet`` også med friteksten, og ``alene``
bare friteksten. ``opp`` er hvor mye signaturen løftes når friteksten står under.
"""
SIGN_FIELDS = ("stil", "rom:double", "loft", *PLACE_FIELDS)
POINT_FIELDS = ("stil", *fysak.NOTES, "samlet:double", "alene:double")
TEXT_FIELDS = (
    *("rom:double", "samlet:double", "tekst", "x:double", "y:double", "ned:double", "mot_ost:double"),
    *("alene:double", "tekst_alene", "x_alene:double", "y_alene:double", "ned_alene:double"),
)
"""``x`` og ``y`` er stedet teksten er regnet ut fra, og ``ned`` er hvor langt under det den begynner.
``mot_ost`` er avstanden til midten av signaturen, når den begynner i stedet.
"""
LINE_FIELDS = ("streng", "gruppe:integer")
NOTE_WIDTH = 30
"""Antall tegn på en linje i en tekst som står ved et punkt."""
STRENG = {"streng": fysak.NOTES["streng"]}
Shape = Callable[[Document, int], "QgsGeometry | None"]
Area = Callable[[int], str]


class Written(NamedTuple):
    """Friteksten og informasjonen på et objekt. ``any`` sier om noe av det er skrevet."""

    streng: str
    informasjon: tuple[str, ...]


class Center(NamedTuple):
    place: QgsPointXY
    room: float
    """Hvor høyt det er plass til over og under signaturen, i meter."""
    sideways: float
    """Halve bredden til signaturen eller arealtallet, i millimeter."""


class _PointLayer:
    """Et punkt i kartet for hvert objekt det gjelder. Det regnes ikke ut før det skal vises."""

    def __init__(self, layer: QgsVectorLayer, count: int):
        self.layer = layer
        self._stale = set(range(count))
        """Gruppene som er endret siden laget sist ble vist."""
        self._shown = False
        self._features: dict[int, int] = {}

    def show(self, on: bool, document: Document) -> None:
        self._shown = on
        self.update(document, ())

    def update(self, document: Document, groups: Iterable[int]) -> None:
        """Tegn gruppene med disse numrene på nytt, nå eller neste gang laget vises."""
        self._stale.update(groups)
        if not self._shown or not self._stale:
            return
        provider = self.layer.dataProvider()
        old = [self._features.pop(index) for index in self._stale if index in self._features]
        if old:
            provider.deleteFeatures(old)
        new = {}
        for index in sorted(self._stale):
            if index < len(document.groups) and self._concerns(document.groups[index]):
                feature = QgsFeature(self.layer.fields())
                feature["serie"] = document.groups[index].serial
                if place := self._fill(feature, document, index):
                    feature.setGeometry(QgsGeometry.fromPointXY(place))
                    new[index] = feature
        self._stale.clear()
        if new:
            _, added = provider.addFeatures(list(new.values()))
            self._features |= {index: feature.id() for index, feature in zip(new, added)}
        self._filled()
        if old or new:
            self.layer.updateExtents()
            self.layer.triggerRepaint()

    def _concerns(self, group: Group) -> bool:
        return group.name == "FLATE"

    def _fill(self, feature: QgsFeature, document: Document, index: int) -> QgsPointXY | None:
        """Sett feltene, og gi stedet. Uten et sted blir ikke objektet med."""
        raise NotImplementedError

    def _filled(self) -> None:
        """Laget har fått det nye innholdet."""


class PointSigns(_PointLayer):
    """Signaturene i representasjonspunktene, som i FYSAK."""

    def __init__(self, layer: QgsVectorLayer, count: int, shape: Shape, area: Area):
        super().__init__(layer, count)
        self._shape, self._area = shape, area
        self._with = Shown()
        self._signs: dict[str, tuple[fysak.Sign, ...]] = {}
        self._styled = 0
        layer.setLabeling(self._labeling())
        layer.setLabelsEnabled(True)

    def show_with(self, shown: Shown) -> None:
        """Gjør plass til det som vises sammen med signaturene."""
        if shown != self._with:
            self._with = shown
            self.layer.setRenderer(self._renderer())
            self.layer.setLabeling(self._labeling())
            self.layer.triggerRepaint()

    def _fill(self, feature: QgsFeature, document: Document, index: int) -> QgsPointXY | None:
        group = document.groups[index]
        if not group.coordinates:
            return None
        signs = fysak.point_signs(group)
        feature["stil"] = sign_key(signs)
        self._signs.setdefault(feature["stil"], signs)
        for name, text in fysak.point_notes(group).items():
            if name not in ("streng", "informasjon"):  # De står i laget med fritekster.
                feature[name] = text
        place = _point(document, index)
        text, shape = _text(document, index), None
        if any(text):
            shape = self._shape(document, index)
        if shape:
            feature["samlet"] = beside_sign(shape, place, signs, text).scale
            feature["alene"] = text_blocks(shape, find_center(shape, signs, self._area(index)), text)[1].scale
        return place

    def _filled(self) -> None:
        if (styles := self._count_styles()) > self._styled:
            self._styled = styles
            self.layer.setRenderer(self._renderer())

    def _count_styles(self) -> int:
        return len(self._signs)

    def _renderer(self) -> QgsFeatureRenderer:
        return point_renderer(self._signs, self._with)

    def _labeling(self) -> QgsAbstractVectorLayerLabeling:
        return note_labeling()


class CenterSigns(PointSigns):
    """Signaturene midt i flatene."""

    def __init__(self, layer: QgsVectorLayer, count: int, shape: Shape, area: Area):
        super().__init__(layer, count, shape, area)
        self._raised: dict[str, set[str]] = {}
        self.moved: dict[int, tuple[float, ...]] = {}
        """De nye verdiene av ``PLACE_FIELDS`` for flatene."""

    def _count_styles(self) -> int:
        return len(self._signs) + sum(map(len, self._raised.values()))

    def _renderer(self) -> QgsFeatureRenderer:
        return centered_sign_renderer(self._signs, self._raised, self._with)

    def _labeling(self) -> QgsAbstractVectorLayerLabeling:
        return obstacle_labeling(self._with)

    def _fill(self, feature: QgsFeature, document: Document, index: int) -> QgsPointXY | None:
        group, shape = document.groups[index], self._shape(document, index)
        signs = fysak.point_signs(group)
        if not signs or shape is None:
            return None
        feature["stil"] = sign_key(signs)
        self._signs.setdefault(feature["stil"], signs)
        center = find_center(shape, signs, self._area(index))
        feature["rom"] = center.room
        half = HALF_SIGN + area_room() / 2
        fits = fit_scale(shape, center.place, center.sideways, half, half)
        text = _text(document, index)
        together, alone = text_blocks(shape, center, text) if any(text) else (None, None)
        places = (center.place.x(), center.place.y(), fits)
        places += (together.up - HALF_SIGN, together.scale, alone.scale) if together else (0.0, 0.0, 0.0)
        if together:
            feature["loft"] = raised_key(together.up - HALF_SIGN)
            self._raised.setdefault(feature["stil"], set()).add(feature["loft"])
        for field, value in zip(PLACE_FIELDS, places):
            feature[field.partition(":")[0]] = value
        self.moved[index] = places
        return center.place


class SurfaceTexts(_PointLayer):
    """Fritekstene, inne i flatene de hører til."""

    def __init__(self, layer: QgsVectorLayer, count: int, shape: Shape, area: Area, at_point: bool):
        super().__init__(layer, count)
        self._shape, self._area, self._at_point = shape, area, at_point
        layer.setLabeling(text_labeling())
        layer.setLabelsEnabled(True)
        self.show_with(Shown())

    def show_with(self, shown: Shown) -> None:
        self.layer.setRenderer(text_renderer(shown, self._at_point))
        self.layer.triggerRepaint()

    def _fill(self, feature: QgsFeature, document: Document, index: int) -> QgsPointXY | None:
        text, shape = _text(document, index), None
        if any(text):
            shape = self._shape(document, index)
        if shape is None:
            return None
        signs = fysak.point_signs(document.groups[index])
        center = find_center(shape, signs, self._area(index))
        together, alone = text_blocks(shape, center, text)
        place, middle = center.place, 0.0
        feature["rom"] = center.room if signs else 0.0
        if self._at_point:
            place = _point(document, index)
            if place is None:
                return None
            middle = sign_places(signs)[-1] / 2 if signs else 0.0
            together = beside_sign(shape, place, signs, text)
        feature["mot_ost"] = middle
        for block, at, ending in ((together, place, ""), (alone, center.place, "_alene")):
            feature[f"x{ending}"], feature[f"y{ending}"] = at.x(), at.y()
            feature[f"tekst{ending}"], feature[f"ned{ending}"] = block.text, block.top
        feature["samlet"], feature["alene"] = together.scale, alone.scale
        return place


class CurveTexts(_PointLayer):
    """Fritekstene på grensene, ved midten av hver av dem."""

    def __init__(self, layer: QgsVectorLayer, count: int, shape: Shape):
        super().__init__(layer, count)
        self._shape = shape
        layer.setRenderer(dot_renderer(fysak.MAGENTA))
        layer.setLabeling(note_labeling(STRENG))
        layer.setLabelsEnabled(True)

    def _concerns(self, group: Group) -> bool:
        # Å lese alle grensene på nytt tar tid, og få av dem har en fritekst.
        return group.name in CURVES and ("STRENG" in group.text or "INFORMASJON" in group.text)

    def _fill(self, feature: QgsFeature, document: Document, index: int) -> QgsPointXY | None:
        text = _text(document, index)
        line = self._shape(document, index) if any(text) else None
        middle = line.interpolate(line.length() / 2) if line else None
        if not middle or middle.isNull():
            return None
        feature["streng"] = note_text(text)
        return middle.asPoint()


class OtherPoints(_PointLayer):
    """Punktene som ikke hører til en flate, fordi de ikke har noen arealtype."""

    def __init__(self, layer: QgsVectorLayer, count: int):
        super().__init__(layer, count)
        layer.setRenderer(dot_renderer((40, 40, 40), 2.6))
        layer.setLabeling(note_labeling(STRENG))

    def show_with(self, texts: bool) -> None:
        self.layer.setLabelsEnabled(texts)
        self.layer.triggerRepaint()

    def _concerns(self, group: Group) -> bool:
        return is_point(group) and not is_area_point(group)

    def _fill(self, feature: QgsFeature, document: Document, index: int) -> QgsPointXY | None:
        feature["streng"], feature["gruppe"] = note_text(_text(document, index)), index
        return _point(document, index)

    def at(self, place: QgsPointXY, reach: float) -> int | None:
        """Gruppenummeret til punktet som er nærmest stedet, innenfor avstanden."""
        area = QgsRectangle(place, place)
        area.grow(reach)
        near = {f["gruppe"]: f.geometry().asPoint().distance(place) for f in self.layer.getFeatures(QgsFeatureRequest(area))}
        near = {index: distance for index, distance in near.items() if distance <= reach}
        return min(near, key=near.__getitem__, default=None)


class Block(NamedTuple):
    text: str
    """Friteksten, delt i linjer."""
    scale: float
    """Hvor langt ut kartet kan zoomes før blokken ikke får plass i flaten."""
    up: float
    """Avstanden fra stedet til toppen av blokken, i millimeter."""
    top: float
    """Avstanden fra stedet ned til toppen av teksten, i millimeter."""


def text_blocks(shape: QgsGeometry, center: Center, text: Written) -> tuple[Block, Block]:
    """Friteksten sammen med signaturen og arealtallet, og alene, delt slik at den får best plass."""
    both, alone = [], []
    # Rører tekstene hverandre, tar QGIS bort den ene.
    above = 2 * HALF_SIGN + area_room() + MARGIN
    for lines, wide, high in _wrapped(text):
        half = (above + high) / 2
        scale = fit_scale(shape, center.place, max(wide, center.sideways), half, half)
        both.append(Block(lines, scale, half, above - half))
        alone.append(Block(lines, fit_scale(shape, center.place, wide, high / 2, high / 2), high / 2, -high / 2))
    return max(both, key=lambda b: b.scale), max(alone, key=lambda b: b.scale)


def beside_sign(shape: QgsGeometry, place: QgsPointXY, signs: tuple[fysak.Sign, ...], text: Written) -> Block:
    """Friteksten under eller over signaturen i representasjonspunktet."""
    middle = sign_places(signs)[-1] / 2 if signs else 0.0
    found = []
    for lines, wide, high in _wrapped(text):
        reach = HALF_SIGN + high
        # Flaten må romme teksten, men signaturen kan stikke utenfor, som i FYSAK.
        found.append(Block(lines, fit_scale(shape, place, wide, reach, 0.0, middle), 0.0, HALF_SIGN))
        found.append(Block(lines, fit_scale(shape, place, wide, 0.0, reach, middle), reach, -reach))
    return max(found, key=lambda b: b.scale)


def _wrapped(text: Written) -> list[tuple[str, float, float]]:
    """Måtene å dele tekstene på: linjene, halve bredden og høyden i millimeter."""
    found = []
    for way in sorted({_lines(text, width) for width in WIDTHS}):
        plain = "\n".join(line for line, _ in way)
        wide, high = text_size(plain, fysak.NOTES["streng"].height)
        found.append((_markup(way), wide / 2 + MARGIN, high + MARGIN))
    return found


def _lines(text: Written, width: int) -> tuple[tuple[str, bool], ...]:
    """Linjene i tekstene, og om hver av dem er fra informasjonen."""
    parts = [(text.streng, False), *((each, True) for each in text.informasjon)]
    return tuple(
        (line, information)
        for part, information in parts
        for line in textwrap.wrap(part, width, break_long_words=False)
    )


def _markup(lines: tuple[tuple[str, bool], ...]) -> str:
    """Linjene slik de skrives i kartet, med informasjonen i sin egen farge."""
    color = "#%02x%02x%02x" % fysak.NOTES["informasjon"].color
    marked = ((html.escape(line, quote=False), information) for line, information in lines)
    # QGIS 3.34 slår sammen linjer i HTML som bare er skilt med linjeskift.
    return "".join(f'<div style="color:{color}">{line}</div>' if blue else f"<div>{line}</div>" for line, blue in marked)


def note_text(text: Written) -> str:
    """Friteksten og informasjonen slik de står ved et punkt."""
    return _markup(_lines(text, NOTE_WIDTH))


def written(group: Group) -> Written:
    """Det som er skrevet på objektet."""
    try:
        streng = free_text(group, "STRENG").strip()
    except SosiError:
        streng = ""  # Står flere ganger.
    found = other_properties(group, ()) if "INFORMASJON" in group.text else {}
    information = (value.strip() for key, value in found.items() if key.partition("#")[0] == "INFORMASJON")
    return Written(streng, tuple(value for value in information if value))


def _text(document: Document, index: int) -> Written:
    return written(document.groups[index])


def _point(document: Document, index: int) -> QgsPointXY | None:
    coordinates = document.groups[index].coordinates
    if not coordinates:
        return None
    north, east = document.to_world(coordinates[0])
    return QgsPointXY(float(east), float(north))


def sign_key(signs: tuple[fysak.Sign, ...]) -> str:
    """Verdien av feltet ``stil`` for en signatur."""
    return " ".join(f"{sign.text}-{'-'.join(map(str, sign.color))}-{sign.size:g}" for sign in signs) or "?"


def find_center(shape: QgsGeometry, signs: tuple[fysak.Sign, ...], area: str) -> Center:
    half = sign_places(signs)[-1] / 2 if signs else 0.0
    place, room = sign_center(shape, 1 + half / HALF_SIGN)
    return Center(place, room, max(half + 2, text_size(area, AREA_SIZE)[0] / 2 + MARGIN))


def sign_center(shape: QgsGeometry, wide: float) -> tuple[QgsPointXY, float]:
    """Midten av flaten, og hvor høyt det er plass til over og under en signatur der.

    ``wide`` er bredden på signaturen i forhold til høyden. Tyngdepunktet er midten når det
    er god plass der. I en bøyd flate, eller en med hull, brukes stedet med mest plass.
    """
    # Med flaten klemt sammen like mye som signaturen er bred, er den største sirkelen
    # den største ellipsen med samme form som signaturen.
    pressed = QgsGeometry(shape)
    pressed.transform(QTransform.fromScale(1 / wide, 1))
    box = pressed.boundingBox()
    try:
        best, room = pressed.poleOfInaccessibility(max(min(box.width(), box.height()) / 40, 0.01))
    except Exception:
        # GEOS kan gi opp en flate som krysser seg selv. Da må filen likevel kunne åpnes og rettes.
        return QgsPointXY(box.center().x() * wide, box.center().y()), 0.0
    place = best.asPoint()
    middle = pressed.centroid()
    if pressed.contains(middle):
        space = QgsGeometry(pressed.constGet().boundary()).distance(middle)
        if space >= CENTRAL * room:
            place, room = middle.asPoint(), space
    return QgsPointXY(place.x() * wide, place.y()), room


def fit_scale(
    shape: QgsGeometry, place: QgsPointXY, sideways: float, down: float, up: float, middle: float = 0.0
) -> float:
    """Hvor langt ut kartet kan zoomes før et rektangel rundt stedet ikke får plass i flaten, som 5000 for 1:5000.

    Målene er i millimeter. ``middle`` er hvor langt øst for stedet midten av rektangelet er.
    """
    inside = QgsGeometry.createGeometryEngine(shape.constGet())
    inside.prepareGeometry()
    box = shape.boundingBox()
    low, high = 0.0, 1000 * min(box.width() / (2 * sideways), box.height() / (down + up))
    west, east = min(middle - sideways, 0.0), max(middle + sideways, 0.0)
    x, y = place.x(), place.y()
    for _ in range(8):
        scale = (low + high) / 2
        metre = scale / 1000
        block = QgsGeometry.fromRect(QgsRectangle(x + west * metre, y - down * metre, x + east * metre, y + up * metre))
        if inside.contains(block.constGet()):
            low = scale
        else:
            high = scale
    return low
