"""Forslag til videre grenseføring mens det tegnes, med et syntetisk flybilde."""

import time

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("qgis.gui")

from conftest import FILE  # noqa: E402


def wait(application, done, seconds=10):
    end = time.monotonic() + seconds
    while not done() and time.monotonic() < end:
        application.processEvents()
        time.sleep(0.01)
    return done()


@pytest.fixture
def drawing(window, application, tmp_path):
    """«Ny flate» med forslag på, over et bilde med en kant langs øst 100150, rett nord-sør."""
    from osgeo import gdal, osr
    from qgis.core import QgsPointXY, QgsRectangle

    res, columns, rows = 0.4, 1500, 1000
    image = gdal.GetDriverByName("GTiff").Create(str(tmp_path / "bilde.tif"), columns, rows, 3, gdal.GDT_Byte)
    image.SetGeoTransform((99800, res, 0, 6600250, 0, -res))
    reference = osr.SpatialReference()
    reference.ImportFromEPSG(25833)
    image.SetProjection(reference.ExportToWkt())
    west = 99800 + (np.arange(columns) + 0.5) * res < 100150
    for band, (dark, light) in enumerate(zip((40, 60, 30), (190, 180, 120))):
        image.GetRasterBand(band + 1).WriteArray(np.tile(np.where(west, dark, light).astype(np.uint8), (rows, 1)))
    image = None
    window.visualisation.background.add_file(tmp_path / "bilde.tif")
    window.canvas.setExtent(QgsRectangle(100050, 6599990, 100250, 6600110))
    editing = window.editing
    assert editing.suggest.isChecked()  # På fra start.
    editing.island.trigger()
    tool = window.canvas.mapTool()
    for north in (6600005, 6600015):
        tool.add(QgsPointXY(100150, north))
    tool.propose()
    assert wait(application, lambda: tool._suggestion.points)
    return tool


def test_a_suggestion_is_accepted_and_removed_as_one(drawing, application):
    tool = drawing
    suggested = list(tool._suggestion.points)
    assert all(abs(point.x() - 100150) < 1 for point in suggested)
    assert suggested[-1].y() == pytest.approx(6600040, abs=0.1)  # der grensen til en annen flate går
    tool._suggestion.take()
    assert tool._points[2:] == suggested
    tool.remove_last()
    assert len(tool._points) == 2


def test_escape_and_switching_off_remove_the_suggestion(window, drawing, application):
    window.editing.suggest.trigger()
    assert not drawing._suggestion.points
    window.editing.suggest.trigger()
    drawing.cancel()
    assert wait(application, lambda: not drawing._suggestion._running)
    assert not drawing._suggestion.points


def test_closing_the_file_while_the_picture_is_on_its_way(window, drawing, application):
    drawing.propose()
    assert window.close_file()
    application.processEvents()


def test_tab_accepts_the_suggestion(window, drawing, application):
    from qgis.PyQt.QtCore import Qt
    from qgis.PyQt.QtTest import QTest

    suggested = list(drawing._suggestion.points)
    window.activateWindow()
    window.canvas.setFocus()
    application.processEvents()
    QTest.keyClick(window.canvas, Qt.Key.Key_Tab)
    assert drawing._points[2:] == suggested
    assert window.canvas.hasFocus()


def test_the_choice_is_under_the_arrow_on_new_boundary(window):
    from qgis.PyQt.QtWidgets import QToolButton

    window.module_tools.toggle("Redigering") if "Redigering" not in window.module_tools.opened else None
    buttons = {button.defaultAction(): button for button in window.module_tools.rows["Redigering"].buttons}
    editing = window.editing
    assert editing.suggest not in buttons
    assert buttons[editing.boundary].menu().actions() == [editing.suggest]
    assert buttons[editing.boundary].popupMode() == QToolButton.ToolButtonPopupMode.MenuButtonPopup
