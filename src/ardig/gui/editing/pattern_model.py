"""Bildemodellen i vinduet: hentes når brukeren slår den på, og regner uten at vinduet stopper."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from qgis.core import QgsNetworkAccessManager
from qgis.PyQt.QtCore import QObject, QStandardPaths, QTimer, QUrl, pyqtSignal
from qgis.PyQt.QtNetwork import QNetworkReply, QNetworkRequest

from ...edges import Picture
from ...session import write_file
from ..journal import write

try:
    from ... import patterns
except ImportError:  # numpy følger med QGIS på Windows, men er en egen pakke i noen Linux-utgaver.
    patterns = None

MEGABYTES = 24
"""Hvor stor modellen er."""
INSTALL = (
    "Modellen trenger Python-pakken onnxruntime, som ikke følger med QGIS.\n\n"
    "Windows: Åpne «OSGeo4W Shell» fra startmenyen, og kjør «python -m pip install --user onnxruntime».\n"
    "Linux: Installer pakken for systemet, for eksempel python-onnxruntime-cpu på Arch.\n\n"
    "Start ARDig på nytt etterpå. Forslagene virker som før uten den."
)
LOOK = 20
"""Så ofte ses det etter om modellen er ferdig, i millisekunder."""


def patterns_available() -> bool:
    """Om det som trengs for å bruke modellen, er installert."""
    return patterns is not None and patterns.available()


def model_folder() -> Path:
    data = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
    return Path(data) / "ardig" / "modeller"


class PatternModel(QObject):
    fetched = pyqtSignal()
    """Modellen er hentet og klar til bruk."""
    failed = pyqtSignal(str)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._reply: QNetworkReply | None = None
        self._model: patterns.Model | None = None
        self._worker: ThreadPoolExecutor | None = None
        self._jobs: list[tuple[Future, Callable[[patterns.Traits | None], None]]] = []
        self._timer = QTimer(self, interval=LOOK)
        # Svaret hentes herfra i stedet for å sendes fra den andre tråden, så ingenting når fram til noe som er slettet.
        self._timer.timeout.connect(self._collect)

    @property
    def file(self) -> Path:
        return model_folder() / patterns.FILE

    @property
    def present(self) -> bool:
        return self.file.is_file()

    @property
    def fetching(self) -> bool:
        return self._reply is not None

    def fetch(self) -> None:
        """Last ned modellen. Filen brukes bare når den er nøyaktig den som er prøvd."""
        if self.fetching:
            return
        request = QNetworkRequest(QUrl(patterns.URL))
        # Hugging Face sender videre til en annen adresse. Kontrollsummen sier om det er riktig fil.
        request.setAttribute(
            QNetworkRequest.Attribute.RedirectPolicyAttribute,
            QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy,
        )
        reply = self._reply = QgsNetworkAccessManager.instance().get(request)

        def finished() -> None:
            reply.deleteLater()
            if self._reply is reply:
                self._reply = None
                status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
                self._read(status, bytes(reply.readAll()))

        reply.finished.connect(finished)

    def cancel(self) -> None:
        reply, self._reply = self._reply, None
        if reply:
            reply.abort()

    def _read(self, status: int | None, content: bytes) -> None:
        if status != 200:
            self.failed.emit(f"Bildemodellen kunne ikke hentes ({status or 'ingen kontakt'})")
        elif not patterns.genuine(content):
            self.failed.emit("Bildemodellen kom ikke fram hel, og blir ikke brukt")
        else:
            try:
                self.file.parent.mkdir(parents=True, exist_ok=True)
                write_file(self.file, content)
            except OSError as error:
                self.failed.emit(f"Bildemodellen kunne ikke lagres: {error}")
                return
            self.fetched.emit()

    def look(self, picture: Picture, place: tuple[float, float], done: Callable[[patterns.Traits | None], None]) -> None:
        """Finn trekkene rundt stedet i bakgrunnen, og gi dem til ``done``. None når det ikke gikk."""
        if self._worker is None:
            self._worker = ThreadPoolExecutor(1, "bildemodell")
        self._jobs.append((self._worker.submit(self._run, picture, place), done))
        self._timer.start()

    def _run(self, picture: Picture, place: tuple[float, float]) -> patterns.Traits:
        if self._model is None:
            self._model = patterns.Model(self.file)
        return self._model.look(picture, place)

    def _collect(self) -> None:
        ready = [job for job in self._jobs if job[0].done()]
        self._jobs = [job for job in self._jobs if not job[0].done()]
        if not self._jobs:
            self._timer.stop()
        for future, done in ready:
            if future.cancelled():
                continue
            if error := future.exception():
                write(f"Bildemodellen virket ikke: {type(error).__name__}: {error}")
                self.failed.emit("Bildemodellen virket ikke. Forslagene kommer uten den")
                done(None)
            else:
                done(future.result())

    def dispose(self) -> None:
        self.cancel()
        self._timer.stop()
        self._jobs.clear()
        if self._worker is not None:
            self._worker.shutdown(wait=True, cancel_futures=True)
            self._worker = None
