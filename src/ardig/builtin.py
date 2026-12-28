"""Verktøyene, regeltypene og spesifikasjonene som følger med ARDig.

De meldes inn på samme måte som i en utvidelse, og er en mal for nye.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from .extensions import Parameter, Registry, Tool, ToolResult
from .properties import set_properties
from .rules import BUILT_IN_RULE_TYPES, built_in_specifications
from .sosi import Document, SosiError
from .topology import move_point


def number(text: str) -> Decimal:
    """Et tall fra kommandolinjen."""
    try:
        value = Decimal(text)
    except InvalidOperation:
        value = Decimal("NaN")
    if not value.is_finite():
        raise ValueError(f"{text} er ikke et tall")
    return value


def register(registry: Registry) -> None:
    registry.add_tool(
        Tool(
            "flytt",
            "flytt et punkt på en grense",
            move,
            (
                Parameter("kurve", int, "serienummeret til kurven"),
                Parameter("punkt", int, "punktnummer på kurven, fra 1"),
                Parameter("til", number, "ny plass", count=2, labels=("NORD", "ØST")),
            ),
        )
    )
    registry.add_tool(
        Tool(
            "endre",
            "endre egenskaper på et objekt",
            edit,
            (
                Parameter("objekt", int, "serienummeret til objektet"),
                Parameter("sett", str, "nye verdier", count=None, labels=("NAVN=VERDI",)),
            ),
        )
    )
    for name, factory in BUILT_IN_RULE_TYPES.items():
        registry.add_rule_type(name, factory)
    for name, source in built_in_specifications().items():
        registry.add_specification(name, source)


def move(document: Document, kurve: int, punkt: int, til: list[Decimal]) -> ToolResult:
    result = move_point(document, kurve, punkt - 1, document.from_world(*til))
    messages = [
        f"Flyttet på kurver: {_list(result.curves)}",
        f"Berørte flater: {_list(result.surfaces)}",
    ]
    if result.points_left:
        messages.append(f"Punktobjekter på gammel plass, ikke flyttet: {_list(result.points_left)}")
    if result.area_extended:
        messages.append("OMRÅDE i filhodet er utvidet")
    return ToolResult(result.document, tuple(messages))


def edit(document: Document, objekt: int, sett: list[str]) -> ToolResult:
    values: dict[str, str] = {}
    for pair in sett:
        name, equals, value = pair.partition("=")
        if not name or not equals:
            raise SosiError(f"{pair} må skrives som NAVN=VERDI")
        if name in values:
            raise SosiError(f"{name} er oppgitt flere ganger")
        values[name] = value
    return ToolResult(set_properties(document, objekt, values).document)


def _list(serials: tuple[int, ...]) -> str:
    return ", ".join(map(str, serials)) or "ingen"
