"""Kartvinduet, styrt med mus og tastatur. Hoppes over uten QGIS."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("qgis.gui")

from map_server import WMS_COLOR, WMTS_COLOR  # noqa: E402
from qgis.core import QgsApplication, QgsPointXY, QgsSettings  # noqa: E402
from qgis.PyQt.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from qgis.PyQt.QtGui import QMouseEvent  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402
from qgis.PyQt.QtWidgets import QComboBox, QLabel, QMessageBox, QPushButton, QTreeWidget  # noqa: E402

from ardig.gui import background  # noqa: E402
from ardig.gui.window import Window  # noqa: E402
from ardig.sosi import Document  # noqa: E402

FILE = Path(__file__).parent / "data" / "to_flater.sos"
LEFT = Qt.MouseButton.LeftButton
SMALL = "0,40 daa er under minstearealet på 2 daa"


@pytest.fixture(scope="session")
def application(tmp_path_factory):
    # Testene skal ikke røre innstillingene til den som kjører dem.
    os.environ["QGIS_CUSTOM_CONFIG_PATH"] = str(tmp_path_factory.mktemp("qgis"))
    app = QgsApplication([], True)
    app.initQgis()
    yield app
    app.exitQgis()


@pytest.fixture
def window(application):
    QgsSettings().remove("ardig")
    window = Window()
    window.resize(1000, 700)
    window.show()
    assert window.open(FILE)
    application.processEvents()
    yield window
    window.dispose()
    window.deleteLater()
    application.processEvents()


@pytest.fixture(scope="session")
def server():
    script = Path(__file__).parent / "map_server.py"
    process = subprocess.Popen([sys.executable, str(script)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    yield f"http://127.0.0.1:{int(process.stdout.readline())}"
    process.terminate()
    process.wait()


def pixel(window, n, e) -> QPoint:
    point = window.canvas.getCoordinateTransform().transform(QgsPointXY(e, n))
    return QPoint(round(point.x()), round(point.y()))


def move_mouse(window, place, button=Qt.MouseButton.NoButton) -> None:
    # QTest.mouseMove sier ikke fra om at en knapp er nede.
    view, at = window.canvas.viewport(), QPointF(pixel(window, *place))
    none, keys = Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier
    event = QMouseEvent(QEvent.Type.MouseMove, at, QPointF(view.mapToGlobal(at.toPoint())), none, button, keys)
    QgsApplication.sendEvent(view, event)


def drag(window, start, *stops, release=True):
    view = window.canvas.viewport()
    move_mouse(window, start)
    QTest.mousePress(view, LEFT, pos=pixel(window, *start))
    for stop in stops:
        move_mouse(window, stop, LEFT)
        QgsApplication.processEvents()
    if release:
        QTest.mouseRelease(view, LEFT, pos=pixel(window, *stops[-1]))
        QgsApplication.processEvents()


def areas(window) -> dict[int, float]:
    features = window._layers.surfaces.getFeatures()
    return {f["serie"]: f.geometry().area() for f in features}


def message(window) -> str:
    return window.statusBar().currentMessage()


def test_shows_every_surface_and_curve(window):
    assert window._layers.curves.featureCount() == 4
    assert areas(window) == pytest.approx({5: 10025, 6: 9575, 7: 400})
    assert window._layers.hidden == 0
    assert message(window).startswith("3 flater, 0 feil")
    assert window._layers.surfaces.crs().authid() == "EPSG:25833"


def test_drag_moves_the_boundary_for_both_surfaces(window):
    before = areas(window)
    drag(window, (6600060, 100099), (6600060, 100095), (6600060, 100080))
    after = areas(window)
    assert after[5] - before[5] == pytest.approx(-19 * 35, abs=15)
    assert after[5] + after[6] == pytest.approx(before[5] + before[6])
    assert after[7] == before[7]
    assert "Berørte flater: 5, 6" in message(window)
    assert window.isWindowModified()

    window.undo()
    assert areas(window) == before
    assert window.session.document.to_bytes() == FILE.read_bytes()
    assert not window.isWindowModified()
    window.redo()
    assert areas(window) == after


def test_lines_follow_the_pointer_on_every_curve(window):
    drag(window, (6600100, 100100), (6600100, 100120), release=False)
    band = window._tool._band
    assert band.isVisible() and not band.boundingRect().isEmpty()
    assert band.size() == 3  # én strek for hver kurve som møtes i knutepunktet
    QTest.keyClick(window.canvas, Qt.Key.Key_Escape)
    assert band.size() == 0


def test_node_moves_on_all_curves(window):
    drag(window, (6600100, 100100), (6600100, 100120))
    ends = {window.session.document.by_serial[s].coordinates[i] for s, i in ((1, -1), (2, 0), (3, -1))}
    assert len(ends) == 1 and ends != {(10000, 10000)}


def test_illegal_place_is_shown_and_refused(window):
    drag(window, (6600060, 100099), (6600060, 100150), release=False)
    assert message(window).startswith("Ikke lov her. .FLATE")
    QTest.mouseRelease(window.canvas.viewport(), LEFT, pos=pixel(window, 6600060, 100150))
    assert message(window).startswith("Ikke flyttet. .FLATE")
    assert window.session.document.to_bytes() == FILE.read_bytes()
    assert not window.session.can_undo


def test_escape_and_plain_click_change_nothing(window):
    drag(window, (6600060, 100099), (6600060, 100090), release=False)
    assert "Berørte flater: 5, 6" in message(window)
    QTest.keyClick(window.canvas, Qt.Key.Key_Escape)
    assert message(window) == "Flyttingen er avbrutt"
    QTest.mouseRelease(window.canvas.viewport(), LEFT, pos=pixel(window, 6600060, 100090))
    assert not window.session.can_undo
    QTest.mouseClick(window.canvas.viewport(), LEFT, pos=pixel(window, 6600060.5, 100099.5))
    assert not window.session.can_undo


def test_dragging_beside_a_point_moves_the_map(window):
    before = window.canvas.extent().center()
    drag(window, (6600050, 100030), (6600050, 100040), (6600050, 100060))
    after = window.canvas.extent().center()
    assert after.x() - before.x() == pytest.approx(-30, abs=1)
    assert not window.session.can_undo


def test_points_can_be_grabbed_after_a_move_and_an_undo(window):
    drag(window, (6600060, 100099), (6600060, 100080))
    drag(window, (6600060, 100080), (6600060, 100070))
    assert len(window.session._undo) == 2
    window.undo()
    window.undo()
    drag(window, (6600060, 100099), (6600060, 100090))
    assert window.session.can_undo


def test_save_and_reopen(window, tmp_path, monkeypatch):
    drag(window, (6600060, 100099), (6600060, 100080))
    out = tmp_path / "ut.sos"
    assert window.save_to(out)
    assert not window.isWindowModified()
    assert Document.read(out).text == window.session.document.text
    after = areas(window)
    assert window.open(out)
    assert areas(window) == pytest.approx(after)
    assert window._layers.surfaces.featureCount() == 3

    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: shown.append(args[-1]))
    assert not window.save_to(out)
    assert not window.open(tmp_path / "finnes_ikke.sos")
    assert len(shown) == 2
    assert window.session.path == out


@pytest.mark.parametrize("answer, closes", [("Discard", True), ("Cancel", False)])
def test_closing_asks_about_unsaved_changes(window, monkeypatch, answer, closes):
    drag(window, (6600060, 100099), (6600060, 100080))
    choice = getattr(QMessageBox.StandardButton, answer)
    monkeypatch.setattr(QMessageBox, "question", lambda *args: choice)
    assert window.close() is closes


def labels(window) -> dict[int, str]:
    return {f["serie"]: f["areal"].replace("\N{NO-BREAK SPACE}", " ") for f in window._layers.surfaces.getFeatures()}


def test_areas_in_daa_follow_the_geometry(window):
    assert labels(window) == {5: "10,0 daa", 6: "9,6 daa", 7: "0,40 daa"}
    drag(window, (6600060, 100099), (6600060, 100080), release=False)
    assert message(window).startswith("Flate 5: fra 10,03 daa til 9,")
    assert "Flate 6: fra 9,58 daa til 10," in message(window)
    QTest.mouseRelease(window.canvas.viewport(), LEFT, pos=pixel(window, 6600060, 100080))
    after = areas(window)
    assert labels(window)[5] == f"{after[5] / 1000:.1f} daa".replace(".", ",")
    assert {s: float(window._layers.areas[i]) for i, s in ((5, 5), (6, 6), (7, 7))} == pytest.approx(after)
    window.undo()
    assert labels(window)[5] == "10,0 daa"


def shown(window) -> list[str]:
    """Teksten i panelet for flaten under pekeren, ovenfra og ned."""
    texts = [w for w in window._surface.findChildren(QLabel) if w.isVisible() and w.text()]
    texts.sort(key=lambda w: (w.y() // 10, w.x()))
    return [w.text().replace("\N{NO-BREAK SPACE}", " ") for w in texts]


def test_panel_shows_the_surface_under_the_pointer(window):
    move_mouse(window, (6600050, 100030))
    assert shown(window)[:3] == ["Fulldyrka jord", "Flate 5", "10,03 daa"]
    move_mouse(window, (6600050, 100150))
    assert shown(window)[:3] == ["Myr", "Flate 7", "0,40 daa"]  # øya, ikke skogen rundt
    assert shown(window)[-1].endswith(SMALL)
    move_mouse(window, (6600050, 100300))
    assert shown(window) == ["Pek på en flate i kartet for å se areal og egenskaper."]


def test_panel_compares_areas_while_dragging(window):
    drag(window, (6600060, 100099), (6600060, 100080), release=False)
    text = shown(window)
    assert text[0] == "Areal etter flytting"
    assert {"Fulldyrka jord", "Skog"} <= set(text)
    QTest.mouseRelease(window.canvas.viewport(), LEFT, pos=pixel(window, 6600060, 100080))
    assert "Areal etter flytting" not in shown(window)


def test_theme_is_remembered(window):
    light = window.canvas.canvasColor()
    window._theme_action.trigger()
    dark = window.canvas.canvasColor()
    assert dark != light
    again = Window()
    assert again.canvas.canvasColor() == dark
    again.dispose()


@pytest.fixture
def only_areas(tmp_path):
    """Testfilen uten brudd på regelen om lovlige kombinasjoner."""
    data = FILE.read_bytes()
    for code, rest in ((b"21", b"98 98 44"), (b"30", b"31 13 44"), (b"60", b"39 11 45")):
        a, b, c = rest.split()
        new = b"..ARTYPE %s\n..ARTRESLAG %s\n..ARSKOGBON %s\n..ARGRUNNF %s\n" % (code, a, b, c)
        data = data.replace(b"..ARTYPE %s\n" % code, new)
    path = tmp_path / "flater.sos"
    path.write_bytes(data)
    return path


def test_small_surfaces_are_marked_while_editing(window, only_areas):
    assert window.open(only_areas)
    assert "Merknader fra FKB-AR5: 1" in message(window)

    def marked():
        return [f["serie"] for f in window._layers.marked.getFeatures()]

    assert marked() == [7]
    # Øya blir større enn 2 daa når ett hjørne dras ut, og liten igjen etterpå.
    drag(window, (6600060, 100160), (6600095, 100195), release=False)
    assert "Flate 7: fra 0,40 daa til 1," in message(window)
    assert "er under minstearealet på 2 daa" in message(window)
    QTest.mouseRelease(window.canvas.viewport(), LEFT, pos=pixel(window, 6600095, 100195))
    drag(window, (6600060, 100140), (6600095, 100105))
    assert "minstearealet" not in message(window)
    assert marked() == []
    window.undo()
    assert marked() == [7]
    window._remarks.trigger()
    assert window._layers.marked not in window.canvas.layers()


def color_at(window, n, e) -> tuple[int, int, int]:
    window.canvas.refresh()
    window.canvas.waitWhileRendering()
    QgsApplication.processEvents()
    color = window.canvas.grab().toImage().pixelColor(pixel(window, n, e))
    return color.red(), color.green(), color.blue()


def test_area_labels_can_be_hidden(window):
    assert window._layers.surfaces.labelsEnabled()
    window._labels.trigger()
    assert not window._layers.surfaces.labelsEnabled()
    assert window.open(FILE)
    assert not window._layers.surfaces.labelsEnabled()


def test_kartverket_tiles_lie_under_the_surfaces(window, server, monkeypatch):
    monkeypatch.setattr(background, "KARTVERKET", f"{server}/WMTSCapabilities.xml")
    panel = window._background
    assert panel.layers == [] and window._layers.surfaces.opacity() == 1
    panel._list.item(0).setCheckState(Qt.CheckState.Checked)
    assert message(window) == "Viser Kartverket, gråtone"
    assert window.canvas.layers()[-1].crs().authid() == "EPSG:25833"
    assert window._layers.surfaces.opacity() == pytest.approx(0.4)
    assert color_at(window, 6600130, 100100) == WMTS_COLOR
    panel._opacity.setValue(0)
    assert color_at(window, 6600080, 100030) == WMTS_COLOR

    # Kartet er på igjen neste gang en fil åpnes.
    assert window.open(FILE)
    assert len(panel.layers) == 1
    panel._list.item(0).setCheckState(Qt.CheckState.Unchecked)
    assert window._layers.surfaces.opacity() == 1
    assert len(window.canvas.layers()) == 3


def test_wms_is_added_from_the_dialog_in_qgis(window, server):
    settings = QgsSettings()
    for key in ("qgis/connections-wms/Test/url", "connections/ows/items/wms/connections/items/Test/url"):
        settings.setValue(key, f"{server}/wms?")  # QGIS 3.34, og nyere
    panel = window._background
    panel.choose()
    dialog = panel.dialog
    dialog.findChild(QComboBox, "cmbConnections").setCurrentText("Test")
    dialog.findChild(QPushButton, "btnConnect").click()
    tree = dialog.findChild(QTreeWidget, "lstLayers")
    root = tree.topLevelItem(0)
    tree.setCurrentItem(root.child(0) if root.childCount() else root)
    dialog.addButtonClicked()
    assert [layer.name() for layer in panel.layers] == ["Grønt kart"]
    assert color_at(window, 6600130, 100100) == WMS_COLOR
    dialog.close()

    again = background.BackgroundPanel(window.canvas)
    assert [source.name for source, on in again._sources() if on] == ["Grønt kart"]
    panel._list.setCurrentRow(0)
    assert not panel._remove.isEnabled()
    panel._list.setCurrentRow(2)
    panel._remove.click()
    assert panel.layers == [] and "Grønt" not in settings.value(background.SOURCES)


def test_a_service_that_fails_is_reported(window, server):
    window._background.add("Borte", f"crs=EPSG:25833&format=image/png&layers=x&styles=&url={server}/borte")
    assert message(window).startswith("Borte kunne ikke hentes. ")
    assert window._background.layers == []
    drag(window, (6600060, 100099), (6600060, 100080))
    assert window.session.can_undo


def test_images_that_fail_are_reported(window, server):
    window._background.add("Tom", f"crs=EPSG:25833&format=image/png&layers=gronn&styles=feil&url={server}/wms")
    window.canvas.refresh()
    window.canvas.waitWhileRendering()
    QTest.qWait(300)
    assert message(window) == "Bakgrunnskartet mangler bilder her. Sjekk nettet og tilgangen til tjenesten"


def test_background_needs_a_known_coordinate_system(window, tmp_path):
    path = tmp_path / "lokalt.sos"
    path.write_bytes(FILE.read_bytes().replace(b"KOORDSYS 23", b"KOORDSYS 99"))
    assert window.open(path)
    assert "Bakgrunnskart krever" in message(window)
    assert not window._background._add.isEnabled()


def test_starts_from_an_unpacked_folder(tmp_path):
    # Som på Windows, der QGIS bytter ut PYTHONPATH og mappen er en annen.
    script = Path(__file__).parent.parent / "src" / "start_ardig.py"
    code = (
        "import runpy, sys; from qgis.PyQt.QtCore import QTimer; import qgis.core as core;"
        "run = core.QgsApplication.exec;"
        "core.QgsApplication.exec = lambda *a: (QTimer.singleShot(200, core.QgsApplication.quit), run())[1];"
        f"sys.argv = ['x', {str(FILE)!r}]; runpy.run_path({str(script)!r}, run_name='__main__')"
    )
    paths = os.pathsep.join(p for p in sys.path if p and Path(p) != script.parent)
    env = {**os.environ, "PYTHONPATH": paths, "QGIS_CUSTOM_CONFIG_PATH": str(tmp_path)}
    result = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
