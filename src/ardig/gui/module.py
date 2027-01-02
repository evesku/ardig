"""Formen alle modulene i kartvinduet har.

En modul lager knappene og panelene sine når den opprettes. Vinduet gir dem
hurtigtast, ikon og plass, og sier fra når en fil åpnes, endres eller lukkes.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from qgis.core import QgsMapLayer
from qgis.PyQt.QtCore import QObject, pyqtSignal
from qgis.PyQt.QtGui import QAction
from qgis.PyQt.QtWidgets import QMessageBox, QWidget

from ..session import Session
from .theme import Theme
from .workspace import Workspace


@dataclass(frozen=True)
class Function:
    """En funksjon brukeren kan velge, med knapp, hurtigtast eller begge deler."""

    action: QAction
    icon: str = ""
    key: str = ""
    """Navnet i innstillingene for hurtigtaster. Må ikke endres. Uten navn kan den ikke få hurtigtast."""
    default: str = ""
    """Hurtigtasten til brukeren velger en annen."""
    alternative: str = ""
    """En tast til for det samme, til brukeren velger en annen."""
    listed: bool = True
    """Om den står i menyen til modulen."""
    mode: bool = False
    """Om den er på til brukeren avslutter den. Da er knappen til modulen framhevet."""
    place: QWidget | None = None
    """Der hurtigtasten virker. Uten et sted virker den i hele vinduet."""
    group: str = ""
    """Overskriften funksjonen står under i verktøylinjen og menyen."""
    pair: str = ""
    """Funksjoner med samme navn her er hverandres motsatte. De står sammen, skilt fra resten med en strek."""
    words: str = ""
    """Andre ord funksjonen kan finnes med i «Søk»."""
    shares: str = ""
    """Navnet på en funksjon den kan dele tast med, fordi bare én av dem virker av gangen."""


@dataclass(frozen=True)
class Page:
    """Innholdet i et panel. Vinduet bestemmer hvor det ligger."""

    key: str
    """Navnet i oppsettet som huskes. Må ikke endres."""
    name: str
    content: QWidget
    status: str = ""
    """Det som står ved navnet når ingen fil er åpen."""


class Module(QObject):
    name = ""
    """Navnet på knappen i modulraden."""
    icon = ""
    layers_changed = pyqtSignal()
    """``layers`` er ikke som før."""
    state_changed = pyqtSignal()
    """``state`` er ikke som før, og skal huskes."""

    def __init__(self, workspace: Workspace, parent: QObject):
        super().__init__(parent)
        self.workspace = workspace
        self.canvas = workspace.canvas
        self.functions: list[Function] = []
        self.pages: list[Page] = []

    def function(
        self,
        text: str,
        call: Callable[[], object],
        tip: str = "",
        *,
        icon: str = "",
        key: str = "",
        default: str = "",
        alternative: str = "",
        checkable: bool = False,
        checked: bool = False,
        repeats: bool = True,
        listed: bool = True,
        mode: bool = False,
        place: QWidget | None = None,
        group: str = "",
        pair: str = "",
        words: str = "",
        shares: str = "",
    ) -> QAction:
        """Lag en funksjon, og meld den inn. ``repeats`` er om den gjentas når tasten holdes nede."""
        # Stedet må eie den. Ellers fjernes den fra et sted som er i ferd med å slettes når vinduet lukkes.
        action = QAction(text, place or self.parent(), triggered=lambda: call())
        if tip:
            action.setToolTip(tip)
        action.setCheckable(checkable)
        action.setChecked(checked)
        action.setAutoRepeat(repeats)
        self.functions.append(Function(
            action, icon, key, default, alternative, listed, mode, place=place, group=group, pair=pair, words=words, shares=shares
        ))
        return action

    @property
    def session(self) -> Session | None:
        """Filen som er åpen."""
        return self.workspace.session

    def error(self, title: str, text: str) -> None:
        QMessageBox.warning(self.parent(), title, text)

    @property
    def layers(self) -> list[QgsMapLayer]:
        """Kartlag som skal ligge øverst i kartet."""
        return []

    def open(self, saved: Mapping[str, Any]) -> None:
        """En fil er åpnet, og står i arbeidsflaten. ``saved`` er det ``state`` ga sist."""

    def update(self, changed: set[int]) -> None:
        """Gruppene med disse numrene er endret, lagt til eller fjernet."""

    def close(self) -> None:
        """Filen lukkes, men står i arbeidsflaten til alle modulene har sluppet den. En ny kan åpnes rett etterpå."""

    def cleared(self) -> None:
        """Ingen fil er åpen, som når ARDig starter."""

    def state(self) -> dict[str, Any]:
        """Det som skal huskes til neste gang filen åpnes."""
        return {}

    def refresh(self, hidden: bool) -> None:
        """Slå funksjonene av og på. ``hidden`` er om filen er skjult, og ikke kan endres."""

    def set_theme(self, theme: Theme) -> None:
        """Bytt farger på det modulen tegner selv."""
