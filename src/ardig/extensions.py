"""Pluginer: nye verktøy, kontroller, regeltyper og spesifikasjoner.

En plugin er en funksjon ``register(registry)`` som melder inn det den
tilbyr. Installerte pakker finnes gjennom inngangspunktet ``ardig.extensions``.
Verktøyene som følger med ARDig bruker det samme API-et, se ``ardig.builtin``.

Pluginer er vanlig Python-kode og kjører med samme rettigheter som ARDig.
Bruk derfor bare pluginer du stoler på.
"""

from __future__ import annotations

import importlib.util
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from pathlib import Path
from typing import Any

from .rules import RuleFactory, Specification, SpecSource, load_specification
from .sosi import Document, Group

ENTRY_POINT = "ardig.extensions"
RESERVED = {"kontroll", "topologi", "pluginer", "utvidelser"}
PICKS: dict[str, int | None] = {"flate": 1, "kurve": 1, "sted": 2, "linje": None, "ny grense": None}
"""Det som kan velges i kartet, og ``count`` parameteren må ha.

En flate og en kurve gir serienummeret. Et sted gir nord og øst, og en linje gir
nord og øst for hvert punkt. En ny grense er en linje som tegnes over den gamle, og
endringen vises mens brukeren klikker.
"""
_NAME = re.compile(r"[a-zæøå][a-zæøå0-9_-]*")


class ExtensionError(Exception):
    """En plugin kan ikke lastes, eller den feilet mens den kjørte."""


@dataclass(frozen=True)
class Parameter:
    """En verdi verktøyet trenger. Kommandolinjen og senere skjemaer lages av denne."""

    name: str
    type: Callable[[str], Any]
    help: str
    count: int | None = 1
    """Antall verdier. None betyr én eller flere, og gir en liste."""
    labels: tuple[str, ...] = ()
    """Navn på hver av verdiene når det er flere."""
    pick: str | None = None
    """Hva brukeren kan klikke på i kartvinduet for å fylle inn verdien, se ``PICKS``."""


@dataclass(frozen=True)
class ToolResult:
    document: Document
    messages: tuple[str, ...] = ()
    registered: tuple[int, ...] = ()
    """Serienumrene til objektene som er tegnet eller vurdert på nytt. De får fotodatoen."""
    places: tuple[tuple[str, tuple[int, int]], ...] = ()
    """Det som må rettes på steder uten en flate å vise til: meldingen, og nord og øst i filens heltall."""
    then: Callable[[Document], Document] | None = None
    """En endring som gjøres etter at de nye delene har fått fotodato og andre verdier."""


@dataclass(frozen=True)
class Tool:
    """Et verktøy som lager et nytt dokument av et dokument.

    Verktøyet trenger ikke å kontrollere resultatet. Det gjør ``ardig.evaluation``.
    """

    name: str
    help: str
    run: Callable[..., ToolResult]
    parameters: tuple[Parameter, ...] = ()
    uses_specification: bool = False
    """Om ``run`` også skal få ``specification``, som er None når ingen er valgt."""
    uses_registration: bool = False
    """Om ``run`` også skal få ``registration``, med fotodatoen og de faste verdiene et nytt objekt skal ha."""


@dataclass(frozen=True)
class Check:
    """En kontroll av ett objekt om gangen, med tilgang til hele dokumentet.

    For en flate kjøres den også på nytt når en av kurvene rundt flaten endres.
    """

    name: str
    help: str
    run: Callable[[Document, Group], Iterable[str]]
    groups: frozenset[str] = frozenset({"FLATE"})


@dataclass
class Registry:
    tools: dict[str, Tool] = field(default_factory=dict)
    checks: dict[str, Check] = field(default_factory=dict)
    rule_types: dict[str, RuleFactory] = field(default_factory=dict)
    specifications: dict[str, SpecSource] = field(default_factory=dict)

    def add_tool(self, tool: Tool) -> None:
        if tool.name in RESERVED:
            raise ExtensionError(f"Navnet {tool.name} er reservert")
        names = [parameter.name for parameter in tool.parameters]
        if len(set(names)) < len(names):
            raise ExtensionError(f"Verktøyet {tool.name} har to parametere med samme navn")
        for name in names:
            _check_name(name)
        for parameter in tool.parameters:
            if parameter.pick is not None and (parameter.pick, parameter.count) not in PICKS.items():
                raise ExtensionError(f"Verktøyet {tool.name}: {parameter.name} kan ikke hentes i kartet slik")
        _add(self.tools, "Verktøyet", tool.name, tool)

    def add_check(self, check: Check) -> None:
        _add(self.checks, "Kontrollen", check.name, check)

    def add_rule_type(self, name: str, factory: RuleFactory) -> None:
        """``factory(id, objekttype, felt)`` lager en regel av feltene i YAML."""
        _add(self.rule_types, "Regeltypen", name, factory)

    def add_specification(self, name: str, source: SpecSource) -> None:
        """``source`` er en YAML-fil, som ``Path`` eller fra ``importlib.resources``."""
        _add(self.specifications, "Spesifikasjonen", name, source)

    def load_specification(self, source: str | Path) -> Specification:
        """Les en spesifikasjon med navn, eller fra en egen YAML-fil."""
        return load_specification(source, self.rule_types, self.specifications)

    def install(self, name: str, register: Callable[[Registry], None]) -> None:
        """Ta inn en plugin. Feiler den, blir ingenting av den tatt inn."""
        trial = Registry(*(dict(part) for part in self._parts()))
        try:
            register(trial)
        except Exception as error:
            raise ExtensionError(f"Pluginen {name} kunne ikke lastes: {error}") from error
        for part, new in zip(self._parts(), trial._parts()):
            part.update(new)

    def install_file(self, file: str | Path) -> None:
        """Ta inn en plugin fra en Python-fil. Koden i filen blir kjørt."""
        self.install(str(file), lambda target: _load_file(Path(file))(target))

    def _parts(self) -> tuple[dict, ...]:
        return self.tools, self.checks, self.rule_types, self.specifications


def core_registry() -> Registry:
    """Bare det som følger med ARDig."""
    from .builtin import register

    registry = Registry()
    registry.install("ardig", register)
    return registry


def load_registry(files: Iterable[str | Path] = ()) -> tuple[Registry, list[ExtensionError]]:
    """Alt som følger med ARDig, alle installerte pluginer og pluginene i ``files``.

    En installert plugin som feiler hoppes over, og feilen blir med i svaret.
    En fil som er bedt om direkte må derimot virke.
    """
    registry = core_registry()
    errors: list[ExtensionError] = []
    for point in sorted(entry_points(group=ENTRY_POINT), key=lambda point: point.name):
        try:
            registry.install(point.name, lambda target, point=point: point.load()(target))
        except ExtensionError as error:
            errors.append(error)
    for file in files:
        registry.install_file(file)
    return registry, errors


def _load_file(path: Path) -> Callable[[Registry], None]:
    if not path.is_file():
        raise ExtensionError("filen finnes ikke")
    spec = importlib.util.spec_from_file_location(f"ardig_extension_{path.stem}", path)
    if spec is None or spec.loader is None:
        raise ExtensionError("filen er ikke en Python-fil")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not callable(getattr(module, "register", None)):
        raise ExtensionError("filen mangler funksjonen register(registry)")
    return module.register


def _add(target: dict[str, Any] | Mapping[str, Any], kind: str, name: str, value: Any) -> None:
    _check_name(name)
    if name in target:
        raise ExtensionError(f"{kind} {name} finnes fra før")
    target[name] = value


def _check_name(name: str) -> None:
    if not _NAME.fullmatch(name):
        raise ExtensionError(f"Navnet «{name}» må ha små bokstaver, tall og bindestrek")
