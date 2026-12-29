"""Tegnereglene i FYSAK for AR5-data uten flater.

Reglene er skrevet av etter kommandofilen AR5_bearbeiding for FYSAK L7. Den
tegner et objekt én gang for hver regel som passer, i rekkefølge etter
prioritet, så brede streker kan ligge under smale. Det gjør ARDig også.

To ting i kommandofilen er tolket: ``!=`` passer ikke når egenskapen mangler, og
antall prikker foran navnet har ingenting å si. Reglene for kontroll etter
overlay, med for eksempel ARTYPE_NY og SIGNATURFEIL, er ikke med.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .sosi import COORDINATE_NAMES, Group, unquote

FONT = "ARsymboler"
"""Skriften med symbolene. NIBIO har den til nedlasting."""
FONT_PAGE = (
    "https://nibio.no/tema/jord/arealressurser/arealressurskart-ar5/ajourhold-av-ar5/"
    "kontinuerlig-ajourhold/kokeb%C3%B8ker-for-kontinuerlig-ajourhold"
)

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


def _values(group: Group) -> _Values:
    values, name = _Values(), ""
    for token in group.tokens[1:]:
        if token.kind == "name":
            name = token.name
            if name in COORDINATE_NAMES:
                break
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

    code: int
    """Tegnet i skriften, eller -1 for et kvadrat."""
    short: str
    """Forkortelsen som vises når skriften mangler."""
    color: Color
    size: float = 4.0
    """I millimeter."""
    step: float = 3.0
    """Avstanden fra tegnet foran."""
    up: float = 0.0
    """Hvor mye tegnet er løftet."""


_SIGNS: dict[str, dict[str, Sign]] = {
    "ARTYPE": {
        "21": Sign(61, "Fd", YELLOW),
        "22": Sign(53, "Od", YELLOW),
        "23": Sign(54, "Ib", YELLOW),
        "30": Sign(119, "Sk", YELLOW),
        "50": Sign(229, "Åf", YELLOW),
        "60": Sign(49, "My", YELLOW),
        "70": Sign(124, "Br", BLACK),
        "80": Sign(110, "Va", BLACK),
        "81": Sign(102, "Fv", BLACK),
        "82": Sign(104, "Ha", BLACK),
        "11": Sign(99, "Be", (255, 0, 128)),
        "12": Sign(122, "Sf", BLACK),
        "99": Sign(-1, "", MAGENTA),
    },
    "ARTRESLAG": {
        "31": Sign(42, "Ba", YELLOW),
        "32": Sign(48, "La", YELLOW),
        "33": Sign(120, "Bl", YELLOW),
        "39": Sign(117, "Ut", YELLOW, step=4.0, up=-0.5),
    },
    "ARSKOGBON": {
        "15": Sign(83, "S", YELLOW),
        "14": Sign(72, "H", YELLOW),
        "13": Sign(77, "M", YELLOW),
        "12": Sign(76, "L", YELLOW),
        "11": Sign(105, "i", YELLOW, up=-1.5),
    },
    "ARGRUNNF": {
        "46": Sign(101, "ko", YELLOW),
        "45": Sign(111, "or", YELLOW),
        "44": Sign(106, "jo", YELLOW),
        "43": Sign(103, "gr", YELLOW),
        "42": Sign(100, "fj", YELLOW),
        "41": Sign(114, "bl", YELLOW),
    },
}


def point_signs(group: Group) -> tuple[Sign, ...]:
    """Signaturen til et punkt: arealtype, treslag, bonitet og grunnforhold. Usikre er oransje."""
    values = _values(group)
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
        signs.append(Sign(sign.code, sign.short, color, size, sign.step, sign.up))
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
    "streng": Note(MAGENTA, 2.8, 6.0, 3.0),
    "informasjon": Note((77, 128, 255), 2.7, 6.0, 3.0),
}


def point_notes(group: Group) -> dict[str, str]:
    """Tekstene ved et punkt, etter navnene i ``NOTES``. Datoen vises bare når punktet er fra kommunen eller web."""
    values = _values(group)
    return {
        "dato": (values["DATAFANGSTDATO"] or "") if values["OPPHAV"] in ("komm", "web") else "",
        "streng": values["STRENG"] or "",
        "informasjon": values["INFORMASJON"] or "",
    }
