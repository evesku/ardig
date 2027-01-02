"""En linje som følger den synlige kanten i et bilde.

Metoden er vanlig bildebehandling: linjen legges der fargen skifter mest.
``follow_edge`` går mellom steder brukeren har klikket, og ``ahead`` foreslår hvordan
en påbegynt linje går videre. ``ahead`` kan også få trekk fra en bildemodell, se
``patterns``. Krever numpy, som følger med QGIS.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from functools import cache
from math import hypot
from typing import TYPE_CHECKING, NamedTuple

import numpy as np

from .habits import Style, draw_like

if TYPE_CHECKING:
    from .patterns import Traits

XY = tuple[float, float]

RESOLUTION = 0.4
"""Meter per piksel i bildet som hentes, og mellom stedene som prøves."""
REACH = 25.0
"""Hvor langt fra den rette linjen mellom to klikk kanten kan ligge, i meter."""
BULGE = 0.2
"""Hvor langt fra den rette linjen kanten kan ligge, som del av lengden mellom klikkene."""
SLACK = 3
"""Hvor mange steg et klikk kan bomme på kanten."""
BAND = 1.6
"""Hvor bredt belte som sammenlignes på hver side av kanten, i meter."""
STEEPEST = 1
"""Hvor mange steg linjen kan flytte seg sidelengs for hvert steg framover."""
BEND = 0.8
"""Prisen for å flytte seg ett steg sidelengs. En tydelig kant gir 1 for hvert steg."""
WEAKEST = 12.0
"""Minste fargeforskjell over kanten, fra 0 til 255. Under dette blir linjen rett."""
TOLERANCE = 0.5
"""Hvor mye linjen kan endres når overflødige punkt fjernes, i meter."""
AHEAD = 60.0
"""Hvor langt framover et forslag kan gå, i meter."""
BEHIND = 30.0
"""Hvor mye av slutten på linjen som viser hvilken kant som følges, i meter."""
SHORTEST = 4.0
"""Den korteste linjen det foreslås noe etter, og det korteste forslaget, i meter."""
SIGHT = 16.0
"""Så langt framover ses det for hver etappe av forslaget, i meter."""
STAGE = 4.0
"""Så mye av det beholdes før det ses på nytt i den nye retningen, i meter."""
WIDTH = 8.0
"""Hvor langt til siden kanten letes etter i hver etappe, i meter."""
HEADING = 8.0
"""Retningen måles over så mye av slutten på linjen, i meter."""
STRIDE = 4
"""Mellom hvert sted forslaget kan endre retning, i steg."""
TURN = 1.0
"""Prisen for å endre retning. Å gå på skrå koster ingenting, så slake svinger følges."""
DOUBTFUL = 0.7
"""Prisen på kanten bak og kanten framover til sammen. Over dette stopper forslaget. 0 er en tydelig kant."""
DOUBTFUL_TRAITS = 0.5
"""Det samme når en bildemodell er med. Den ser kanter overalt, så den må være sikrere."""
LOST = 0.5
"""Steder på enden av forslaget med høyere pris enn dette kuttes. Der er det ingen kant."""
UNSURE = 2.0
"""Så mange meter kuttes av enden på et forslag. Der er kanten dårligst bestemt."""
EVEN = 5.0
"""Forslaget glattes over så mange meter."""
WEAKEST_UNCLEAR = 6.0
"""Som ``WEAKEST``, når det også foreslås ved utydelige kanter."""
DOUBTFUL_UNCLEAR = 0.9
"""Som ``DOUBTFUL``, ved utydelige kanter."""
LOST_UNCLEAR = 0.75
"""Som ``LOST``, ved utydelige kanter."""
CURVES = (0, 0.02, 0.05, 0.1, 0.17, 0.25, 0.4)
"""Hvor krappe buene linjen kan følge i en sving, er: 1 delt på radiusen i meter."""
PIECE = 8
"""Hvor mange steg hver bue er."""
PIECES = 5
"""Så mange buer framover ses det før den første beholdes."""
CHOICES = 32
"""Så mange veier følges samtidig gjennom svingene."""
AIMS = (0, 8, 16, 26)
"""Så mye kan retningen fra enden av linjen avvike fra slutten på den, i grader."""
SWING = 50.0
"""Prisen for å gå fra en bue til en krappere eller slakere, så linjen ikke slingrer."""
DOUBTFUL_CURVE = 0.65
"""Prisen på kanten bak og buene framover til sammen. Over dette stopper de."""
AGREE = 1.5
"""Så langt fra hverandre kan etappene og buene gå før forslaget kuttes der, i meter."""
LOOSE_END = 2.0
"""Så mye av enden på den korteste av dem trenger ikke å stemme, i meter."""
ARM = 8.0
"""Så langt må begge gå forbi skillet for at de vises som to veier, i meter."""
FORK = 4.0
"""Så langt fra hverandre må de to veiene ende, i meter."""
BENDS = (1.5, 2.0, 3.0, 4.5, 6.5, 9.0)
"""Hvor krappe svingene rundt en ende kan være: radiusen i meter."""
ANGLES = (100, 120, 140, 160, 180)
"""Hvor mye linjen snur rundt en ende, i grader."""
BEFORE_BEND = 8
"""Så langt fram kan svingen begynne, i meter."""
AFTER_BEND = 5.0
"""Så langt etter svingen må kanten også synes, i meter."""
AROUND_BEND = 25.0
"""Så langt rundt enden av linjen må bildet nå for at en sving skal prøves, i meter."""
DOUBTFUL_BEND = 0.55
"""Prisen på kanten bak og kanten gjennom svingen til sammen. Over dette foreslås den ikke."""
CLEAR = 5.0
"""Hvor godt fargene må skille sidene bak før en sving prøves. I skog er skillet ofte svakt."""
BEYOND = 4.0
"""Så langt forbi svingen må det se ut som på utsiden, i meter. Ellers fortsetter trolig veien i en skygge."""
OUTSIDE = 0.3
"""Hvor likt utsiden det må være der: 1 er som langs linjen, og 0 er midt mellom sidene."""
SHADE = 15.0
"""Er det så mye blåere forbi svingen enn på utsiden bak, ligger det trolig en skygge over veien der."""
SIDEWAYS = (30, 45, 60, 75, 90)
"""Så mange grader til hver side det letes, når det ikke er noe forslag rett fram."""
DOUBTFUL_SIDEWAYS = 0.15
"""Høyeste snittpris for et forslag til siden. Strengt, for det bommer lettere enn de andre."""
SAME = 1.5
"""Så nær et annet forslag må et sted ligge for å være det samme, i meter."""
LEAST_SAME = 0.7
"""Er så stor del av et forslag det samme, er det en gjentakelse."""
MEET = 1.5
"""Kommer forslaget så nær en grense det er på vei mot, i meter, slutter det på den."""
FREE = 4.0
"""Så langt fra det siste punktet kan forslaget møte en grense. Nærmere er det trolig den det begynte på."""
BESIDE = 8.0
"""Så langt unna kan en grense ligge og regnes som den på andre siden, som over en grøft, i meter."""
TOWARDS = 0.5
"""Så mye nærmere grensen må forslaget komme for hver meter for å være på vei mot den. Ellers går de ved siden av hverandre."""
TOUCH = 0.5
"""Går de ved siden av hverandre og er nærmere enn dette, i meter, er forslaget på feil grense."""
IN_SHADE = 0.1
"""Så stor del av beltet rundt et forslag må ligge i skygge før det fra bildet uten skygger brukes. 1 slår det av."""
LIFTED = 30
"""Så mye må en piksel være løftet, lagt sammen over fargene, for å regnes som skygge."""
ASIDE = 2.0
"""Så bredt er det beltet til hver side, i meter."""
APART = 1.0
"""Avstanden mellom stedene et punkt kan settes på, i meter."""
CONTRAST = 2.0
"""Så mye forsterkes gråtonene i et skyggerelieff, som ellers er for like til at kanten synes."""
GRAIN = ((0.8, 10.0), (2.4, 8.0))
"""Hvor langt rundt hver piksel ujevnheten i et skyggerelieff måles, i meter, og hvor mye den forsterkes."""

ALONG = 8.0
"""Så mye av slutten på linjen må ha gått langs en nabogrense, i meter."""
NEAREST = 0.5
"""Nærmere enn dette er det samme grense, ikke en nabo, i meter."""
FARTHEST_BESIDE = 3.0
"""Så langt unna kan en nabogrense ligge, i meter."""
UNEVEN = 0.7
"""Så mye kan avstanden til nabogrensen variere (standardavvik), i meter."""
NEXT = 8.0
"""Så langt går et forslag langs en nabogrense, i meter."""


class Picture(NamedTuple):
    """Et bilde i minnet, med nord opp."""

    pixels: np.ndarray
    """Rad, kolonne og farge. Er det en fjerde farge, er den 0 der bildet mangler."""
    left: float
    top: float
    resolution: float
    relief: bool = False
    """Om fargene er gråtone og ujevnhet i et skyggerelieff, se ``textured``."""

    def sample(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        """Fargene på stedene. Utenfor bildet brukes den nærmeste pikselen."""
        rows, columns = self.pixels.shape[:2]
        column = np.clip((x - self.left) / self.resolution, 0, columns - 1).astype(int)
        row = np.clip((self.top - y) / self.resolution, 0, rows - 1).astype(int)
        return self.pixels[row, column, :3].astype(np.float32)

    def missing(self) -> np.ndarray | None:
        """Pikslene som mangler, eller None når bildet er helt."""
        return self.pixels[..., 3] == 0 if self.pixels.shape[2] == 4 else None

    def covers(self, place: Sequence[float], margin: float) -> bool:
        """Om bildet dekker stedet, og så mange meter rundt det."""
        rows, columns = self.pixels.shape[:2]
        x, y = place[0] - self.left, self.top - place[1]
        return (
            margin <= x <= columns * self.resolution - margin and margin <= y <= rows * self.resolution - margin
        )


def textured(picture: Picture) -> Picture:
    """Et skyggerelieff med mønsteret som farger: gråtonen, og ujevnheten tett rundt og litt lenger ut.

    Skog, åker og vei har ofte samme gråtone i et skyggerelieff, men ikke like jevn overflate.
    """
    gray = picture.pixels[..., 0].astype(np.float64)
    colors = [(gray - gray.mean()) * CONTRAST + 128]
    for reach, gain in GRAIN:
        half = max(round(reach / picture.resolution), 1)
        mean = _around_mean(gray, half)
        colors.append(np.sqrt(np.maximum(_around_mean(gray**2, half) - mean**2, 0)) * gain)
    pixels = np.clip(np.stack(colors, axis=-1), 0, 255).astype(np.uint8)
    if picture.pixels.shape[2] == 4:  # Det som mangler i bildet.
        pixels = np.concatenate([pixels, picture.pixels[..., 3:]], axis=-1)
    return picture._replace(pixels=pixels, relief=True)


def _around_mean(values: np.ndarray, half: int) -> np.ndarray:
    """Gjennomsnittet i en firkant rundt hver piksel."""
    width = 2 * half + 1
    padded = np.pad(values, ((half + 1, half), (half + 1, half)), mode="edge")
    total = padded.cumsum(axis=0).cumsum(axis=1)
    return (total[width:, width:] - total[:-width, width:] - total[width:, :-width] + total[:-width, :-width]) / width**2


def blend(values: np.ndarray, column: np.ndarray, row: np.ndarray) -> np.ndarray:
    """Verdiene på steder mellom rutene, jevnet mellom de fire nærmeste. Utenfor brukes den nærmeste."""
    rows, columns = values.shape[:2]
    column, row = np.clip(column, 0, columns - 1), np.clip(row, 0, rows - 1)
    left, top = np.minimum(column.astype(int), columns - 2), np.minimum(row.astype(int), rows - 2)
    across, down = ((at - low).astype(np.float32)[..., None] for at, low in ((column, left), (row, top)))
    upper = values[top, left] * (1 - across) + values[top, left + 1] * across
    lower = values[top + 1, left] * (1 - across) + values[top + 1, left + 1] * across
    return upper * (1 - down) + lower * down


class Likeness(NamedTuple):
    """Hvor mye stedene i et bilde ligner på hver side av linjen: 1 som venstre, og -1 som høyre."""

    picture: Picture
    traits: Traits | None
    middle: np.ndarray
    scale: np.ndarray

    def sample(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        result = self.of(_look(self.picture, self.traits, x, y))
        missing = self.picture.missing()
        if missing is not None:
            # Ligner ikke på noen av sidene, så forslaget stopper der.
            result[self.picture._replace(pixels=missing[..., None]).sample(x, y)[..., 0] > 0] = 0
        return result

    def of(self, looks: np.ndarray) -> np.ndarray:
        # Skygger og hus skal ikke veie mer enn flere vanlige piksler.
        return np.clip((looks - self.middle) @ self.scale, -2, 2)[..., None]


def _look(picture: Picture, traits: Traits | None, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Fargene på stedene, og trekkene fra bildemodellen når de er med."""
    colors = picture.sample(x, y)
    return colors if traits is None else np.concatenate([colors, traits.sample(x, y)], axis=-1)


def follow_edge(picture: Picture, clicks: Sequence[XY]) -> list[XY]:
    """Linjen gjennom klikkene, lagt langs kanten der den er tydelig."""
    line = [clicks[0]]
    for start, end in zip(clicks, clicks[1:]):
        line += simplify(_between(picture, start, end), TOLERANCE)[1:]
    return line


def _between(picture: Picture, start: XY, end: XY) -> list[XY]:
    """Følg kanten fra et klikk til det neste.

    Bildet rettes ut til en stripe langs den rette linjen. Hver kolonne er et steg
    framover, og hver rad er en avstand til siden.
    """
    a, b = np.array(start), np.array(end)
    length = float(np.hypot(*(b - a)))
    steps = int(length / RESOLUTION)
    if steps < 8:
        return [start, end]
    reach = int(min(REACH, length * BULGE) / RESOLUTION)
    band = round(BAND / RESOLUTION)
    forward = (b - a) / length
    side = np.array([-forward[1], forward[0]])
    along = np.linspace(0, length, steps + 1)
    offsets = np.arange(-reach - band, reach + band + 1) * RESOLUTION
    x = a[0] + forward[0] * along + side[0] * offsets[:, None]
    y = a[1] + forward[1] * along + side[1] * offsets[:, None]
    below, above = _sides(_smooth(picture.sample(x, y), band), band)
    contrast = above - below
    # Klikkene viser hvilken overgang som skal følges, også når en annen er skarpere.
    near = slice(reach - SLACK, reach + SLACK + 1)
    ends = [(near.start + int(np.linalg.norm(contrast[near, c], axis=1).argmax()), c) for c in (0, steps)]
    change = np.mean([contrast[end] for end in ends], axis=0)
    strength = float(np.linalg.norm(change))
    if strength < WEAKEST:
        return [start, end]
    wanted = [np.mean([colors[end] for end in ends], axis=0) for colors in (below, above)]
    path = _best_path(_cost(below, above, wanted, change))
    places = a + forward * along[:, None] + side * ((path - reach) * RESOLUTION)[:, None]
    return [start, *map(tuple, places[1:-1].tolist()), end]


def ahead(
    picture: Picture, line: Sequence[XY], style: Style | None = None, traits: Traits | None = None
) -> list[XY]:
    """Det første av forslagene fra ``choices``, eller tom når det ikke er noen."""
    return next(iter(choices(picture, line, style, traits)), [])


def choices(
    picture: Picture, line: Sequence[XY], style: Style | None = None, traits: Traits | None = None
) -> list[list[XY]]:
    """Forslag til hvordan linjen går videre, uten stedet den slutter nå. Tom når kanten ikke er tydelig.

    Det er som regel ett forslag, og to ved et veiskille, med det som svinger minst
    først. Slutten på linjen viser hvordan det ser ut på hver side av kanten. Så følges
    skillet mellom de to en etappe om gangen, og hver etappe ser i retningen den
    forrige endte i. Samtidig følges skillet med buer, som kommer lenger i svinger.
    Er det ingen kant rett fram, prøves krappe svinger tilbake, som i
    enden av en vei. Med ``style`` settes punktene slik de vanligvis settes der,
    ellers så få som mulig. Med ``traits`` brukes også det en bildemodell ser.
    """
    tail = _every(line, RESOLUTION, BEHIND)
    if len(tail) * RESOLUTION < SHORTEST:
        return []
    edge = _learn(picture, tail, traits)
    if edge is None:
        return []
    likeness, aside, behind, strength = edge
    doubtful = DOUBTFUL if traits is None else DOUBTFUL_TRAITS
    forks = traits is None and not picture.relief
    follow = _follow if forks else lambda *given: [_onwards(*given)]
    found = follow(picture, likeness, tail, aside, behind, doubtful)
    if len(found) == 1 and (_sure(found[0][1]) + 1) * RESOLUTION <= SHORTEST:
        # Rett fram er det ingen kant. Kanskje den snur, som i enden av en vei.
        possible = traits is None and strength >= CLEAR and picture.covers(tail[-1], AROUND_BEND)
        around = _around(likeness, tail, aside, behind) if possible else None
        if around is None:
            return []
        places, bend, forward = around
        path, paid = follow(picture, likeness, np.vstack([tail, places]), 0, behind, doubtful, forward)[0]
        count = len(places) + max(_sure(paid), -round(UNSURE / RESOLUTION))
        return [_finish(path[len(tail) - 1 : len(tail) + count], line, aside, style, bend)]
    lines = [path[len(tail) - 1 : len(tail) + _sure(paid)] for path, paid in found]
    lines = [way for way in lines if (len(way)) * RESOLUTION > SHORTEST]
    if len(lines) > 1:
        lines.sort(key=_turned)
    return [_finish(way, line, aside, style, None) for way in lines]


def unclear_choice(picture: Picture, line: Sequence[XY], style: Style | None = None) -> list[XY]:
    """Et forslag der kanten er for utydelig for ``choices``, uten stedet linjen slutter nå. Tom når ingen er."""
    tail = _every(line, RESOLUTION, BEHIND)
    if len(tail) * RESOLUTION < SHORTEST:
        return []
    edge = _learn(picture, tail, None, weakest=WEAKEST_UNCLEAR)
    if edge is None:
        return []
    likeness, aside, behind, _ = edge
    path, paid = _onwards(picture, likeness, tail, aside, behind, DOUBTFUL_UNCLEAR)
    count = _sure(paid, LOST_UNCLEAR)
    if count * RESOLUTION <= SHORTEST:
        return []
    return _finish(path[len(tail) - 1 : len(tail) + count], line, aside, style, None)


def choices_in_shade(
    picture: Picture, lifted: Picture | None, line: Sequence[XY], style: Style | None = None
) -> tuple[list[list[XY]], bool]:
    """Forslagene fra ``choices``, og om de kommer fra bildet uten skygger.

    ``lifted`` er ``picture`` med skyggene løftet, se ``shadows``, eller None når det ikke
    har skygger. Forslagene derfra brukes bare når det første går i skygge og er omtrent
    like langt som det vanlige eller lenger. Ellers er alt som uten skygger.
    """
    found = choices(picture, line, style)
    if lifted is None:
        return found, False
    other = choices(lifted, line, style)
    if not other or _in_shade(picture, lifted, [line[-1], *other[0]]) <= IN_SHADE:
        return found, False
    if found and _length([line[-1], *other[0]]) <= _length([line[-1], *found[0]]) - SHORTEST:
        return found, False
    return other, True


SHORTER = (15.0, 8.0)
"""Så lange stykker av slutten på linjen prøves hver for seg når brukeren ber om nye forslag, i meter."""


def other_choices(
    picture: Picture, lifted: Picture | None, line: Sequence[XY], style: Style | None = None
) -> Iterator[list[XY]]:
    """Forslag regnet ut på andre måter, til brukeren ber om nye. Det samme kan komme flere ganger.

    Bare et kortere stykke av slutten på linjen brukes, så det som er lenger bak, ikke
    veier med. I tillegg prøves bildet uten skygger, skrå retninger og utydelige kanter.
    """
    ends = [_last(line, length) for length in SHORTER]
    for end in ends:
        yield from choices(picture, end, style)
    if lifted is not None:
        yield from choices(lifted, line, style)
    for end in (line, *ends):
        yield sideways(picture, end, style)
        yield unclear_choice(picture, end, style)


def _last(line: Sequence[XY], length: float) -> list[XY]:
    """De siste ``length`` meterne av linjen."""
    return [tuple(place) for place in _every(line, RESOLUTION, length).tolist()]


def _length(line: Sequence[XY]) -> float:
    return float(np.hypot(*np.diff(np.asarray(line, dtype=float), axis=0).T).sum())


def _in_shade(picture: Picture, lifted: Picture, line: Sequence[XY]) -> float:
    """Hvor stor del av stedene langs linjen, og litt til sidene for den, som ble løftet."""
    raised = lifted.pixels[..., :3].astype(np.int16) - picture.pixels[..., :3]
    shade = picture._replace(pixels=np.repeat((raised.sum(axis=-1) > LIFTED)[..., None], 3, axis=-1))
    places = _every(line, RESOLUTION)
    belt = places[None] + np.array([(0, 0), (ASIDE, 0), (-ASIDE, 0), (0, ASIDE), (0, -ASIDE)])[:, None]
    return float(shade.sample(belt[..., 0], belt[..., 1])[..., 0].mean())


def sideways(picture: Picture, line: Sequence[XY], style: Style | None = None) -> list[XY]:
    """Et forslag som begynner på skrå til siden, uten stedet linjen slutter nå. Tom når ingen er tydelig.

    Brukes der ``choices`` ikke gir noe, som oftest fordi linjen svinger skarpt. Buene
    følges på nytt fra hver retning i ``SIDEWAYS``, og den billigste vinner, med et
    lite fradrag for lengden og et tillegg for hvor mye den svinger av.
    """
    tail = _every(line, RESOLUTION, BEHIND)
    if picture.relief or len(tail) * RESOLUTION < SHORTEST:
        return []
    edge = _learn(picture, tail, None)
    if edge is None:
        return []
    likeness, aside, behind, _ = edge
    straight = _direction(tail[-round(HEADING / RESOLUTION) - 1 :])
    best = None
    for angle in (side * aim for aim in SIDEWAYS for side in (1, -1)):
        cos, sin = np.cos(np.radians(angle)), np.sin(np.radians(angle))
        forward = np.array([[cos, -sin], [sin, cos]]) @ straight
        path, paid = _along_curves(picture, likeness, tail, aside, behind, forward)
        count = _sure(paid)
        if count * RESOLUTION <= SHORTEST or np.mean(paid[:count]) > DOUBTFUL_SIDEWAYS:
            continue
        price = np.mean(paid[:count]) + 0.15 * abs(angle) / 90 - 0.002 * min(count, 60)
        if best is None or price < best[0]:
            best = price, path[len(tail) - 1 : len(tail) + count]
    return [] if best is None else _finish(best[1], line, aside, style, None)


def _turned(way: np.ndarray) -> float:
    """Hvor mye veien bøyer av fra retningen den begynner i, der den ender."""
    first, last = _direction(way[: round(HEADING / RESOLUTION)]), way[-1] - way[0]
    return float(abs(np.arctan2(first[0] * last[1] - first[1] * last[0], first @ last)))


def _finish(
    found: np.ndarray, line: Sequence[XY], aside: int, style: Style | None, bend: tuple[int, int] | None
) -> list[XY]:
    """Gjør stedene langs kanten til punktene i et forslag."""
    found = found.copy()
    # Linjen holder den avstanden til kanten som brukeren har valgt.
    along = _even(np.gradient(found[1:], axis=0))
    along /= np.maximum(np.hypot(*along.T), 1e-9)[:, None]
    found[1:] -= np.stack([-along[:, 1], along[:, 0]], axis=1) * aside * RESOLUTION
    smooth = _even(found)
    if bend is not None:
        # En krapp sving ville blitt kuttet av så mye glatting.
        away = np.maximum(bend[0] - np.arange(len(found)), np.arange(len(found)) - bend[1])
        near = np.clip(1 - away * RESOLUTION / (EVEN / 2), 0, 1)[:, None]
        smooth += (_even(found, BAND) - smooth) * near
    fade = np.clip(1 - np.arange(len(found)) * RESOLUTION / EVEN, 0, 1)
    smooth += (found[0] - smooth[0]) * fade[:, None]
    if style:
        before = tuple(np.asarray(line[-2], dtype=float).tolist())
        return draw_like([tuple(place) for place in _every(smooth, APART).tolist()], style, before)[1:]
    return simplify(smooth, TOLERANCE)[1:]


def _follow(
    picture: Picture,
    likeness: Likeness,
    tail: np.ndarray,
    aside: int,
    behind: float,
    doubtful: float,
    forward: np.ndarray | None = None,
) -> list[tuple[np.ndarray, list[float]]]:
    """Følg kanten med både etapper og buer. Gir en eller to veier, hver som fra ``_onwards``.

    Etappene er sikrest der kanten er nokså rett, og buene kommer lenger i svinger.
    Går de samme vei, brukes den som kommer lengst. Skilles de, og begge går et stykke
    videre til hver sin kant, er begge med. Ellers stopper forslaget der de skilles.
    """
    found = []
    for path, paid in (
        _onwards(picture, likeness, tail, aside, behind, doubtful, forward),
        _along_curves(picture, likeness, tail, aside, behind, forward),
    ):
        count = max(_sure(paid) + round(UNSURE / RESOLUTION), 0)
        found.append((path[: len(tail) + count], paid[:count]))
    stages, curves = found
    shortest = round((SHORTEST + UNSURE) / RESOLUTION)
    if len(curves[1]) <= shortest:
        return [stages]
    if len(stages[1]) <= shortest:
        return [curves]
    # Enden på det korteste er usikker. Etappene går for eksempel litt forbi et hjørne før de stopper.
    count = min(len(stages[1]), len(curves[1])) - round(LOOSE_END / RESOLUTION)
    short, long = sorted((path[len(tail) - 1 :] for path, _ in found), key=len)
    away = distance(long[1 : max(count, 1) + 1], short)
    if away.max() > AGREE:
        count = int((away > AGREE).argmax())
        arm = (len(short) - count) * RESOLUTION
        if arm >= ARM and distance(long[[len(short) - 1]], short)[0] >= FORK:
            return [stages, curves]
        return [(stages[0][: len(tail) + count], stages[1][:count])]
    return [curves if len(curves[1]) >= len(stages[1]) + PIECE // 2 else stages]


def _along_curves(
    picture: Picture, likeness: Likeness, tail: np.ndarray, aside: int, behind: float, forward: np.ndarray | None
) -> tuple[np.ndarray, list[float]]:
    """Følg kanten videre med korte buer, og mål sidene på tvers av buen. Gir det samme som ``_onwards``.

    Mange veier følges samtidig. Den første buen på den beste beholdes når det er
    sett noen buer lenger fram, så en feil vei kan forkastes i tide.
    """
    if forward is None:
        forward = _direction(tail[-round(HEADING / RESOLUTION) - 1 :])
    band = round(BAND / RESOLUTION)
    across = np.concatenate([np.arange(-band, 0), np.arange(1, band + 1)]) * RESOLUTION
    bows = np.array(sorted({side * bow for bow in CURVES for side in (1, -1)}))
    along = np.arange(1, PIECE + 1) * RESOLUTION
    turned, halfway = bows[:, None] * along, bows[:, None] * (along - RESOLUTION / 2)
    x, y = (function(halfway).cumsum(axis=1) * RESOLUTION for function in (np.cos, np.sin))

    aims = np.radians(sorted({side * aim for aim in AIMS for side in (1, -1)}))
    aim, shift = (values.ravel() for values in np.meshgrid(aims, (-1, 0, 1)))
    end = tail[-1] + np.array([-forward[1], forward[0]]) * ((aside + shift) * RESOLUTION)[:, None]
    heading, bow = np.arctan2(forward[1], forward[0]) + aim, np.zeros(len(aim))
    total = (aim / np.radians(20)) ** 2 / 2 + np.abs(shift) * 0.3

    waiting: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    """Buene som ikke er valgt ennå: hvilken vei hver fortsetter, stedene, og prisen for hver halvdel."""
    path, paid = [tail], []
    while len(paid) * RESOLUTION < AHEAD:
        cos, sin = np.cos(heading)[:, None, None], np.sin(heading)[:, None, None]
        places = end[:, None, None] + np.stack([cos * x - sin * y, sin * x + cos * y], axis=-1)
        headings = heading[:, None, None] + turned
        seen = likeness.sample(
            places[..., 0, None] - np.sin(headings)[..., None] * across,
            places[..., 1, None] + np.cos(headings)[..., None] * across,
        )[..., 0]
        # Gjennomsnittet av hver halve bue, så enkelttrær betyr mindre.
        seen = seen.reshape(*seen.shape[:2], 2, PIECE // 2, 2 * band).mean(axis=3)
        price = _doubt(seen[..., :band].mean(axis=-1, keepdims=True), seen[..., band:].mean(axis=-1, keepdims=True))
        sums = total[:, None] + price.sum(axis=2) + SWING * (bows - bow[:, None]) ** 2 + np.abs(bows)
        # De billigste går videre, men bare én av dem som kommer til samme sted i samme retning.
        order = np.unravel_index(np.argsort(sums, axis=None)[: CHOICES * 6], sums.shape)
        turn = heading[order[0]] + turned[order[1], -1]
        last = np.column_stack([places[order][:, -1] // 0.6, turn // 0.2])
        kept = np.sort(np.unique(last, axis=0, return_index=True)[1])[:CHOICES]
        came, chosen = order[0][kept], order[1][kept]
        waiting.append((came, places[came, chosen], price[came, chosen]))
        end, heading, bow = places[came, chosen, -1], heading[came] + turned[chosen, -1], bows[chosen]
        total = sums[came, chosen]
        if len(waiting) < PIECES:
            continue
        at, way = int(total.argmin()), []
        for before, _, _ in reversed(waiting):
            way.append(at)
            at = before[at]
        way.reverse()
        prices = np.concatenate([own[at] for at, (_, _, own) in zip(way, waiting)])
        if behind + prices[:3].mean() > DOUBTFUL_CURVE:  # Den første buen, og halve den neste.
            break
        path.append(waiting[0][1][way[0]])
        paid.extend(np.repeat(prices[:2], PIECE // 2).tolist())
        if not picture.covers(path[-1][-1], SHORTEST):
            break
        # Bare veiene som begynner med den samme buen, følges videre.
        first = np.arange(len(total))
        for before, _, _ in reversed(waiting[1:]):
            first = before[first]
        same = first == way[0]
        waiting = [*waiting[1:-1], tuple(values[same] for values in waiting[-1])]
        end, heading, bow, total = end[same], heading[same], bow[same], total[same]
    return np.vstack(path), paid


def _onwards(
    picture: Picture,
    likeness: Likeness,
    tail: np.ndarray,
    aside: int,
    behind: float,
    doubtful: float,
    forward: np.ndarray | None = None,
) -> tuple[np.ndarray, list[float]]:
    """Følg kanten videre en etappe om gangen: stedene med ``tail`` først, og prisen for hvert nytt sted.

    ``forward`` er retningen fra enden av ``tail``, når den ikke skal måles langs den.
    """
    band = round(BAND / RESOLUTION)
    reach = round(WIDTH / RESOLUTION)
    stage = round(STAGE / RESOLUTION)
    heading = round(HEADING / RESOLUTION)
    steps = np.arange(round(SIGHT / RESOLUTION) + 1) * RESOLUTION
    offsets = np.arange(-reach - band, reach + band + 1) * RESOLUTION
    first = 0 if forward is None else len(tail) - 1
    # Den første etappen begynner på kanten, som kan ligge litt til siden for linjen.
    path, paid, center = tail, [], reach + aside
    while (len(path) - len(tail)) * RESOLUTION < AHEAD:
        if forward is None:
            forward = _direction(path[max(len(path) - heading - 1, first) :])
        side = np.array([-forward[1], forward[0]])
        places = path[-1] + forward * steps[:, None] + side * offsets[:, None, None]
        strip = likeness.sample(places[..., 0], places[..., 1])
        cost = _doubt(*_sides(_smooth(strip, band // 2), band))
        start = np.full(len(cost), 1e6)
        start[center - 1 : center + 2] = 1, 0, 1
        rows = _steady_path(cost, start + cost[:, 0])
        price = cost[rows, np.arange(len(rows))]
        if behind + price[: 2 * stage + 1].mean() > doubtful:
            break
        path = np.vstack([path, places[rows + band, np.arange(len(rows))][1 : stage + 1]])
        paid.extend(price[1 : stage + 1])
        center, forward = reach, None
        if not picture.covers(path[-1], SHORTEST):
            break
    return path, paid


def _sure(paid: list[float], lost: float | None = None) -> int:
    """Hvor mange av stedene som beholdes, når enden der kanten er borte, kuttes."""
    sure = np.flatnonzero(np.array(paid) <= (LOST if lost is None else lost))
    return (int(sure[-1]) if len(sure) else -1) + 1 - round(UNSURE / RESOLUTION)


class _Bends(NamedTuple):
    """Linjer som går rett fram, snur til venstre og går litt videre. En rad for hver, med start i 0 mot øst."""

    x: np.ndarray
    y: np.ndarray
    heading: np.ndarray
    """Retningen i hvert sted, i radianer."""
    used: np.ndarray
    """Stedene som er med. Linjene er ikke like lange."""
    first: np.ndarray
    """Stedet svingen begynner."""
    last: np.ndarray
    """Stedet svingen slutter."""
    radius: np.ndarray


@cache
def _bends() -> _Bends:
    rows = []
    for before in range(BEFORE_BEND + 1):
        for radius in BENDS:
            for angle in np.radians(ANGLES):
                first, count = round(before / RESOLUTION), round(radius * angle / RESOLUTION)
                rows.append((first, first + count, angle / count, radius))
    first, last = (np.array([row[i] for row in rows]) for i in (0, 1))
    after = round(AFTER_BEND / RESOLUTION)
    at = np.arange(last.max() + after)
    turning = ((at >= first[:, None]) & (at < last[:, None])) * np.array([row[2] for row in rows])[:, None]
    heading = turning.cumsum(axis=1) - turning / 2
    x, y = (function(heading).cumsum(axis=1) * RESOLUTION for function in (np.cos, np.sin))
    return _Bends(x, y, heading, at < last[:, None] + after, first, last, np.array([row[3] for row in rows]))


def _around(
    likeness: Likeness, tail: np.ndarray, aside: int, behind: float
) -> tuple[np.ndarray, tuple[int, int], np.ndarray] | None:
    """Den beste svingen tilbake etter ``tail``, eller None når ingen er tydelig.

    Gir stedene, hvor i dem svingen begynner og slutter, og retningen etter den.
    En sving i enden av en vei er krappere enn etappene kan følge, så her prøves
    ferdige svinger i mange størrelser, til begge sider.
    """
    forward = _direction(tail[-round(HEADING / RESOLUTION) - 1 :])
    left = np.array([-forward[1], forward[0]])
    origin = tail[-1] + left * aside * RESOLUTION
    band = round(BAND / RESOLUTION)
    bends, best = _bends(), None
    # Annethvert sted holder for å velge.
    used = bends.used[:, ::2]
    x, y, heading = (values[:, ::2][used] for values in (bends.x, bends.y, bends.heading))
    at = np.broadcast_to(np.arange(used.shape[1]) * 2, used.shape)
    curved = used & (at >= bends.first[:, None] - 2) & (at <= bends.last[:, None] + 2)
    across = np.arange(1, band + 1)[:, None] * RESOLUTION

    def look(turn, x, y):
        """Hvor likt stedene er innsiden av en sving til venstre (1) eller høyre (-1)."""
        places = origin + x[..., None] * forward + y[..., None] * left * turn
        return likeness.sample(places[..., 0], places[..., 1]) * turn

    for turn in (1, -1):
        inner = look(turn, x - np.sin(heading) * across, y + np.cos(heading) * across).mean(axis=0)
        outer = look(turn, x + np.sin(heading) * across, y - np.cos(heading) * across).mean(axis=0)
        cost = np.zeros(used.shape)
        cost[used] = _doubt(outer, inner)
        total = np.cumsum(np.pad(cost, ((0, 0), (1, 0))), axis=1)
        worst = ((total[:, STRIDE:] - total[:, :-STRIDE]) / STRIDE * used[:, STRIDE - 1 :]).max(axis=1)
        price = cost.sum(axis=1) / used.sum(axis=1)
        score = price + (cost * curved).sum(axis=1) / curved.sum(axis=1) + worst / 2
        chosen = int(score.argmin())
        if best is None or score[chosen] < best[0]:
            best = float(score[chosen]), chosen, turn, float(price[chosen])
    _, chosen, turn, price = best
    side = left * turn
    if behind + price > DOUBTFUL_BEND:
        return None
    used, first, last = bends.used[chosen], int(bends.first[chosen]), int(bends.last[chosen])
    x, y, heading = (values[chosen][used] for values in (bends.x, bends.y, bends.heading))
    middle, width = y[first:last].mean(), bends.radius[chosen] * 0.8
    beyond = x.max() + np.arange(1, round(BEYOND / RESOLUTION) + 1)[:, None] * RESOLUTION
    beyond, along = np.broadcast_arrays(beyond, middle + np.linspace(-width, width, 7))
    if look(turn, beyond, along).mean() > -OUTSIDE:
        return None
    # En skygge lyses bare opp av himmelen, så den er blåere enn trær og gress.
    places = origin + beyond[..., None] * forward + along[..., None] * side
    outside = tail - side * across[..., None]
    past, usual = (likeness.picture.sample(at[..., 0], at[..., 1]).mean(axis=(0, 1)) for at in (places, outside))
    if not likeness.picture.relief and (past - usual)[2] - (past - usual)[0] > SHADE:
        return None
    # Til slutt flyttes svingen dit kanten er, som langs etappene.
    count = (len(x) // STRIDE) * STRIDE
    x, y, heading = (np.concatenate([[0], values[:count]]) for values in (x, y, heading))
    offsets = np.arange(-SLACK - band, SLACK + band + 1)[:, None] * RESOLUTION
    x, y = x - np.sin(heading) * offsets, y + np.cos(heading) * offsets
    cost = _doubt(*_sides(look(turn, x, y), band))
    start = np.full(len(cost), 1e6)
    start[SLACK] = 0
    rows = _steady_path(cost, start) + band
    x, y = (values[rows, np.arange(count + 1)][1:, None] for values in (x, y))
    onwards = np.cos(heading[-1]) * forward + np.sin(heading[-1]) * side
    return origin + x * forward + y * side, (first, last), onwards


def until_boundary(
    start: XY, line: Sequence[XY], gap: Callable[[XY, float], float | None]
) -> tuple[list[XY], XY | None]:
    """Den delen av forslaget som kan brukes, og stedet det møter en grense, eller None.

    ``gap`` gir avstanden fra et sted til nærmeste grense innenfor en rekkevidde. En
    grense ved siden av, som på andre siden av en grøft, stopper ikke forslaget. Glir
    det over på den, kuttes det der de begynte å nærme seg hverandre.
    """
    kept: list[XY] = []
    walked, gone = [start], [0.0]
    """Steder for hver meter langs forslaget, og hvor langt det er dit."""
    previous, before = start, 0.0
    for place in line:
        length = hypot(place[0] - previous[0], place[1] - previous[1])
        for step in range(1, int(length) + 2):
            share = min(step / max(length, 1e-9), 1)
            at = tuple(a + (b - a) * share for a, b in zip(previous, place))
            along = before + share * length
            near = gap(at, MEET) if along >= FREE else None
            if near is not None:
                back = max(len(walked) - 2, 0)
                earlier = gap(walked[back], BESIDE)
                if earlier is None or earlier - near >= TOWARDS * (along - gone[back]):
                    return kept, at
                if near < min(TOUCH, earlier):
                    beside = gap(start, BESIDE)
                    if beside is None or beside < TOUCH:
                        return kept, at  # Den lå ikke ved siden av, så her møtes de i en spiss vinkel.
                    return _before_closing(walked, gone, [*kept, place], gap, max(0.7 * beside, TOUCH)), None
            walked.append(at)
            gone.append(along)
        kept.append(place)
        previous, before = place, before + length
    return kept, None


def _before_closing(walked, gone, line, gap, wanted: float) -> list[XY]:
    """Forslaget fram til det siste stedet som er minst ``wanted`` meter fra grensen ved siden av."""
    last = len(walked) - 1
    while last and (near := gap(walked[last], BESIDE)) is not None and near < wanted:
        last -= 1
    if gone[last] < SHORTEST:
        return []
    result, length, previous = [], 0.0, walked[0]
    for place in line:
        length += hypot(place[0] - previous[0], place[1] - previous[1])
        if length >= gone[last] - 1:
            break
        result.append(place)
        previous = place
    return [*result, walked[last]]


def beside(line: Sequence[XY], boundaries: Sequence[Sequence[XY]], style: Style | None = None) -> list[XY]:
    """Et forslag parallelt med en nabogrense, uten stedet linjen slutter nå. Tom når ingen passer.

    Naboen passer når slutten på linjen har gått langs den i jevn avstand, på
    samme side. Forslaget holder den avstanden videre, og slutter der naboen
    slutter. Bildet brukes ikke.
    """
    if len(line) < 2:
        return []
    tail = _every(line, 1.0, ALONG)
    if len(tail) < SHORTEST + 1:
        return []
    best = None
    for boundary in boundaries:
        curve = np.asarray(boundary, dtype=float)
        if len(curve) < 2:
            continue
        away, at, lengths = _along(tail, curve)
        spread = float(np.std(away))  # Med fortegn, så en grense som krysses, ikke teller.
        if not NEAREST <= np.median(np.abs(away)) < FARTHEST_BESIDE or spread > UNEVEN:
            continue
        if abs(at[-1] - at[0]) < 0.7 * (len(tail) - 1):  # Linjen går ikke langs den.
            continue
        if best is None or spread < best[0]:
            best = spread, curve, float(np.median(away[-5:])), at, lengths
    if best is None:
        return []
    _, curve, offset, at, lengths = best
    onwards = at[-1] + (1 if at[-1] > at[0] else -1) * np.arange(1.0, NEXT + 0.5)
    onwards = onwards[(onwards >= 0) & (onwards <= lengths[-1])]
    if len(onwards) < SHORTEST:
        return []

    def place(distances: np.ndarray) -> np.ndarray:
        return np.stack([np.interp(distances, lengths, curve[:, i]) for i in (0, 1)], axis=1)

    # Retningen til naboen, som siden av den regnes fra.
    forward = place(np.minimum(onwards + 0.5, lengths[-1])) - place(np.maximum(onwards - 0.5, 0))
    forward /= np.maximum(np.hypot(*forward.T), 1e-9)[:, None]
    way = place(onwards) + np.stack([-forward[:, 1], forward[:, 0]], axis=1) * offset
    way = np.vstack([np.asarray(line[-1], dtype=float), way])
    if style:
        before = tuple(np.asarray(line[-2], dtype=float).tolist())
        return draw_like([tuple(p) for p in _every(way, APART).tolist()], style, before)[1:]
    return simplify(way, TOLERANCE)[1:]


def _along(places: np.ndarray, curve: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Avstanden fra hvert sted til kurven, positiv til venstre for den, og hvor langt ute på den det er.

    Gir også avstanden ut til hvert punkt i kurven.
    """
    start, step = curve[:-1], np.diff(curve, axis=0)
    squared = np.maximum((step**2).sum(axis=1), 1e-12)
    share = np.clip(((places[:, None] - start) * step).sum(axis=2) / squared, 0, 1)
    off = places[:, None] - (start + share[..., None] * step)
    lengths = np.concatenate([[0], np.cumsum(np.sqrt(squared))])
    nearest, rows = np.hypot(off[..., 0], off[..., 1]).argmin(axis=1), np.arange(len(places))
    off, own = off[rows, nearest], step[nearest]
    side = np.sign(own[:, 0] * off[:, 1] - own[:, 1] * off[:, 0])
    return np.hypot(*off.T) * side, lengths[nearest] + share[rows, nearest] * np.sqrt(squared[nearest]), lengths


def repeats(suggestion: Sequence[XY], refused: Sequence[XY]) -> bool:
    """Om forslaget, regnet fra stedet linjen slutter, går samme vei som et som ble avvist."""
    places = _every(suggestion, RESOLUTION)[round(UNSURE / RESOLUTION) :]  # De første meterne er alltid like.
    if not len(places):
        return False
    return bool((distance(places, np.asarray(refused, dtype=float)) < SAME).mean() > LEAST_SAME)


def _every(line: Sequence[XY] | np.ndarray, step: float, length: float = np.inf) -> np.ndarray:
    """Steder langs slutten av linjen med samme avstand, og det siste punktet til slutt."""
    points = np.asarray(line, dtype=float)
    lengths = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(points, axis=0).T))])
    total = float(lengths[-1])
    at = np.arange(total, max(total - length, 0.0), -step)[::-1]
    if length == np.inf:
        at[:1] = 0  # Også det første punktet er med.
    return np.stack([np.interp(at, lengths, points[:, i]) for i in (0, 1)], axis=1)


def _direction(places: np.ndarray) -> np.ndarray:
    """Retningen stedene går i, som en vektor med lengde 1."""
    count = np.arange(len(places)) - (len(places) - 1) / 2
    forward = count @ places
    return forward / max(float(np.hypot(*forward)), 1e-9)


def _learn(
    picture: Picture, tail: np.ndarray, traits: Traits | None, weakest: float | None = None
) -> tuple[Likeness, int, float, float] | None:
    """Skillet mellom de to sidene av linjen, eller None når de er for like.

    Gir likheten med hver side, hvor mange steg til venstre for linjen kanten
    ligger, prisen for å følge kanten langs linjen, og hvor godt sidene skilles. Fargene og trekkene veies
    etter hvor godt de skiller sidene (lineær diskriminantanalyse).
    """
    weakest = WEAKEST if weakest is None else weakest
    along = np.gradient(tail, axis=0)
    along /= np.maximum(np.hypot(*along.T), 1e-9)[:, None]
    normal = np.stack([-along[:, 1], along[:, 0]], axis=1)
    band = round(BAND / RESOLUTION)
    across = np.arange(-SLACK - band, SLACK + band + 1) * RESOLUTION
    places = tail + normal * across[:, None, None]
    looks = _look(picture, traits, places[..., 0], places[..., 1]).astype(float)
    best = 0.0
    for shift in range(2 * SLACK + 1):
        right, left = (
            looks[first : first + band].reshape(-1, looks.shape[-1]) for first in (shift, shift + band + 1)
        )
        change = left.mean(axis=0) - right.mean(axis=0)
        if np.linalg.norm(change) < weakest:
            continue
        # Tillegget gjør at en farge eller et trekk som nesten ikke varierer, ikke bestemmer alt.
        varies = (np.cov(left.T) + np.cov(right.T)) / 2
        varies += np.eye(len(varies)) * (0.05 * np.trace(varies) / len(varies) + 4)
        weights = np.linalg.solve(varies, change)
        strength = float(change @ weights)
        if strength > best:
            best, scale = strength, weights * 2 / strength
            middle = (left.mean(axis=0) + right.mean(axis=0)) / 2
    if not best:
        return None

    missing = picture.missing()
    if missing is not None:
        if (picture._replace(pixels=missing[..., None]).sample(places[..., 0], places[..., 1]) > 0).any():
            return None
    likeness = Likeness(picture, traits, middle.astype(np.float32), scale.astype(np.float32))
    # Stedet kanten ligger, måles på samme måte som langs forslaget.
    prices = _doubt(*_sides(likeness.of(looks.astype(np.float32)), band)).mean(axis=1)
    chosen = int(prices.argmin())
    return likeness, chosen - SLACK, float(prices[chosen]), best


def _doubt(right: np.ndarray, left: np.ndarray) -> np.ndarray:
    """Prisen for å gå hvert sted: 0 der sidene er som langs linjen, 1 der de ikke er."""
    right, left = right[..., 0], left[..., 0]
    unlike = (np.abs(left - 1) + np.abs(right + 1)) / 4
    return (1 - np.clip((left - right) / 2, 0, 1) + np.clip(unlike, 0, 1)) / 2


def _steady_path(cost: np.ndarray, start: np.ndarray) -> np.ndarray:
    """Raden i hver kolonne på den billigste veien, der det koster å endre retning."""
    rows, moves = np.arange(len(cost)), np.arange(-STRIDE, STRIDE + 1)
    count = (cost.shape[1] - 1) // STRIDE
    turning = TURN * (moves[:, None] - moves) ** 2
    came = rows - moves[:, None]
    outside = (came < 0) | (came >= len(rows))
    came = np.clip(came, 0, len(rows) - 1)
    part = np.arange(1, STRIDE + 1)
    between = np.clip(came[..., None] + np.rint(moves[:, None] * part / STRIDE).astype(int)[:, None], 0, len(rows) - 1)
    best, before = start + TURN * moves[:, None] ** 2, []
    """Prisen for å gå videre fra hver rad med hvert skritt."""
    for stride in range(count):
        reached = np.take_along_axis(best, came, 1) + cost[between, stride * STRIDE + part].sum(axis=2)
        reached[outside] = 1e6
        options = reached[:, None] + turning[..., None]
        before.append(options.argmin(axis=0))
        best = options.min(axis=0)
    move, row = np.unravel_index(int(reached.argmin()), reached.shape)
    path = [np.array([row])]
    for stride in range(count - 1, -1, -1):
        step = moves[move]
        row = row - step
        path.append(row + np.rint(step * np.arange(STRIDE) / STRIDE).astype(int))
        if stride:
            move = before[stride - 1][move, row]
    return np.concatenate(path[::-1])


def _even(places: np.ndarray, length: float = EVEN) -> np.ndarray:
    """Gjennomsnittet langs linjen, så småhopp og trappetrinn forsvinner."""
    half = min(int(length / RESOLUTION) // 2, len(places) - 1)
    padded = np.pad(places, ((half + 1, half), (0, 0)), mode="reflect", reflect_type="odd")
    total = np.cumsum(padded - padded[0], axis=0)
    return (total[2 * half + 1 :] - total[: -2 * half - 1]) / (2 * half + 1) + padded[0]


def _sides(strip: np.ndarray, band: int) -> tuple[np.ndarray, np.ndarray]:
    """Middelfargen i beltet på hver side av alle stedene i stripen, på tvers av den første aksen."""
    total = np.cumsum(np.pad(strip, ((1, 0), (0, 0), (0, 0))), axis=0, dtype=np.float64)
    means = (total[band:] - total[:-band]) / band
    return means[:-band], means[band:]


def _cost(below, above, wanted, change) -> np.ndarray:
    """Prisen for å gå hvert sted: 0 der kanten er lik den som følges, 1 der den ikke er."""
    strength = float(np.linalg.norm(change))
    unlike = sum(np.linalg.norm(colors - color, axis=2) for colors, color in zip((below, above), wanted))
    weak = 1 - np.clip((above - below) @ change / strength**2, 0, 1)
    return (weak + np.clip(unlike / (2 * strength), 0, 1)) / 2


def _smooth(strip: np.ndarray, width: int) -> np.ndarray:
    """Gjennomsnittet langs stripen, så enkelttrær og striper betyr mindre."""
    padded = np.pad(strip, ((0, 0), (width + 1, width), (0, 0)), mode="edge")
    total = np.cumsum(padded, axis=1, dtype=np.float64)
    return (total[:, 2 * width + 1 :] - total[:, : -2 * width - 1]) / (2 * width + 1)


def _best_path(cost: np.ndarray) -> np.ndarray:
    """Den billigste raden for hver kolonne, fra midten i den første til midten i den siste."""
    rows = len(cost)
    middle, big = rows // 2, 1e9
    start = np.full(rows, big)
    start[middle] = 0
    _, chosen = _spread(cost, start)
    return _back(chosen, middle)


def _spread(cost: np.ndarray, best: np.ndarray, bend: float = BEND) -> tuple[np.ndarray, np.ndarray]:
    """Prisen for å nå hver rad i den siste kolonnen, fra prisene i den første, og veien dit."""
    rows, columns = cost.shape
    moves = range(-STEEPEST, STEEPEST + 1)
    chosen = np.zeros((columns, rows), dtype=np.int8)
    for column in range(1, columns):
        padded = np.pad(best, STEEPEST, constant_values=1e9)
        options = np.stack([padded[STEEPEST + m : STEEPEST + m + rows] + bend * abs(m) for m in moves])
        pick = options.argmin(axis=0)
        chosen[column] = pick - STEEPEST
        best = options[pick, np.arange(rows)] + cost[:, column]
    return best, chosen


def _back(chosen: np.ndarray, last: int) -> np.ndarray:
    """Raden i hver kolonne på veien som ender i ``last``."""
    path = np.empty(len(chosen), dtype=int)
    path[-1] = last
    for column in range(len(chosen) - 1, 0, -1):
        path[column - 1] = path[column] + chosen[column, path[column]]
    return path


def simplify(line: Sequence[XY], tolerance: float) -> list[XY]:
    """Fjern punkt som ligger nærmere enn ``tolerance`` fra linjen uten dem (Douglas-Peucker)."""
    points = np.asarray(line, dtype=float)
    keep, waiting = {0, len(points) - 1}, [(0, len(points) - 1)]
    while waiting:
        first, last = waiting.pop()
        if last - first < 2:
            continue
        away = distance(points[first + 1 : last], points[[first, last]])
        worst = int(away.argmax())
        if away[worst] > tolerance:
            middle = first + 1 + worst
            keep.add(middle)
            waiting += [(first, middle), (middle, last)]
    return [tuple(points[i].tolist()) for i in sorted(keep)]


def distance(places: np.ndarray, line: np.ndarray) -> np.ndarray:
    """Avstanden fra hvert sted til nærmeste sted på linjen."""
    a, step = line[:-1], np.diff(line, axis=0)
    square = np.maximum((step**2).sum(axis=1), 1e-12)
    along = np.clip(((places[:, None] - a) * step).sum(axis=2) / square, 0, 1)
    return np.linalg.norm(places[:, None] - (a + along[:, :, None] * step), axis=2).min(axis=1)
