"""Mål hvor godt ARDig skiller sikre fra utydelige kanter: ``python -m ardig.gui.measure_unclear FIL.SOS``.

Fasiten er synbarheten på grensene i filen. Hver grense vurderes mot flybildet
fra loggen over forslag, slik «Merk usikre strekk med 3» ville gjort, og det
telles hvor mange meter som ville fått 3. På grenser med 3 i filen bør det være
mye, og på grenser med 0 lite. Bare tall skrives ut, og ingenting lagres.
"""

from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path

from qgis.core import QgsApplication, QgsCoordinateReferenceSystem

from .. import edges, suggestion_log
from ..sosi import Document
from ..topology import CURVES
from . import edge_picture
from .editing.suggestion import folder
from .replay import Photos, changed
from .visualisation import nib

LIMITS = (2.0, 3.0, 5.0, 8.0)
"""Verdiene av ``edges.SHARP`` som prøves."""


def boundaries(document: Document, count: int, seed: int = 1) -> dict[str, list[list[tuple[float, float]]]]:
    """Høyst ``count`` tilfeldige grenser med synbarhet 0, og like mange med 3, som punkt med øst først."""
    found: dict[str, list] = {"3": [], "0": []}
    for curve in document.by_serial.values():
        if curve.name not in CURVES or len(curve.points) < 2:
            continue
        values = curve.values("SYNBARHET")
        value = values[0].strip('"') if len(values) == 1 else None
        if value in found:
            world = (document.to_world(point) for point in curve.coordinates)
            found[value].append([(float(east), float(north)) for north, east in world])
    chance = random.Random(seed)
    return {value: chance.sample(lines, min(count, len(lines))) for value, lines in found.items()}


def measure(lines: dict, fetch, limits=LIMITS) -> dict:
    """For hver synbarhet: antall grenser vurdert, meter i alt, og meter som ville fått 3 for hver grense.

    ``fetch`` gir bildet rundt en linje, eller None.
    """
    result = {}
    for value, group in lines.items():
        count, length, marked = 0, 0.0, [0.0 for _ in limits]
        for line in group:
            picture = fetch(line)
            if picture is None or (picture.pixels.shape[2] == 4 and not picture.pixels[..., 3].any()):
                continue
            count += 1
            length += sum(((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5 for a, b in zip(line, line[1:]))
            for number, limit in enumerate(limits):
                with changed({"SHARP": limit}):
                    marked[number] += sum(end - start for start, end in edges.unclear_stretches(picture, line))
        result[value] = count, length, marked
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m ardig.gui.measure_unclear", description=__doc__.splitlines()[0]
    )
    parser.add_argument("fil", type=Path, help="SOSI-fil med synbarhet på grensene")
    parser.add_argument("--logg", type=Path, help="logg over forslag, for adressen til flybildet. Ellers din egen")
    parser.add_argument("--antall", type=int, default=200, help="flest grenser med hver synbarhet")
    args = parser.parse_args(argv)

    QgsApplication.setOrganizationName(QgsApplication.QGIS_ORGANIZATION_NAME)
    QgsApplication.setApplicationName(QgsApplication.QGIS_APPLICATION_NAME)
    application = QgsApplication.instance()
    if application is None:
        application = QgsApplication([], True)
        application.initQgis()
    from qgis.gui import QgsCredentialDialog

    credentials = QgsCredentialDialog()  # Spør om hovedpassordet i QGIS når det trengs.

    log = args.logg or folder() / suggestion_log.FILE
    if not log.is_file() or not args.fil.is_file():
        print(f"Fant ikke {args.fil if log.is_file() else log}", file=sys.stderr)
        return 2
    latest = None
    for record in suggestion_log.read([log]):
        for attempt in record["forsok"]:
            if not attempt["lag"]["relieff"]:
                latest = attempt["lag"], record["crs"]
    if latest is None:
        print("Loggen har ingen flybilder. Bruk «Foreslå videre» med et flybilde først", file=sys.stderr)
        return 2
    layer, system = latest
    try:
        photo = Photos().layer(layer["kilde"], layer["type"])
        if photo is None:
            return 2
        lines = boundaries(Document.read(args.fil), args.antall)
        crs = QgsCoordinateReferenceSystem(system)
        result = measure(lines, lambda line: edge_picture.along(crs, photo, line, edges.AROUND_PLACE + 5))
    except nib.NibError as error:
        print(f"Feil: {error}", file=sys.stderr)
        return 2
    finally:
        del credentials
    print(f"{'Synbarhet i filen':20}{'Grenser':>8}{'Meter':>10}" + "".join(f"{f'3 ved {v:g}':>12}" for v in LIMITS))
    for value, (count, length, marked) in result.items():
        shares = "".join(f"{100 * meters / length if length else 0:>10.0f} %" for meters in marked)
        print(f"{value:20}{count:>8}{length:>10.0f}{shares}")
    print(f"ARDig bruker grensen {edges.SHARP:g}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
