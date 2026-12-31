"""Signaturene og fritekstene i flatene, og visningen uten flater."""

import html
import re

import pytest
from conftest import FILE

pytest.importorskip("qgis.gui")

from qgis.core import (  # noqa: E402
    Qgis,
    QgsExpression,
    QgsGeometry,
    QgsRenderContext,
    QgsTextFormat,
    QgsTextRenderer,
)
from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtGui import QFont  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402
from test_gui import areas, click, message, shown  # noqa: E402

from ardig.gui.view import style  # noqa: E402
from ardig.gui.view.signatures import fit_scale, sign_center  # noqa: E402

INFORMATION = "Åkeren til 'Kåre' ! ikke en kommentar"
LONG = "EVE Er kommunen enig i egen klassifisering av traktorveg som innmarksbeite?"


@pytest.fixture(params=["", "Noto Sans", "DejaVu Sans"])
def font(request, window, application):
    """Skriften avgjør hvor stor plass teksten tar. Finnes den ikke på maskinen, brukes en annen."""
    before = application.font()
    if request.param:
        application.setFont(QFont(request.param))
        assert window.open(FILE)
    yield request.param
    application.setFont(before)


def drawn(window) -> list[str]:
    return [layer.name() for layer in window.canvas.layers()]


def render(window, scale: float, place=None) -> dict[str, list]:
    """Tekstene i kartet etter laget de hører til: tekst og rektangel."""
    canvas = window.canvas
    if place:
        canvas.setCenter(place)
    canvas.zoomScale(scale)
    canvas.refresh()
    canvas.waitWhileRendering()
    names = {layer.id(): layer.name() for layer in canvas.layers()}
    found = {}
    for label in canvas.labelingResults().allLabels():
        if not label.isUnplaced:
            found.setdefault(names[label.layerID], []).append((label.labelText, QgsGeometry.fromRect(label.labelRect)))
    return found


def write(window, text: str, *serials: int) -> None:
    before = window.workspace.session.document
    window.workspace.session.run("streng", {"objekt": list(serials), "tekst": text})
    window.workspace.edited.emit(before)


def outline(window, serial: int) -> QgsGeometry:
    document = window.workspace.session.document
    return window.workspace.layers.outline(document.groups.index(document.by_serial[serial]))


def surfaces(window) -> list[int]:
    return [group.serial for group in window.workspace.session.document.groups if group.name == "FLATE"]


def test_formed_data_can_be_seen_without_surfaces_and_back(window):
    before, document = drawn(window), window.workspace.session.document
    assert "Flater" in before and not window.workspace.layers.fysak
    QTest.keyClick(window.canvas, Qt.Key.Key_Ooblique)
    assert window.workspace.layers.unformed and window.workspace.layers.fysak
    assert "Flater" not in drawn(window) and "Signaturer uten flater" in drawn(window)
    assert window.workspace.layers.places.layer.featureCount() == 3 == len(areas(window))
    assert window.canvas.canvasColor().name() == style.FYSAK_CANVAS and window.workspace.layers.strokes
    window.view.unformed.trigger()
    assert drawn(window) == before and not window.workspace.layers.fysak
    assert window.workspace.session.document is document and not window.workspace.session.can_undo


def test_the_view_without_surfaces_follows_changes(window):
    window.view.unformed.trigger()
    click(window, 6600050, 100050)
    assert "Flate 5" in shown(window)
    QTest.keyClick(window.canvas, Qt.Key.Key_3, Qt.KeyboardModifier.AltModifier)
    key = {f["serie"]: f["stil"] for f in window.workspace.layers.places.layer.getFeatures()}[5]
    assert key.startswith("6-") and message(window).startswith("Flate 5 er endret")
    window.view.unformed.trigger()
    assert {f["serie"]: f["stil"] for f in window.workspace.layers.signs.layer.getFeatures()}[5] == key
    window.editing.undo()
    assert {f["serie"]: f["stil"] for f in window.workspace.layers.signs.layer.getFeatures()}[5] != key


def test_only_boundaries_goes_before_the_view_without_surfaces(window):
    window.view.unformed.trigger()
    window.view.plain.trigger()
    assert drawn(window) == ["Grenser"] and not window.view.unformed.isEnabled() and not window.view.signs.isEnabled()
    window.view.plain.trigger()
    assert "Flater" not in drawn(window) and window.view.unformed.isEnabled()


def test_dissolving_and_forming_shows_the_surfaces_again(window):
    window.view.unformed.trigger()
    window.editing.form.trigger()
    assert areas(window) == {} and not window.view.unformed.isEnabled() and not window.view.unformed.isChecked()
    window.editing.form.trigger()
    assert "Flater" in drawn(window) and window.view.unformed.isEnabled()


def test_signatures_can_be_hidden(window):
    assert "Signaturer" in drawn(window)
    window.view.signs.trigger()
    assert "Signaturer" not in drawn(window)
    window.view.signs.trigger()
    assert "Signaturer" in drawn(window)


def test_the_signature_is_inside_every_surface(window):
    for feature in window.workspace.layers.signs.layer.getFeatures():
        assert outline(window, feature["serie"]).contains(feature.geometry())


@pytest.mark.parametrize(
    "wkt",
    [
        "POLYGON((0 0,90 0,90 10,10 10,10 80,90 80,90 90,0 90,0 0))",
        "POLYGON((0 0,90 0,90 90,0 90,0 0),(20 20,70 20,70 70,20 70,20 20))",
    ],
)
def test_the_center_of_a_bent_surface_or_one_with_a_hole_is_inside(wkt):
    shape = QgsGeometry.fromWkt(wkt)
    assert not shape.contains(shape.centroid())
    place, room = sign_center(shape, 3)
    assert shape.contains(QgsGeometry.fromPointXY(place)) and room > 0


def test_the_center_of_a_square_and_how_far_out_a_text_fits():
    shape = QgsGeometry.fromWkt("POLYGON((0 0,100 0,100 100,0 100,0 0))")
    place, _ = sign_center(shape, 3)
    assert (place.x(), place.y()) == (pytest.approx(50), pytest.approx(50))
    # 20 mm er 100 meter i 1:5000.
    assert fit_scale(shape, place, 10, 2, 2) == pytest.approx(5000, rel=0.01)


@pytest.mark.parametrize("size", [2.4, 2.8, 3.0, 3.2, 3.5])
def test_the_measured_text_is_large_enough_for_every_screen(font, size):
    lines = ["EVE Er kommunen", "enig i egen", "innmarksbeite?"]
    text = QgsTextFormat()
    text.setSize(size)
    text.setSizeUnit(Qgis.RenderUnit.Millimeters)
    wide, high = style.text_size("\n".join(lines), size)
    for density in range(96, 241, 4):
        context = QgsRenderContext()
        context.setScaleFactor(density / 25.4)
        assert QgsTextRenderer.textWidth(context, text, lines) / density * 25.4 <= wide
        height = QgsTextRenderer.textHeight(context, text, lines, Qgis.TextLayoutMode.Labeling)
        assert height / density * 25.4 <= high


@pytest.mark.parametrize("unformed", [False, True])
@pytest.mark.parametrize("text", ["EVE sjekk", LONG])
def test_texts_are_whole_and_never_outside_their_surface(window, font, unformed, text):
    write(window, text, *surfaces(window))
    if unformed:
        window.view.unformed.trigger()
    seen = set()
    for serial in surfaces(window):
        for scale in (300, 600, 1200, 2500, 5000):
            layer = "Fritekster uten flater" if unformed else "Fritekster"
            place = outline(window, serial).boundingBox().center()
            for shown_text, box in render(window, scale, place).get(layer, []):
                words = " ".join(html.unescape(re.sub(r"<[^>]+>", "", shown_text.replace("</div>", " "))).split())
                assert words in (text, f"{text} {INFORMATION}")  # Flate 5 har informasjon fra før.
                assert any(outline(window, each).contains(box) for each in surfaces(window))
                seen.add(serial)
    assert seen


def test_the_area_stands_between_the_signature_and_the_text(window, font):
    write(window, "EVE sjekk", 5)
    found = render(window, 600, outline(window, 5).boundingBox().center())
    ((_, text),) = found["Fritekster"]
    middle = text.boundingBox().center()
    below = [box for _, box in found["Flater"] if outline(window, 5).contains(box)]
    assert len(below) == 1 and below[0].boundingBox().center().y() > middle.y()
    assert below[0].boundingBox().center().x() == pytest.approx(middle.x(), abs=1)


def test_the_texts_have_their_own_button(window):
    write(window, "EVE sjekk", 5)
    window.view.remarks.trigger()
    assert "Merknader" not in drawn(window) and "Fritekster" in drawn(window)
    window.view.texts.trigger()
    assert "Fritekster" not in drawn(window)
    # Valgene gjelder også neste gang en fil åpnes.
    assert window.open(FILE) and "Fritekster" not in drawn(window)
    window.view.texts.trigger()
    assert "Fritekster" in drawn(window)
    window.view.unformed.trigger()
    assert "Fritekster uten flater" in drawn(window)
    window.view.plain.trigger()
    assert drawn(window) == ["Grenser"] and not window.view.texts.isEnabled()


def test_removed_text_leaves_the_map(window):
    layer = window.workspace.layers.texts.layer
    before = layer.featureCount()  # Flate 5 har informasjon fra før.
    write(window, "EVE sjekk", 7)
    assert layer.featureCount() == before + 1
    write(window, "", 7)
    assert layer.featureCount() == before


def test_the_expressions_are_valid(window):
    layers = window.workspace.layers
    for layer in (
        layers.surfaces,
        layers.signs.layer,
        layers.places.layer,
        layers.texts.layer,
        layers.place_texts.layer,
    ):
        labeling, found = layer.labeling(), [layer.renderer().classAttribute()]
        for provider in labeling.subProviders():
            settings = labeling.settings(provider)
            found += [settings.geometryGenerator, settings.fieldName if settings.isExpression else ""]
            # Disse kan gi krasj når laget slettes mens kartet tegnes.
            assert not settings.dataDefinedProperties().hasActiveProperties()
        if hasattr(labeling, "rootRule"):
            found += [rule.filterExpression() for rule in labeling.rootRule().children()]
        assert not [text for text in found if text and QgsExpression(text).hasParserError()]
        categories = layer.renderer().categories()  # Symbolene lever bare så lenge listen gjør det.
        assert not any(category.symbol().hasDataDefinedProperties() for category in categories if category.symbol())


def test_a_surface_geos_gives_up_on_still_gets_a_center(application, monkeypatch):
    def give_up(*_args):
        raise Exception("unknown")

    monkeypatch.setattr(QgsGeometry, "poleOfInaccessibility", give_up)
    place, room = sign_center(QgsGeometry.fromWkt("Polygon((0 0, 10 10, 10 0, 0 10, 0 0))"), 2)
    assert (place.x(), place.y(), room) == (5, 5, 0)
