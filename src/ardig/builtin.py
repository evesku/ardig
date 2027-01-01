"""Verktøyene, regeltypene og spesifikasjonene som følger med ARDig.

De meldes inn på samme måte som i en plugin, og er en mal for nye.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal, InvalidOperation

from .copying import copy_properties
from .extensions import Parameter, Registry, Tool, ToolResult
from .details import add_property, edit_properties, set_details
from .faults import join_ends
from .form import dissolve_surfaces, form_surface, form_surfaces
from .island import add_surface
from .loose import add_boundary, add_point, delete_objects, move_area_point
from .merge import merge_surfaces
from .properties import free_text, set_free_text, set_properties
from .redraw import redraw_boundary
from .repair import NODE, Step, apply_steps, parse_step
from .newparts import join_boundaries
from .node import find_crossing, remove_node, set_node
from .rules import BUILT_IN_RULE_TYPES, NewBoundary, Specification, built_in_specifications
from .sosi import Document, SosiError
from .split import add_vertex, split_boundary, split_surface
from .topology import CURVES, move_point, remove_point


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
            "fjern-punkt",
            "fjern et punkt på en grense",
            remove,
            (
                Parameter("kurve", int, "serienummeret til kurven"),
                Parameter("punkt", int, "punktnummer på kurven, fra 1"),
            ),
        )
    )
    registry.add_tool(
        Tool(
            "del-grense",
            "del en grense i to, uten å endre flatene",
            divide_boundary,
            (
                Parameter("kurve", int, "serienummeret til kurven"),
                Parameter("sted", number, "stedet på grensen", count=2, labels=("NORD", "ØST")),
            ),
        )
    )
    registry.add_tool(
        Tool(
            "del-grense-løs",
            "del en grense i to uten knutepunkt, så endene kan flyttes for seg",
            divide_loose,
            (
                Parameter("kurve", int, "serienummeret til kurven"),
                Parameter("sted", number, "stedet på grensen", count=2, labels=("NORD", "ØST")),
            ),
        )
    )
    registry.add_tool(
        Tool(
            "slå-sammen-grenser",
            "slå sammen to grenser som møtes ende mot ende",
            join_two,
            (Parameter("sted", number, "stedet der de møtes", count=2, labels=("NORD", "ØST")),),
        )
    )
    registry.add_tool(
        Tool(
            "sett-knutepunkt",
            "sett knutepunkt der grenser krysser hverandre",
            add_crossing_node,
            (Parameter("sted", number, "krysset", count=2, labels=("NORD", "ØST")),),
        )
    )
    registry.add_tool(
        Tool(
            "fjern-knutepunkt",
            "slå grensene sammen tvers over et knutepunkt",
            drop_node,
            (Parameter("sted", number, "knutepunktet", count=2, labels=("NORD", "ØST")),),
        )
    )
    registry.add_tool(
        Tool(
            "legg-til-punkt",
            "sett inn et punkt på en grense",
            insert,
            (
                Parameter("kurve", int, "serienummeret til kurven"),
                Parameter("sted", number, "stedet på grensen", count=2, labels=("NORD", "ØST")),
            ),
        )
    )
    registry.add_tool(
        Tool(
            "endre",
            "endre egenskaper på ett eller flere objekter",
            edit,
            (
                Parameter("objekt", int, "serienumrene til objektene", count=None),
                Parameter("sett", str, "nye verdier", count=None, labels=("NAVN=VERDI",)),
            ),
            uses_specification=True,
        )
    )
    registry.add_tool(
        Tool(
            "streng",
            "skriv en fritekst på flater, til kontrollen i produksjonen",
            write_text,
            (
                Parameter("objekt", int, "serienumrene til flatene", count=None),
                Parameter("tekst", str, "friteksten, eller tom tekst for å fjerne den"),
            ),
            uses_specification=True,
        )
    )
    registry.add_tool(
        Tool(
            "påkrevd",
            "sett påkrevde egenskaper og informasjon, også der de mangler",
            write_details,
            (
                Parameter("objekt", int, "serienumrene til objektene", count=None),
                Parameter("sett", str, "nye verdier", count=None, labels=("NAVN=VERDI",)),
            ),
            uses_specification=True,
        )
    )
    registry.add_tool(
        Tool(
            "rediger",
            "endre eller fjern en hvilken som helst egenskap som står i filen",
            write_properties,
            (
                Parameter("objekt", int, "serienumrene til objektene", count=None),
                Parameter("sett", str, "nye verdier, tomt for å fjerne", count=None, labels=("NAVN=VERDI",)),
            ),
        )
    )
    registry.add_tool(
        Tool(
            "ny-egenskap",
            "legg til en egenskap med et hvilket som helst navn",
            new_property,
            (
                Parameter("objekt", int, "serienumrene til objektene", count=None),
                Parameter("navn", str, "navnet, som NAVN eller OVER.NAVN for en underegenskap"),
                Parameter("verdi", str, "verdien"),
            ),
        )
    )
    registry.add_tool(
        Tool(
            "del",
            "del en flate langs en linje",
            split,
            (
                Parameter("flate", int, "serienummeret til flaten"),
                Parameter("linje", number, "punktene på linjen", count=None, labels=("NORD ØST",)),
            ),
            uses_specification=True,
        )
    )
    registry.add_tool(
        Tool(
            "slå-sammen",
            "slå sammen to naboflater",
            merge,
            (
                Parameter("flate", int, "serienummeret til flaten som beholder egenskapene"),
                Parameter("med", int, "serienummeret til flaten som fjernes"),
            ),
            uses_specification=True,
        )
    )
    registry.add_tool(
        Tool(
            "tegn-om",
            "tegn en del av en grense på nytt",
            redraw,
            (
                Parameter(
                    "linje", number, "den nye grensen, tegnet over den gamle", count=None, labels=("NORD ØST",)
                ),
            ),
        )
    )
    registry.add_tool(
        Tool(
            "ny-flate",
            "tegn en ny flate over dem som finnes",
            island,
            (
                Parameter("linje", number, "punktene rundt den nye flaten", count=None, labels=("NORD ØST",)),
            ),
            uses_specification=True,
        )
    )
    registry.add_tool(
        Tool(
            "kopier",
            "kopier egenskaper fra en gruppe til andre, også mellom punkt, kurver og flater",
            copy,
            (
                Parameter("fra", int, "serienummeret til gruppen det kopieres fra"),
                Parameter("til", int, "serienumrene til gruppene som får verdiene", count=None),
                Parameter("egenskap", str, "navnene på egenskapene", count=None, labels=("NAVN",)),
            ),
            uses_specification=True,
        )
    )
    registry.add_tool(Tool("dann-flater", "dann flater av grenser og punkt med egenskaper", form))
    registry.add_tool(Tool("fjern-flater", "gjør flatene om til punkt med de samme egenskapene", dissolve))
    registry.add_tool(
        Tool(
            "dann-flate",
            "dann flaten rundt ett sted, av punktet i området",
            form_one,
            (Parameter("sted", number, "et sted inne i området", count=2, labels=("NORD", "ØST")),),
        )
    )
    registry.add_tool(
        Tool(
            "fjern-flate",
            "gjør valgte flater om til punkt",
            dissolve_some,
            (Parameter("flate", int, "serienumrene til flatene", count=None),),
        )
    )
    registry.add_tool(
        Tool(
            "knytt",
            "knytt sammen de løse endene nær et sted",
            join,
            (
                Parameter("sted", number, "stedet", count=2, labels=("NORD", "ØST")),
                Parameter("avstand", number, "hvor langt fra stedet endene kan ligge, i meter"),
            ),
        )
    )
    registry.add_tool(
        Tool(
            "rett-topologi",
            "utfør rettinger som kontrollen topologi foreslår",
            repair,
            (Parameter("retting", parse_step, "stegene, slik kontrollen skriver dem", count=None, labels=("STEG",)),),
        )
    )
    registry.add_tool(
        Tool(
            "ny-grense",
            "tegn en grense der flatene ikke er dannet",
            boundary,
            (Parameter("linje", number, "punktene på grensen", count=None, labels=("NORD ØST",)),),
            uses_specification=True,
            uses_registration=True,
        )
    )
    registry.add_tool(
        Tool(
            "nytt-punkt",
            "sett et punkt med egenskaper der flatene ikke er dannet",
            point,
            (
                Parameter("sted", number, "plassen", count=2, labels=("NORD", "ØST")),
                Parameter("sett", str, "egenskapene", count=None, labels=("NAVN=VERDI",)),
            ),
            uses_specification=True,
            uses_registration=True,
        )
    )
    registry.add_tool(
        Tool(
            "flytt-punkt",
            "flytt et punkt med egenskaper",
            shift,
            (
                Parameter("punkt", int, "serienummeret til punktet"),
                Parameter("til", number, "ny plass", count=2, labels=("NORD", "ØST")),
            ),
        )
    )
    registry.add_tool(
        Tool(
            "slett",
            "slett grenser og punkt som ikke hører til en flate",
            delete,
            (Parameter("objekt", int, "serienumrene til objektene", count=None),),
        )
    )
    for name, factory in BUILT_IN_RULE_TYPES.items():
        registry.add_rule_type(name, factory)
    for name, source in built_in_specifications().items():
        registry.add_specification(name, source)


def move(document: Document, kurve: int, punkt: int, til: list[Decimal]) -> ToolResult:
    to = document.from_world(*til)
    result = move_point(document, kurve, punkt - 1, to)
    messages = [
        f"Flyttet på kurver: {_list(result.curves)}",
        f"Berørte flater: {_list(result.surfaces)}",
    ]
    if result.points_left:
        messages.append(f"Punktobjekter på gammel plass, ikke flyttet: {_list(result.points_left)}")
    if result.area_extended:
        messages.append("OMRÅDE i filhodet er utvidet")
    knit = None
    others = (document.groups[i] for i in document.groups_at(to))
    if any(curve.name in CURVES and curve.serial not in result.curves for curve in others):
        # Grensene får et felles knutepunkt, så de som går gjennom punktet deles der.
        def knit(moved: Document) -> Document:
            return apply_steps(moved, [Step(NODE, to)])

        try:
            knit(result.document)
        except SosiError as error:
            messages.append(f"Ikke delt i knutepunktet. {error}")
            knit = None
        else:
            messages.append("Knyttet til nabogrensen")
    return ToolResult(result.document, tuple(messages), result.curves, then=knit)


def edit(
    document: Document, objekt: int | list[int], sett: list[str], specification: Specification | None = None
) -> ToolResult:
    values = _values(sett)
    serials = (objekt,) if isinstance(objekt, int) else tuple(objekt)
    return ToolResult(set_properties(document, serials, values, specification).document, registered=serials)


def write_text(
    document: Document, objekt: list[int], tekst: str, specification: Specification | None
) -> ToolResult:
    """Flatene er ikke vurdert på nytt, så de får ikke fotodatoen."""
    if not specification or not specification.free_text:
        raise SosiError("Fritekst krever en spesifikasjon med fritekst")
    return ToolResult(set_free_text(document, objekt, specification.free_text, tekst))


def write_details(
    document: Document, objekt: list[int], sett: list[str], specification: Specification | None
) -> ToolResult:
    """Bare det brukeren har valgt blir satt, så objektene får ikke fotodatoen i tillegg."""
    if not specification or not specification.required:
        raise SosiError("Krever en spesifikasjon med påkrevde egenskaper")
    return ToolResult(set_details(document, objekt, _values(sett), specification))


def copy(
    document: Document, fra: int, til: list[int], egenskap: list[str], specification: Specification | None
) -> ToolResult:
    """Verdiene blir som på kilden, så objektene får ikke fotodatoen i tillegg."""
    return ToolResult(copy_properties(document, fra, til, egenskap, specification))


def write_properties(document: Document, objekt: list[int], sett: list[str]) -> ToolResult:
    """Som ``write_details``, men for alt som står i filen, og uten å kontrollere verdien."""
    return ToolResult(edit_properties(document, objekt, _values(sett)))


def new_property(document: Document, objekt: list[int], navn: str, verdi: str) -> ToolResult:
    return ToolResult(add_property(document, objekt, navn, verdi))


def split(
    document: Document,
    flate: int,
    linje: list[Decimal],
    specification: Specification | None,
    klasse: Mapping[str, str] | None = None,
) -> ToolResult:
    """Den minste delen får egenskapene i ``klasse``, som kartvinduet bruker."""
    line = _line(document, linje)
    result = split_surface(document, flate, line, _new_boundary(document, flate, specification))
    return ToolResult(
        _with_class(result.document, result.surfaces[-1], klasse),
        (f"Flate {flate} er delt i {_list(result.surfaces)}", f"Nye grenser: {_list(result.boundaries)}"),
        (*result.surfaces, *result.boundaries),
    )


def remove(document: Document, kurve: int, punkt: int) -> ToolResult:
    result = remove_point(document, kurve, punkt - 1)
    messages = [f"Punktet er fjernet fra kurve {_list(result.curves)}", f"Berørte flater: {_list(result.surfaces)}"]
    if result.points_left:
        messages.append(f"Punktobjekter på stedet, ikke flyttet: {_list(result.points_left)}")
    return ToolResult(result.document, tuple(messages), result.curves)


def divide_boundary(document: Document, kurve: int, sted: list[Decimal]) -> ToolResult:
    return _divide(document, kurve, sted, loose=False)


def divide_loose(document: Document, kurve: int, sted: list[Decimal]) -> ToolResult:
    return _divide(document, kurve, sted, loose=True)


def _divide(document: Document, kurve: int, sted: list[Decimal], loose: bool) -> ToolResult:
    place = document.from_world(*sted)
    result = split_boundary(document, kurve, place, loose)
    first, second = (result.document.by_serial[serial].coordinates for serial in result.curves)
    shared = {first[0], first[-1]} & {second[0], second[-1]}
    if min(max(abs(a - b) for a, b in zip(node, place)) for node in shared) * document.unit > 1:
        raise SosiError(f"Stedet ligger ikke på kurve {kurve}")
    messages = [f"Grensen er delt i kurve {_list(result.curves)}"]
    if loose:
        messages = [f"Kurve {_list(result.curves)} har hver sin løse ende"]
    if result.surfaces:
        messages.append(f"Flatene er de samme: {_list(result.surfaces)}")
    return ToolResult(result.document, tuple(messages), result.curves[:1])


def join_two(document: Document, sted: list[Decimal]) -> ToolResult:
    result, serial = join_boundaries(document, document.from_world(*sted))
    return ToolResult(result, (f"Grensene er slått sammen til kurve {serial}",), (serial,))


def add_crossing_node(document: Document, sted: list[Decimal]) -> ToolResult:
    place = find_crossing(document, document.from_world(*sted), float(1 / document.unit))
    if place is None:
        raise SosiError("Her krysser ingen grenser uten knutepunkt")
    result, parts = set_node(document, place)
    return ToolResult(result, (f"Knutepunkt satt. Grensene er kurve {_list(parts)}",), parts[:1])


def drop_node(document: Document, sted: list[Decimal]) -> ToolResult:
    result, serials = remove_node(document, document.from_world(*sted))
    return ToolResult(result, (f"Knutepunktet er fjernet. Grensene er kurve {_list(serials)}",), serials[:1])


def insert(document: Document, kurve: int, sted: list[Decimal]) -> ToolResult:
    place = document.from_world(*sted)
    result = add_vertex(document, kurve, place)
    new = set(result.by_serial[kurve].coordinates) - set(document.by_serial[kurve].coordinates)
    if any(max(abs(a - b) for a, b in zip(node, place)) * document.unit > 1 for node in new):
        raise SosiError(f"Stedet ligger ikke på kurve {kurve}")
    return ToolResult(result, (f"Punktet er satt inn på kurve {kurve}",), (kurve,))


def merge(document: Document, flate: int, med: int, specification: Specification | None) -> ToolResult:
    result = merge_surfaces(document, flate, med)
    messages = [f"Flate {med} er slått sammen med {flate}", f"Fjernede grenser: {_list(result.removed[1:])}"]
    if text := _text(document, med, specification):
        messages.append(f"{specification.free_text.property} på flaten som ble fjernet: «{text}»")
    return ToolResult(result.document, tuple(messages), (flate,))


EXTENDED = "Forlenget kurve"


def redraw(document: Document, linje: list[Decimal]) -> ToolResult:
    result = redraw_boundary(document, _line(document, linje))
    if result.extended:
        # Grensen er den samme, så den får ikke ny dato og blir ikke delt.
        return ToolResult(result.document, (f"{EXTENDED} {_list(result.curves)}",))
    messages = [f"Tegnet om kurve {_list(result.curves)}"]
    if result.adjusted:
        messages.append(f"Tilpasset kurve {_list(result.adjusted)}")
    messages.append(f"Berørte flater: {_list(result.surfaces)}")
    if result.points_left:
        messages.append(f"Punktobjekter på gammel plass, ikke flyttet: {_list(result.points_left)}")
    return ToolResult(result.document, tuple(messages), result.curves)


def island(
    document: Document,
    linje: list[Decimal],
    specification: Specification | None,
    klasse: Mapping[str, str] | None = None,
) -> ToolResult:
    """Den nye flaten får egenskapene i ``klasse``, som kartvinduet bruker."""
    result = add_surface(
        document,
        _line(document, linje),
        lambda surface: _new_boundary(document, surface.serial, specification),
    )
    messages = [f"Ny flate {result.surface}", f"Nye grenser: {_list(result.boundaries)}"]
    if result.kept:
        messages.append(f"Urørte flater innenfor linjen: {_list(result.kept)}")
    new = result.document
    if _text(new, result.surface, specification):
        # Teksten gjelder flaten den nye er tegnet i, og den har den fortsatt.
        new = set_free_text(new, [result.surface], specification.free_text, "")
    return ToolResult(
        _with_class(new, result.surface, klasse),
        tuple(messages),
        (result.surface, *result.boundaries),
    )


def form(document: Document) -> ToolResult:
    result = form_surfaces(document)
    messages = [f"{_count(len(result.formed), 'flate')} er dannet"]
    if result.cut:
        messages.append(f"{_count(len(result.cut), 'grense')} er delt der de møter andre")
    messages += (f"{place.message}, ved {_place(document, place.ne)}" for place in result.places)
    return ToolResult(result.document, tuple(messages), places=tuple((p.message, p.ne) for p in result.places))


def dissolve(document: Document) -> ToolResult:
    result, serials = dissolve_surfaces(document)
    return ToolResult(result, (f"{_count(len(serials), 'flate')} er gjort om til punkt",))


def form_one(document: Document, sted: list[Decimal]) -> ToolResult:
    result, serial, cut = form_surface(document, document.from_world(*sted))
    messages = [f"Flate {serial} er dannet"]
    if cut:
        messages.append(f"{_count(len(cut), 'grense')} er delt der de møter andre")
    return ToolResult(result, tuple(messages))


def dissolve_some(document: Document, flate: list[int]) -> ToolResult:
    result, serials = dissolve_surfaces(document, set(flate))
    return ToolResult(result, (f"Flate {_list(serials)} er gjort om til punkt",))


def join(document: Document, sted: list[Decimal], avstand: Decimal) -> ToolResult:
    north, east = document.from_world(*sted)
    steps = join_ends(document, (north, east), avstand)
    count = len(steps) - 1
    return ToolResult(apply_steps(document, steps), (f"Knyttet sammen {count} {'ende' if count == 1 else 'ender'}",))


def repair(document: Document, retting: list[Step]) -> ToolResult:
    return ToolResult(apply_steps(document, retting))


def boundary(
    document: Document,
    linje: list[Decimal],
    specification: Specification | None,
    registration: Mapping[str, str],
) -> ToolResult:
    if not specification or not specification.new_boundary:
        raise SosiError("En ny grense krever en spesifikasjon med ny_grense")
    result = add_boundary(document, _line(document, linje), specification.new_boundary, registration)
    messages = [f"Ny grense: {_list(result.boundaries)}"]
    if result.cut:
        messages.append(f"Delte grenser: {_list(result.cut)}")
    return ToolResult(result.document, (*messages, *_without_date(specification, registration)), result.boundaries)


def point(
    document: Document,
    sted: list[Decimal],
    sett: list[str],
    specification: Specification | None,
    registration: Mapping[str, str],
) -> ToolResult:
    if not specification or not specification.new_point:
        raise SosiError("Et nytt punkt krever en spesifikasjon med nytt_punkt")
    properties = {**specification.new_point, **registration, **_values(sett)}
    if "ARTYPE" not in properties:
        raise SosiError("Et nytt punkt må ha ARTYPE")
    result, serial = add_point(document, document.from_world(*sted), properties)
    return ToolResult(result, (f"Nytt punkt {serial}", *_without_date(specification, registration)), (serial,))


def shift(document: Document, punkt: int, til: list[Decimal]) -> ToolResult:
    return ToolResult(move_area_point(document, punkt, document.from_world(*til)), (f"Punkt {punkt} er flyttet",))


def delete(document: Document, objekt: list[int]) -> ToolResult:
    return ToolResult(delete_objects(document, objekt), (f"Slettet: {_list(tuple(objekt))}",))


def _without_date(specification: Specification, registration: Mapping[str, str]) -> list[str]:
    missing = [name for name in specification.photo_dates if name not in registration]
    return [f"Uten {' og '.join(missing)}, for fotodatoen er ikke valgt"] if missing else []


def _values(pairs: list[str]) -> dict[str, str]:
    values: dict[str, str] = {}
    for pair in pairs:
        name, equals, value = pair.partition("=")
        if not name or not equals:
            raise SosiError(f"{pair} må skrives som NAVN=VERDI")
        if name in values:
            raise SosiError(f"{name} er oppgitt flere ganger")
        values[name] = value
    return values


def _count(number: int, word: str) -> str:
    return f"{number} {word}{'' if number == 1 else 'r'}"


def _place(document: Document, ne: tuple[int, int]) -> str:
    north, east = document.to_world(ne)
    return f"{north:.2f} {east:.2f}"


def _text(document: Document, serial: int, specification: Specification | None) -> str:
    definition = specification.free_text if specification else None
    return free_text(document.by_serial[serial], definition.property) if definition else ""


def _with_class(document: Document, serial: int, values: Mapping[str, str] | None) -> Document:
    return set_properties(document, serial, values).document if values else document


def _new_boundary(
    document: Document, serial: int, specification: Specification | None
) -> NewBoundary | None:
    surface = document.by_serial.get(serial)
    return specification.new_boundary if specification and surface and specification.covers(surface) else None


def _line(document: Document, values: list[Decimal]) -> list[tuple[int, int]]:
    if len(values) % 2:
        raise SosiError("Linjen må ha både nord og øst for hvert punkt")
    return [document.from_world(n, e) for n, e in zip(values[::2], values[1::2])]


def _list(serials: tuple[int, ...]) -> str:
    return ", ".join(map(str, serials)) or "ingen"
