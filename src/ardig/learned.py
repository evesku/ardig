"""Forslag som er lært av linjene brukeren har tegnet før.

Veien videre er satt sammen av korte buer. Et lite nevralt nett sier hvor trolig det
er at brukeren går langs hver av dem, ut fra bildet, slutten på linjen og svingen. Det
trenes på det brukeren faktisk tegnet, også der det ikke kom noe forslag, og blir
derfor bedre når det er tegnet mer. Alt regnes på maskinen. Eksemplene som lagres, er
tall om farger og kanter, og ikke bilder eller koordinater. Krever numpy.
"""

from __future__ import annotations

import io
import time
from collections.abc import Callable, Iterable, Sequence
from math import hypot
from pathlib import Path
from typing import NamedTuple

import numpy as np

from .edges import (
    APART, BEHIND, EVEN, HEADING, RESOLUTION, TOLERANCE, Likeness, Picture, _direction, _doubt, _every, _even,
    _learn, distance, simplify,
)
from .habits import Style, draw_like
from .session import write_file
from .suggestion_log import ON

XY = tuple[float, float]

VERSION = 1
"""Økes når trekkene eller buene endres, så gamle eksempler og modeller ikke brukes."""
PIECE = 8
"""Hvor mange steg hver bue er, på ``RESOLUTION`` meter."""
BOWS = np.array([-0.4, -0.25, -0.17, -0.1, -0.05, -0.02, 0, 0.02, 0.05, 0.1, 0.17, 0.25, 0.4])
"""Hvor krappe buene er: 1 delt på radiusen i meter."""
CORNERS = np.radians([-90, -65, -45, -25, 25, 45, 65, 90])
"""Knekkene linjen kan gjøre før den går rett videre."""
BOW = np.concatenate([BOWS, np.zeros(len(CORNERS))])
CORNER = np.concatenate([np.zeros(len(BOWS)), CORNERS])
WAYS = len(BOW)
LONGEST = 19
"""Så mange buer framover går søket."""
KEPT = 14
"""Så mange veier følges samtidig."""
SURE = 0.25
"""Forslaget kuttes der det er mindre trolig enn dette at hele veien dit er riktig."""
FEWEST = 3
"""Så mange buer må forslaget ha for å vises."""
SHORTEST = 2.0
"""Den korteste linjen det foreslås noe etter, i meter."""
MARGIN = 20.0
"""Så langt rundt linjen må bildet til et eksempel nå, i meter."""
STEPS = 4
"""Så mange buer langs det som ble tegnet, blir eksempler fra hvert sted."""
NEAR, MEAN_NEAR = 0.8, 0.5
"""Så langt unna det som ble tegnet kan en bue gå, på det meste og i snitt, og være riktig. I meter."""

LINES = 25
"""Så mange linjer må være tegnet før forslagene brukes."""
MANY = 800
"""Så mange steder må linjene ha eksempler fra før forslagene brukes."""
NEW = 5
"""Nettet trenes på nytt når det er kommet så mange nye linjer."""
MOST = 6000
"""Så mange steder trenes det på. De nyeste linjene går først."""
EVERY = 5
"""Hver femte linje trenes det ikke på. Den brukes til å måle om et nytt nett er bedre."""
WORSE = 1.01
"""Et nytt nett brukes ikke når målet er så mye dårligere enn for det forrige."""
LAYERS = (48, 24)
ROUNDS = 14
BATCH = 1024
RATE = 3e-3
DECAY = 1e-3

_along = np.arange(1, PIECE + 1) * RESOLUTION
_turned = CORNER[:, None] + BOW[:, None] * _along
_halfway = CORNER[:, None] + BOW[:, None] * (_along - RESOLUTION / 2)
_X, _Y = (function(_halfway).cumsum(axis=1) * RESOLUTION for function in (np.cos, np.sin))
ACROSS = np.arange(-8, 9) * RESOLUTION
"""Stedene på tvers av linjen det ses på. Høyre side er negativ."""
RIGHT, LEFT = slice(4, 8), slice(9, 13)


class Place:
    """Enden av en linje, og det slutten av den sier om hva som følges."""

    def __init__(self, picture: Picture, line: Sequence[XY]):
        self.picture = picture
        self.tail = tail = _every(line, RESOLUTION, BEHIND)
        edge = _learn(picture, tail, None, weakest=2.0) if len(tail) > 9 else None
        self.likeness: Likeness | None
        self.likeness, self.aside, self.behind, self.strength = edge or (None, 0, 1.0, 0.0)
        along = np.gradient(tail, axis=0)
        along /= np.maximum(np.hypot(*along.T), 1e-9)[:, None]
        normal = np.stack([-along[:, 1], along[:, 0]], axis=1)
        places = tail[:, None] + normal[:, None] * (ACROSS + self.aside * RESOLUTION)[:, None]
        seen = picture.sample(places[..., 0], places[..., 1])
        last = seen[-round(6 / RESOLUTION) :]
        self.right, self.left = (last[:, side].reshape(-1, 3).mean(axis=0) for side in (RIGHT, LEFT))
        self.all_right, self.all_left = (seen[:, side].reshape(-1, 3).mean(axis=0) for side in (RIGHT, LEFT))
        self.middle = float(seen[:, 7:10].mean() - (seen[:, 4:6].mean() + seen[:, 11:13].mean()) / 2)
        self.rough = [float(seen[:, side].mean(axis=2).std()) for side in (RIGHT, LEFT)]
        self.sharp = float(np.linalg.norm(seen[:, 8:11].mean(axis=(0, 1)) - seen[:, 6:8].mean(axis=(0, 1))))
        end = _direction(tail[-9:])
        before = _direction(tail[-18:-8]) if len(tail) >= 18 else end
        self.heading = float(np.arctan2(end[1], end[0]))
        self.bow = float(np.arctan2(before[0] * end[1] - before[1] * end[0], before @ end)) / 3.6

    def look(self, end: np.ndarray, heading: np.ndarray, bow: np.ndarray, depth: int) -> tuple:
        """Alle buene fra hvert sted i ``end``: stedene, retningen de ender i, og trekkene.

        ``bow`` er buen som førte dit, og ``depth`` hvor mange buer det er siden linjen sluttet.
        """
        shape = (len(end), WAYS)
        cos, sin = np.cos(heading)[:, None, None], np.sin(heading)[:, None, None]
        places = end[:, None, None] + np.stack([cos * _X - sin * _Y, sin * _X + cos * _Y], axis=-1)
        headings = heading[:, None, None] + _turned
        offset = ACROSS + self.aside * RESOLUTION
        seen = self.picture.sample(
            places[..., 0, None] - np.sin(headings)[..., None] * offset,
            places[..., 1, None] + np.cos(headings)[..., None] * offset,
        )
        near_right, near_left = seen[..., RIGHT, :], seen[..., LEFT, :]
        right, left = near_right.mean(axis=(2, 3)), near_left.mean(axis=(2, 3))
        change = left - right
        contrast = np.linalg.norm(change, axis=-1)
        far = np.linalg.norm(seen[..., 13:17, :].mean(axis=(2, 3)) - seen[..., 0:4, :].mean(axis=(2, 3)), axis=-1)
        usual = self.left - self.right
        size = max(float(np.linalg.norm(usual)), 1.0)
        recent = np.stack([np.linalg.norm(right - self.right, axis=-1), np.linalg.norm(left - self.left, axis=-1)])
        whole = np.stack(
            [np.linalg.norm(right - self.all_right, axis=-1), np.linalg.norm(left - self.all_left, axis=-1)]
        )
        step = seen[..., 9:11, :].mean(axis=3) - seen[..., 6:8, :].mean(axis=3)
        sharp, even = np.linalg.norm(step.mean(axis=2), axis=-1), np.linalg.norm(step, axis=-1).min(axis=-1)
        gray = seen.mean(axis=-1)
        sides = (gray[..., 4:6].mean(axis=(2, 3)) + gray[..., 11:13].mean(axis=(2, 3))) / 2
        middle = gray[..., 7:10].mean(axis=(2, 3)) - sides
        rough = np.stack([gray[..., side].std(axis=(2, 3)) for side in (RIGHT, LEFT)])
        if self.likeness is None:
            first = second = highest = np.full(shape, 1.5)
            unlike = np.full((2, *shape), 1.5)
        else:
            like = self.likeness.of(np.concatenate([near_right, near_left], axis=3))[..., 0]
            like_right, like_left = like[..., :4].mean(axis=3), like[..., 4:].mean(axis=3)
            price = _doubt(like_right[..., None], like_left[..., None])
            first, second = price[..., : PIECE // 2].mean(axis=-1), price[..., PIECE // 2 :].mean(axis=-1)
            highest = price.max(axis=-1)
            unlike = np.sort(np.stack([np.abs(like_right.mean(-1) + 1), np.abs(like_left.mean(-1) - 1)]), axis=0)
        same_way = change @ usual / size
        curving = np.sign(np.where(np.abs(bow) > 0.01, bow, self.bow))[:, None]
        turn = CORNER + BOW * PIECE * RESOLUTION
        traits = [
            first, second, highest, *unlike, contrast, far, same_way / size, same_way / np.maximum(contrast, 1),
            recent.min(axis=0), recent.max(axis=0), whole.min(axis=0), whole.max(axis=0), sharp, even, middle,
            np.abs(middle - self.middle), rough.min(axis=0), rough.max(axis=0),
            np.abs(rough[0] - self.rough[0]) + np.abs(rough[1] - self.rough[1]),
            # Mot de andre buene fra samme sted.
            *(each - each.min(axis=1, keepdims=True) for each in (first, second, recent.max(axis=0), whole.max(axis=0))),
            *(each - each.max(axis=1, keepdims=True) for each in (contrast, sharp, even, same_way)),
            np.abs(BOW), np.abs(CORNER), curving * turn, np.abs(turn), np.abs(BOW - bow[:, None]),
            # Stedet selv, likt for alle buene.
            depth, len(self.tail) * RESOLUTION, self.strength, self.behind, size, self.sharp, self.middle,
            min(self.rough), max(self.rough), np.abs(bow if depth else np.full(len(end), self.bow))[:, None],
        ]  # fmt: skip
        table = np.stack([np.broadcast_to(each, shape) for each in traits], axis=-1)
        return places, headings[..., -1], table.astype(np.float32)


class Examples(NamedTuple):
    """Stedene det læres av: trekkene til buene fra hvert sted, og hvilke som fulgte det som ble tegnet."""

    traits: np.ndarray
    right: np.ndarray


def crop(picture: Picture, line: Sequence[XY]) -> Picture | None:
    """Den delen av bildet som trengs for å lære av stedet, eller None når den ikke er hel."""
    points = np.asarray(line, dtype=float)
    low, high = points.min(axis=0) - MARGIN, points.max(axis=0) + MARGIN
    rows, columns = picture.pixels.shape[:2]
    left, right = ((at - picture.left) / picture.resolution for at in (low[0], high[0]))
    top, bottom = ((picture.top - at) / picture.resolution for at in (high[1], low[1]))
    if left < 0 or top < 0 or right > columns or bottom > rows:
        return None
    left, top = int(left), int(top)
    part = picture._replace(
        pixels=picture.pixels[top : int(bottom) + 1, left : int(right) + 1].copy(),
        left=picture.left + left * picture.resolution,
        top=picture.top - top * picture.resolution,
    )
    missing = part.missing()
    return None if missing is not None and missing.any() else part


def examples(places: Iterable[tuple[Sequence[XY], Picture]], drawn: Sequence[XY]) -> Examples | None:
    """Det som kan læres av en ferdig linje. ``places`` er slutten av linjen ved hvert forsøk, og bildet der.

    Er stedet siden tatt bort av brukeren, hoppes det over.
    """
    line = np.asarray(drawn, dtype=float)
    if len(line) < 2:
        return None
    random = np.random.default_rng(len(line))
    traits, right = [], []
    for tail, picture in places:
        onwards = _onwards_from(tail[-1], line)
        if onwards is None or _length(tail) < SHORTEST:
            continue
        place = Place(picture, tail)
        for depth, (end, heading, bow) in enumerate(_states(place, onwards, random)):
            pieces, _, table = place.look(end[None], np.array([heading]), np.array([bow]), depth)
            away = distance(pieces.reshape(-1, 2), onwards).reshape(pieces.shape[:-1])[0]
            traits.append(table[0])
            right.append((away.max(axis=-1) < NEAR) & (away.mean(axis=-1) < MEAN_NEAR))
    return Examples(np.array(traits), np.array(right)) if traits else None


def _length(line: Sequence[XY]) -> float:
    return sum(hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(line, line[1:]))


def _onwards_from(start: Sequence[float], line: np.ndarray) -> np.ndarray | None:
    """Det som ble tegnet videre fra stedet, så langt det trengs."""
    a, step = line[:-1], np.diff(line, axis=0)
    share = np.clip(((start - a) * step).sum(axis=1) / np.maximum((step**2).sum(axis=1), 1e-12), 0, 1)
    at = a + share[:, None] * step
    away = np.hypot(*(at - start).T)
    nearest = int(away.argmin())
    if away[nearest] > ON:
        return None
    rest = np.vstack([at[nearest], line[nearest + 1 :]])
    gone = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(rest, axis=0).T))])
    return rest[: int((gone < (STEPS + 1) * PIECE * RESOLUTION).sum()) + 1] if len(rest) > 1 else None


def _states(place: Place, onwards: np.ndarray, random: np.random.Generator):
    """Steder langs det som ble tegnet, litt forskjøvet, slik søket kommer til dem: sted, retning og bue."""
    gone = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(onwards, axis=0).T))])

    def at(distance_: float) -> np.ndarray:
        return np.array([np.interp(max(distance_, 0), gone, onwards[:, i]) for i in (0, 1)])

    for index in range(STEPS):
        here = index * PIECE * RESOLUTION
        if here + PIECE * RESOLUTION > gone[-1]:
            return
        if not index:
            yield onwards[0], place.heading, 0.0
            continue
        forward, before = at(here) - at(here - 1.2), at(here - 2) - at(here - 3.2)
        heading = np.arctan2(forward[1], forward[0])
        bow = ((heading - np.arctan2(before[1], before[0]) + np.pi) % (2 * np.pi) - np.pi) / 2
        normal = np.array([-np.sin(heading), np.cos(heading)])
        yield at(here) + normal * random.normal(0, 0.3), heading + random.normal(0, 0.12), float(np.clip(bow, -0.4, 0.4))


class Net:
    """Et lite nevralt nett som gir sannsynligheten for hver bue."""

    def __init__(self, middle, scale, weights, biases):
        self.middle, self.scale, self.weights, self.biases = middle, scale, weights, biases

    def chance(self, traits: np.ndarray) -> np.ndarray:
        values = np.clip((traits - self.middle) / self.scale, -5, 5)
        for weight, bias in zip(self.weights[:-1], self.biases[:-1]):
            values = np.maximum(values @ weight + bias, 0)
        return 1 / (1 + np.exp(-(values @ self.weights[-1] + self.biases[-1])[..., 0]))

    def loss(self, given: Examples) -> float:
        """Hvor dårlig nettet treffer på eksemplene (logaritmisk tap). 0 er helt riktig."""
        chance = np.clip(self.chance(given.traits), 1e-4, 1 - 1e-4)
        return float(-np.where(given.right, np.log(chance), np.log(1 - chance)).mean())

    def to_bytes(self) -> bytes:
        file = io.BytesIO()
        layers = {f"{kind}{i}": each for kind, all_ in (("w", self.weights), ("b", self.biases)) for i, each in enumerate(all_)}
        np.savez(file, version=VERSION, middle=self.middle, scale=self.scale, **layers)
        return file.getvalue()

    @classmethod
    def read(cls, path: Path) -> Net | None:
        """Nettet i filen, eller None når det ikke finnes eller er fra en annen utgave."""
        try:
            with np.load(path, allow_pickle=False) as data:
                if int(data["version"]) != VERSION:
                    return None
                count = sum(name.startswith("w") for name in data.files)
                return cls(data["middle"], data["scale"], *([data[f"{kind}{i}"] for i in range(count)] for kind in "wb"))
        except (OSError, ValueError, KeyError, EOFError):
            return None
        except Exception:  # En ødelagt zip-fil gir sin egen feil.
            return None


def train(given: Examples, pause: Callable[[], bool] = lambda: False) -> Net | None:
    """Tren et nytt nett fra bunnen av. ``pause`` kalles ofte, og avbryter når den gir True."""
    traits = given.traits.reshape(-1, given.traits.shape[-1]).astype(np.float32)
    right = given.right.ravel().astype(np.float32)
    random = np.random.default_rng(0)
    middle, scale = traits[::7].mean(axis=0), traits[::7].std(axis=0) + 1e-3
    traits = np.clip((traits - middle) / scale, -5, 5)
    sizes = [traits.shape[1], *LAYERS, 1]
    weights = [random.normal(0, np.sqrt(2 / a), (a, b)).astype(np.float32) for a, b in zip(sizes, sizes[1:])]
    biases = [np.zeros(size, np.float32) for size in sizes[1:]]
    values = weights + biases
    first, second = ([np.zeros_like(value) for value in values] for _ in range(2))
    batch = min(BATCH, len(traits))
    total, done = ROUNDS * (len(traits) // batch), 0
    for _ in range(ROUNDS):
        order = random.permutation(len(traits))
        for start in range(0, len(traits) - batch + 1, batch):
            if pause():
                return None
            chosen = order[start : start + batch]
            seen = [traits[chosen]]
            for weight, bias in zip(weights[:-1], biases[:-1]):
                seen.append(np.maximum(seen[-1] @ weight + bias, 0))
            guess = 1 / (1 + np.exp(-(seen[-1] @ weights[-1] + biases[-1])[:, 0]))
            error = ((guess - right[chosen]) / batch)[:, None]
            slopes_w, slopes_b = [], []
            for layer in reversed(range(len(weights))):
                slopes_w.insert(0, seen[layer].T @ error + DECAY * weights[layer])
                slopes_b.insert(0, error.sum(axis=0))
                if layer:
                    error = (error @ weights[layer].T) * (seen[layer] > 0)
            done += 1
            rate = RATE * min(1, done / 200) * (1 + np.cos(np.pi * done / total)) / 2 + 1e-5
            for value, slope, mean, square in zip(values, slopes_w + slopes_b, first, second):  # Adam
                mean += 0.1 * (slope - mean)
                square += 0.001 * (slope**2 - square)
                value -= rate * (mean / (1 - 0.9**done)) / (np.sqrt(square / (1 - 0.999**done)) + 1e-8)
    return Net(middle, scale, weights, biases)


def suggest(net: Net, picture: Picture, line: Sequence[XY], style: Style | None = None) -> list[XY]:
    """Et forslag etter linjen, uten stedet den slutter nå. Tom når nettet er for usikkert."""
    if _length(line) < SHORTEST:
        return []
    found = way(net, Place(picture, line))
    if found is None:
        return []
    return _finish(found, line, style)


def way(net: Net, place: Place) -> np.ndarray | None:
    """Veien som er mest trolig, med stedet linjen slutter først, eller None når den er for kort.

    Den beste veien er den der flest buer kan ventes å være riktige.
    """
    end, heading = place.tail[-1][None], np.array([place.heading])
    bow, chance, worth = np.zeros(1), np.ones(1), np.zeros(1)
    gone: list[np.ndarray] = [np.empty((0, 2))]
    sure: list[int] = [0]
    for depth in range(LONGEST):
        places, headings, traits = place.look(end, heading, bow, min(depth, STEPS - 1))
        onwards = chance[:, None] * net.chance(traits)
        value = worth[:, None] + onwards
        order = np.argsort(-(value + 2 * onwards), axis=None)[: KEPT * 7]
        came, chosen = np.unravel_index(order, onwards.shape)
        # Bare én av dem som kommer til samme sted i samme retning.
        last = np.column_stack([places[came, chosen, -1] // 0.6, headings[came, chosen] // 0.25])
        kept = np.sort(np.unique(last, axis=0, return_index=True)[1])[:KEPT]
        came, chosen = came[kept], chosen[kept]
        end, heading = places[came, chosen, -1], headings[came, chosen]
        bow = BOW[chosen]
        chance, worth = onwards[came, chosen], value[came, chosen]
        gone = [np.vstack([gone[a], places[a, b]]) for a, b in zip(came, chosen)]
        sure = [sure[a] + int(own >= SURE) for a, own in zip(came, chance)]
        if chance.max() < 0.03 or not place.picture.covers(end[0], 6.0):
            break
    best = int(worth.argmax())
    if sure[best] < FEWEST:
        return None
    return np.vstack([place.tail[-1], gone[best][: sure[best] * PIECE]])


def _finish(found: np.ndarray, line: Sequence[XY], style: Style | None) -> list[XY]:
    """Glatt veien, og sett punktene slik de er satt før."""
    smooth = _even(found, EVEN / 2)
    fade = np.clip(1 - np.arange(len(found)) * RESOLUTION / EVEN, 0, 1)
    smooth += (found[0] - smooth[0]) * fade[:, None]
    if style:
        before = tuple(np.asarray(line[-2], dtype=float).tolist())
        return draw_like([tuple(place) for place in _every(smooth, APART).tolist()], style, before)[1:]
    return simplify(smooth, TOLERANCE)[1:]


class Memory:
    """Eksemplene og nettet på disken. Hver tegnet linje har sin egen fil."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.net_file = folder / "nett.npz"

    def files(self) -> list[Path]:
        """Linjene, med den eldste først."""
        return sorted(self.folder.glob("linje-*.npz"))

    def add(self, given: Examples) -> None:
        """Lagre det som ble lært av en linje. Gir OSError når det ikke går."""
        self.folder.mkdir(parents=True, exist_ok=True)
        number = int(self.files()[-1].stem.split("-")[1]) + 1 if self.files() else 1
        file = io.BytesIO()
        small = np.clip(given.traits, -60000, 60000).astype(np.float16)
        np.savez_compressed(file, version=VERSION, traits=small, right=given.right.astype(bool))
        write_file(self.folder / f"linje-{number:06d}.npz", file.getvalue())

    def read(self) -> tuple[Examples | None, Examples | None, int, int]:
        """Eksemplene til trening og til måling, og hvor mange linjer og steder det er."""
        parts: tuple[list, list] = ([], [])
        lines = states = 0
        for path in reversed(self.files()):
            if states >= MOST * STEPS:
                break
            try:
                with np.load(path, allow_pickle=False) as data:
                    if int(data["version"]) != VERSION:
                        continue
                    own = Examples(data["traits"].astype(np.float32), data["right"])
            except Exception:  # En fil som er ødelagt, skal ikke stoppe resten.
                continue
            number = int(path.stem.split("-")[1])
            parts[number % EVERY == 0].append(own)
            lines += 1
            states += len(own.traits)
        training, measure = (
            Examples(*(np.concatenate(each) for each in zip(*part))) if part else None for part in parts
        )
        return training, measure, lines, states

    def ready(self) -> Net | None:
        """Nettet som brukes nå, eller None når det ikke er tegnet nok."""
        return Net.read(self.net_file)

    def learn(self, stop: Callable[[], bool] = lambda: False) -> Net | None:
        """Tren et nytt nett når det er nok å lære av, og ta vare på det når det ikke er dårligere enn det forrige.

        Gir nettet som skal brukes, eller None når det ikke er noe ennå.
        """
        current = self.ready()
        training, measure, lines, states = self.read()
        if training is None or measure is None or lines < LINES or states < MANY * STEPS:
            return current

        def pause() -> bool:
            time.sleep(0.001)  # Slipper til vinduet.
            return stop()

        new = train(training, pause)
        if new is None or (current is not None and new.loss(measure) > current.loss(measure) * WORSE):
            return current
        write_file(self.net_file, new.to_bytes())
        return new
