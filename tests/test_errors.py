"""Uventede feil i kartvinduet, og «Lagre» uten å spørre om navnet hver gang."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("qgis.gui")

from qgis.PyQt.QtWidgets import QFileDialog, QMessageBox  # noqa: E402

from ardig.gui import errors  # noqa: E402
from ardig.sosi import Document  # noqa: E402

ROOT = Path(__file__).parent.parent
FILE = Path(__file__).parent / "data" / "to_flater.sos"
MOVE = {"kurve": 1, "punkt": 3, "til": (6600060, 100090)}


def edit(window, **values) -> None:
    before = window.workspace.session.document
    window.workspace.session.run("flytt", MOVE | values)
    window.workspace.edited.emit(before)


@pytest.fixture
def log(tmp_path, monkeypatch) -> Path:
    file = tmp_path / "logg" / "feil.log"
    monkeypatch.setattr(errors, "log_file", lambda: file)
    return file


@pytest.fixture
def catcher(window, log):
    catcher = errors.ErrorCatcher(window, window.files.backup)
    yield catcher
    if catcher.box:
        catcher.box.close()


def fail(catcher, text="prøvefeil") -> None:
    try:
        raise RuntimeError(text)
    except RuntimeError as error:
        catcher.catch(type(error), error, error.__traceback__)


def test_an_error_is_logged_and_the_changes_are_kept(window, catcher, log, backups, application):
    edit(window)
    assert not list(backups.glob("*.sos"))
    fail(catcher)
    assert "RuntimeError: prøvefeil" in log.read_text("utf-8")
    (copy,) = backups.glob("*.sos")
    assert copy.read_bytes() == window.workspace.session.document.to_bytes()
    application.processEvents()
    assert "sikkerhetskopiert" in catcher.box.informativeText() and str(log) in catcher.box.informativeText()


def test_the_same_error_is_only_shown_once(window, catcher, log, application):
    for _ in range(3):
        fail(catcher)
    application.processEvents()
    catcher.box.close()
    assert catcher.box is None
    fail(catcher)
    application.processEvents()
    assert catcher.box is None
    assert log.read_text("utf-8").count("RuntimeError: prøvefeil") == 1


def test_later_changes_are_also_kept_when_the_error_repeats(window, catcher, backups):
    session = window.workspace.session
    for east in (100090, 100080):
        # Som når feilen stanser det som skulle skje etter endringen.
        session.run("flytt", MOVE | {"til": (6600060, east)})
        fail(catcher)
    assert window.files.backup._timer.isActive()
    window.files.backup.write()
    (copy,) = backups.glob("*.sos")
    assert copy.read_bytes() == session.document.to_bytes()


def test_an_error_without_a_log_or_backup_is_still_shown(window, log, application):
    log.parent.write_text("ikke en mappe")
    catcher = errors.ErrorCatcher(window, window.files.backup)
    fail(catcher)
    application.processEvents()
    assert "kunne ikke skrives" in catcher.box.informativeText()
    catcher.box.close()


def test_a_large_log_starts_again(log):
    log.parent.mkdir()
    log.write_text("x" * (errors.LARGEST + 1))
    assert errors.write_log("ny") == log
    assert log.stat().st_size < 1000 and log.with_name("feil.log.1").exists()


def test_the_program_survives_an_error(tmp_path):
    """I et eget program, for uten ``ErrorCatcher`` avslutter PyQt det."""
    script = tmp_path / "start.py"
    script.write_text(
        f"""
import os, sys
from pathlib import Path
sys.path.insert(0, {str(ROOT / "src")!r})
from qgis.PyQt.QtCore import QTimer
from ardig.gui import errors, window
from ardig.gui.files import backup, progress
folder = Path({str(tmp_path)!r})
errors.log_file = lambda: folder / "feil.log"
backup.backup_folder = lambda: folder / "kopier"
progress.progress_folder = lambda: folder / "fremdrift"

def broken(self, path):
    def later():
        print("fortsatt i gang" if self.isVisible() else "borte", flush=True)
        os._exit(0)
    QTimer.singleShot(500, later)
    raise RuntimeError("prøvefeil")

window.Window.open = broken
from ardig.gui.__main__ import main
main([{str(FILE)!r}])
""",
        encoding="utf-8",
    )
    environment = os.environ | {"QGIS_CUSTOM_CONFIG_PATH": str(tmp_path / "qgis"), "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run([sys.executable, str(script)], env=environment, capture_output=True, timeout=120)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    assert "fortsatt i gang" in done.stdout.decode("utf-8")
    assert "prøvefeil" in (tmp_path / "feil.log").read_text("utf-8")


@pytest.fixture
def asked(tmp_path, monkeypatch) -> list[Path]:
    """Svarer på spørsmålet om filnavn, og husker svarene."""
    names: list[Path] = []

    def answer(*_args):
        names.append(tmp_path / f"ny{len(names) + 1}.sos")
        return str(names[-1]), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", answer)
    return names


def test_save_asks_for_the_name_only_once(window, asked):
    original = FILE.read_bytes()
    edit(window)
    window.files.save_action.trigger()
    edit(window, til=(6600060, 100080))
    assert window.workspace.session.modified
    window.files.save_action.trigger()
    assert len(asked) == 1 and not window.workspace.session.modified
    assert Document.read(asked[0]).to_bytes() == window.workspace.session.document.to_bytes()
    assert FILE.read_bytes() == original


def test_save_as_asks_again_and_save_follows(window, asked):
    window.files.save_action.trigger()
    window.files.save_as_action.trigger()
    first = asked[0].read_bytes()
    edit(window)
    window.files.save_action.trigger()
    assert len(asked) == 2
    assert asked[0].read_bytes() == first != asked[1].read_bytes()


def test_save_does_not_overwrite_changes_from_another_program(window, asked, monkeypatch):
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: shown.append(args[2]))
    window.files.save_action.trigger()
    asked[0].write_bytes(b"endret i FYSAK")
    window.files.save_action.trigger()
    assert len(shown) == 1 and len(asked) == 2
    assert asked[0].read_bytes() == b"endret i FYSAK"


def test_save_asks_again_after_opening_a_file(window, asked):
    window.files.save_action.trigger()
    assert window.open(FILE)
    window.files.save_action.trigger()
    assert len(asked) == 2
