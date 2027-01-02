"""Loggen over forslagene til videre grenseføring, og målet på hvor godt de traff.

Hver linje i loggen er en tegnet linje (JSON): linjen slik den ble til slutt, og
hvert forsøk på et forslag underveis. Hver linje står for seg selv, så logger fra
flere maskiner kan settes etter hverandre. Ingen bilder lagres.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator, Sequence
from math import hypot
from pathlib import Path
from typing import NamedTuple
from urllib.parse import unquote

VERSION = 1
"""Økes når feltene endres, så gamle logger kan leses riktig."""
FILE = "forslag.jsonl"

ON = 0.5
"""Så nær den ferdige linjen må forsøket ha startet for å telle, i meter. Ellers er punktet tatt bort."""
HIT = 1.0
"""Så langt fra den ferdige linjen kan et forslag gå og fortsatt treffe, i meter."""
STEP = 0.5
"""Så tett måles forslaget, i meter."""

SECRETS = ("token", "gkt", "ticket", "password", "pwd", "username", "apikey", "api_key")

XY = Sequence[float]


def without_credentials(source: str) -> str:
    """Kilden til et kartlag uten token, passord og innloggingsheadere."""

    def secret(part: str) -> bool:
        key = unquote(part.partition("=")[0]).lower()
        return key.startswith("http-header:") or key in SECRETS

    return "&".join(part for part in source.split("&") if not secret(part))


def append(folder: Path, record: dict) -> None:
    """Legg til en tegnet linje. Gir OSError når den ikke kan skrives."""
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / FILE, "a", encoding="utf-8") as file:
        file.write(json.dumps({"v": VERSION, **record}, ensure_ascii=False, separators=(",", ":")) + "\n")


def read(files: Iterable[Path]) -> Iterator[dict]:
    """Linjene i loggene. Det som er halvskrevet eller fra en nyere utgave, hoppes over."""
    for path in files:
        with open(path, encoding="utf-8", errors="replace") as file:
            for text in file:
                try:
                    record = json.loads(text)
                except ValueError:
                    continue
                if isinstance(record, dict) and record.get("v") == VERSION:
                    yield record


def _nearest(place: XY, line: Sequence[XY]) -> tuple[float, int, tuple[float, float]]:
    """Avstanden til linjen, hvilket stykke som er nærmest, og stedet på det."""
    best = (float("inf"), 0, (line[0][0], line[0][1]))
    for index, ((ax, ay), (bx, by)) in enumerate(zip(line, line[1:])):
        dx, dy = bx - ax, by - ay
        share = ((place[0] - ax) * dx + (place[1] - ay) * dy) / (dx * dx + dy * dy or 1.0)
        share = min(max(share, 0.0), 1.0)
        at = (ax + dx * share, ay + dy * share)
        away = hypot(place[0] - at[0], place[1] - at[1])
        if away < best[0]:
            best = (away, index, at)
    return best


def rest_of(start: XY, line: Sequence[XY]) -> list | None:
    """Det brukeren tegnet etter stedet forsøket startet, eller None når det ikke kan måles."""
    if len(line) < 2:
        return None
    away, index, at = _nearest(start, line)
    if away > ON:
        return None
    rest = [at, *line[index + 1 :]]
    length = sum(hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(rest, rest[1:]))
    return rest if length > STEP else None


def taken(attempt: dict, line: Sequence[XY]) -> bool:
    """Om forslaget ble godtatt og ble stående. Alt annet har brukeren klikket selv."""
    return (
        attempt["godtatt"]
        and len(line) > 1
        and all(_nearest(place, line)[0] <= ON for place in attempt["vist"])
    )


def neither(attempt: dict, line: Sequence[XY], allowed: float = HIT) -> bool | None:
    """Om linjen gikk en annen vei enn begge forslagene ved et veiskille. None når det ikke kan måles.

    Skjer det ofte, kan et tredje forslag være til nytte.
    """
    made = attempt.get("valg", {})
    # «andre» er det blå i eldre logger, fra før forslagene hadde navn.
    ways = list(made.values()) if "blaa" in made else [attempt["vist"], attempt["andre"]] if attempt.get("andre") else []
    drawn = rest_of(attempt["hale"][-1], line) if ways else None
    if drawn is None:
        return None
    for way in ways:
        hit, miss = score(attempt["hale"][-1], way, drawn, allowed)
        if hit > miss:
            return False
    return True


class Colour(NamedTuple):
    """Hvordan forslagene med én farge har gjort det."""

    made: int = 0
    chosen: int = 0
    measured: int = 0
    hit: int = 0
    clicked: int = 0
    """Målt der brukeren klikket selv."""
    clicked_hit: int = 0


def by_colour(records: Iterable[dict], allowed: float = HIT) -> dict[str, Colour]:
    """Tallene for hver farge. Et forslag traff når mer av det traff enn det som bommet."""
    totals: dict[str, list[int]] = {}
    for record in records:
        for attempt in record["forsok"]:
            accepted = taken(attempt, record["linje"])
            drawn = rest_of(attempt["hale"][-1], record["linje"])
            made = [*attempt.get("valg", {}).items(), *(("ny", way) for way in attempt.get("nye", []))]
            for name, way in made:
                total = totals.setdefault(name, [0] * len(Colour._fields))
                chosen = accepted and attempt.get("valgt") == name
                total[0] += 1
                total[1] += chosen
                if drawn is None:
                    continue
                hit, miss = score(attempt["hale"][-1], way, drawn, allowed)
                total[2] += 1
                total[3] += hit > miss
                if not accepted:
                    total[4] += 1
                    total[5] += hit > miss
    return {name: Colour(*total) for name, total in totals.items()}


def score(start: XY, suggested: Sequence[XY], drawn: Sequence[XY], allowed: float = HIT) -> tuple[float, float]:
    """Meter av forslaget som traff, og meter som bommet.

    Det traff fram til det første stedet det går for langt fra linjen brukeren
    tegnet. Det som går forbi der linjen slutter, telles ikke, for brukeren kan ha
    stoppet ved en grense.
    """
    hit = miss = 0.0
    end = (drawn[-1][0], drawn[-1][1])
    previous = start
    for place in suggested:
        length = hypot(place[0] - previous[0], place[1] - previous[1])
        count = max(int(length / STEP + 0.5), 1)
        for step in range(1, count + 1):
            at = tuple(a + (b - a) * step / count for a, b in zip(previous, place))
            away, _, nearest = _nearest(at, drawn)
            if away <= allowed and not miss:
                hit += length / count
            elif away > allowed and nearest == end:
                return hit, miss
            else:
                miss += length / count
        previous = place
    return hit, miss
