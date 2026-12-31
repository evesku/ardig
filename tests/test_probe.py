import time
import pytest
pytest.importorskip("qgis.gui")
from qgis.core import QgsApplication
from test_gui import color_at


def test_probe(window):
    vertex, white = (6600060, 100099), (255, 255, 255)
    canvas, start, log = window.canvas, time.monotonic(), []
    note = lambda name: lambda *_: log.append(f"{(time.monotonic() - start) * 1000:.0f} {name} tegner={canvas.isDrawing()} sent={len(window._redrawing._late)}")
    canvas.mapRefreshCanceled.connect(note("avbrutt"))
    canvas.renderStarting.connect(note("starter"))
    canvas.mapCanvasRefreshed.connect(note("ferdig"))
    curves = window.workspace.layers.curves
    curves.repaintRequested.connect(note("grenser endret"))
    note("begynner")()
    window.view.remarks.setChecked(False)
    window.view.remarks_changed()
    assert color_at(window, *vertex) == white
    note("første farge lest")()
    window.view.vertices.trigger()
    note("punkter skjult")()
    found = color_at(window, *vertex)
    note(f"andre farge {found}")()
    if found == white:
        QgsApplication.processEvents()
        grabbed = color_at(window, *vertex)
        log.append(f"ny tegning: {grabbed}")
        time.sleep(0.5)
        log.append(f"etter ventetid: {color_at(window, *vertex)}")
        canvas.clearCache()
        log.append(f"uten hurtiglager: {color_at(window, *vertex)}")
        pytest.fail("PROBE " + " | ".join(log))
