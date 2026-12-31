"""Loggen fra hver gang ARDig har vært i bruk, og sporene etter et krasj."""

import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("qgis.gui")

from qgis.core import Qgis, QgsApplication  # noqa: E402
from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402

from ardig.gui import journal, native  # noqa: E402
from ardig.gui.trail import Trail  # noqa: E402

ROOT = Path(__file__).parent.parent
FILE = Path(__file__).parent / "data" / "to_flater.sos"


@pytest.fixture
def log(tmp_path):
    yield journal.start(tmp_path / "logg")
    journal.finish()


def run(folder: Path, action: str) -> tuple[int, str]:
    """Start ARDig i et eget program, og gjør ``action`` når filen er åpen. Svaret er koden og loggen."""
    script = folder / "start.py"
    script.write_text(
        f"""
import ctypes, faulthandler, os, signal, sys, time
from pathlib import Path
sys.path.insert(0, {str(ROOT / "src")!r})
from qgis.PyQt.QtCore import QTimer, qFatal
from ardig.gui import journal, window
from ardig.gui.files import backup, progress
from ardig.gui.settings.module import Settings
folder = Path({str(folder)!r})
journal.folder = lambda: folder / "logg"
backup.backup_folder = lambda: folder / "kopier"
progress.progress_folder = lambda: folder / "fremdrift"
Settings.ask_about_crash = lambda self, log: print("krasjet sist", log.name, flush=True)
original = window.Window.open

def open_and_act(self, path):
    original(self, path)
    def act():
        {action}
    QTimer.singleShot(100, act)

window.Window.open = open_and_act
from ardig.gui.__main__ import main
raise SystemExit(main([{str(FILE)!r}]))
""",
        encoding="utf-8",
    )
    environment = os.environ | {"QGIS_CUSTOM_CONFIG_PATH": str(folder / "qgis"), "PYTHONIOENCODING": "utf-8"}
    before = set((folder / "logg").glob("*.log"))
    done = subprocess.run([sys.executable, str(script)], env=environment, capture_output=True, timeout=120)
    (file,) = set((folder / "logg").glob("*.log")) - before
    return done.returncode, file.read_text("utf-8", "replace") + done.stdout.decode("utf-8", "replace")


@pytest.mark.krasj
@pytest.mark.parametrize("action", ["faulthandler._sigsegv()", 'qFatal("stans fra Qt")'])
def test_a_crash_leaves_the_place_in_the_code(tmp_path, action):
    code, text = run(tmp_path, action)
    assert code != 0
    assert "Åpner to_flater.sos" in text, text
    # Stanser Qt programmet på Windows, får Python ikke skrevet hvor i koden det sto.
    assert "in act" in text or ("qFatal" in action and sys.platform == "win32"), text
    assert any(sign in text for sign in journal.CRASHES), text
    assert ("stans fra Qt" in text) == ("qFatal" in action)
    assert journal.END not in text
    # Neste gang står det hvordan det gikk, og brukeren blir spurt én gang.
    (crashed,) = (tmp_path / "logg").glob("*.log")
    code, text = run(tmp_path, "self.close()")
    assert code == 0 and f"krasjet sist {crashed.name}" in text
    assert "krasjet" in crashed.read_text("utf-8", "replace").splitlines()[-1]
    assert "Vinduet lukkes" in text and f"{journal.END}avsluttet riktig" in text
    assert "krasjet sist" not in run(tmp_path, "self.close()")[1]


# En tråd uten Python, slik QGIS har når det tegner kartet.
ABORT = (
    "crt = ctypes.CDLL('ucrtbase'); ctypes.windll.kernel32.CreateThread"
    "(None, 0, ctypes.cast(crt.abort, ctypes.c_void_p), None, 0, None); time.sleep(30)"
    if sys.platform == "win32"
    else "libc = ctypes.CDLL(None); libc.pthread_create"
    "(ctypes.byref(ctypes.c_ulong()), None, ctypes.cast(libc.abort, ctypes.c_void_p), None); time.sleep(30)"
)


@pytest.mark.krasj
def test_a_crash_in_cpp_leaves_the_libraries(tmp_path):
    code, text = run(tmp_path, ABORT)
    assert code != 0
    assert "Fatal Python error" in text
    place = text.split(native.TITLE)[1]
    assert ("ucrtbase.dll+0x" if sys.platform == "win32" else "libc") in place, text


@pytest.mark.krasj
@pytest.mark.skipif(sys.platform != "win32", reason="bare Windows har et eget unntak for dette")
def test_an_unhandled_fault_in_cpp_leaves_the_libraries(tmp_path):
    code, text = run(
        tmp_path, "ctypes.windll.kernel32.CreateThread(None, 0, ctypes.c_void_p(16), None, 0, None); time.sleep(30)"
    )
    assert code != 0
    assert f"{native.TITLE}, unntak 0xc0000005" in text, text


def test_errors_from_gdal_are_in_the_log(tmp_path):
    pytest.importorskip("osgeo.gdal")
    _, text = run(tmp_path, "from osgeo import gdal; gdal.Error(gdal.CE_Failure, 1, 'prove fra GDAL'); self.close()")
    assert "prove fra GDAL" in text, text


@pytest.mark.skipif(sys.platform == "win32", reason="Windows har ikke disse signalene")
def test_a_stop_from_outside_is_not_a_crash(tmp_path):
    code, _ = run(tmp_path, "os.kill(os.getpid(), signal.SIGTERM)")
    assert code == -signal.SIGTERM
    (stopped,) = (tmp_path / "logg").glob("*.log")
    assert journal.Journal(tmp_path / "logg").crashed is None
    assert "stanset av systemet" in stopped.read_text("utf-8").splitlines()[-1]


def test_a_hang_leaves_the_place_in_the_code(tmp_path):
    _, text = run(tmp_path, "journal.HUNG = 1; journal._current._beat(); time.sleep(2); journal._current._beat(); self.close()")
    assert "Timeout (0:00:01)!" in text and "in act" in text and "svarer igjen etter 2 sekunder" in text


@pytest.mark.parametrize(
    ("text", "verdict"),
    [
        ("Timeout (0:00:20)!\nThread 1 (most recent call first):\n", "hang"),
        ("Timeout (0:00:20)!\nThread 1 (most recent call first):\n10 ARDig svarer igjen etter 25 sekunder\n", "ukjent"),
        ("Fatal Python error: Aborted\n", "krasjet"),
        ("10:00:00 Qt fatal: noe gikk galt\n", "krasjet"),
        ("The Wayland connection experienced a fatal error: Protocol error\n", "krasjet"),
        ("The Wayland connection broke. Did the Wayland compositor die?\n", "ukjent"),
    ],
)
def test_the_verdict_on_a_log_without_an_end(tmp_path, text, verdict):
    old = tmp_path / "2026-01-01 10.00.00 1.log"
    old.write_text(f"start\n{text}", "utf-8")
    new = journal.Journal(tmp_path)
    assert verdict in old.read_text("utf-8").splitlines()[-1]
    assert (new.crashed == old) == (verdict == "krasjet")
    new.finish()


def test_another_ardig_in_use_is_left_alone(tmp_path):
    other = tmp_path / "2026-01-01 10.00.00 1.log"
    other.write_text("start\n", "utf-8")
    lock = journal._lock(other)
    assert lock.tryLock(0)
    new = journal.Journal(tmp_path)
    assert other.read_text("utf-8") == "start\n" and new.crashed is None
    lock.unlock()
    new.finish()


def test_only_the_newest_logs_are_kept(tmp_path):
    for number in range(journal.KEPT + 5):
        (tmp_path / f"2026-01-01 10.00.{number:02} 1.log").write_text(journal.END)
    journal.Journal(tmp_path).finish()
    names = sorted(file.name for file in tmp_path.glob("2026-01-01*.log"))
    assert len(names) == journal.KEPT and names[0].startswith("2026-01-01 10.00.05")


def test_a_large_log_keeps_the_start_and_the_end(log):
    first = log.file.read_text("utf-8").splitlines()[0]
    log._append("x" * journal.LARGEST)
    log.write("det siste")
    log._shorten()
    lines = log.file.read_text("utf-8").splitlines()
    assert lines[0] == first and lines[-1].endswith("det siste")
    assert log.file.stat().st_size < journal.TAIL * 1.1


@pytest.mark.parametrize(
    "text",
    [
        "https://kart.no/wms?token=hemmelig&LAYERS=a",
        "url=https%3A//kart.no?gkt%3Dhemmelig&crs=EPSG:25832",
        "http-header:X=Bearer hemmelig",
        "crs=EPSG:25832&url=x&http-header:X-Esri-Authorization=Bearer%20hemmelig",
        "https://bruker:hemmelig@kart.no",
    ],
)
def test_secrets_are_not_logged(log, text):
    journal.write(text)
    assert "hemmelig" not in log.file.read_text("utf-8")


def answer(window, text: str) -> None:
    window.settings.note.setTextValue(text)
    window.settings.note.accept()


def test_the_log_shows_what_the_user_did(window, log, application):
    trail = Trail(window)
    next(f.action for f in window.functions if f.action.text() == "Del flate").trigger()
    QTest.mouseClick(window.canvas.viewport(), Qt.MouseButton.LeftButton)
    QTest.keyClick(window.canvas, Qt.Key.Key_Escape)
    window.workspace.select(next(iter(window.workspace.layers.areas)))
    before = window.workspace.session.document
    window.workspace.session.run("flytt", {"kurve": 1, "punkt": 3, "til": (6600060, 100090)})
    window.workspace.edited.emit(before)
    window.workspace.message.emit("Flaten blir 1,2 daa")
    window.workspace.message.emit("Flaten blir 1,3 daa")
    for number in range(9):
        QgsApplication.messageLog().logMessage(f"Rute {number} mangler", "WMS", Qgis.MessageLevel.Warning)
    QgsApplication.messageLog().logMessage("bare til orientering", "Messages", Qgis.MessageLevel.Info)
    window.canvas.setLayers(window.canvas.layers()[1:])
    window.canvas.refresh()
    window.canvas.waitWhileRendering()
    application.processEvents()
    window.settings._take_note()
    answer(window, "  Mangler en knapp ")
    text = log.file.read_text("utf-8")
    for part in ("Valgte: Del flate (på)", "Verktøy: SplitTool", "Trykket venstre museknapp", "Valgt 1 flater", "Filen er endret"):
        assert part in text, text
    assert text.count("Flaten blir") == 1 and text.count("QGIS advarsel, WMS") == 3
    for part in ("Lag i kartet", "Tegner kartet, 1:", "Kartet er tegnet, ", "QGIS melding, Messages: bare til orientering"):
        assert part in text, text
    assert "NOTAT Mangler en knapp" in text
    trail.deleteLater()


def test_a_note_about_the_crash_goes_in_that_log(window, tmp_path):
    old = tmp_path / "gammel.log"
    old.write_text("start\n", "utf-8")
    window.settings.ask_about_crash(old)
    answer(window, "")
    assert old.read_text("utf-8") == "start\n"
    window.settings.ask_about_crash(old)
    answer(window, "Tegnet i 3D")
    assert old.read_text("utf-8").endswith(": Tegnet i 3D\n")


def test_the_memory_use_is_written_when_it_has_changed(tmp_path, monkeypatch):
    log = journal.Journal(tmp_path)
    used = iter((900, 1000, 1500, 0))
    monkeypatch.setattr(journal, "memory", lambda: next(used))
    for _ in range(4):
        log._note_memory()
    text = log.file.read_text("utf-8")
    assert [line.split(": ", 1)[1] for line in text.splitlines() if "Minnebruk" in line] == ["900 MB", "1500 MB"]
    monkeypatch.undo()
    assert journal.memory() > 0
    log.finish()
