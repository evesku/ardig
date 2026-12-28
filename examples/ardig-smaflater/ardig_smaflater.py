"""Eksempel på en utvidelse: en kontroll og et verktøy.

Kontrollen finner små flater. Verktøyet flytter representasjonspunktet i en
flate, som trengs når en grense skal flyttes forbi det.
"""

from decimal import Decimal

from ardig.builtin import number
from ardig.extensions import Check, Parameter, Registry, Tool, ToolResult
from ardig.sosi import Document, Group, SosiError
from ardig.topology import surface_area

# Bare et eksempel. Dette er ikke minstearealene i AR5-instruksen.
SMALLEST = Decimal(500)


def register(registry: Registry) -> None:
    registry.add_check(Check("smaflater", f"finn flater under {SMALLEST} m²", small_surface))
    registry.add_tool(
        Tool(
            "flytt-flatepunkt",
            "flytt representasjonspunktet i en flate",
            move_surface_point,
            (
                Parameter("flate", int, "serienummeret til flaten", pick="flate"),
                Parameter("til", number, "ny plass", count=2, labels=("NORD", "ØST"), pick="sted"),
            ),
        )
    )


def small_surface(document: Document, surface: Group):
    area = surface_area(document, surface)
    if area < SMALLEST:
        yield f"arealet er {area:.0f} m²"


def move_surface_point(document: Document, flate: int, til: list[Decimal]) -> ToolResult:
    surface = document.by_serial.get(flate)
    if surface is None or surface.name != "FLATE" or len(surface.points) != 1:
        raise SosiError(f"{flate} er ikke en flate med ett representasjonspunkt")
    (point,) = surface.points
    n, e = document.from_world(*til)
    index = document.groups.index(surface)
    changed = document.replace({index: [(point.n_token, str(n)), (point.e_token, str(e))]})
    return ToolResult(changed, (f"Flyttet representasjonspunktet i flate {flate}",))
