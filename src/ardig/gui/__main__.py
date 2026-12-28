"""Start kartvinduet: ``python -m ardig.gui [fil]``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ardig", description="Åpne kartvinduet i ARDig.")
    parser.add_argument("fil", type=Path, nargs="?", help="SOSI-filen som skal åpnes")
    args = parser.parse_args(argv)
    try:
        from qgis.core import QgsApplication
        from qgis.PyQt import sip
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
    application = QgsApplication([], True)
    application.initQgis()
    from .window import Window

    window = Window()
    window.show()
    if args.fil:
        window.open(args.fil)
    code = application.exec()
    # Kartet må bort før QGIS avsluttes, ellers kan programmet krasje på vei ut.
    window.dispose()
    sip.delete(window)
    application.exitQgis()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
