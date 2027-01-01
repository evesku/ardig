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
    window.maps.background.add_file(tmp_path / "bilde.tif")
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


def test_the_next_suggestion_uses_the_picture_that_is_already_there(drawing, application):
    from qgis.core import QgsPointXY

    tool = drawing
    assert wait(application, lambda: not tool._suggestion._running)
    tool._points = [QgsPointXY(100150, 6600005), QgsPointXY(100150, 6600020)]
    tool.propose()
    assert tool._suggestion.points  # Med en gang, uten å vente på et nytt bilde.
    assert not tool._suggestion._running


def test_a_refused_suggestion_is_not_repeated_at_once(drawing, application):
    from qgis.core import QgsPointXY

    tool = drawing
    assert wait(application, lambda: not tool._suggestion._running)
    assert tool._suggestion.points
    tool.add(QgsPointXY(100150, 6600018))  # Brukeren klikker i stedet for å godta.
    tool.propose()
    assert not tool._suggestion.points
    tool.add(QgsPointXY(100150, 6600021))  # Og følger kanten likevel, så det kommer igjen.
    tool.propose()
    assert tool._suggestion.points


def test_removing_a_point_brings_the_suggestion_back(drawing, application):
    from qgis.core import QgsPointXY

    tool = drawing
    assert wait(application, lambda: not tool._suggestion._running)
    tool.add(QgsPointXY(100150, 6600018))
    tool.propose()
    assert not tool._suggestion.points
    tool.remove_last()
    assert tool._suggestion.points


def test_the_picture_around_the_end_of_the_suggestion_is_fetched_beforehand(drawing, application, monkeypatch):
    from ardig.gui.editing import suggestion
    from qgis.core import QgsPointXY

    tool = drawing
    monkeypatch.setattr(tool._suggestion, "_boundary", None)  # Ingen grense å stoppe på.
    monkeypatch.setattr(suggestion, "SPARE", 5.0)
    tool._suggestion._pictures.clear()
    tool.propose()
    assert wait(application, lambda: tool._suggestion.points)
    assert tool._suggestion.points[-1].y() > 6600030
    assert wait(application, lambda: not tool._suggestion._running)
    tool._suggestion.take()
    assert tool._suggestion.points


def test_a_picture_with_holes_is_fetched_again(drawing, application):
    from qgis.core import QgsPointXY

    tool = drawing
    tool._points = [QgsPointXY(100150, 6600190), QgsPointXY(100150, 6600205)]  # 45 m fra kanten av bildet.
    tool.propose()
    assert wait(application, lambda: tool._suggestion.points)
    assert tool._suggestion.points[-1].y() < 6600250
    assert wait(application, lambda: not tool._suggestion._running)
    tool.propose()  # Bruker et bilde med hull som er hentet på forhånd, om det rekker.
    assert wait(application, lambda: tool._suggestion.points)
    tool.propose()
    assert all(picture.missing() is None for _, picture in tool._suggestion._pictures)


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


def test_the_key_that_accepts_can_be_changed(window, drawing, application):
    from qgis.PyQt.QtCore import Qt
    from qgis.PyQt.QtTest import QTest

    shortcuts, suggested = window.settings.shortcuts, list(drawing._suggestion.points)
    shortcuts.save(shortcuts.current() | {"godta_forslag": "Shift+E"})
    window.activateWindow()
    window.canvas.setFocus()
    application.processEvents()
    QTest.keyClick(window.canvas, Qt.Key.Key_E, Qt.KeyboardModifier.ShiftModifier)
    assert drawing._points[2:] == suggested
    drawing.cancel()
    assert not window.editing.take.isEnabled()


def test_the_key_works_only_in_the_map_while_a_suggestion_is_shown(window, drawing):
    take = window.editing.take
    assert take.isEnabled() and take not in window.actions() and take in window.canvas.actions()
    window.editing.suggest.trigger()
    assert not take.isEnabled()
    window.editing.suggest.trigger()
    assert take.isEnabled()  # Bildet er der alt, så forslaget kommer med en gang.
    assert window.close_file()
    assert not take.isEnabled()


def test_the_switch_has_its_own_button_with_the_model_under_the_arrow(window):
    from qgis.PyQt.QtWidgets import QToolButton

    window.module_tools.toggle("Redigering") if "Redigering" not in window.module_tools.opened else None
    buttons = {button.defaultAction(): button for button in window.module_tools.rows["Redigering"].buttons}
    editing = window.editing
    switch = buttons[editing.suggest]
    assert switch.menu().actions() == [editing.unclear, editing.use_model]
    assert switch.popupMode() == QToolButton.ToolButtonPopupMode.MenuButtonPopup
    assert not switch.isHidden() and switch.isChecked()
    switch.click()
    assert not editing.suggest.isChecked()
    switch.click()
    assert editing.suggest.isChecked()
    assert buttons[editing.boundary].menu() is None


def test_the_outcome_is_logged_and_can_be_replayed(drawing, application, tmp_path):
    from ardig import suggestion_log
    from ardig.gui import replay

    tool = drawing
    tool._suggestion.take()
    assert wait(application, lambda: not tool._suggestion._running)
    tool.finish()
    assert not tool.drawing

    (record,) = suggestion_log.read([tmp_path / "forslag" / suggestion_log.FILE])
    first = record["forsok"][0]
    assert first["godtatt"] and first["vist"]
    assert record["linje"][-1] == pytest.approx(first["vist"][-1], abs=0.1)

    photos = replay.Photos()
    (_, accepted), measured = replay.replay([record], [{}, {"WEAKEST": 10000.0}], photos.picture)
    same, shut = accepted
    assert measured == [0, 1]
    assert same[0] > 10 and same[1] < 1
    assert shut == [0.0, 0.0, 0]
    assert replay.edges.WEAKEST != 10000.0


def test_a_line_that_is_cancelled_is_not_logged(drawing, application, tmp_path):
    drawing.cancel()
    assert not (tmp_path / "forslag").exists()


def test_a_click_before_the_picture_has_arrived_is_logged(drawing, application, tmp_path):
    from qgis.core import QgsPointXY

    from ardig import suggestion_log

    tool = drawing
    tool.cancel()
    tool._suggestion._pictures.clear()
    for north in (6600005, 6600015, 6600025):  # Uten å vente på bildet imellom.
        tool.add(QgsPointXY(100150, north))
        tool.propose()
    tool._suggestion.save(tool.path())

    (record,) = suggestion_log.read([tmp_path / "forslag" / suggestion_log.FILE])
    assert [attempt["hale"][-1][1] for attempt in record["forsok"]] == [6600015, 6600025]


@pytest.fixture
def exit_road(window, application, tmp_path):
    """«Ny flate» langs nordkanten av en vei mot øst, med avkjøring mot nord fra øst 100150."""
    from osgeo import gdal, osr
    from qgis.core import QgsPointXY, QgsRectangle

    res, columns, rows = 0.4, 1500, 1000
    left, top, radius = 99800, 6600250, 6.0
    x, y = np.meshgrid(left + (np.arange(columns) + 0.5) * res - 100150, top - (np.arange(rows) + 0.5) * res - 6600000)
    road = (y >= -6) & (y <= 0) | (x >= 0) & (x <= 6) & (y >= 0)
    road |= (x >= -radius) & (x <= 0) & (y >= 0) & (y <= radius) & (np.hypot(x + radius, y - radius) >= radius)
    noise = np.random.default_rng(1).normal(0, 6, road.shape)
    image = gdal.GetDriverByName("GTiff").Create(str(tmp_path / "vei.tif"), columns, rows, 3, gdal.GDT_Byte)
    image.SetGeoTransform((left, res, 0, top, 0, -res))
    reference = osr.SpatialReference()
    reference.ImportFromEPSG(25833)
    image.SetProjection(reference.ExportToWkt())
    for band, (ground, asphalt) in enumerate(((90, 130), (130, 130), (70, 132))):
        image.GetRasterBand(band + 1).WriteArray(np.clip(np.where(road, asphalt, ground) + noise, 0, 255).astype(np.uint8))
    image = None
    window.maps.background.add_file(tmp_path / "vei.tif")
    window.canvas.setExtent(QgsRectangle(100050, 6599950, 100250, 6600070))
    window.editing.island.trigger()  # «Ny grense» finnes bare der flatene ikke er dannet.
    tool = window.canvas.mapTool()
    tool._suggestion._boundary = None  # Bare bildet avgjør hvor forslagene går.
    for east in (100080, 100110):
        tool.add(QgsPointXY(east, 6600000))
    tool.propose()
    assert wait(application, lambda: tool._suggestion.points)
    return tool


@pytest.mark.parametrize("shift", [False, True])
def test_an_exit_gives_two_suggestions_with_a_key_each(window, exit_road, application, tmp_path, shift):
    from qgis.PyQt.QtCore import Qt
    from qgis.PyQt.QtTest import QTest

    from ardig import suggestion_log

    tool = exit_road
    straight, turn = list(tool._suggestion.points), list(tool._suggestion.other)
    assert straight[-1].x() > 100160 and turn[-1].y() > 6600015
    assert [tag.text for tag in tool._suggestion._tags] == ["Tab", "Shift+Tab"]
    assert window.editing.take_other.isEnabled()
    window.activateWindow()
    window.canvas.setFocus()
    application.processEvents()
    if shift:
        QTest.keyClick(window.canvas, Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
    else:
        QTest.keyClick(window.canvas, Qt.Key.Key_Tab)
    assert tool._points[2:] == (turn if shift else straight)
    tool._suggestion.save(tool.path())
    (record,) = suggestion_log.read([tmp_path / "forslag" / suggestion_log.FILE])
    first = record["forsok"][0]
    assert first.get("blaa", False) == shift
    assert suggestion_log.taken(first, record["linje"])
    assert suggestion_log.neither(first, record["linje"]) is False


def test_the_replay_sends_the_token_to_norge_i_bilder(monkeypatch):
    from urllib.parse import quote

    from ardig.gui import replay

    opened = []

    class Layer:
        def __init__(self, source, name, provider):
            opened.append(source)

        def isValid(self):
            return True

    class Login:
        known = True

        def valid_token(self):
            return "abc"

    monkeypatch.setattr(replay, "QgsRasterLayer", Layer)
    monkeypatch.setattr(replay.nib, "NibLogin", Login)
    source = "url=" + quote(f"{replay.nib.TILE_HOST}/wmts", safe="")  # Slik QGIS skriver den i loggen.
    replay.Photos().layer(source, "wms")
    assert opened == [f"{source}&http-header:{replay.nib.HEADER}=Bearer%20abc"]


@pytest.mark.parametrize("east, value", [(100150, "0"), (100240, "3")])
def test_a_drawn_boundary_is_marked_by_how_clear_the_edge_is(drawing, window, east, value):
    from qgis.core import QgsPointXY

    window.editing.registration.unsure.setChecked(True)
    tool = window.editing.boundary_tool
    tool.start()  # Filen har flater, så knappen «Ny grense» er ikke på.
    assert tool.mark_unsure
    before = window.editing.session.document
    for north in (6600130, 6600170):  # Nord for flatene.
        tool.add(QgsPointXY(east, north))
    tool.finish()
    after = window.editing.session.document
    new = [c for s, c in after.by_serial.items() if s not in before.by_serial]
    assert [c.values("SYNBARHET") for c in new] == [[value]]
    window.editing.undo()  # Merkingen er en del av det samme steget.
    assert window.editing.session.document is before


def test_the_measure_counts_what_would_be_marked(drawing, window):
    from ardig.gui import edge_picture, measure_unclear

    layer = edge_picture.background(window.canvas)
    system = window.canvas.mapSettings().destinationCrs()
    line = [(100150.0, 6600130.0), (100150.0, 6600170.0)]
    flat = [(100240.0, 6600130.0), (100240.0, 6600170.0)]
    result = measure_unclear.measure(
        {"0": [line], "3": [flat]}, lambda place: edge_picture.along(system, layer, place, 11), limits=(3.0,)
    )
    assert result["0"] == (1, 40.0, [0.0])
    assert result["3"] == (1, 40.0, [40.0])
