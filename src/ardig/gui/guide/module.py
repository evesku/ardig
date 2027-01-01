"""Knappene «Søk», «Hjelp» og «Dokumentasjon», nederst i raden til venstre."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import Path

from qgis.PyQt.QtCore import QObject
from qgis.PyQt.QtGui import QKeySequence

from ..module import Function, Module
from ..workspace import Workspace
from .finder import FunctionSearch
from .help_window import HelpWindow
from .pages import DOCS, about, chapters
from .reader import Reader


class Guide(Module):
    name = "Hjelp"

    def __init__(
        self, workspace: Workspace, functions: Callable[[], Iterable[tuple[str, Function]]], parent: QObject
    ):
        super().__init__(workspace, parent)
        self._functions = functions
        """Alle funksjonene i programmet, hver med navnet på modulen den står i."""
        self.reader: Reader | None = None
        self.window: HelpWindow | None = None
        self.finder: FunctionSearch | None = None
        self.search_action = self.function(
            "Søk",
            self.show_search,
            "Finn en funksjon etter navnet, og bruk den",
            key="finn_funksjon",
            default="Space",
            alternative="Ctrl+F",
            repeats=False,
            listed=False,
        )
        self.help_action = self.function(
            "Hjelp",
            self.show_help,
            "Kort hjelp til verktøyet du bruker",
            key="hjelp",
            default="F9",
            repeats=False,
            listed=False,
        )
        self.read_action = self.function(
            "Dokumentasjon",
            self.show_documentation,
            "Les om funksjonene i ARDig, og søk i teksten",
            key="dokumentasjon",
            default="Shift+F9",
            repeats=False,
            listed=False,
        )

    def show_search(self) -> None:
        if not self.finder:
            self.finder = FunctionSearch(self.parent())
        found = [(module, function) for module, function in self._functions() if function.action is not self.search_action]
        self.finder.open(found, self.canvas)

    def show_documentation(self, path: Path | None = None, name: str = "") -> None:
        # Sidene leses på nytt når vinduet har vært lukket, så en oppdatering kommer med.
        if not self.reader or not self.reader.isVisible():
            self.reader = Reader(chapters(), self.parent())
        self.reader.show()
        self.reader.raise_()
        self.reader.activateWindow()
        if path:
            self.reader.find.clear()
            self.reader.open_page(path, name)

    def show_help(self) -> None:
        if not self.window:
            self.window = HelpWindow(self.show_documentation, self.parent())
        tool = next((f.action for _, f in self._functions() if f.mode and f.action.isChecked()), None)
        if tool:
            name = tool.text()
            section = about(name, chapters())
            text = f"# {name}\n\n{tool.toolTip()}.\n\n**Esc** avslutter verktøyet.\n\n"
            if section:
                # Overskriften til avsnittet står under navnet på verktøyet.
                body = "##" + section.text.lstrip("#")
                if section.title == name:
                    body = section.text.partition("\n")[2]
                text += body
                self.window.show_help(text, "Les mer i dokumentasjonen", section.chapter.path, section.anchor)
            else:
                self.window.show_help(text, "Åpne dokumentasjonen", None)
        else:
            self.window.show_help(self._start(), "Alle hurtigtastene", DOCS / "brukerveiledning" / "hurtigtaster.md")
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def _start(self) -> str:
        """Hjelpen når ingen verktøy er på."""
        keys = self.help_action.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
        again = f"trykk **{keys}**" if keys else "trykk på «Hjelp»"
        return (
            "# Kom i gang\n\n"
            "- Åpne en SOSI-fil i modulen «Filer».\n"
            "- Funksjonene ligger i modulene i raden til venstre. Tallene **1** til **9** åpner dem.\n"
            "- Hold pekeren over en knapp for å se hva den gjør.\n"
            "- Klikk på en grense for å velge den, og dra i et punkt på den for å flytte det.\n"
            "- **Ctrl+Z** angrer, og **Esc** avslutter verktøyet du bruker.\n\n"
            f"Slå på et verktøy og {again}, så får du hjelp til akkurat det. "
            "«Dokumentasjon» har hele brukerveiledningen."
        )
