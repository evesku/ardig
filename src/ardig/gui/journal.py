"""Loggen: hva som skjedde fra ARDig startet til det sluttet, også når programmet krasjer.

Hver gang ARDig starter, lages en ny fil. Alt som skrives til stderr havner der, for bare
slik kommer de siste ordene fra Qt og C++ med når programmet stanser midt i noe. Hver linje
skrives rett til filen. En logg uten en siste linje er fra en ARDig som ikke ble avsluttet riktig.
"""

from __future__ import annotations

import faulthandler
import os
import platform
import re
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from qgis.core import Qgis, QgsProjUtils
from qgis.PyQt.QtCore import PYQT_VERSION_STR, QLockFile, QObject, QStandardPaths, QTimer, qVersion

from . import native

KEPT = 30
"""Så mange logger beholdes."""
LARGEST, TAIL = 5_000_000, 1_000_000
"""Når loggen er større enn det første, beholdes bare så mye av slutten."""
STEP = 250
"""Så mange MB må minnebruken ha endret seg før den skrives på nytt."""
BEAT, HUNG = 5, 20
"""Sekunder mellom hvert livstegn, og hvor lenge ARDig kan være uten før det regnes som at det henger."""
END = "== Slutt: "
CRASHES = (
    "Fatal Python error",
    "Windows fatal exception",
    " Qt fatal: ",  # På Windows stanser Qt programmet uten at Python får skrive noe.
    "The Wayland connection experienced a fatal error",
)
"""Det Python og Qt skriver når programmet ikke kan fortsette."""
SECRET = re.compile(r"(?i)((?:token|gkt|password|passord|pwd|api_?key|authcfg)(?:=|%3D)|bearer(?:\s|%20)+|://[^/\s:@]*:)[^&\s'\"@]+")


def folder() -> Path:
    data = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
    return Path(data) / "ardig" / "logg"


def without_secrets(text: str) -> str:
    """Adressene til karttjenester kan ha passord og token i seg."""
    return SECRET.sub(r"\1…", text)


def memory() -> int:
    """Minnet ARDig bruker nå, i MB. 0 når det ikke kan leses."""
    try:
        if sys.platform != "win32":
            pages = int(Path("/proc/self/statm").read_text().split()[1])
            return pages * os.sysconf("SC_PAGE_SIZE") // 1_000_000
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):  # PROCESS_MEMORY_COUNTERS_EX
            _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                (name, ctypes.c_size_t)
                for name in "peak_set set peak_paged paged peak_unpaged unpaged pagefile peak_pagefile private".split()
            ]

        kernel = ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        read = kernel.K32GetProcessMemoryInfo
        read.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
        counters = Counters(cb=ctypes.sizeof(Counters))
        return counters.private // 1_000_000 if read(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb) else 0
    except (OSError, ValueError, AttributeError):
        return 0


def _surroundings() -> str:
    """Maskinen og bibliotekene under QGIS."""
    try:
        from osgeo import gdal

        version = gdal.VersionInfo("RELEASE_NAME")
    except ImportError:
        version = "ukjent"
    return (
        f"{platform.platform()}, {os.cpu_count()} prosessorer, GDAL {version}, "
        f"PROJ {QgsProjUtils.projVersionMajor()}.{QgsProjUtils.projVersionMinor()}"
    )


def build() -> str:
    """Hvilken commit ARDig er laget fra. Git har satt den inn i en nedlastet ZIP."""
    here = Path(__file__).parent
    try:
        text = (here / "commit.txt").read_text("utf-8").strip()
        if not text.startswith("$"):
            return text
        if (here.parents[2] / ".git").exists():
            command = ["git", "-C", str(here), "describe", "--always", "--dirty"]
            return subprocess.run(command, capture_output=True, text=True, timeout=2).stdout.strip() or "ukjent"
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return "ukjent"


class Journal(QObject):
    """Loggen til denne ARDig, fra den lages til ``finish``."""

    def __init__(self, place: Path):
        """Gir OSError når loggen ikke kan skrives."""
        super().__init__()
        place.mkdir(parents=True, exist_ok=True)
        self.crashed: Path | None = None
        """Loggen fra sist, når ARDig krasjet da."""
        self._close_abandoned(place)
        self.file = place / f"{datetime.now():%Y-%m-%d %H.%M.%S} {os.getpid()}.log"
        self._lock = _lock(self.file)
        self._lock.tryLock(0)
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_BINARY", 0)
        self._out = os.open(self.file, flags, 0o600)
        self._pulse = time.monotonic()
        self._timer: QTimer | None = None
        self._memory = 0
        """Minnebruken slik den sist ble skrevet."""
        self.write(
            f"ARDig {build()}, QGIS {Qgis.version()}, Qt {qVersion()}, PyQt {PYQT_VERSION_STR}, "
            f"Python {sys.version.split()[0]}, {sys.platform}, {os.environ.get('XDG_SESSION_TYPE', 'uten XDG_SESSION_TYPE')}"
        )
        self.write(_surroundings())

    def write(self, text: str) -> bool:
        """Legg til teksten med klokkeslettet foran. False når det ikke går."""
        return self._append(f"{datetime.now():%H:%M:%S.%f}"[:12] + f" {without_secrets(text.rstrip())}\n")

    def _append(self, text: str) -> bool:
        try:
            os.write(self._out, text.encode("utf-8", "backslashreplace"))
        except OSError:
            return False
        return True

    def capture(self) -> None:
        """Ta imot stderr og harde krasj. Gjelder hele programmet, og varer til det er slutt."""
        # Uten konsoll sender Qt ellers meldingene sine til feilsøkeren på Windows, også den siste før et krasj.
        os.environ["QT_FORCE_STDERR_LOGGING"] = "1"
        os.dup2(self._out, 2)
        # Den gamle kan være knyttet til vinduet på Windows, eller mangle.
        sys.stderr = open(2, "w", buffering=1, encoding="utf-8", errors="backslashreplace", closefd=False)
        faulthandler.disable()
        # Må komme først, så faulthandler sender krasjet videre hit etter Python-stedet.
        native.install(self._out)
        faulthandler.enable(self._out)
        for name in ("SIGTERM", "SIGHUP"):  # Som når terminalen lukkes.
            number = getattr(signal, name, None)
            if number and hasattr(faulthandler, "register") and signal.getsignal(number) == signal.SIG_DFL:
                faulthandler.register(number, self._out, all_threads=False, chain=True)

    def watch(self) -> None:
        """Skriv hvor i koden ARDig står når det henger. Programmet i Qt må være laget først."""
        self._pulse = time.monotonic()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._beat)
        self._timer.start(BEAT * 1000)
        self._beat()

    def _beat(self) -> None:
        """Kommer ikke det neste livstegnet, skriver Python hvor i koden ARDig står."""
        waited, self._pulse = time.monotonic() - self._pulse, time.monotonic()
        if waited > HUNG:
            self.write(f"ARDig svarer igjen etter {waited:.0f} sekunder")
        faulthandler.dump_traceback_later(HUNG, file=self._out)
        self._note_memory()
        self._shorten()

    def _note_memory(self) -> None:
        """Går maskinen tom for minne, stanser Qt og QGIS uten å si hvorfor."""
        if (used := memory()) and abs(used - self._memory) >= STEP:
            self._memory = used
            self.write(f"Minnebruk: {used} MB")

    def _shorten(self) -> None:
        """Qt kan gjenta den samme advarselen hver gang noe tegnes."""
        try:
            if os.fstat(self._out).st_size <= LARGEST:
                return
            with self.file.open("rb") as log:
                first = log.readline()
                log.seek(-TAIL, os.SEEK_END)
                tail = log.read()
            os.ftruncate(self._out, 0)
            os.write(self._out, first + "[Loggen ble for stor, så det eldste er fjernet]\n".encode() + tail)
        except OSError:
            pass

    def finish(self) -> None:
        """ARDig er avsluttet riktig."""
        if self._timer:
            self._timer.stop()
            faulthandler.cancel_dump_traceback_later()
        self._append(f"{END}avsluttet riktig {datetime.now():%H:%M:%S}\n")
        self._lock.unlock()

    def _close_abandoned(self, place: Path) -> None:
        """Skriv hvordan det gikk i loggene som mangler slutten, og fjern de eldste."""
        logs = sorted(place.glob("????-??-?? *.log"), reverse=True)
        for number, file in enumerate(logs):
            lock = _lock(file)
            if not lock.tryLock(0):
                continue  # Den ARDig-en er i gang ennå.
            try:
                if number >= KEPT:
                    file.unlink()
                elif not (text := _tail(file)).count(END):
                    crashed = any(sign in text for sign in CRASHES)
                    with file.open("a", encoding="utf-8") as log:
                        log.write(f"{END}{_verdict(text, crashed)}\n")
                    if crashed and not self.crashed:
                        self.crashed = file
            except OSError:
                pass
            finally:
                lock.unlock()


def _lock(file: Path) -> QLockFile:
    lock = QLockFile(f"{file}.lock")
    # Låsen er bare gammel når prosessen er borte, uansett hvor lenge den har vart.
    lock.setStaleLockTime(0)
    return lock


def _tail(file: Path) -> str:
    with file.open("rb") as log:
        log.seek(max(0, file.stat().st_size - TAIL))
        return log.read().decode("utf-8", "replace")


def _verdict(text: str, crashed: bool) -> str:
    if crashed:
        return "ARDig krasjet. Årsaken står over"
    last = text.rsplit("Timeout (", 1)
    if len(last) == 2 and "ARDig svarer igjen" not in last[1]:
        return "ARDig hang, og ble stanset. Stedet i koden står over"
    if "(most recent call first)" in last[0].rsplit("ARDig svarer igjen", 1)[-1]:
        return "ARDig ble stanset av systemet eller et annet program, eller terminalen ble lukket"
    return "ukjent. ARDig ble borte uten å si fra, som når maskinen slås av eller programmet tvinges til å slutte"


_current: Journal | None = None


def start(place: Path | None = None) -> Journal | None:
    """Begynn på en ny logg. None når det ikke går, og da virker ARDig uten."""
    global _current
    try:
        _current = Journal(place or folder())
    except OSError:
        _current = None
    return _current


def write(text: str) -> Path | None:
    """Skriv i loggen til denne ARDig. Svaret er filen, eller None når det ikke gikk."""
    return _current.file if _current and _current.write(text) else None


def finish() -> None:
    global _current
    if _current:
        _current.finish()
    _current = None


def add_note(file: Path, text: str) -> bool:
    """Skriv det brukeren husker fra et krasj i loggen det gjelder."""
    try:
        with file.open("a", encoding="utf-8") as log:
            log.write(f"NOTAT {datetime.now():%Y-%m-%d %H:%M}: {text}\n")
    except OSError:
        return False
    return True


def crashed() -> Path | None:
    """Loggen fra forrige gang, når ARDig krasjet da."""
    return _current.crashed if _current else None
