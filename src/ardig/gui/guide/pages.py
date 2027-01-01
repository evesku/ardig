"""Sidene i ``docs``, slik de vises inne i programmet.

Oversikten i ``docs/README.md`` bestemmer hvilke sider som er med, og i hvilken rekkefølge.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

DOCS = Path(__file__).resolve().parents[4] / "docs"
GROUPS = ("Brukerveiledning", "Referanse")
"""Delene av oversikten som er for den som bruker programmet."""


@dataclass(frozen=True)
class Chapter:
    title: str
    group: str
    path: Path
    text: str


@dataclass(frozen=True)
class Section:
    chapter: Chapter
    title: str
    text: str
    """Overskriften og alt fram til den neste."""

    @property
    def anchor(self) -> str:
        return anchor(self.title)


def anchor(title: str) -> str:
    """Navnet en overskrift har i en lenke, som på GitHub."""
    return re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")


def chapters(docs: Path = DOCS) -> list[Chapter]:
    """Sidene i den rekkefølgen oversikten har dem. Tom når ``docs`` ikke følger med."""
    try:
        index = (docs / "README.md").read_text("utf-8")
    except OSError:
        return []
    found, group = [], ""
    for line in index.splitlines():
        if line.startswith("## "):
            group = line[3:].strip()
        elif group in GROUPS and (link := re.search(r"\[([^\]]+)\]\(([^)#]+\.md)\)", line)):
            path = (docs / link[2]).resolve()
            if path.is_file():
                found.append(Chapter(link[1], group, path, path.read_text("utf-8")))
    return found


def sections(chapter: Chapter) -> list[Section]:
    parts: list[tuple[str, list[str]]] = []
    fenced = False
    for line in chapter.text.splitlines():
        if line.startswith("```"):
            fenced = not fenced
        if not fenced and (heading := re.match(r"#+ (.+)", line)):
            parts.append((heading[1].strip(), [line]))
        elif parts:
            parts[-1][1].append(line)
    return [Section(chapter, title, "\n".join(lines).strip()) for title, lines in parts]


def about(name: str, found: list[Chapter]) -> Section | None:
    """Avsnittet som forklarer funksjonen med dette navnet, eller ingen."""
    name = name.removesuffix(" (beta)")
    every = [section for chapter in found if chapter.group == GROUPS[0] for section in sections(chapter)]
    word = re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", re.IGNORECASE)
    if titled := next((section for section in every if word.search(section.title)), None):
        return titled

    # Avsnittet der navnet står uthevet eller først på en linje, forklarer funksjonen.
    defines = re.compile(rf"(?m)\*\*«{re.escape(name)}»|^(?:- )?«{re.escape(name)}»")

    def score(section: Section) -> tuple[bool, int]:
        # Tabellene lister opp navnene uten å forklare dem.
        prose = "\n".join(line for line in section.text.splitlines() if not line.startswith("|"))
        return bool(defines.search(prose)), prose.count(f"«{name}»")

    best = max(every, key=score, default=None)
    return best if best and score(best)[1] else None
