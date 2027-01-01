"""Støttelag fra filer: rekkefølge, dekkevne, stil og hva de sier under pekeren. Hoppes over uten QGIS."""

import json
from pathlib import Path
from urllib.parse import parse_qsl

import pytest

pytest.importorskip("qgis.gui")

from conftest import FILE  # noqa: E402
from qgis.core import (  # noqa: E402
    QgsApplication,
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

from ardig.gui.visualisation import background  # noqa: E402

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
    window.workspace.pointer = QgsPointXY(e, n)
    window.maps._show_support()
    return window.maps.support_box.text if window.maps.support_box.isVisible() else ""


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
    panel = window.maps.background
    panel.add_file(write(tmp_path / f"jord.{ending}", WEST, code=code, artype="21", tilstand="Drenert", fid_gml="7"))
    assert window.statusBar().currentMessage() == "Viser jord"
    (layer,) = panel.layers
    shown = window.canvas.layers()
    assert shown.index(window.workspace.layers.curves) < shown.index(layer) < shown.index(window.workspace.layers.surfaces)
    assert window.workspace.layers.surfaces.opacity() == 1  # ingenting ligger under dem
    assert window.settings.panels.of(window.maps.background).status == "jord"

    text = point_at(window, 6600050, 100030)
    assert "jord" in text and "Arealtype" in text and "21 (Fulldyrka jord)" in text and "Drenert" in text
    assert point_at(window, 6600050, 100150) == ""
    window.maps.info.trigger()
    assert point_at(window, 6600050, 100030) == ""


def test_layers_can_be_moved_under_the_surfaces_and_are_remembered(window, tmp_path):
    panel = window.maps.background
    panel.add_file(write(tmp_path / "a.gpkg", tilstand="A"))
    panel.add_file(write(tmp_path / "b.gpkg", tilstand="B"))
    assert [layer.name() for layer in panel.above] == ["b", "a"]
    colors = {source.color for source, _ in panel._sources() if source.uri}
    assert len(colors) == 2
    move(panel, "a", panel._list.count() - 1)
    assert [layer.name() for layer in panel.above] == ["b"] and [layer.name() for layer in panel.below] == ["a"]
    assert window.canvas.layers()[-1].name() == "a" and window.workspace.layers.surfaces.opacity() == pytest.approx(0.4)

    panel._list.setCurrentItem(item_named(panel, "b"))
    panel._layer_opacity.setValue(30)
    assert panel.above[0].opacity() == pytest.approx(0.3)

    again = background.BackgroundPanel(window.canvas)
    again.open(utm33())
    assert [layer.name() for layer in again.above] == ["b"] and [layer.name() for layer in again.below] == ["a"]
    assert again.above[0].opacity() == pytest.approx(0.3)
    assert {source.color for source, _ in again._sources() if source.uri} == colors


def test_a_new_order_is_drawn_and_remembered(window, tmp_path):
    panel = window.maps.background
    panel.add_file(write(tmp_path / "a.gpkg"))
    called = []
    panel.changed.connect(lambda: called.append(panel._list.row(item_named(panel, "a"))))
    assert not item_named(panel, "a").flags() & Qt.ItemFlag.ItemIsDropEnabled
    move(panel, "a", 2)
    assert called == [2] and "a.gpkg" in json.loads(QgsSettings().value(background.ORDER))[2]


def test_support_layers_are_hidden_with_one_key(window, tmp_path):
    panel = window.maps.background
    panel.add_file(write(tmp_path / "a.gpkg", tilstand="A"))
    window.canvas.setFocus()
    QTest.keyClick(window.canvas, Qt.Key.Key_L)
    assert panel.layers == [] and window.settings.panels.of(window.maps.background).status == "støttelag skjult"
    assert point_at(window, 6600050, 100030) == ""
    QTest.keyClick(window.canvas, Qt.Key.Key_L)
    assert len(panel.layers) == 1 and "A" in point_at(window, 6600050, 100030)


def test_a_sosi_file_can_be_a_support_layer(window, tmp_path):
    path = tmp_path / "gammel.sos"
    path.write_bytes(FILE.read_bytes())
    before = window.workspace.session.document
    window.maps.background.add_file(path)
    assert [layer.featureCount() for layer in window.maps.background.layers] == [3, 1]  # flatene og et punkt, men ikke grensene rundt flatene
    text = point_at(window, 6600050, 100050)
    assert "gammel" in text and "Fulldyrka jord" in text and "Kåre" in text
    assert window.workspace.session.document is before


def test_the_user_picks_layers_when_the_file_has_several(window, tmp_path, monkeypatch):
    path = write(tmp_path / "flere.gpkg", name="jord", tilstand="A")
    write(path, name="vern", more=True, tilstand="B")
    offered = []

    def choose(_file, parts):
        offered.extend(sorted(part.name() for part in parts))
        return [part for part in parts if part.name() == "vern"]

    panel = window.maps.background
    monkeypatch.setattr(panel, "choose_parts", choose)
    panel.add_file(path)
    assert offered == ["jord", "vern"] and [layer.name() for layer in panel.layers] == ["vern"]
    assert "B" in point_at(window, 6600050, 100030)


def test_a_raster_shows_its_value_and_lies_under_the_surfaces(window, tmp_path):
    path = tmp_path / "fukt.asc"
    rows = "\n".join(" ".join(["7.5"] * 24) for _ in range(14))
    path.write_text(f"ncols 24\nnrows 14\nxllcorner 99980\nyllcorner 6599980\ncellsize 10\nNODATA_value -9999\n{rows}\n")
    panel = window.maps.background
    panel.add_file(path)
    assert "oppgir ikke koordinatsystem" in window.statusBar().currentMessage()
    assert panel.above == [] and [layer.name() for layer in panel.below] == ["fukt"]
    assert "7,5" in point_at(window, 6600050, 100030)
    panel._list.setCurrentItem(item_named(panel, "fukt"))
    assert not panel._style.isEnabled() and panel._remove.isEnabled()


def test_a_chosen_style_is_remembered_until_the_layer_is_removed(window, tmp_path):
    panel = window.maps.background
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
    panel = window.maps.background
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
    assert [source.name for source, on in panel._sources() if on and source.uri] == ["Mitt kart"]


def test_the_box_follows_the_pointer(window, tmp_path):
    window.maps.background.add_file(write(tmp_path / "a.gpkg", tilstand="A"))
    window.canvas.setExtent(WEST)  # da dekker laget hele kartet
    window.canvas.xyCoordinates.emit(QgsPointXY(100030, 6600050))
    QTest.qWait(200)
    assert window.maps.support_box.isVisible()
    assert window.maps.support_box.y() > 100
    box = window.maps.support_box.geometry().center()
    under = window.canvas.getCoordinateTransform().toMapCoordinates(box.x(), box.y())
    point_at(window, under.y(), under.x())
    assert window.maps.support_box.y() < 100
    QgsApplication.sendEvent(window.canvas, QEvent(QEvent.Type.Leave))
    assert not window.maps.support_box.isVisible()


def test_support_layers_are_still_visible_when_only_the_boundaries_are_shown(window, tmp_path):
    panel = window.maps.background
    panel.add_file(write(tmp_path / "under.gpkg", tilstand="Under"))
    move(panel, "under", panel._list.count() - 1)
    panel.add_file(write(tmp_path / "over.gpkg", WEST, tilstand="Over"))
    window.canvas.setFocus()
    QTest.keyClick(window.canvas, Qt.Key.Key_B)
    assert window.canvas.layers() == [window.workspace.layers.curves, *panel.above, *panel.below]
    text = point_at(window, 6600050, 100030)
    assert "Over" in text and "Under" in text
    QTest.keyClick(window.canvas, Qt.Key.Key_L)
    assert window.canvas.layers() == [window.workspace.layers.curves]
    QTest.keyClick(window.canvas, Qt.Key.Key_L)
    QTest.keyClick(window.canvas, Qt.Key.Key_B)
    assert window.workspace.layers.surfaces in window.canvas.layers() and len(panel.layers) == 2


def click(window, n, e) -> None:
    place = window.canvas.getCoordinateTransform().transform(QgsPointXY(e, n))
    QTest.mouseClick(window.canvas.viewport(), Qt.MouseButton.LeftButton, pos=place.toQPointF().toPoint())


def test_the_open_file_is_a_layer_that_can_be_hidden(window, tmp_path):
    panel = window.maps.background
    panel.add_file(write(tmp_path / "a.gpkg", tilstand="A"))
    item = item_named(panel, FILE.name)
    shown = window.canvas.layers()
    click(window, 6600050, 100030)
    chosen = window.workspace.chosen
    assert len(chosen) == 1 and window.workspace.outline.size() > 0
    item.setCheckState(Qt.CheckState.Unchecked)
    assert window.canvas.layers() == panel.layers and [layer.name() for layer in panel.layers] == ["a"]
    assert window.settings.panels.of(window.maps.background).status == "filen er skjult, a" and window.maps.hide_file.isChecked()
    assert window.workspace.chosen == [] and "Filen er skjult" in window.editing.surface._hint.text()
    assert "A" in point_at(window, 6600050, 100030)  # støttelagene kan fortsatt leses

    window.canvas.setFocus()
    QTest.keyClick(window.canvas, Qt.Key.Key_H)
    assert item.checkState() == Qt.CheckState.Checked and window.canvas.layers() == shown
    assert window.workspace.chosen == chosen and window.settings.panels.of(window.maps.background).status == "a"


def test_nothing_can_be_changed_while_the_file_is_hidden(window):
    window.canvas.setFocus()
    before, extent = window.workspace.session.document, window.canvas.extent()
    QTest.keyClick(window.canvas, Qt.Key.Key_H)
    click(window, 6600050, 100030)
    assert window.workspace.chosen == []
    window.workspace.pointer = QgsPointXY(100030, 6600050)
    assert not any(action.isEnabled() for action in (window.workflow.approve, window.workflow.forward, window.workflow.back, window.workflow.make_list))
    approved = window.workflow.worklist_panel.status.text()
    QTest.keyClick(window.canvas, Qt.Key.Key_1, Qt.KeyboardModifier.AltModifier)
    for key in (Qt.Key.Key_V, Qt.Key.Key_K, Qt.Key.Key_D, Qt.Key.Key_T, Qt.Key.Key_F, Qt.Key.Key_Space, Qt.Key.Key_Z, Qt.Key.Key_F8, Qt.Key.Key_Delete):
        QTest.keyClick(window.canvas, key)
    assert window.workspace.session.document is before and not window.workspace.session.can_undo
    assert window.canvas.mapTool() is window.editing.move_tool and window.workspace.chosen == []
    assert window.workflow.worklist_panel.status.text() == approved and window.canvas.extent() == extent
    assert not window.workflow.worklist_panel.isEnabled() and not window.editing.quick.isEnabled()

    # Å dra i et punkt flytter bare kartet.
    view, at = window.canvas.viewport(), window.canvas.getCoordinateTransform().transform(QgsPointXY(100099, 6600060))
    start = at.toQPointF().toPoint()
    QTest.mousePress(view, Qt.MouseButton.LeftButton, pos=start)
    assert not window.editing.move_tool.dragging
    QTest.mouseRelease(view, Qt.MouseButton.LeftButton, pos=start)

    QTest.keyClick(window.canvas, Qt.Key.Key_H)
    assert window.workflow.worklist_panel.isEnabled() and window.editing.split.isEnabled() and not window.editing.undo_action.isEnabled()
    QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=start)  # velger grensen
    QTest.mousePress(view, Qt.MouseButton.LeftButton, pos=start)
    assert window.editing.move_tool.dragging
    QTest.keyClick(window.canvas, Qt.Key.Key_H)  # midt i et drag blir den stående
    assert window.maps.background.file_shown and window.editing.move_tool.dragging
    QTest.keyClick(window.canvas, Qt.Key.Key_Escape)


def test_a_file_is_always_shown_when_it_is_opened(window):
    panel = window.maps.background
    window.maps.hide_file.trigger()
    assert window.canvas.layers() == []
    assert window.open(FILE)
    assert panel.file_shown and window.workspace.layers.surfaces in window.canvas.layers() and window.editing.split.isEnabled()
    window.maps.hide_file.trigger()
    assert window.close_file()
    assert item_named(panel, background.NO_FILE) and not window.maps.hide_file.isEnabled() and window.workflow.worklist_panel.isEnabled()
    again = background.BackgroundPanel(window.canvas)
    assert again.file_shown


def press(window, *keys) -> None:
    for key in keys:
        QTest.keyClick(window.canvas, key)


def test_the_number_keys_turn_layers_on_and_off(window, tmp_path):
    panel, key = window.maps.background, Qt.Key
    panel.add_file(write(tmp_path / "a.gpkg", tilstand="A"))
    panel.add_file(write(tmp_path / "b.gpkg", tilstand="B"))
    assert [name for name, on in panel.rows if on] == ["b", "a", FILE.name]
    window.canvas.setFocus()
    before = window.workspace.session.document
    click(window, 6600050, 100030)
    press(window, key.Key_X)
    assert window.maps.layer_box.isVisible() and "<b>b</b>" in window.maps.layer_box.text
    assert window.maps.layer_sign.isVisible() and "X-modus" in window.maps.layer_sign.text
    press(window, key.Key_1)
    assert [layer.name() for layer in panel.layers] == ["a"] and "<b>b</b>" not in window.maps.layer_box.text
    press(window, key.Key_1, key.Key_2)
    assert [layer.name() for layer in panel.layers] == ["b"]
    assert window.workspace.session.document is before  # klassen er ikke rørt
    assert window.module_tools.opened == []  # og ingen modul er åpnet

    # Numrene følger rekkefølgen i listen.
    move(panel, "a", 0)
    press(window, key.Key_1)
    assert [layer.name() for layer in panel.layers] == ["a", "b"]
    # Filen er med, og tallene virker også mens den er skjult.
    press(window, key.Key_3)
    assert not panel.file_shown
    press(window, key.Key_2, key.Key_3)
    assert panel.file_shown and [layer.name() for layer in panel.layers] == ["a"]
    press(window, key.Key_9)
    assert "ikke noe kartlag 9" in window.statusBar().currentMessage()

    # Er støttelagene skjult, henter tallet dem fram i stedet for å slå av noe som ikke synes.
    press(window, key.Key_X, key.Key_L, key.Key_X, key.Key_1)
    assert [layer.name() for layer in panel.layers] == ["a"]

    press(window, key.Key_Escape)
    assert not window.maps.layer_box.isVisible() and window.workspace.chosen
    press(window, key.Key_6)
    assert window.module_tools.opened == ["Kontroll"] and len(panel.layers) == 1  # tallene åpner modulene igjen


def test_another_key_or_a_click_ends_the_layer_keys(window):
    from qgis.PyQt.QtWidgets import QToolButton

    part, key = window.maps, Qt.Key
    window.canvas.setFocus()
    click(window, 6600050, 100030)
    press(window, key.Key_X)
    press(window, key.Key_Shift)
    assert part.pick_layers.isChecked()
    # Tasten virker som vanlig: H skjuler filen.
    press(window, key.Key_H)
    assert not part.pick_layers.isChecked() and not part.background.file_shown
    assert not part.layer_sign.isVisible() and not part.layer_box.isVisible()
    press(window, key.Key_H, key.Key_X)

    click(window, 6600050, 100030)
    assert not part.pick_layers.isChecked() and window.workspace.chosen
    # Alt og et tall setter klassen som vanlig, også rett fra modusen.
    press(window, key.Key_X)
    QTest.keyClick(window.canvas, key.Key_4, Qt.KeyboardModifier.AltModifier)
    assert not part.pick_layers.isChecked() and window.workspace.session.can_undo
    assert window.editing.class_actions[1].isEnabled() and not part.layer_actions[0].isEnabled()

    # Knappen til modusen slår den av, og ikke av og på igjen.
    button = QToolButton(window)
    button.setDefaultAction(part.pick_layers)
    button.show()
    press(window, key.Key_X)
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    assert not part.pick_layers.isChecked()


def test_layer_keys_are_off_when_a_file_is_opened(window):
    window.canvas.setFocus()
    press(window, Qt.Key.Key_X)
    assert window.open(FILE)
    assert not window.maps.pick_layers.isChecked() and not window.maps.layer_box.isVisible()
    assert window.editing.class_actions[1].isEnabled() and not window.maps.layer_actions[0].isEnabled()


def test_the_list_shows_the_numbers(window):
    from qgis.PyQt.QtWidgets import QStyleOptionViewItem

    rows, option = window.maps.background._list, QStyleOptionViewItem()
    rows.itemDelegate().initStyleOption(option, rows.model().index(0, 0))
    assert option.text == f"1  {FILE.name}"


def test_ctrl_and_a_number_shows_and_hides_the_views(window, monkeypatch):
    module = window.maps
    views = window.visualisation
    actions = module.aerial_action, views.compare_action, views.relief_action, module.services_action, views.street_action
    actions += tuple(action for action, _ in module.relief_maps)
    assert [action.shortcut().toString() for action in actions] == [f"Ctrl+{number}" for number in range(1, 8)]
    assert [key.toString() for key in views.compare_action.shortcuts()] == ["Ctrl+2", "W"]
    panel, opened = module.background, []
    monkeypatch.setattr(panel, "choose", lambda: opened.append(True))

    # Uten noen kart fra WMS eller WMTS åpnes dialogen, og knappen står ikke på.
    module.services_action.trigger()
    assert opened and not module.services_action.isChecked()

    monkeypatch.setattr(panel, "_read", lambda source: (QgsVectorLayer("Point?crs=EPSG:25833", source.name, "memory"), ""))
    panel.add("En", "url=https://example.invalid/en")
    panel.add("To", "url=https://example.invalid/to")
    item_named(panel, "To").setCheckState(Qt.CheckState.Unchecked)
    assert module.services_action.isChecked()

    module.services_action.trigger()
    assert not module.services_action.isChecked() and panel.names == []
    module.services_action.trigger()
    assert module.services_action.isChecked() and panel.names == ["En"]  # bare de som var på

    module.hide_support.trigger()
    assert not module.services_action.isChecked()
    module.services_action.trigger()
    assert module.services_action.isChecked() and panel.names == ["En"]

    # Innloggingen avbrytes: flybildet er ikke på, og knappen sier det samme.
    monkeypatch.setattr(panel, "log_in", lambda: False)
    monkeypatch.setattr(type(panel.login), "known", property(lambda _: False))
    module.aerial_action.trigger()
    assert not module.aerial_action.isChecked() and not panel.is_on(background.NIB)
    monkeypatch.setattr(type(panel.login), "known", property(lambda _: True))
    module.aerial_action.trigger()
    assert module.aerial_action.isChecked() and panel.is_on(background.NIB)
    module.aerial_action.trigger()
    assert not module.aerial_action.isChecked() and not panel.is_on(background.NIB)


def test_a_height_model_that_is_turned_on_lies_on_top_of_the_aerial_picture(window, monkeypatch):
    module, panel = window.maps, window.maps.background
    monkeypatch.setattr(panel, "_read", lambda source: (QgsVectorLayer("Point?crs=EPSG:25833", source.name, "memory"), ""))
    monkeypatch.setattr(type(panel.login), "known", property(lambda _: True))
    (terrain_action, terrain), (surface_action, surface) = module.relief_maps

    module.aerial_action.trigger()
    terrain_action.trigger()
    assert module.aerial_action.isChecked() and terrain_action.isChecked()
    assert panel.names == [terrain.name, "Norge i bilder"]
    surface_action.trigger()
    assert panel.names == [surface.name, terrain.name, "Norge i bilder"]

    # Flybildet som slås av og på igjen, legges øverst.
    module.aerial_action.trigger()
    module.aerial_action.trigger()
    assert panel.names == ["Norge i bilder", surface.name, terrain.name]
    terrain_action.trigger()
    assert not terrain_action.isChecked() and panel.names == ["Norge i bilder", surface.name]


def test_the_economic_map_is_always_in_the_list(window, server, monkeypatch):
    monkeypatch.setattr(background, "ECONOMIC_URL", f"{server}/wms")
    monkeypatch.setattr(background, "ECONOMIC_LAYER", "gronn")
    panel = window.maps.background
    assert not panel.is_on(background.ECONOMIC)
    panel.toggle_base(background.ECONOMIC)
    assert panel.names[0] == "Økonomisk kartverk"
    panel._list.setCurrentRow([source for source, _ in panel._sources()].index(background.ECONOMIC))
    assert not panel._remove.isEnabled()


def test_the_coordinate_system_is_not_encoded_in_the_source():
    # QGIS finner ikke kartet med «crs=EPSG%3A25833».
    for uri in (background.economic_uri("EPSG:25833"), background.relief_uri("dtm", "EPSG:25833")):
        assert uri.startswith("crs=EPSG:25833&")


@pytest.mark.parametrize(
    "system, zone", [("EPSG:25832", "25832"), ("EPSG:25833", "25833"), ("EPSG:25834", "25833"), ("EPSG:25835", "25835")]
)
def test_the_hillshade_comes_from_the_open_service_for_the_zone(system, zone):
    query = dict(parse_qsl(background.relief_uri("dom", system)))
    assert query["crs"] == system and query["layers"] == f"NHM_DOM_{zone}:skyggerelieff"
    assert query["url"] == f"https://wms.geonorge.no/skwms1/wms.hoyde-dom-nhm-{zone}"
