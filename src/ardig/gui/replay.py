"""Spill av de loggede forslagene med andre verdier: ``python -m ardig.gui.replay``.

For hvert forsøk i loggen hentes flybildet på nytt, forslaget regnes ut igjen, og
det måles mot linjen brukeren endte med. Stedene der brukeren klikket selv, er dem
det skal læres av. De godtatte forslagene måles for seg, så det som virker ikke blir
dårligere. Bare steder der bildet kan hentes, teller.
Forslaget kuttes ikke ved grenser her, for grensene er ikke i loggen, og derfor er
forslagene fra en nabogrense heller ikke med.
"""

from __future__ import annotations

import argparse
import sys
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote, unquote

from qgis.core import (
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsMapRendererParallelJob,
    QgsRasterLayer,
)

from .. import edges, shadows, suggestion_log
from ..habits import Style
from . import edge_picture
from .editing.pattern_model import model_folder, patterns, patterns_available
from .editing.suggestion import SPARE, folder
from .visualisation import nib

VARIANTS = (
    ("DOUBTFUL", 0.6), ("DOUBTFUL", 0.8),
    ("DOUBTFUL_CURVE", 0.55), ("DOUBTFUL_CURVE", 0.75),
    ("LOST", 0.4), ("LOST", 0.6),
    ("UNSURE", 1.0), ("UNSURE", 3.0),
    ("WEAKEST", 8.0), ("WEAKEST", 18.0),
    ("BAND", 1.2), ("BAND", 2.4),
    ("IN_SHADE", 0.3), ("IN_SHADE", 1.0),
)
"""Verdiene i ``edges`` som prøves hver for seg når ingen er oppgitt."""


@contextmanager
def changed(values: dict[str, float]):
    """Bruk andre verdier i ``edges`` så lenge blokken varer."""
    before = {name: getattr(edges, name) for name in values}
    try:
        for name, value in values.items():
            setattr(edges, name, value)
        yield
    finally:
        for name, value in before.items():
            setattr(edges, name, value)


class Photos:
    """Flybildene i loggen, hentet på nytt."""

    def __init__(self):
        self._layers: dict[tuple, QgsRasterLayer | None] = {}
        self._login = nib.NibLogin()

    def layer(self, source: str, provider: str) -> QgsRasterLayer | None:
        if (source, provider) not in self._layers:
            full = source
            if nib.TILE_HOST in unquote(source):  # Adressen står prosentkodet i kilden.
                if not self._login.known:
                    nib.LoginDialog(self._login).exec()
                token = quote(f"Bearer {self._login.valid_token()}", safe="")
                full = f"{source}&http-header:{nib.HEADER}={token}"
            layer = QgsRasterLayer(full, "flybilde", provider)
            if not layer.isValid():
                print("Fikk ikke åpnet et kartlag i loggen, så stedene med det hoppes over", file=sys.stderr)
            self._layers[source, provider] = layer if layer.isValid() else None
        return self._layers[source, provider]

    def picture(self, attempt: dict, crs: str) -> edges.Picture | None:
        layer = self.layer(attempt["lag"]["kilde"], attempt["lag"]["type"])
        if layer is None:
            return None
        x, y = attempt["hale"][-1]
        around = edges.AHEAD + SPARE
        left, top = x - around, y + around
        job = QgsMapRendererParallelJob(
            edge_picture.settings_for(
                QgsCoordinateReferenceSystem(crs), layer, left, y - around, x + around, top
            )
        )
        job.start()
        job.waitForFinished()
        return edge_picture.picture(job.renderedImage(), left, top, holes=True, relief=attempt["lag"]["relieff"])


def suggest(attempt: dict, picture: edges.Picture, model, traits: dict) -> list:
    """Forslagene slik vinduet ville laget dem, med verdiene som gjelder nå. To ved et veiskille."""
    tail = [tuple(place) for place in attempt["hale"]]
    style = Style(*attempt["stil"]) if attempt["stil"] else None
    if "lifted" not in traits:
        traits["lifted"] = None if picture.relief else shadows.lighten(picture)
    found = edges.choices_in_shade(picture, traits["lifted"], tail, style)[0]
    if not found and attempt["modell"] and model is not None and not picture.relief:
        if "seen" not in traits:
            traits["seen"] = model.look(picture, tail[-1])
        found = edges.choices(picture, tail, style, traits["seen"])
    if not found and (way := edges.sideways(picture, tail, style)):
        found = [way]
    return found


def replay(records: list[dict], variants: list[dict], fetch, model=None, allowed: float = suggestion_log.HIT):
    """Meter treff og bom og antall forslag for hver variant, og hvor mange forsøk som ble målt.

    Først der brukeren klikket selv, så der forslaget ble godtatt. ``fetch`` gir
    bildet til et forsøk, eller None.
    """
    totals = [[[0.0, 0.0, 0] for _ in variants] for _ in range(2)]
    measured = [0, 0]
    for record in records:
        for attempt in record["forsok"]:
            drawn = suggestion_log.rest_of(attempt["hale"][-1], record["linje"])
            # Forslag fra en nabogrense kan ikke regnes ut her, for grensene er ikke i loggen.
            picture = None if drawn is None or attempt.get("nabo") else fetch(attempt, record["crs"])
            if picture is None:
                continue
            kind = int(suggestion_log.taken(attempt, record["linje"]))
            measured[kind] += 1
            traits: dict = {}
            for total, values in zip(totals[kind], variants):
                with changed(values):
                    found = suggest(attempt, picture, model, traits)
                if found:
                    # Brukeren velger, så det beste av to forslag teller.
                    hit, miss = max(
                        (suggestion_log.score(attempt["hale"][-1], line, drawn, allowed) for line in found),
                        key=lambda score: score[0] - score[1],
                    )
                    total[0] += hit
                    total[1] += miss
                    total[2] += 1
    return totals, measured


def _value(text: str) -> tuple[str, float]:
    name, _, value = text.partition("=")
    current = getattr(edges, name, None)
    if not name.isupper() or not isinstance(current, (int, float)):
        raise argparse.ArgumentTypeError(f"{name} er ikke en verdi i edges.py")
    return name, type(current)(value)


def _print_colours(records: list[dict], allowed: float) -> None:
    """Hvor ofte hver farge er laget, valgt og har truffet. Bare for logger der forslagene har navn."""
    colours = suggestion_log.by_colour(records, allowed)
    if not colours:
        return
    print(f"\n{'Farge':8}{'Laget':>8}{'Valgt':>8}{'Traff':>14}{'Traff, klikket selv':>22}")
    for name, title in (("gul", "Gul"), ("blaa", "Blå"), ("rosa", "Rosa"), ("ny", "Nye")):
        if name in colours:
            c = colours[name]
            hit, clicked = f"{c.hit} av {c.measured}", f"{c.clicked_hit} av {c.clicked}"
            print(f"{title:8}{c.made:>8}{c.chosen:>8}{hit:>14}{clicked:>22}")
    hidden = sum("lik" in attempt for record in records for attempt in record["forsok"])
    print(f"Rosa var nesten lik en annen og ble ikke vist {hidden} ganger. De er med i «Laget».")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ardig.gui.replay", description=__doc__.splitlines()[0])
    parser.add_argument("logg", type=Path, nargs="*", help="loggfiler. Uten noen brukes din egen")
    parser.add_argument(
        "--sett",
        type=_value,
        action="append",
        metavar="NAVN=VERDI",
        help="prøv denne verdien fra edges.py. Gis den flere ganger, prøves hver for seg",
    )
    parser.add_argument("--avvik", type=float, default=suggestion_log.HIT, help="meter fra linjen din som regnes som treff")
    args = parser.parse_args(argv)

    # Samme innstillinger som ARDig, så den lagrede innloggingen til Norge i bilder finnes.
    QgsApplication.setOrganizationName(QgsApplication.QGIS_ORGANIZATION_NAME)
    QgsApplication.setApplicationName(QgsApplication.QGIS_APPLICATION_NAME)
    application = QgsApplication.instance()
    if application is None:
        application = QgsApplication([], True)
        application.initQgis()
    from qgis.gui import QgsCredentialDialog

    credentials = QgsCredentialDialog()  # Spør om hovedpassordet i QGIS når det trengs.

    files = args.logg or [folder() / suggestion_log.FILE]
    missing = [str(path) for path in files if not path.is_file()]
    if missing:
        print(f"Fant ingen logg: {', '.join(missing)}", file=sys.stderr)
        return 2
    records = list(suggestion_log.read(files))
    attempts = [attempt for record in records for attempt in record["forsok"]]
    shown = [attempt for attempt in attempts if attempt["vist"]]
    accepted = sum(suggestion_log.taken(attempt, record["linje"]) for record in records for attempt in record["forsok"])
    print(f"{len(records)} linjer, {len(attempts)} forsøk, {len(shown)} forslag vist, {accepted} godtatt")
    forks = [
        missed
        for record in records
        for attempt in record["forsok"]
        if (missed := suggestion_log.neither(attempt, record["linje"], args.avvik)) is not None
    ]
    blue = sum(attempt.get("valgt") == "blaa" or attempt.get("blaa", False) for attempt in attempts)
    print(f"Veiskiller med to forslag: {len(forks)}, det blå valgt {blue}, ingen av dem passet {sum(forks)}")
    _print_colours(records, args.avvik)

    model = None
    if patterns_available() and (model_folder() / patterns.FILE).is_file():
        model = patterns.Model(model_folder() / patterns.FILE)
    variants = [{}, *({name: value} for name, value in args.sett or VARIANTS)]
    try:
        totals, measured = replay(records, variants, Photos().picture, model, args.avvik)
    except nib.NibError as error:
        print(f"Feil: {error}", file=sys.stderr)
        return 2
    finally:
        del credentials
    titles = ("Der du klikket selv", "Der du godtok forslaget")
    for title, count, rows in zip(titles, measured, totals):
        print(f"\n{title}: {count} forsøk målt")
        print(f"{'Verdi':24}{'Forslag':>8}{'Treff m':>10}{'Bom m':>10}{'Treff %':>9}")
        for values, (hit, miss, suggested) in zip(variants, rows):
            name = ", ".join(f"{key}={value:g}" for key, value in values.items()) or "Som nå"
            share = 100 * hit / (hit + miss) if hit + miss else 0.0
            print(f"{name:24}{suggested:>8}{hit:>10.0f}{miss:>10.0f}{share:>8.0f} %")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
