"""Kartvinduet og karttjeneren som testene deler. QGIS lastes først når en test trenger det."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
FILE = Path(__file__).parent / "data" / "to_flater.sos"


def pytest_addoption(parser):
    parser.addoption("--krasj", action="store_true", help="kjør også testene som krasjer ARDig med vilje")


def pytest_collection_modifyitems(config, items):
    """Et krasj gir et varsel på maskinen til den som kjører testene. GitHub kjører dem alltid."""
    if config.getoption("--krasj") or os.environ.get("CI"):
        return
    for item in items:
        if item.get_closest_marker("krasj"):
            item.add_marker(pytest.mark.skip(reason="krasjer med vilje, og kjøres med --krasj"))


@pytest.fixture(scope="session")
def application(tmp_path_factory):
    from qgis.core import QgsApplication

    # Testene skal ikke røre innstillingene til den som kjører dem.
    os.environ["QGIS_CUSTOM_CONFIG_PATH"] = str(tmp_path_factory.mktemp("qgis"))
    app = QgsApplication([], True)
    app.initQgis()
    yield app
    app.exitQgis()


@pytest.fixture
def backups(tmp_path, monkeypatch) -> Path:
    from ardig.gui.editing import suggestion
    from ardig.gui.files import backup, progress
    from ardig.gui.visualisation import support

    folder = tmp_path / "kopier"
    monkeypatch.setattr(backup, "backup_folder", lambda: folder)
    monkeypatch.setattr(support, "style_folder", lambda: tmp_path / "stiler")
    monkeypatch.setattr(progress, "progress_folder", lambda: tmp_path / "fremdrift")
    monkeypatch.setattr(suggestion, "folder", lambda: tmp_path / "forslag")
    return folder


def delete_now() -> None:
    """Uten en hendelsesløkke venter Qt med det som er slettet med ``deleteLater``."""
    from qgis.core import QgsApplication
    from qgis.PyQt.QtCore import QEvent

    QgsApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def delete_window(window) -> None:
    from qgis.core import QgsApplication
    from qgis.PyQt.QtCore import QThreadPool

    window.dispose()
    # QGIS 3.34 henger hvis kartet slettes før en avbrutt tegning er ferdig.
    QThreadPool.globalInstance().waitForDone()
    QgsApplication.processEvents()
    window.deleteLater()
    delete_now()


@pytest.fixture
def window(application, backups, monkeypatch):
    from qgis.core import QgsSettings

    from ardig.gui.editing import line_tool, module, pattern_model
    from ardig.gui.visualisation import projects
    from ardig.gui.window import Window

    # Testene skal ikke spørre Norge i bilder på ordentlig.
    monkeypatch.setattr(projects, "PROJECTS_URL", "http://127.0.0.1:9/projects")
    # En treg testmaskin skal ikke utsette kontrollen av linjen som tegnes.
    monkeypatch.setattr(line_tool, "SLOW", 60.0)
    # Bildemodellen på maskinen skal ikke brukes, og ingen dialog skal stå og vente på svar.
    monkeypatch.setattr(pattern_model, "model_folder", lambda: backups.parent / "modeller")
    monkeypatch.setattr(module.Editing, "_may_fetch", lambda self: False)
    QgsSettings().remove("ardig")
    window = Window()
    window.show()
    # Raden med modulene er bredere med noen skrifter. Kartet skal være like stort uansett.
    window.resize(1328 + window.module_bar.sizeHint().width(), 700)
    assert window.open(FILE)
    application.processEvents()
    yield window
    delete_window(window)


@pytest.fixture(scope="session")
def server():
    script = Path(__file__).parent / "map_server.py"
    process = subprocess.Popen([sys.executable, str(script)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    yield f"http://127.0.0.1:{int(process.stdout.readline())}"
    process.terminate()
    process.wait()


@pytest.fixture
def aerial(window, server, monkeypatch):
    """Panelet, koblet til en etterligning av Norge i bilder."""
    from qgis.core import QgsApplication

    from ardig.gui.visualisation import nib

    monkeypatch.setattr(nib, "TOKEN_URL", f"{server}/token/tilecache")
    monkeypatch.setattr(nib, "TILE_HOST", server)
    assert QgsApplication.authManager().setMasterPassword("hovedpassord", True)
    yield window.maps.background
    window.maps.background.login.forget()
