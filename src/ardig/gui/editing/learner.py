"""Læringen av linjene som tegnes, uten at vinduet stopper. Det som skjer, står i ``learned``."""

from __future__ import annotations

from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from itertools import takewhile

from qgis.PyQt.QtCore import QObject

from ...edges import Picture
from ...learned import LINES, MANY, NEW, Memory, Net, examples
from ..journal import write
from . import suggestion

XY = tuple[float, float]


class Learner(QObject):
    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._memory = Memory(suggestion.folder() / "laering")
        self._net: Net | None = None
        self._read = False
        """Om nettet er lest fra disken."""
        self._worker: ThreadPoolExecutor | None = None
        self._stop = False
        self._tried: int | None = None
        """Det høyeste linjenummeret da det sist ble trent, også når det nye nettet ikke ble brukt."""

    @property
    def net(self) -> Net | None:
        """Nettet forslagene skal komme fra, eller None når det ikke er tegnet nok."""
        if not self._read:
            self._read = True
            self._net = self._memory.ready()
        return self._net

    def progress(self) -> str:
        return f"{len(self._memory.files())} av minst {LINES} linjer, med {MANY} steder til sammen"

    def add(self, line: Sequence[XY], places: Sequence[tuple[Sequence[XY], Picture]]) -> None:
        """Lær av en ferdig linje i bakgrunnen, og tren på nytt når det er kommet nok nye."""
        if self._worker is None:
            self._stop = False
            self._worker = ThreadPoolExecutor(1, "laering")
        self._worker.submit(self._run, line, places)

    def _run(self, line: Sequence[XY], places: Sequence[tuple[Sequence[XY], Picture]]) -> None:
        try:
            # Lukkes filen imens, lagres det som er rukket.
            given = examples(takewhile(lambda _: not self._stop, places), line)
            if given is not None:
                self._memory.add(given)
            if not self._stop and self._due():
                net = self._memory.learn(lambda: self._stop)
                if not self._stop:
                    self._net, self._read, self._tried = net, True, self._newest()
        except Exception as error:  # Læringen skal aldri hindre tegningen.
            write(f"Læringen av linjen virket ikke: {type(error).__name__}: {error}")

    def _newest(self) -> int:
        files = self._memory.files()
        return int(files[-1].stem.split("-")[1]) if files else 0

    def _due(self) -> bool:
        """Om det er kommet nok nye linjer siden det sist ble trent."""
        files = self._memory.files()
        if len(files) < LINES:
            return False
        if self._tried is not None:
            return self._newest() - self._tried >= NEW
        try:
            trained = self._memory.net_file.stat().st_mtime
        except OSError:
            return True
        return sum(path.stat().st_mtime > trained for path in files) >= NEW

    def dispose(self) -> None:
        self._stop = True
        if self._worker is not None:
            self._worker.shutdown(wait=True)
            self._worker = None
