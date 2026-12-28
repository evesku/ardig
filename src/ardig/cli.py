"""Kommandolinje for å prøve SOSI-kjernen på egne filer."""

from __future__ import annotations

import argparse
import sys
from decimal import Decimal
from pathlib import Path

from .properties import set_properties
from .rules import SpecError, Specification, load_specification
from .sosi import Document, SosiError
from .topology import EditRejected, check, move_point


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ardig-sosi", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    control = commands.add_parser("kontroll", help="les filen og kontroller flatene")
    control.add_argument("fil", type=Path)
    control.add_argument(
        "--spesifikasjon", help="kontroller også mot en spesifikasjon: fkb-ar5 eller en YAML-fil"
    )
    move = commands.add_parser("flytt", help="flytt et punkt på en grense og skriv en ny fil")
    move.add_argument("fil", type=Path)
    move.add_argument("ut", type=Path)
    move.add_argument("--kurve", type=int, required=True, help="serienummeret til kurven")
    move.add_argument("--punkt", type=int, required=True, help="punktnummer på kurven, fra 1")
    move.add_argument("--til", type=Decimal, nargs=2, required=True, metavar=("NORD", "ØST"))
    edit = commands.add_parser("endre", help="endre egenskaper på et objekt og skriv en ny fil")
    edit.add_argument("fil", type=Path)
    edit.add_argument("ut", type=Path)
    edit.add_argument("--objekt", type=int, required=True, help="serienummeret til objektet")
    edit.add_argument("--sett", nargs="+", required=True, metavar="NAVN=VERDI")
    edit.add_argument("--spesifikasjon", help="avvis endringer som bryter reglene: fkb-ar5 eller en YAML-fil")
    args = parser.parse_args(argv)

    try:
        data = args.fil.read_bytes()
        document = Document.from_bytes(data)
        if args.command == "kontroll":
            return _control(document, data, _specification(args.spesifikasjon))
        if args.ut.exists():
            raise SosiError(f"{args.ut} finnes fra før og blir ikke overskrevet")
        if args.command == "endre":
            return _edit(document, args)
        result = move_point(document, args.kurve, args.punkt - 1, document.from_world(*args.til))
        result.document.write(args.ut)
    except EditRejected as error:
        print("Flyttingen ble avvist, og ingen fil er skrevet:", file=sys.stderr)
        for problem in error.problems:
            print(f"  {problem}", file=sys.stderr)
        return 1
    except (SosiError, SpecError, OSError) as error:
        print(f"Feil: {error}", file=sys.stderr)
        return 2
    print(f"Skrev {args.ut}")
    print(f"Flyttet på kurver: {_list(result.curves)}")
    print(f"Berørte flater: {_list(result.surfaces)}")
    if result.points_left:
        print(f"Punktobjekter på gammel plass, ikke flyttet: {_list(result.points_left)}")
    if result.area_extended:
        print("OMRÅDE i filhodet er utvidet")
    return 0


def _specification(source: str | None) -> Specification | None:
    return load_specification(source) if source else None


def _edit(document: Document, args: argparse.Namespace) -> int:
    values: dict[str, str] = {}
    for pair in args.sett:
        name, equals, value = pair.partition("=")
        if not name or not equals:
            raise SosiError(f"{pair} må skrives som NAVN=VERDI")
        if name in values:
            raise SosiError(f"{name} er oppgitt flere ganger")
        values[name] = value
    result = set_properties(document, args.objekt, values, _specification(args.spesifikasjon))
    if result.new_problems:
        print("Endringen bryter reglene, og ingen fil er skrevet:", file=sys.stderr)
        for problem in result.new_problems:
            print(f"  {problem}", file=sys.stderr)
        return 1
    result.document.write(args.ut)
    print(f"Skrev {args.ut}")
    for problem in result.problems:
        print(f"Regelbrudd fra før: {problem}")
    return 0


def _control(document: Document, data: bytes, specification: Specification | None) -> int:
    print(f"Grupper: {len(document.groups)}")
    same = document.to_bytes() == data
    print(f"Lest og skrevet uten endring: {'ja' if same else 'NEI'}")
    problems = check(document)
    print(f"Feil i flater: {len(problems)}")
    for problem in problems:
        print(f"  {problem}")
    if specification:
        covered = [group for group in document.groups if specification.covers(group)]
        broken = [problem for group in covered for problem in specification.check_group(group)]
        print(f"Spesifikasjon: {specification.name} {specification.version}")
        print(f"Objekter med regler: {len(covered)}")
        print(f"Regelbrudd: {len(broken)}")
        for problem in broken:
            print(f"  {problem}")
        problems += broken
    return 0 if same and not problems else 1


def _list(serials: tuple[int, ...]) -> str:
    return ", ".join(map(str, serials)) or "ingen"


if __name__ == "__main__":
    raise SystemExit(main())
