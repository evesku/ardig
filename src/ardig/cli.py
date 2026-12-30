"""Kommandolinje for å prøve ARDig på egne filer."""

from __future__ import annotations

import argparse
import re
import sys
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .evaluation import evaluate, run_tool
from .extensions import ExtensionError, Registry, Tool, load_registry
from .faults import NEARBY, TOLERANCE, find_faults
from .rules import SpecError
from .sosi import Document, SosiError
from .topology import EditRejected


def main(argv: list[str] | None = None) -> int:
    # Pluginene bestemmer hvilke kommandoer som finnes, så de må lastes først.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--plugin",
        "--utvidelse",  # Navnet før det het plugin.
        action="append",
        default=[],
        metavar="FIL",
        help="last en plugin fra en Python-fil. Står foran kommandoen og kan gjentas",
    )
    early, _ = common.parse_known_args(argv)
    try:
        registry, errors = load_registry(early.plugin)
    except ExtensionError as error:
        print(f"Feil: {error}", file=sys.stderr)
        return 2
    for error in errors:
        print(f"Advarsel: {error}", file=sys.stderr)

    args = _parser(common, registry).parse_args(argv)
    try:
        if args.command in ("pluginer", "utvidelser"):
            return _overview(registry)
        if args.command == "kontroll":
            return _control(args, registry)
        if args.command == "topologi":
            return _topology(args)
        return _run(args, registry)
    except EditRejected as error:
        print("Endringen ble avvist, og ingen fil er skrevet:", file=sys.stderr)
        for problem in error.problems:
            print(f"  {problem}", file=sys.stderr)
        return 1
    except (SosiError, SpecError, ExtensionError, OSError) as error:
        print(f"Feil: {error}", file=sys.stderr)
        return 2


def _parser(common: argparse.ArgumentParser, registry: Registry) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ardig-sosi", description=__doc__, parents=[common])
    commands = parser.add_subparsers(dest="command", required=True)
    specifications = f"{', '.join(sorted(registry.specifications))} eller en YAML-fil"

    commands.add_parser("pluginer", aliases=["utvidelser"], help="vis verktøy, kontroller og spesifikasjoner")
    control = commands.add_parser("kontroll", help="les filen og kontroller den")
    control.add_argument("fil", type=Path)
    control.add_argument("--spesifikasjon", help=f"kontroller også reglene i {specifications}")
    topology = commands.add_parser("topologi", help="finn feil i topologien, og rettingene som er mulige")
    topology.add_argument("fil", type=Path)
    topology.add_argument(
        "--toleranse", type=_metres, default=TOLERANCE, metavar="METER", help="hvor stor en glippe kan være"
    )
    topology.add_argument(
        "--tett", type=_metres, default=NEARBY, metavar="METER", help="punkt som er nærmere hverandre enn dette, meldes"
    )
    for tool in registry.tools.values():
        _add_tool(commands, tool, specifications)
    return parser


def _add_tool(commands, tool: Tool, specifications: str) -> None:
    command = commands.add_parser(tool.name, help=f"{tool.help}, og skriv en ny fil")
    command.add_argument("fil", type=Path)
    command.add_argument("ut", type=Path)
    for parameter in tool.parameters:
        labels = parameter.labels or (parameter.name.upper(),) * (parameter.count or 1)
        command.add_argument(
            f"--{parameter.name}",
            dest=f"value {parameter.name}",
            type=parameter.type,
            nargs={1: None, None: "+"}.get(parameter.count, parameter.count),
            required=True,
            metavar=labels[0] if len(labels) == 1 else labels,
            help=parameter.help,
        )
    command.add_argument(
        "--spesifikasjon", help=f"avvis endringer som bryter reglene i {specifications}"
    )
    command.add_argument(
        "--fotodato",
        type=_date,
        metavar="ÅÅÅÅMMDD",
        help="sett datoen til flybildet på det som endres. Krever --spesifikasjon",
    )
    command.add_argument(
        "--registrering",
        type=_pair,
        nargs="+",
        default=[],
        metavar="NAVN=VERDI",
        help="sett for eksempel OPPHAV på det som endres. Krever --spesifikasjon",
    )


def _metres(text: str) -> Decimal:
    try:
        value = Decimal(text)
    except InvalidOperation:
        value = Decimal("NaN")
    if not value.is_finite() or value < 0:
        raise argparse.ArgumentTypeError(f"{text} er ikke en lengde")
    return value


def _pair(text: str) -> tuple[str, str]:
    name, equals, value = text.partition("=")
    if not name or not equals or not value:
        raise argparse.ArgumentTypeError(f"{text} må skrives som NAVN=VERDI")
    return name.upper(), value


def _date(text: str) -> date:
    if not re.fullmatch(r"\d{8}", text):
        raise argparse.ArgumentTypeError(f"{text} må skrives som ÅÅÅÅMMDD")
    try:
        return datetime.strptime(text, "%Y%m%d").date()
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text} er ikke en dato") from None


def _run(args: argparse.Namespace, registry: Registry) -> int:
    tool = registry.tools[args.command]
    specification = registry.load_specification(args.spesifikasjon) if args.spesifikasjon else None
    document = Document.read(args.fil)
    if args.ut.exists():
        raise SosiError(f"{args.ut} finnes fra før og blir ikke overskrevet")
    values = {p.name: getattr(args, f"value {p.name}") for p in tool.parameters}
    registration = dict(args.registrering)
    if len(registration) < len(args.registrering):
        raise SosiError("Samme egenskap er oppgitt flere ganger i --registrering")
    result = run_tool(
        registry, tool.name, document, values, specification, args.fotodato, registration
    )
    if result.new.rules:
        print("Endringen bryter reglene, og ingen fil er skrevet:", file=sys.stderr)
        for problem in result.new.rules:
            print(f"  {problem}", file=sys.stderr)
        return 1
    result.document.write(args.ut)
    print(f"Skrev {args.ut}")
    for message in result.messages:
        print(message)
    for problem in result.changed.rules:
        print(f"Regelbrudd fra før: {problem}")
    for problem in result.new.findings:
        print(f"Nytt funn ({problem.code}): {problem}")
    return 0


def _control(args: argparse.Namespace, registry: Registry) -> int:
    specification = registry.load_specification(args.spesifikasjon) if args.spesifikasjon else None
    data = args.fil.read_bytes()
    document = Document.from_bytes(data)
    same = document.to_bytes() == data
    print(f"Grupper: {len(document.groups)}")
    print(f"Lest og skrevet uten endring: {'ja' if same else 'NEI'}")

    result = evaluate(document, registry, specification)
    print(f"Feil i flater: {len(result.geometry)}")
    for problem in result.geometry:
        print(f"  {problem}")
    if specification:
        print(f"Spesifikasjon: {specification.name} {specification.version}")
        print(f"Objekter med regler: {sum(map(specification.covers, document.groups))}")
        print(f"Regelbrudd: {len(result.rules)}")
        for problem in result.rules:
            print(f"  {problem}")
    for name in dict.fromkeys([*registry.checks, *(problem.code for problem in result.findings)]):
        found = [problem for problem in result.findings if problem.code == name]
        print(f"Funn fra {name}: {len(found)}")
        for problem in found:
            print(f"  {problem}")
    return 0 if same and not result.geometry and not result.rules else 1


def _topology(args: argparse.Namespace) -> int:
    document = Document.read(args.fil)
    faults = find_faults(document, args.toleranse, args.tett)
    print(f"Feil i topologien: {len(faults)}")
    for fault in faults:
        north, east = document.to_world(fault.ne)
        print(f"  {fault.kind.name}: {fault.message}, ved {north:.2f} {east:.2f}")
        for fix in fault.fixes:
            print(f"    {fix.label}: --retting {' '.join(map(str, fix.steps))}")
    return 1 if faults else 0


def _overview(registry: Registry) -> int:
    print("Verktøy:")
    for tool in registry.tools.values():
        print(f"  {tool.name}: {tool.help}")
    print("Kontroller:")
    for check in registry.checks.values():
        print(f"  {check.name}: {check.help}")
    print(f"Regeltyper: {', '.join(registry.rule_types)}")
    print(f"Spesifikasjoner: {', '.join(registry.specifications)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
