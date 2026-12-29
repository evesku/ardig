"""Start kartvinduet: ``python -m ardig.gui [fil]``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ardig", description="Åpne kartvinduet i ARDig.")
    parser.add_argument("fil", type=Path, nargs="?", help="SOSI-filen som skal åpnes")
    parser.add_argument(
        "--plugin",
        "--utvidelse",  # Navnet før det het plugin.
        type=Path,
        action="append",
        default=[],
        metavar="FIL",
        help="last en plugin fra en Python-fil. Kan gjentas",
    )
    args = parser.parse_args(argv)
    try:
        from qgis.core import QgsApplication
        from qgis.PyQt import sip
        from qgis.PyQt.QtCore import Qt, QTimer
    except ImportError as error:
        print(
            f"Feil: fant ikke QGIS for denne Python-versjonen ({error}).\n"
            "Bruk Python som følger med QGIS, se README.",
            file=sys.stderr,
        )
        return 2

    # Samme innstillinger som QGIS, så lagrede karttilkoblinger og innlogging kan brukes.
    QgsApplication.setOrganizationName(QgsApplication.QGIS_ORGANIZATION_NAME)
    QgsApplication.setApplicationName(QgsApplication.QGIS_APPLICATION_NAME)
    # Skarpe ikoner og riktig størrelse på skjermer med skalering. Qt 6 gjør dette selv.
    for name in ("AA_EnableHighDpiScaling", "AA_UseHighDpiPixmaps"):
        if hasattr(Qt, name):
            QgsApplication.setAttribute(getattr(Qt, name))
    application = QgsApplication([], True)
    application.initQgis()
    from .errors import ErrorCatcher
    from .window import Window

    window = Window(args.plugin)
    window.show()
    errors = ErrorCatcher(window, window.files.backup)
    errors.install()

    def begin() -> None:
        if not window.offer_backups() and args.fil:
            window.open(args.fil)

    # Først når programmet er i gang blir en feil her meldt som de andre.
    QTimer.singleShot(0, begin)
    code = application.exec()
    errors.remove()
    # Kartet må bort før QGIS avsluttes, ellers kan programmet krasje på vei ut.
    window.dispose()
    sip.delete(window)
    application.exitQgis()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
