"""Eksempel på en utvidelse: en kontroll og et verktøy.

Kontrollen finner små flater. Verktøyet flytter representasjonspunktet i en
flate, som trengs når en grense skal flyttes forbi det.
"""

from decimal import Decimal

from ardig.builtin import number
from ardig.extensions import Check, Parameter, Registry, Tool, ToolResult
from ardig.sosi import Document, Group, SosiError
from ardig.topology import ring_coordinates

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
                Parameter("flate", int, "serienummeret til flaten"),
                Parameter("til", number, "ny plass", count=2, labels=("NORD", "ØST")),
            ),
        )
    )


def small_surface(document: Document, surface: Group):
    outer, *holes = (ring_area(ring_coordinates(document, ring)) for ring in surface.rings)
    area = Decimal(outer - sum(holes)) / 2 * document.unit**2
    if area < SMALLEST:
        yield f"arealet er {area:.0f} m²"


def ring_area(ring) -> int:
    """Det dobbelte arealet, i filens egne enheter."""
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:])))


def move_surface_point(document: Document, flate: int, til: list[Decimal]) -> ToolResult:
    surface = document.by_serial.get(flate)
    if surface is None or surface.name != "FLATE" or len(surface.points) != 1:
        raise SosiError(f"{flate} er ikke en flate med ett representasjonspunkt")
    (point,) = surface.points
    n, e = document.from_world(*til)
    index = document.groups.index(surface)
    changed = document.replace({index: [(point.n_token, str(n)), (point.e_token, str(e))]})
    return ToolResult(changed, (f"Flyttet representasjonspunktet i flate {flate}",))
