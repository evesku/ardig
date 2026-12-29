"""Støttelag fra filer: rekkefølge, dekkevne, stil og hva de sier under pekeren. Hoppes over uten QGIS."""

import json
from pathlib import Path

import pytest

pytest.importorskip("qgis.gui")

from conftest import FILE  # noqa: E402
from qgis.core import (  # noqa: E402
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsFillSymbol,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
    QgsSettings,
    QgsSingleSymbolRenderer,
    QgsVectorFileWriter,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QEvent, Qt  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402

from ardig.gui import background  # noqa: E402

WEST, WHOLE = QgsRectangle(100010, 6600010, 100080, 6600090), QgsRectangle(99990, 6599990, 100210, 6600110)


def utm33() -> QgsCoordinateReferenceSystem:
    # Lages først når QGIS er startet, ellers blir systemet ugyldig.
    return QgsCoordinateReferenceSystem("EPSG:25833")


def write(path: Path, shape: QgsRectangle = WHOLE, name: str = "lag", code: str = "EPSG:25833", more=False, **values) -> Path:
    fields = "&".join(f"field={field}:string" for field in values)
    layer = QgsVectorLayer(f"Polygon?crs={code}&{fields}", name, "memory")
    feature = QgsFeature(layer.fields())
    feature.setAttributes(list(values.values()))
    geometry = QgsGeometry.fromRect(shape)
    geometry.transform(QgsCoordinateTransform(utm33(), layer.crs(), QgsProject.instance()))
    feature.setGeometry(geometry)
    layer.dataProvider().addFeatures([feature])
    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = {".gpkg": "GPKG", ".shp": "ESRI Shapefile", ".geojson": "GeoJSON"}[path.suffix]
    options.layerName = name
    if more:
        options.actionOnExistingFile = QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer
    error, text, *_ = QgsVectorFileWriter.writeAsVectorFormatV3(layer, str(path), QgsProject.instance().transformContext(), options)
    assert error == QgsVectorFileWriter.WriterError.NoError, text
    return path


def point_at(window, n, e) -> str:
    """Teksten i boksen når pekeren er her. Tom når den er skjult."""
    window._pointer = QgsPointXY(e, n)
    window._show_support()
    return window._support_box.text if window._support_box.isVisible() else ""


def item_named(panel, name):
    (item,) = panel._list.findItems(name, Qt.MatchFlag.MatchExactly)
    return item


def move(panel, name, row) -> None:
    item = item_named(panel, name)
    panel._list.takeItem(panel._list.row(item))
    panel._list.insertItem(row, item)
    panel._list.reordered.emit()


def color_at(window, n, e):
    window.canvas.refresh()
    window.canvas.waitWhileRendering()
    place = window.canvas.getCoordinateTransform().transform(QgsPointXY(e, n))
    return window.canvas.grab().toImage().pixelColor(round(place.x()), round(place.y())).getRgb()[:3]


@pytest.mark.parametrize("ending", ["gpkg", "shp", "geojson"])
def test_a_file_is_shown_between_the_surfaces_and_the_boundaries(window, tmp_path, ending):
    code = "EPSG:4326" if ending == "geojson" else "EPSG:25832"
    panel = window._background
    panel.add_file(write(tmp_path / f"jord.{ending}", WEST, code=code, artype="21", tilstand="Drenert", fid_gml="7"))
    assert window.statusBar().currentMessage() == "Viser jord"
    (layer,) = panel.layers
    shown = window.canvas.layers()
    assert shown.index(window._layers.curves) < shown.index(layer) < shown.index(window._layers.surfaces)
    assert window._layers.surfaces.opacity() == 1  # ingenting ligger under dem
    assert window._background_fold.summary == "jord"

    text = point_at(window, 6600050, 100030)
    assert "jord" in text and "Arealtype" in text and "Fulldyrka jord" in text and "Drenert" in text
    assert point_at(window, 6600050, 100150) == ""
    window._info_action.trigger()
    assert point_at(window, 6600050, 100030) == ""


def test_layers_can_be_moved_under_the_surfaces_and_are_remembered(window, tmp_path):
    panel = window._background
    panel.add_file(write(tmp_path / "a.gpkg", tilstand="A"))
    panel.add_file(write(tmp_path / "b.gpkg", tilstand="B"))
    assert [layer.name() for layer in panel.above] == ["b", "a"]
    colors = {source.color for source, _ in panel._sources() if source.uri}
    assert len(colors) == 2
    move(panel, "a", panel._list.count() - 1)
    assert [layer.name() for layer in panel.above] == ["b"] and [layer.name() for layer in panel.below] == ["a"]
    assert window.canvas.layers()[-1].name() == "a" and window._layers.surfaces.opacity() == pytest.approx(0.4)

    panel._list.setCurrentItem(item_named(panel, "b"))
    panel._layer_opacity.setValue(30)
    assert panel.above[0].opacity() == pytest.approx(0.3)

    again = background.BackgroundPanel(window.canvas)
    again.open(utm33())
    assert [layer.name() for layer in again.above] == ["b"] and [layer.name() for layer in again.below] == ["a"]
    assert again.above[0].opacity() == pytest.approx(0.3)
    assert {source.color for source, _ in again._sources() if source.uri} == colors


def test_a_new_order_is_drawn_and_remembered(window, tmp_path):
    panel = window._background
    panel.add_file(write(tmp_path / "a.gpkg"))
    called = []
    panel.changed.connect(lambda: called.append(panel._list.row(item_named(panel, "a"))))
    assert not item_named(panel, "a").flags() & Qt.ItemFlag.ItemIsDropEnabled
    move(panel, "a", 2)
    assert called == [2] and "a.gpkg" in json.loads(QgsSettings().value(background.ORDER))[2]


def test_support_layers_are_hidden_with_one_key(window, tmp_path):
    panel = window._background
    panel.add_file(write(tmp_path / "a.gpkg", tilstand="A"))
    window.canvas.setFocus()
    QTest.keyClick(window.canvas, Qt.Key.Key_L)
    assert panel.layers == [] and window._background_fold.summary == "støttelag skjult"
    assert point_at(window, 6600050, 100030) == ""
    QTest.keyClick(window.canvas, Qt.Key.Key_L)
    assert len(panel.layers) == 1 and "A" in point_at(window, 6600050, 100030)


def test_a_sosi_file_can_be_a_support_layer(window, tmp_path):
    path = tmp_path / "gammel.sos"
    path.write_bytes(FILE.read_bytes())
    before = window.session.document
    window._background.add_file(path)
    assert [layer.featureCount() for layer in window._background.layers] == [3, 1]  # flatene og et punkt, men ikke grensene rundt flatene
    text = point_at(window, 6600050, 100050)
    assert "gammel" in text and "Fulldyrka jord" in text and "Kåre" in text
    assert window.session.document is before


def test_the_user_picks_layers_when_the_file_has_several(window, tmp_path, monkeypatch):
    path = write(tmp_path / "flere.gpkg", name="jord", tilstand="A")
    write(path, name="vern", more=True, tilstand="B")
    offered = []

    def choose(_file, parts):
        offered.extend(sorted(part.name() for part in parts))
        return [part for part in parts if part.name() == "vern"]

    panel = window._background
    monkeypatch.setattr(panel, "choose_parts", choose)
    panel.add_file(path)
    assert offered == ["jord", "vern"] and [layer.name() for layer in panel.layers] == ["vern"]
    assert "B" in point_at(window, 6600050, 100030)


def test_a_raster_shows_its_value_and_lies_under_the_surfaces(window, tmp_path):
    path = tmp_path / "fukt.asc"
    rows = "\n".join(" ".join(["7.5"] * 24) for _ in range(14))
    path.write_text(f"ncols 24\nnrows 14\nxllcorner 99980\nyllcorner 6599980\ncellsize 10\nNODATA_value -9999\n{rows}\n")
    panel = window._background
    panel.add_file(path)
    assert "oppgir ikke koordinatsystem" in window.statusBar().currentMessage()
    assert panel.above == [] and [layer.name() for layer in panel.below] == ["fukt"]
    assert "7,5" in point_at(window, 6600050, 100030)
    panel._list.setCurrentItem(item_named(panel, "fukt"))
    assert not panel._style.isEnabled() and panel._remove.isEnabled()


def test_a_chosen_style_is_remembered_until_the_layer_is_removed(window, tmp_path):
    panel = window._background
    file = write(tmp_path / "a.gpkg")
    panel.add_file(file)
    source = panel._current()
    red = QgsFillSymbol.createSimple({"color": "255,0,0", "outline_style": "no"})
    panel._loaded[source].main.setRenderer(QgsSingleSymbolRenderer(red))
    panel.save_style(source)
    assert window.open(FILE)
    assert color_at(window, 6600105, 100030) == (255, 0, 0)
    assert not list(tmp_path.glob("*.qml"))  # ingenting skrives ved siden av dataene
    panel._list.setCurrentItem(item_named(panel, "a"))
    panel._remove.click()
    assert panel.layers == [] and file.exists()
    assert list((tmp_path / "stiler").iterdir()) == []


def test_missing_and_unreadable_files_are_reported(window, tmp_path):
    panel = window._background
    text = tmp_path / "notat.txt"
    text.write_text("ikke et kart")
    panel.add_file(text)
    assert "ingen kartlag" in window.statusBar().currentMessage()
    broken = tmp_path / "feil.sos"
    broken.write_text("tull")
    panel.add_file(broken)
    assert "feil kunne ikke hentes" in window.statusBar().currentMessage() and panel.layers == []
    # Windows lar ikke en åpen fil slettes, så denne har aldri vært der.
    panel.add("borte", str(tmp_path / "borte.geojson"), "ogr")
    assert "Filen finnes ikke" in window.statusBar().currentMessage()
    assert panel.layers == [] and item_named(panel, "borte").checkState() == Qt.CheckState.Unchecked


def test_layers_saved_before_support_layers_are_kept(window):
    settings = QgsSettings()
    settings.remove("ardig")
    settings.setValue(background.SOURCES, json.dumps([("Mitt kart", "crs=EPSG:25833&url=http://127.0.0.1:1")]))
    settings.setValue(background.VISIBLE, json.dumps(["Mitt kart"]))
    panel = background.BackgroundPanel(window.canvas)
    assert [source.name for source, on in panel._sources() if on] == ["Mitt kart"]


def test_the_box_follows_the_pointer(window, tmp_path):
    window._background.add_file(write(tmp_path / "a.gpkg", tilstand="A"))
    window.canvas.setExtent(WEST)  # da dekker laget hele kartet
    window.canvas.xyCoordinates.emit(QgsPointXY(100030, 6600050))
    QTest.qWait(200)
    assert window._support_box.isVisible()
    assert window._support_box.y() > 100
    box = window._support_box.geometry().center()
    under = window.canvas.getCoordinateTransform().toMapCoordinates(box.x(), box.y())
    point_at(window, under.y(), under.x())
    assert window._support_box.y() < 100
    window.eventFilter(window.canvas, QEvent(QEvent.Type.Leave))
    assert not window._support_box.isVisible()


def test_support_layers_are_still_visible_when_only_the_boundaries_are_shown(window, tmp_path):
    panel = window._background
    panel.add_file(write(tmp_path / "under.gpkg", tilstand="Under"))
    move(panel, "under", panel._list.count() - 1)
    panel.add_file(write(tmp_path / "over.gpkg", WEST, tilstand="Over"))
    window.canvas.setFocus()
    QTest.keyClick(window.canvas, Qt.Key.Key_B)
    assert window.canvas.layers() == [window._layers.curves, *panel.above, *panel.below]
    text = point_at(window, 6600050, 100030)
    assert "Over" in text and "Under" in text
    QTest.keyClick(window.canvas, Qt.Key.Key_L)
    assert window.canvas.layers() == [window._layers.curves]
    QTest.keyClick(window.canvas, Qt.Key.Key_L)
    QTest.keyClick(window.canvas, Qt.Key.Key_B)
    assert window._layers.surfaces in window.canvas.layers() and len(panel.layers) == 2
