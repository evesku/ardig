"""Kommandolinje for å prøve SOSI-kjernen på egne filer."""

from __future__ import annotations

import argparse
import sys
from decimal import Decimal
from pathlib import Path

from .sosi import Document, SosiError
from .topology import EditRejected, check, move_point


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ardig-sosi", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    control = commands.add_parser("kontroll", help="les filen og kontroller flatene")
    control.add_argument("fil", type=Path)
    move = commands.add_parser("flytt", help="flytt et punkt på en grense og skriv en ny fil")
    move.add_argument("fil", type=Path)
    move.add_argument("ut", type=Path)
    move.add_argument("--kurve", type=int, required=True, help="serienummeret til kurven")
    move.add_argument("--punkt", type=int, required=True, help="punktnummer på kurven, fra 1")
    move.add_argument("--til", type=Decimal, nargs=2, required=True, metavar=("NORD", "ØST"))
    args = parser.parse_args(argv)

    try:
        data = args.fil.read_bytes()
        document = Document.from_bytes(data)
        if args.command == "kontroll":
            return _control(document, data)
        if args.ut.exists():
            raise SosiError(f"{args.ut} finnes fra før og blir ikke overskrevet")
        result = move_point(document, args.kurve, args.punkt - 1, document.from_world(*args.til))
        result.document.write(args.ut)
    except EditRejected as error:
        print("Flyttingen ble avvist, og ingen fil er skrevet:", file=sys.stderr)
        for problem in error.problems:
            print(f"  {problem}", file=sys.stderr)
        return 1
    except (SosiError, OSError) as error:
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


def _control(document: Document, data: bytes) -> int:
    print(f"Grupper: {len(document.groups)}")
    same = document.to_bytes() == data
    print(f"Lest og skrevet uten endring: {'ja' if same else 'NEI'}")
    problems = check(document)
    print(f"Feil i flater: {len(problems)}")
    for problem in problems:
        print(f"  {problem}")
    return 0 if same and not problems else 1


def _list(serials: tuple[int, ...]) -> str:
    return ", ".join(map(str, serials)) or "ingen"


if __name__ == "__main__":
    raise SystemExit(main())
