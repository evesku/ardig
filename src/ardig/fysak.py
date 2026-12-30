"""Tegnereglene i FYSAK for AR5-data uten flater.

Reglene er skrevet av etter kommandofilen AR5_bearbeiding for FYSAK L7. Den
tegner et objekt én gang for hver regel som passer, i rekkefølge etter
prioritet, så brede streker kan ligge under smale. Det gjør ARDig også.

To ting i kommandofilen er tolket: ``!=`` passer ikke når egenskapen mangler, og
antall prikker foran navnet har ingenting å si.

Reglene for kontroll sammenligner arealtypen med den gamle, etter overlay med et
eldre kart. I kommandofilen passer noen av dem også når typen er den samme. Det
er ingen endring, så ARDig merker den ikke.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace

from .sosi import COORDINATE_NAMES, Group, unquote

FONT = "ARsymboler"
"""Skriften med symbolene, fra NIBIO. Den ligger i ``gui/fonts``."""

Color = tuple[int, int, int]
YELLOW, ORANGE, BLACK = (255, 255, 0), (255, 128, 0), (0, 0, 0)
MAGENTA, CYAN, GREEN, RED = (255, 0, 255), (0, 255, 255), (0, 255, 0), (255, 0, 0)

SOLID, DASH, DOT, DASH_DOT, DASH_DOT_DOT = range(5)
"""Strektypene SH 0 til 4 i FYSAK."""


@dataclass(frozen=True)
class Stroke:
    name: str
    """Navnet i tegnforklaringen."""
    color: Color
    width: float
    """I millimeter."""
    pattern: int | tuple[float, float] = SOLID
    """Strektypen, eller lengden på strek og opphold i millimeter."""


class _Values(dict):
    """Egenskapene til et objekt. En som mangler er None."""

    def __missing__(self, name: str) -> None:
        return None

    def other(self, name: str, *values: str) -> bool:
        """``!=`` for alle verdiene."""
        return self[name] is not None and self[name] not in values

    def between(self, name: str, low: int, high: int) -> bool:
        """``<>``, med begge grensene."""
        text = self[name]
        return text is not None and text.isdigit() and low <= int(text) <= high


_TEXTS = frozenset(["STRENG", "INFORMASJON"])


def _values(group: Group) -> _Values:
    values, name, repeated = _Values(), "", False
    for token in group.tokens[1:]:
        if token.kind == "name":
            name = token.name
            if name in COORDINATE_NAMES:
                break
            repeated = name in values
        elif name in _TEXTS and name in values and not repeated:
            values[name] += f" {token.text}"  # Fritekst kan være skrevet uten anførselstegn.
        elif name:
            values.setdefault(name, unquote(token.text))
    return values


def _boundary(v: _Values) -> bool:
    return v["OBJTYPE"] == "ArealressursGrense"


def _plain(v: _Values) -> bool:
    """En grense som ikke er mot veg, vann, ikke kartlagt, bebyggelse eller isbre."""
    return _boundary(v) and v.other("ARAVGRTYPE", "7200", "3000", "9300", "5200", "3310")


def _uncertain(v: _Values) -> bool:
    return _boundary(v) and v["SYNBARHET"] == "3"


_PLAIN_GREEN = Stroke("Andre grenser", GREEN, 0.35)
_UNCERTAIN_RED = Stroke("Svært usikker, ikke ortofoto", RED, 0.35, DASH)
_COARSE = Stroke("Usikker eller unøyaktig", RED, 0.75)
_FICTIVE = Stroke("Fiktiv grense", (191, 191, 191), 0.35)

_CURVES: tuple[tuple[Stroke, Callable[[_Values], bool]], ...] = (
    # Prioritet 11
    (Stroke("Objekttype 4205", (200, 200, 200), 0.10), lambda v: v["OBJTYPE"] == "4205"),
    # Prioritet 40
    (Stroke("Fra kommunen", (0, 255, 64), 0.25), lambda v: _boundary(v) and v["OPPHAV"] == "komm"),
    (Stroke("Fra web", MAGENTA, 0.25), lambda v: _boundary(v) and v["OPPHAV"] == "web"),
    # Prioritet 45
    (
        _PLAIN_GREEN,
        lambda v: _plain(v)
        and v.other("DATAFANGSTMETODE", "fot", "dig")
        and v.other("NØYAKTIGHET", "600", "1200", "1400", "1500", "1800", "3600"),
    ),
    (
        Stroke("Datafangstmetode mdig", YELLOW, 0.35),
        lambda v: _boundary(v)
        and v["DATAFANGSTMETODE"] == "mdig"
        and v.between("NØYAKTIGHET", 1, 600)
        and v.other("SYNBARHET", "3"),
    ),
    (Stroke("Fra NIBIO-JM", YELLOW, 0.35, (3.5, 0.9)), lambda v: _plain(v) and v["OPPHAV"] == "jm"),
    (_PLAIN_GREEN, lambda v: _plain(v) and v["OPPHAV"] == "ok"),
    (
        Stroke("Fra ortofoto", CYAN, 0.35),
        lambda v: _plain(v)
        and v["DATAFANGSTMETODE"] == "dig"
        and v.other("SYNBARHET", "1")
        and v.other("OPPHAV", "ok", "jm", "komm", "web"),
    ),
    (
        Stroke("Svært usikker, ortofoto", MAGENTA, 0.35),
        lambda v: _uncertain(v) and v["DATAFANGSTMETODE"] == "dig" and v.other("OPPHAV", "komm", "web"),
    ),
    (
        _UNCERTAIN_RED,
        lambda v: _uncertain(v)
        and v.other("DATAFANGSTMETODE", "dig")
        and v["OPPHAV"] not in ("komm", "web")
        and v.other("ARAVGRTYPE", "3000", "7200"),
    ),
    (
        Stroke("Svært usikker, fra kommunen eller web", MAGENTA, 0.70),
        lambda v: _uncertain(v) and v["DATAFANGSTMETODE"] == "dig" and v["OPPHAV"] in ("komm", "web"),
    ),
    (
        _COARSE,
        lambda v: _boundary(v)
        and (
            v["KLASSIFISERINGSMETODE"] == "uOrto"
            and v.between("NØYAKTIGHET", 600, 1200)
            or v["DATAFANGSTMETODE"] == "mdig"
            and (v["SYNBARHET"] == "3" or v.between("NØYAKTIGHET", 600, 1799))
        ),
    ),
    (
        Stroke("Dårlig nøyaktighet", (173, 48, 204), 0.35, DASH_DOT_DOT),
        lambda v: _plain(v) and v.between("NØYAKTIGHET", 1201, 1801),
    ),
    (
        Stroke("Fra skogkart", (0, 50, 200), 1.0, DASH_DOT),
        lambda v: _boundary(v) and v["OPPHAV"] == "skog" and v["ARAVGRTYPE"] == "4206",
    ),
    (Stroke("Mot bebyggelse", (192, 0, 0), 0.35), lambda v: v["ARAVGRTYPE"] == "5200"),
    (Stroke("Mot vann", (0, 0, 255), 0.35), lambda v: v["ARAVGRTYPE"] == "3000"),
    (Stroke("Mot ikke kartlagt", YELLOW, 0.35), lambda v: v["ARAVGRTYPE"] == "9300"),
    (Stroke("Mot samferdsel", (240, 120, 0), 0.20), lambda v: v["ARAVGRTYPE"] == "7200"),
    (_FICTIVE, lambda v: v["OBJTYPE"] == "ArealressursGrenseFiktiv" or v["NGIS-FLAGG"] == "H"),
    # Prioritet 49
    (
        Stroke("Fra kommunen eller web", YELLOW, 1.05, DOT),
        lambda v: _boundary(v) and v["OPPHAV"] in ("komm", "web"),
    ),
    # Prioritet 52
    (
        Stroke("Beregnet, svært usikker", MAGENTA, 0.75, DASH),
        lambda v: _uncertain(v) and v["DATAFANGSTMETODE"] == "gen",
    ),
    # Prioritet 90
    (
        Stroke("Kanten av kartet", (255, 147, 147), 0.10),
        lambda v: "9" in (v["LTEMA"] or "") or v["OBJTYPE"] == "KantUtsnitt" or v["ARAVGRTYPE"] == "9111",
    ),
)
_REST = Stroke("Uten tegneregel", RED, 0.10)

STROKES: tuple[Stroke, ...] = tuple(dict.fromkeys([_REST, *(stroke for stroke, _ in _CURVES)]))


def curve_strokes(group: Group) -> tuple[Stroke, ...]:
    """Strekene en grense tegnes med, den nederste først."""
    values = _values(group)
    found = dict.fromkeys(stroke for stroke, applies in _CURVES if applies(values))
    return tuple(found) or (_REST,)


@dataclass(frozen=True)
class Sign:
    """Ett tegn i signaturen til et punkt."""

    text: str
    """Tegnet i skriften. Uten tegn er det et kvadrat."""
    color: Color
    size: float = 4.0
    """I millimeter."""
    step: float = 3.0
    """Avstanden fra tegnet foran: summen av RELATIV-FORSKYVING og FORSKYVING mot øst."""
    plain: bool = False
    """Om teksten skal ha vanlig skrift."""


_SIGNS: dict[str, dict[str, Sign]] = {
    "ARTYPE": {
        "21": Sign("=", YELLOW),
        "22": Sign("5", YELLOW),
        "23": Sign("6", YELLOW),
        "30": Sign("w", YELLOW),
        "50": Sign("å", YELLOW),
        "60": Sign("1", YELLOW),
        # FYSAK bruker et tegn som ikke finnes i skriften.
        "70": Sign("Br", BLACK, plain=True),
        "80": Sign("n", BLACK),
        "81": Sign("f", BLACK),
        "82": Sign("h", BLACK),
        "11": Sign("c", (255, 0, 128)),
        "12": Sign("z", BLACK),
        "99": Sign("", MAGENTA),
    },
    "ARTRESLAG": {
        "31": Sign("*", YELLOW),
        "32": Sign("0", YELLOW),
        "33": Sign("x", YELLOW),
        "39": Sign("u", YELLOW, step=3.5),
    },
    "ARSKOGBON": {
        "15": Sign("S", YELLOW),
        "14": Sign("H", YELLOW),
        "13": Sign("M", YELLOW),
        "12": Sign("L", YELLOW),
        "11": Sign("i", YELLOW, step=1.5),
    },
    "ARGRUNNF": {
        "46": Sign("e", YELLOW),
        "45": Sign("o", YELLOW),
        "44": Sign("j", YELLOW),
        "43": Sign("g", YELLOW),
        "42": Sign("d", YELLOW),
        "41": Sign("r", YELLOW),
    },
}


def point_signs(group: Group) -> tuple[Sign, ...]:
    """Signaturen til et punkt: arealtype, treslag, bonitet og grunnforhold. Usikre er oransje."""
    return signs_for(_values(group))


def signs_for(properties: Mapping[str, str | None]) -> tuple[Sign, ...]:
    """Signaturen et punkt med disse egenskapene får."""
    values = _Values(properties)
    method = values["KLASSIFISERINGSMETODE"] or ""
    signs = []
    for name, known in _SIGNS.items():
        if (sign := known.get(values[name] or "")) is None:
            continue
        color, size = sign.color, sign.size
        if color == YELLOW and "u" in method.lower():
            color = ORANGE
        if values[name] == "11" and name == "ARTYPE" and method == "uAnnen":
            color, size = MAGENTA, 6.0
        signs.append(replace(sign, color=color, size=size))
    return tuple(signs)


@dataclass(frozen=True)
class Note:
    """Tekst ved et punkt."""

    color: Color
    height: float
    up: float
    right: float


NOTES = {
    "dato": Note((255, 179, 0), 4.0, 3.5, -2.5),
    "streng": Note(MAGENTA, 3.2, 6.0, 3.0),
    "informasjon": Note((77, 128, 255), 3.2, 6.0, 3.0),  # Samme størrelse som friteksten.
}


def point_notes(group: Group) -> dict[str, str]:
    """Tekstene ved et punkt, etter navnene i ``NOTES``. Datoen vises bare når punktet er fra kommunen eller web."""
    values = _values(group)
    return {
        "dato": (values["DATAFANGSTDATO"] or "") if values["OPPHAV"] in ("komm", "web") else "",
        "streng": values["STRENG"] or "",
        "informasjon": values["INFORMASJON"] or "",
    }


# Kontroll

CIRCLE, SQUARE, DIAMOND, LINE, SIGN = range(5)
FILL, HATCH = 5, 6

BLUE, WHITE = (0, 0, 255), (255, 255, 255)
SMALLEST = 500
"""Flater med mindre areal enn dette, i kvadratmeter, blir ikke sammenlignet."""


@dataclass(frozen=True)
class Mark:
    """En påvisning ved kontroll."""

    name: str
    """Navnet i tegnforklaringen."""
    color: Color
    shape: int
    size: float = 0.0
    """I millimeter."""
    text: str = ""
    up: float = 0.0


_FIELD, _OTHER = ("21", "22", "23"), ("30", "60")
_CHANGED_FIELD = {
    "21": Mark("Endret til fulldyrka", MAGENTA, CIRCLE, 10.0),
    "22": Mark("Endret til overflatedyrka", RED, CIRCLE, 10.0),
    "23": Mark("Endret til innmarksbeite", BLUE, CIRCLE, 10.0),
}
_NEW_FIELD = Mark("Blitt jordbruksareal", GREEN, LINE, 7.0, up=-3.0)
_LOST_FIELD = Mark("Ikke jordbruksareal nå", BLACK, LINE, 10.0, up=-3.0)
_CHECKED = Mark("Sjekket", RED, SQUARE, 6.0)
_CHECKED_HATCH = Mark("Sjekket", WHITE, HATCH)
_WRONG_SIGN = Mark("Signaturfeil", (190, 125, 255), SQUARE, 6.0)
_NODES = {
    996: Mark("Knutepunktfeil 996", MAGENTA, CIRCLE, 4.0),
    997: Mark("Knutepunktfeil 997", MAGENTA, CIRCLE, 4.0),
    998: Mark("Knutepunktfeil 998", MAGENTA, DIAMOND, 2.5),
}
_YELLOW_FILL = Mark("Annet jordbruksareal", YELLOW, FILL)
_GREEN_FILL = Mark("Nytt jordbruksareal", GREEN, FILL)
_RED_FILL = Mark("Tapt jordbruksareal", RED, FILL)
_COMPARED = ("21", "22", "23", "30", "50", "60")

_CONTROLS = frozenset(
    ["ARTYPE_VAR", "ARTYPE_NY", "ARTYPE_GML", "ARTYPE_DMK", "AREALSJEKK", "KARTID", "SJEKKET"]
    + ["SIGNATURFEIL", "SIGNATUR-FEIL", "INFO", "INNFO", "INFORMASJON"]
)

CONTROL_NOTES = {
    "dmk": Note(RED, 3.5, 6.0, 0.0),
    "arealsjekk": Note((178, 255, 255), 2.7, -9.0, -3.0),
    "areal": Note((178, 255, 255), 2.7, -13.0, -3.0),
    "kartid": Note(BLUE, 2.7, -2.0, -3.0),
    "info": Note(MAGENTA, 4.5, -5.5, 0.0),
}


@dataclass(frozen=True)
class Controls:
    marks: tuple[Mark, ...] = ()
    """Merkene ved punktet, det nederste først."""
    fills: tuple[Mark, ...] = ()
    """Det som dekker hele flaten."""
    notes: tuple[tuple[str, str], ...] = ()
    """Tekstene, etter navnene i ``CONTROL_NOTES``."""


def controls(group: Group, area: float | None = None, area_label: str = "") -> Controls:
    """Påvisningene fra en kontroll. ``area`` er arealet til en flate, i kvadratmeter."""
    names = _CONTROLS.intersection(token.name for token in group.tokens[1:] if token.kind == "name")
    if not names:
        return Controls()
    v = _values(group)
    marks: list[Mark] = []
    fills: list[Mark] = []
    now, before = v["ARTYPE"], v["ARTYPE_VAR"]
    if now in _FIELD and before in _FIELD and now != before:
        marks.append(_CHANGED_FIELD[now])
    elif now in _FIELD and v.between("ARTYPE_VAR", 30, 60):
        marks.append(_NEW_FIELD)
    elif before in _FIELD and v.between("ARTYPE", 30, 60):
        marks.append(_LOST_FIELD)
    if area is not None and area > SMALLEST:
        new, old = v["ARTYPE_NY"], v["ARTYPE_GML"]
        if new and old and new != old and (new in _FIELD or old in _FIELD):
            fills.append(_YELLOW_FILL if new in _FIELD and old in _FIELD else _GREEN_FILL if new in _FIELD else _RED_FILL)
        for code, up, name in ((new, 5.0, "Ny arealtype, nederst"), (old, 10.0, "Gammel arealtype, øverst")):
            if code in _COMPARED:
                marks.append(Mark(name, BLACK, SIGN, 5.0, _SIGNS["ARTYPE"][code].text, up))
    if "SJEKKET" in names:
        marks.append(_CHECKED)
        fills.append(_CHECKED_HATCH)
    if v.between("SIGNATURFEIL", 1, 3) or v.between("SIGNATUR-FEIL", 1, 3):
        marks.append(_WRONG_SIGN)
    notes = {
        "dmk": v["ARTYPE_DMK"],
        "arealsjekk": v["AREALSJEKK"],
        "areal": area_label if v["AREALSJEKK"] else "",
        "kartid": v["KARTID"],
        "info": "Info 1" if names & {"INFO", "INNFO"} or v["INFORMASJON"] == "1" else "",
    }
    return Controls(tuple(marks), tuple(fills), tuple((name, text) for name, text in notes.items() if text))


def node_marks(group: Group) -> list[tuple[tuple[int, int], Mark]]:
    """Stedene på en grense der FYSAK har merket en feil i nettverket."""
    return [(point.ne, _NODES[point.kp]) for point in group.points if point.kp in _NODES]
