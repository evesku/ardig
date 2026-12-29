"""Syntetiske data uten flater, som testene bygger selv."""

from ardig.sosi import Document

HEAD = """.HODE
..TEGNSETT UTF-8
..TRANSPAR
...KOORDSYS 23
...ORIGO-NØ 6600000 100000
...ENHET 0.01
..OMRÅDE
...MIN-NØ 6600000 100000
...MAX-NØ 6600100 100200
..SOSI-VERSJON 4.5
..SOSI-NIVÅ 4
"""


def curve(serial, *points, kind="ArealressursGrense", extra="") -> str:
    rows = "\n".join(f"{n} {e}" for n, e in points)
    return f".KURVE {serial}:\n..OBJTYPE {kind}\n{extra}..NØ\n{rows}\n"


def point(serial, n, e, area_type=21, extra="") -> str:
    return f".PUNKT {serial}:\n..OBJTYPE ArealressursFlate\n..ARTYPE {area_type}\n{extra}..NØ\n{n} {e}\n"


def document(*groups: str) -> Document:
    return Document(HEAD + "".join(groups) + ".SLUTT\n")


FRAME = curve(1, (0, 0), (10000, 0), (10000, 20000), (0, 20000), (0, 0))
"""Et rektangel på 100 × 200 meter."""
