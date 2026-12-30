"""Flybilder ved siden av kartet. Hoppes over uten QGIS."""

import json
import urllib.request
from datetime import date

import pytest

pytest.importorskip("qgis.gui")

from conftest import FILE  # noqa: E402
from map_server import PASSWORD, PROJECTS, USER  # noqa: E402
from qgis.core import QgsApplication, QgsPointXY  # noqa: E402
from qgis.PyQt.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from qgis.PyQt.QtGui import QMouseEvent  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402
from test_gui import move_point, fill_in, message  # noqa: E402

from ardig.extensions import load_registry  # noqa: E402
from ardig.gui.visualisation import projects  # noqa: E402
from ardig.gui.visualisation.nib import NibError  # noqa: E402
from ardig.gui.visualisation.projects import Project, pick, read_error, read_projects  # noqa: E402

NEWEST, OLD, OLDEST = "Testbygda 2024", "Testbygda & omegn 2017", "Testbygda 1956"


def until(condition, message="ventet for lenge") -> None:
    for _ in range(100):
        if condition():
            return
        QTest.qWait(50)
    pytest.fail(message)


def color(panel) -> tuple[int, int, int]:
    """Fargen i et hjørne av bildet, der det ikke går noen grense."""
    return panel.view.grab().toImage().pixelColor(3, 3).getRgb()[:3]


def shows(panel, name: str) -> None:
    until(lambda: panel.shown and panel.shown.name == name and color(panel) == PROJECTS[name][0], f"viser ikke {name}")


@pytest.fixture
def panel(window, aerial, server, monkeypatch):
    monkeypatch.setattr(projects, "PROJECTS_URL", f"{server}/projects")
    monkeypatch.setattr(projects, "WMS_URL", f"{server}/wms/prosjekter")
    fill_in(monkeypatch, (USER, PASSWORD), remember=False)
    window.visualisation.compare_action.trigger()
    return window.visualisation.compare


def test_shows_the_image_before_the_newest_and_steps_through_the_years(window, panel):
    shows(panel, OLD)
    names = [panel.choice.itemData(row).name for row in range(panel.choice.count())]
    assert names == [NEWEST, OLD, OLDEST]
    assert panel.choice.currentText() == "02.06.2017  Testbygda & omegn 2017 (10 cm)"
    window.visualisation.older.trigger()
    shows(panel, OLDEST)
    window.visualisation.older.trigger()
    assert message(window) == "Dette er det eldste bildet her"
    window.visualisation.newer.trigger()
    window.visualisation.newer.trigger()
    shows(panel, NEWEST)


def test_the_image_is_to_the_left_of_the_map(window, panel):
    shows(panel, OLD)
    left, right = (part.mapTo(window, QPoint(0, 0)).x() for part in (panel, window.canvas))
    assert left + panel.width() <= right
    assert abs(panel.width() - window.canvas.width()) < 10
    assert not panel.isAncestorOf(window.focusWidget())


def test_follows_the_map_and_keeps_the_scale(window, panel):
    shows(panel, OLD)
    window.canvas.zoomScale(1500)
    window.canvas.setCenter(QgsPointXY(100080, 6600040))
    view, extent = window.canvas.extent(), panel.view.extent
    assert extent.center().distance(view.center()) < 0.01
    assert extent.width() / panel.view.width() == pytest.approx(view.width() / window.canvas.width())
    until(lambda: panel.view._image and panel.view._image[1] == panel.view.extent)


def test_the_boundaries_follow_an_edit(window, panel):
    shows(panel, OLD)
    until(lambda: panel.view._lines and not panel.view._job)
    before = panel.view._lines[1]
    move_point(window, (6600060, 100099), (6600060, 100080))
    until(lambda: panel.view._lines[1] != before)


def test_dragging_the_image_moves_the_map(window, panel):
    shows(panel, OLD)
    before, per_pixel = window.canvas.extent().center(), panel.view.extent.width() / panel.view.width()
    QTest.mousePress(panel.view, Qt.MouseButton.LeftButton, pos=QPoint(100, 100))
    at, keys = QPointF(140, 90), Qt.KeyboardModifier.NoModifier
    left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    QgsApplication.sendEvent(panel.view, QMouseEvent(QEvent.Type.MouseMove, at, at, none, left, keys))
    QTest.mouseRelease(panel.view, Qt.MouseButton.LeftButton, pos=QPoint(140, 90))
    after = window.canvas.extent().center()
    assert before.x() - after.x() == pytest.approx(40 * per_pixel, abs=0.1)
    assert before.y() - after.y() == pytest.approx(10 * per_pixel, abs=0.1)


def test_the_nearest_year_is_shown_where_the_chosen_image_ends(window, panel):
    shows(panel, OLD)
    window.visualisation.older.trigger()
    shows(panel, OLDEST)
    center = window.canvas.extent().center()
    window.canvas.setCenter(QgsPointXY(150000, center.y()))
    shows(panel, OLD)
    window.canvas.setCenter(center)
    shows(panel, OLDEST)
    window.canvas.setCenter(QgsPointXY(300000, center.y()))
    until(lambda: panel.status.text() == "Ingen flybilder dekker dette stedet")
    assert panel.shown is None and not panel.use_date.isEnabled()


def test_the_photo_date_is_set_on_what_changes(window, panel):
    shows(panel, OLD)
    assert window.editing.registration.date is None
    panel.use_date.click()
    supported = window.workspace.session.specification is not None and bool(window.workspace.session.specification.photo_dates)
    assert window.editing.registration.date == (date(2017, 6, 2) if supported else None)
    assert ("02.06.2017" in message(window)) == supported


def test_a_rejected_token_is_renewed(window, panel, server):
    shows(panel, OLD)
    urllib.request.urlopen(f"{server}/gamle-token").close()
    window.visualisation.newer.trigger()
    shows(panel, NEWEST)


def test_says_when_a_new_token_is_rejected_too(window, panel, monkeypatch):
    shows(panel, OLD)
    monkeypatch.setattr(panel._login, "renew", lambda: None)
    panel._login._token = "feil"
    window.visualisation.newer.trigger()
    until(lambda: "godtok ikke tokenet" in panel.status.text())


def test_reports_the_answer_from_the_service_and_tries_again(window, panel, monkeypatch):
    shows(panel, OLD)
    unknown = Project("Borte", date(2017, 6, 2))
    panel._show_list([unknown])
    until(lambda: "Klikk" in panel.status.text())
    assert panel.status.text() == "Bildet kunne ikke hentes. Ukjent lag. Klikk i bildet for å prøve igjen"
    QTest.mouseClick(panel.view, Qt.MouseButton.LeftButton)
    shows(panel, OLD)


def test_cancelled_login_keeps_the_panel_closed(window, aerial, monkeypatch):
    fill_in(monkeypatch)
    window.visualisation.compare_action.trigger()
    assert not window.visualisation.compare_action.isChecked() and not window.visualisation.compare.isVisible()
    window.visualisation.older.trigger()
    assert message(window) == "Slå på «Sammenlign» for å bla i flybildene"


def test_opening_another_file_starts_over(window, panel):
    shows(panel, OLD)
    window.visualisation.older.trigger()
    shows(panel, OLDEST)
    assert window.open(FILE)
    assert panel.shown is None
    shows(panel, OLD)


def test_suggests_the_dates_that_cover_the_middle_of_the_map(window, server, monkeypatch):
    monkeypatch.setattr(projects, "PROJECTS_URL", f"{server}/projects")
    registration = window.editing.registration
    registration.reset(load_registry()[0].load_specification("fkb-ar5"))
    box = registration.suggestions
    window.editing.registration_fold.header.click()
    until(box.isEnabled, "fikk ingen forslag")
    assert [box.itemText(row) for row in range(box.count())] == [
        "I bakgrunnskartet",
        "15.05.2024  Testbygda 2024",
        "02.06.2017  Testbygda & omegn 2017",
        "Andre flybilder",
        "15.07.1956  Testbygda 1956",
    ]
    assert registration.date is None
    box.activated.emit(2)
    assert registration.date == date(2017, 6, 2) and box.currentIndex() == -1
    window.canvas.setCenter(QgsPointXY(300000, window.canvas.extent().center().y()))
    until(lambda: box.placeholderText() == "Ingen flybilder med dato her")
    assert not box.isEnabled() and registration.date == date(2017, 6, 2)


def test_reads_the_list_of_projects():
    def project(name, taken, kind=9):
        return {"projectName": name, "metadata": {"photoDate": taken, "orthophotoType": kind}}

    body = {"projects": [project("Uten", None), project("A", "2020-04-10T00:00:00"), project("IR", "2021-01-01", 7)]}
    assert read_projects(json.dumps(body).encode()) == [Project("A", date(2020, 4, 10)), Project("Uten", None)]
    body["projects"][1]["metadata"]["inCache"] = True
    assert read_projects(json.dumps(body).encode())[0] == Project("A", date(2020, 4, 10), None, True)
    for wrong in (b"<html>", b"[]", b'{"projects": null}'):
        with pytest.raises(NibError):
            read_projects(wrong)


def test_picks_the_wanted_image_or_the_nearest_in_time():
    new, same_day, old = (Project(n, date(y, 5, 1)) for n, y in (("n", 2024), ("s", 2024), ("o", 2010)))
    assert pick([], old) is None
    assert pick([new], None) == new
    assert pick([new, same_day, old], None) == old
    assert pick([new, old], Project("x", date(2012, 1, 1))) == old


def test_reads_errors_from_the_service():
    assert read_error(b'{"error": {"code": 498, "message": "Invalid token"}}') == (498, "Invalid token")
    assert read_error(b"<a><b>Ukjent\n lag</b></a>") == (None, "Ukjent lag")
    assert read_error(b"") == (None, "")
