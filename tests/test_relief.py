"""Kartet i 3D. Hoppes over uten QGIS, og tegningen også uten OpenGL."""

from urllib.parse import parse_qsl, urlsplit

import pytest

pytest.importorskip("qgis.gui")
np = pytest.importorskip("numpy")

from map_server import hill_tiff  # noqa: E402
from qgis.core import QgsApplication, QgsPointXY, QgsRectangle  # noqa: E402
from qgis.PyQt.QtCore import QEvent, QPointF, QSize, Qt  # noqa: E402
from qgis.PyQt.QtGui import QMouseEvent, QSurfaceFormat  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402
from test_compare import until  # noqa: E402
from test_gui import click, move_point, message  # noqa: E402

from ardig.gui.visualisation import heights, relief_panel  # noqa: E402
from ardig.gui.visualisation.heights import Heights, read_heights, request_url  # noqa: E402
from ardig.gui.visualisation.scene import Camera, Scene, SceneError, distance_for, place_at, project, wanted_format  # noqa: E402

AREA = QgsRectangle(100000, 6600000, 100200, 6600200)
LEFT, RIGHT = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton


def test_asks_for_one_height_per_metre_but_not_too_many():
    def asked(side: int) -> dict[str, str]:
        area = QgsRectangle(100000, 6600000, 100000 + side, 6600000 + side)
        return dict(parse_qsl(urlsplit(request_url("dom", "EPSG:25833", area)).query))

    assert asked(500)["WIDTH"] == asked(500)["HEIGHT"] == "500"
    assert asked(5000)["WIDTH"] == "800"
    assert asked(500)["COVERAGE"] == "nhm_dom_topo_25833"


def test_reads_heights_and_fills_places_without_data(application):
    found = read_heights(hill_tiff(100, 50, 40), AREA)
    assert found.values.shape == (50, 100)
    assert found.values[0, 0] == 0  # uten data i filen
    assert found.height_of(QgsPointXY(100050, 6600100)) == 0
    assert found.height_of(QgsPointXY(100150, 6600100)) == pytest.approx(20)
    assert found.height_of(QgsPointXY(100300, 6600100)) == pytest.approx(found.values.max())
    assert read_heights(b"<ServiceExceptionReport/>", AREA) is None


@pytest.mark.parametrize("turn, tilt", [(0, 90), (0, 45), (70, 30), (200, 60)])
def test_a_place_in_the_image_is_found_again_on_the_ground(application, turn, tilt):
    ground = Heights(AREA, read_heights(hill_tiff(200, 200, 40), AREA).values)
    camera = Camera(AREA.center(), ground.height_of(AREA.center()), distance_for(200), turn, tilt, 1.5)
    size = QSize(400, 300)
    middle = project(camera, size, AREA.center(), camera.height)
    assert (middle.x(), middle.y()) == pytest.approx((200, 150), abs=0.01)
    for east, north in ((100060, 6600080), (100130, 6600120)):
        place = QgsPointXY(east, north)
        found = place_at(camera, size, ground, project(camera, size, place, ground.height_of(place)))
        assert found.distance(place) < 0.1
    assert place_at(Camera(AREA.center(), 0, 300, 0, 8), size, ground, QPointF(200, 1)) is None  # himmelen


def test_asks_for_desktop_opengl():
    """Ellers kan Qt velge OpenGL ES, som ikke har versjon 2.1. Det skjer på Wayland med NVIDIA."""
    assert wanted_format().renderableType() == QSurfaceFormat.RenderableType.OpenGL


def test_says_why_it_cannot_be_shown(window, monkeypatch):
    def broken():
        raise SceneError("3D krever OpenGL, som ikke er tilgjengelig her")

    monkeypatch.setattr(relief_panel, "Scene", broken)
    window.visualisation.relief_action.trigger()
    assert not window.visualisation.relief_action.isChecked() and not window.visualisation.relief.isVisible()
    assert "OpenGL" in message(window)


@pytest.fixture
def relief(window, server, monkeypatch):
    try:
        Scene().dispose()
    except SceneError as error:
        pytest.skip(str(error))
    monkeypatch.setattr(heights, "URL", server)
    window.visualisation.relief_action.trigger()
    ready(window.visualisation.relief)
    return window.visualisation.relief


def ready(panel) -> None:
    until(lambda: panel.view.heights and not panel._waiting and not panel._job and panel.view.heights.area == panel._area)


def picture(panel):
    return panel.view.grab().toImage()


def move(view, at: QPointF, button) -> None:
    keys = Qt.KeyboardModifier.NoModifier
    QgsApplication.sendEvent(view, QMouseEvent(QEvent.Type.MouseMove, at, at, Qt.MouseButton.NoButton, button, keys))


def test_shows_the_map_over_the_terrain(window, relief):
    assert relief.status.text() == relief_panel.HELP
    assert relief.isVisible() and relief._area.contains(window.canvas.extent())
    before, view = picture(relief), relief.view
    middle = before.pixelColor(before.width() // 2, before.height() // 2)
    assert middle != window.canvas.canvasColor()
    view.look(40, 30)
    assert picture(relief) != before


def test_can_show_the_surface_model_and_exaggerate(window, relief):
    lower, before = relief.view.heights.values.max(), picture(relief)
    relief.model.setCurrentIndex(relief.model.findData("dom"))
    relief._model_changed()
    until(lambda: relief.view.heights.values.max() > lower)
    after = picture(relief)
    assert after != before
    relief.stretch.setCurrentIndex(relief.stretch.findData(3.0))
    relief._stretch_changed()
    assert picture(relief) != after


def test_an_edit_and_a_choice_are_shown(window, relief):
    before = picture(relief)
    move_point(window, (6600060, 100099), (6600060, 100080))
    until(lambda: picture(relief) != before)
    ready(relief)
    before = picture(relief)
    click(window, 6600050, 100030)
    assert picture(relief) != before


def test_a_click_chooses_the_surface(window, relief):
    place = QgsPointXY(100030, 6600050)
    at = relief.view.position_of(place)
    QTest.mouseClick(relief.view, LEFT, pos=at.toPoint())
    assert window.workspace.chosen == [window.workspace.layers.surface_at(place)]
    move(relief.view, at, Qt.MouseButton.NoButton)
    assert window.workspace.pointer.distance(place) < 1 and relief.view._marker


def test_dragging_moves_the_map_and_the_right_button_turns(window, relief):
    before, view = window.canvas.extent().center(), relief.view
    for button in (LEFT, RIGHT):
        QTest.mousePress(view, button, pos=QPointF(100, 100).toPoint())
        move(view, QPointF(140, 100), button)
        QTest.mouseRelease(view, button, pos=QPointF(140, 100).toPoint())
        after = window.canvas.extent().center()
        assert after.x() < before.x() and after.y() == pytest.approx(before.y())
    assert view.turn == pytest.approx(16)
    view.compass.click()
    assert view.turn == 0


def test_older_images_and_3d_can_be_shown_together(window, relief, application, monkeypatch):
    compare, width = window.visualisation.compare, window.canvas.width()
    monkeypatch.setattr(compare, "turn", lambda on: compare.setVisible(on) or on)
    window.visualisation.compare_action.trigger()
    application.processEvents()
    assert compare.isVisible() and relief.isVisible()
    above, below = window.visualisation.maps.box("compare"), window.visualisation.maps.box("relief")
    assert above.geometry().bottom() < below.geometry().top()
    assert abs(compare.height() - relief.height()) < 20 and abs(window.canvas.width() - width) < 3
    move(relief.view, relief.view.position_of(window.canvas.extent().center()), Qt.MouseButton.NoButton)
    assert compare.view._pointer.distance(window.canvas.extent().center()) < 3  # en piksel dekker nesten 2 m
    window.visualisation.relief_action.trigger()
    application.processEvents()
    assert compare.isVisible() and not relief.isVisible() and abs(window.canvas.width() - width) < 3
    window.visualisation.compare_action.trigger()
    application.processEvents()
    assert not window.visualisation.maps.column.isVisible() and window.canvas.width() > 1.9 * width


def test_closing_the_file_closes_3d(window, relief):
    assert window.close_file()
    assert not relief.isVisible() and relief.view._scene is None
    window.visualisation.relief_action.trigger()
    assert not relief.isVisible() and "Åpne en fil" in message(window)


class Unbound:
    """Som en QOpenGLBuffer i PyQt 6.12: uten binding er lengden ugyldig, og den kan ikke prøves som sann."""

    def __init__(self, buffer):
        self._buffer = buffer

    def __len__(self):
        raise SystemError("lengden er -1")

    def __getattr__(self, name):
        return getattr(self._buffer, name)


def test_can_be_turned_off_and_on_after_the_terrain_is_drawn(window, relief):
    scene = relief.view._scene
    assert not picture(relief).isNull()
    scene._points, scene._corners = Unbound(scene._points), Unbound(scene._corners)
    window.visualisation.relief_action.trigger()
    assert not relief.isVisible() and relief.view._scene is None and scene._points is None
    window.visualisation.relief_action.trigger()
    ready(relief)
    assert relief.status.text() == relief_panel.HELP


def test_signatures_and_texts_are_only_shown_in_the_map(window, relief):
    layers = window.workspace.layers
    window.view.signs.setChecked(True)
    window.view._signs_changed()
    assert layers.signs.layer in window.canvas.layers()
    assert layers.signs.layer not in relief._layers and layers.texts.layer not in relief._layers
    assert layers.curves in relief._layers and layers.surfaces in relief._layers


def test_no_contact_is_told_and_tried_again(window, relief, server, monkeypatch):
    monkeypatch.setattr(heights, "URL", f"{server}/finnes-ikke?x=")
    relief._service.forget()
    relief.model.setCurrentIndex(1)
    relief._model_changed()
    until(lambda: "kunne ikke hentes" in relief.status.text())
    monkeypatch.setattr(heights, "URL", server)
    window.canvas.zoomByFactor(0.9)
    ready(relief)
