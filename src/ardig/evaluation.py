"""Kontroll av et dokument, og av det et verktøy har endret.

Her møtes de tre delene av ARDig: et verktøy endrer dokumentet, og flatene,
reglene i spesifikasjonen og kontrollene fra pluginer vurderer resultatet.
Grupper som ikke er endret deles mellom dokumentene, så det er billig å finne ut
hva som må kontrolleres på nytt.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from .extensions import ExtensionError, Registry, ToolResult
from .newparts import register_changes
from .properties import registration_values
from .rules import Specification
from .sosi import REMOVED, Document, SosiError
from .topology import EditRejected, Problem, check_surface, same_outline


FAILURES = (EditRejected, SosiError, ExtensionError)
"""Det som kan gå galt når et verktøy kjøres. Dokumentet er da urørt."""


@dataclass(frozen=True)
class Evaluation:
    geometry: tuple[Problem, ...]
    """Flater med ugyldig geometri eller brutte relasjoner."""
    rules: tuple[Problem, ...]
    """Brudd på reglene i spesifikasjonen."""
    findings: tuple[Problem, ...]
    """Veiledende regler og kontroller fra pluginer. De er til opplysning og stopper ingenting."""


@dataclass(frozen=True)
class ToolRun:
    document: Document
    messages: tuple[str, ...]
    new: Evaluation
    """Det som er galt etter verktøyet, og som ikke var galt før."""
    changed: Evaluation
    """Alt som er galt med objektene verktøyet påvirket."""
    affected: frozenset[int] | None
    """Numrene på gruppene verktøyet påvirket. None betyr at alle kan være påvirket."""
    places: tuple[tuple[str, tuple[int, int]], ...] = ()
    """Det som må rettes på steder uten en flate å vise til, se ``ToolResult``."""


def evaluate(
    document: Document,
    registry: Registry,
    specification: Specification | None = None,
    only: Iterable[int] | None = None,
) -> Evaluation:
    """Kontroller hele dokumentet, eller bare gruppene med numrene i ``only``."""
    geometry: list[Problem] = []
    rules: list[Problem] = []
    findings: list[Problem] = []
    for index in range(len(document.groups)) if only is None else sorted(only):
        if index >= len(document.groups):
            continue  # gruppen finnes bare i det andre dokumentet
        group = document.groups[index]
        if group.name == "FLATE":
            geometry += check_surface(document, index)
        if specification:
            for problem in specification.check_group(document, group):
                (findings if problem.advisory else rules).append(problem)
        for check in registry.checks.values():
            if group.name in check.groups:
                try:
                    messages = list(check.run(document, group))
                except SosiError:
                    # Ødelagt geometri er alt meldt over.
                    continue
                except Exception as error:
                    raise ExtensionError(f"Kontrollen {check.name} feilet på {group}: {error!r}") from error
                findings += [Problem(check.name, str(group), message) for message in messages]
    return Evaluation(tuple(geometry), tuple(rules), tuple(findings))


def sketch_tool(
    registry: Registry,
    name: str,
    document: Document,
    values: Mapping[str, Any],
    specification: Specification | None = None,
    registration: Mapping[str, str] | None = None,
) -> ToolResult:
    """Kjør et verktøy uten å kontrollere resultatet. Det er raskere, og bare til visning."""
    tool = registry.tools[name]
    arguments = {key.replace("-", "_"): value for key, value in values.items()}
    if tool.uses_specification:
        arguments["specification"] = specification
    if tool.uses_registration:
        arguments["registration"] = registration or {}
    try:
        return tool.run(document, **arguments)
    except (SosiError, EditRejected, ExtensionError):
        raise
    except Exception as error:
        raise ExtensionError(f"Verktøyet {name} feilet: {error!r}") from error


def run_tool(
    registry: Registry,
    name: str,
    document: Document,
    values: Mapping[str, Any],
    specification: Specification | None = None,
    photo_date: date | None = None,
    registration: Mapping[str, str] | None = None,
    more: Sequence[Mapping[str, Any]] = (),
    finish: Callable[[Document, Document], Document] | None = None,
) -> ToolRun:
    """Kjør et verktøy og kontroller det som ble påvirket.

    Gir EditRejected hvis verktøyet lager en ny feil i geometrien. Regelbrudd og
    funn følger med i svaret, så den som kaller kan bestemme.

    Med ``photo_date`` får objektene som er registrert på nytt denne datoen, i
    egenskapene spesifikasjonen nevner. ``registration`` er verdier for
    egenskapene under ``registrering``, og settes på de samme objektene. Er bare en
    del av en grense ny, deles grensen, og bare den nye delen får verdiene.

    Med ``more`` kjøres verktøyet en gang til for hvert sett med verdier, og alt
    kontrolleres og angres samlet.

    ``finish`` får dokumentet før og etter verktøyet, og kan gjøre mer i samme steg.
    """
    values_to_set = registration_values(specification, photo_date, registration or {})
    after, messages, registered, places, later = document, [], [], [], []
    for step in (values, *more):
        result = sketch_tool(registry, name, after, step, specification, values_to_set)
        after = result.document
        messages += result.messages
        registered += result.registered
        places += result.places
        later += [result.then] if result.then else []
    if values_to_set:
        drawn = specification.redrawn if specification else {}
        after = register_changes(document, after, registered, values_to_set, drawn)
    for change in later:
        after = change(after)
    if finish:
        after = finish(document, after)
    affected = affected_groups(document, after)
    if affected is None:
        old = evaluate(document, registry, specification)
        new = evaluate(after, registry, specification)
    else:
        for index, problems in document.known_problems.items():
            if index not in affected or same_outline(document, after, index):
                after.known_problems.setdefault(index, problems)
        old = evaluate(document, registry, specification, affected)
        new = evaluate(after, registry, specification, affected)

    # Teksten i en melding kan ha tall som endrer seg, så feilen kjennes på koden.
    difference = Evaluation(
        geometry=_not_in(new.geometry, old.geometry),
        rules=tuple(problem for problem in new.rules if problem not in old.rules),
        findings=_not_in(new.findings, old.findings),
    )
    if difference.geometry:
        raise EditRejected(list(difference.geometry))
    return ToolRun(
        after,
        tuple(messages),
        difference,
        new,
        None if affected is None else frozenset(affected),
        tuple(places),
    )


def affected_groups(before: Document, after: Document) -> set[int] | None:
    """Numrene på gruppene som er endret, lagt til eller fjernet, og på flatene som kan være påvirket.

    Det er flatene rundt endrede kurver, og naboene til endrede flater. Nye
    grupper står rett før .SLUTT, så et nummer kan mangle i det ene dokumentet.

    None betyr at grupper er byttet om, så alt må kontrolleres.
    """
    changed: set[int] = set()
    for index, (old, new) in enumerate(zip(before.groups[:-1], after.groups[:-1])):
        if old is not new:
            if REMOVED not in (old, new) and (old.name, old.serial) != (new.name, new.serial):
                return None
            if old != new:
                changed.add(index)
    ends = sorted((len(before.groups) - 1, len(after.groups) - 1))
    changed.update(range(*ends))
    if before.groups[-1] != after.groups[-1]:
        changed.add(ends[1])
    surfaces: set[int] = set()
    for document in (before, after):
        for index in changed:
            if index >= len(document.groups):
                continue
            group = document.groups[index]
            curves = {abs(ref) for ring in group.rings for ref in ring} or {group.serial}
            for curve in curves:
                surfaces.update(document.surfaces_by_curve.get(curve, ()))
    return changed | surfaces


def _not_in(new: tuple[Problem, ...], old: tuple[Problem, ...]) -> tuple[Problem, ...]:
    known = {(problem.code, problem.group) for problem in old}
    return tuple(problem for problem in new if (problem.code, problem.group) not in known)
