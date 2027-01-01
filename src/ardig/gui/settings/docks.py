"""Panelene rundt kartet. Hvert av dem kan minimeres, flyttes, legges som fane, skjules.

Ingen paneler kan løsnes til egne vinduer. Derfor flyttes de med egen kode og ikke med den i Qt,
der panelet først må bli et eget vindu.
"""

from __future__ import annotations

import json
from collections.abc import Callable

from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt, QTimer
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import (
    QDockWidget,
    QFrame,
    QLabel,
    QMainWindow,
    QMenu,
    QScrollArea,
    QTabBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..header import HEADER, LEAST_WIDTH, Header

STATE, MINIMISED = "ardig/paneler", "ardig/paneler_minimert"
VERSION = 1
"""Økes når et lagret oppsett ikke lenger passer."""
LEFT, RIGHT = Qt.DockWidgetArea.LeftDockWidgetArea, Qt.DockWidgetArea.RightDockWidgetArea
TOP, BOTTOM = Qt.DockWidgetArea.TopDockWidgetArea, Qt.DockWidgetArea.BottomDockWidgetArea
AREAS = {LEFT: "til venstre", RIGHT: "til høyre", BOTTOM: "nederst", TOP: "øverst"}
LEAST = 60
"""Høyden innholdet i et panel kan krympe til før vinduet må bli høyere."""
UNLIMITED = 16777215
"""Den største størrelsen Qt tillater, altså ingen grense."""
Place = tuple[object, "Panel | None", str]
"""Siden av vinduet, panelet det slippes på, og om det skal «over», «under» eller som «fane»."""


class Body(QScrollArea):
    """Innholdet i panelet. Det ruller når panelet er lavere enn innholdet."""

    def __init__(self, content: QWidget):
        super().__init__()
        inside = QWidget()
        inside.setObjectName("sidebody")
        layout = QVBoxLayout(inside)
        layout.setContentsMargins(14, 6, 14, 10)
        layout.addWidget(content)
        self.setWidget(inside)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def minimumSizeHint(self) -> QSize:
        return QSize(LEAST_WIDTH, LEAST)


class Panel(QDockWidget):
    def __init__(self, key: str, name: str, content: QWidget, panels: Panels, scrolls: bool):
        super().__init__(name, panels.window)
        self.setObjectName(f"panel_{key}")
        self.key, self.name, self.content = key, name, content
        self._panels = panels
        self._status = ""
        # Uten dette løsner Qt panelet ved et dobbeltklikk på overskriften.
        features = QDockWidget.DockWidgetFeature
        self.setFeatures(features.DockWidgetClosable | features.DockWidgetMovable)
        self.minimised = False
        self._height = 0
        """Høyden før panelet ble minimert."""
        self._icons = (QIcon(), QIcon())
        side = QFrame()
        side.setObjectName("side")
        side.setMinimumWidth(LEAST_WIDTH)
        layout = QVBoxLayout(side)
        layout.setContentsMargins(0, 0, 0, 0)
        self._body = Body(content) if scrolls else content
        layout.addWidget(self._body)
        self.setWidget(side)
        self._side = side
        self.header = Header(self, panels)
        self.setTitleBarWidget(self.header)
        self._mark = QLabel()
        self._mark.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._mark.hide()
        self.header.layout().insertWidget(1, self._mark)

    def set_mark(self, mark: QIcon | None) -> None:
        """Merk panelet med ikonet til modulen det hører til, eller fjern merkingen."""
        if mark:
            self._mark.setPixmap(mark.pixmap(16, 16))
        self._mark.setVisible(bool(mark))
        self._side.layout().setContentsMargins(*[2 if mark else 0] * 4)
        for widget in (self.header, self._side):
            if bool(widget.property("marked")) != bool(mark):
                widget.setProperty("marked", bool(mark))
                widget.style().unpolish(widget)
                widget.style().polish(widget)

    def set_status(self, text: str, active: bool = False) -> None:
        """Hva som gjelder eller gjenstår. Det står i overskriften og på fanen."""
        self._status = text
        summary = self.header.summary
        summary.setObjectName("active" if active else "muted")
        summary.setText(text)
        summary.setToolTip(text)
        summary.style().unpolish(summary)
        summary.style().polish(summary)
        self._show_title()

    @property
    def status(self) -> str:
        return self._status

    @property
    def shown(self) -> bool:
        """Om brukeren har panelet framme, også når det ligger bak en annen fane."""
        return not self.isHidden()

    @property
    def natural_height(self) -> int:
        """Høyden som viser alt innholdet uten å rulle."""
        body = self._body.widget() if isinstance(self._body, Body) else self._body
        return HEADER + body.minimumSizeHint().height()

    def _show_title(self) -> None:
        tabbed = self._panels.tab_status(self)
        self.setWindowTitle(f"{self.name}\n{self._status}" if tabbed else self.name)

    def toggle(self) -> None:
        """Minimer panelet til overskriften, eller åpne det igjen. Fanene på samme plass følger med."""
        self._panels.minimise(self, not self.minimised)

    def set_minimised(self, on: bool) -> None:
        if on == self.minimised:
            return
        if on:
            self._height = self.height()
        self.minimised = on
        self._body.setVisible(not on)
        # Uten dette husker panelet minstehøyden fra før, og Qt 6 regner den ikke ut på nytt av seg selv.
        self.widget().layout().activate()
        self.layout().activate()
        self.setMaximumHeight(HEADER if on else UNLIMITED)
        self._show_fold()

    def set_icons(self, opened: QIcon, minimised: QIcon, menu: QIcon, close: QIcon) -> None:
        self._icons = (opened, minimised)
        self.header.menu.setIcon(menu)
        self.header.close_button.setIcon(close)
        self._show_fold()

    def _show_fold(self) -> None:
        self.header.fold.setIcon(self._icons[self.minimised])
        self.header.fold.setToolTip("Åpne" if self.minimised else "Minimer")


class Panels(QObject):
    """Oppsettet av panelene. Det huskes til neste gang, og «Standardoppsett» henter det første tilbake."""

    def __init__(self, window: QMainWindow):
        super().__init__(window)
        self.window = window
        self.all: dict[str, Panel] = {}
        self._default: dict[object, list[list[Panel]]] = {LEFT: [], RIGHT: []}
        self._sizes: dict[Panel, tuple[int, int]] = {}
        self._later: Callable[[], None] | None = None
        """Det som venter til vinduet vises, for før det virker ikke størrelsene."""
        self.also_reset: list[Callable[[], None]] = []
        self._put_away: list[Panel] = []
        """Panelene som ble skjult samlet, og som skal fram igjen samlet."""
        self._modules: dict[str, tuple[list[Panel], str]] = {}
        """Panelene og ikonet til hver åpne modul som har paneler, i rekkefølgen de ble åpnet."""
        self.mark_icon: Callable[[str], QIcon] = lambda name: QIcon()
        # Det som er endret for de åpne modulene, og som settes tilbake når de lukkes.
        self._fetched: list[Panel] = []
        self._unfolded: list[Panel] = []
        self._folded: list[Panel] = []
        self._covered: list[Panel] = []
        options = QMainWindow.DockOption
        window.setDockOptions(options.AllowTabbedDocks | options.AllowNestedDocks)
        window.setTabPosition(Qt.DockWidgetArea.AllDockWidgetAreas, QTabWidget.TabPosition.North)
        for corner, area in (
            (Qt.Corner.TopLeftCorner, LEFT),
            (Qt.Corner.BottomLeftCorner, LEFT),
            (Qt.Corner.TopRightCorner, RIGHT),
            (Qt.Corner.BottomRightCorner, RIGHT),
        ):
            window.setCorner(corner, area)
        window.installEventFilter(self)
        self._target = QFrame(window)
        self._target.setObjectName("droptarget")
        self._target.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._target.hide()

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.Type.ChildPolished and isinstance(event.child(), QTabBar):
            # Ellers forkorter Qt alle fanene som har to linjer.
            event.child().setElideMode(Qt.TextElideMode.ElideNone)
        return False

    # Innhold

    def add(
        self,
        key: str,
        name: str,
        content: QWidget,
        side: object = LEFT,
        beside: str = "",
        size: tuple[int, int] = (300, 300),
        scrolls: bool = True,
    ) -> Panel:
        """Legg til et panel nederst på siden, eller som fane sammen med panelet ``beside``.

        ``key`` er navnet i innstillingene, og må ikke endres. ``size`` er bredden og høyden i standardoppsettet.
        """
        panel = Panel(key, name, content, self, scrolls)
        self.all[key] = panel
        self._sizes[panel] = size
        if beside:
            next(g for groups in self._default.values() for g in groups if self.all[beside] in g).append(panel)
        else:
            self._default[side].append([panel])
        return panel

    def of(self, content: QWidget) -> Panel:
        return next(panel for panel in self.all.values() if panel.content is content)

    def show_page(self, content: QWidget) -> None:
        """Vis panelet, for brukeren har bedt om noe som står der."""
        self.show(self.of(content))

    def show(self, panel: Panel) -> None:
        # Brukeren har bedt om det, så det blir stående når modulen lukkes.
        self._keep(panel)
        if panel.minimised:
            self.minimise(panel, False)
        panel.show()
        panel.raise_()

    def bring_forward(self, content: QWidget) -> None:
        """Legg panelet foran de andre fanene, uten å hente det fram når brukeren har skjult det."""
        if self.of(content) in self._folded:
            self.show(self.of(content))
        elif self.of(content).shown:
            self.of(content).raise_()

    def set_status(self, content: QWidget, status: str, active: bool = False) -> None:
        self.of(content).set_status(status, active)

    def tab_status(self, panel: Panel) -> bool:
        """Fanene som hører sammen fra starten, viser hvor mye som gjenstår i hver av dem."""
        return any(panel in group and len(group) > 1 for groups in self._default.values() for group in groups)

    # Panelene til de åpne modulene

    def focus(self, module: str, contents: list[QWidget], mark: str) -> None:
        """Hent fram og merk panelene til modulen, og gi dem plassen i kolonnen de står i."""
        self._unfocus()
        self._modules[module] = ([self.of(content) for content in contents], mark)
        self._focus_all()

    def release(self, module: str) -> None:
        """Modulen er lukket, så oppsettet blir som før den ble åpnet."""
        self._unfocus()
        self._modules.pop(module, None)
        self._focus_all()

    def refresh_marks(self) -> None:
        for panels, mark in self._modules.values():
            for panel in panels:
                if self.window.isVisible():
                    panel.set_mark(self.mark_icon(mark))

    def _focus_all(self) -> None:
        # Før vinduet vises virker ikke størrelsene. Da gjøres det i window_shown.
        if not self._modules or not self.window.isVisible():
            return
        wanted = [panel for panels, _ in self._modules.values() for panel in panels]
        for panels, _ in self._modules.values():
            for panel in panels:
                if panel.isHidden():
                    panel.show()
                    self._fetched.append(panel)
                if panel.minimised:
                    self._unfolded += [other for other in self.group(panel) if other not in self._unfolded]
                    self._set_folded(panel, False)
            # Står flere paneler som faner, blir den brukeren har framme stående.
            for group in {tuple(self.group(panel)) for panel in panels}:
                front = self._front(list(group))
                if front not in panels:
                    self._covered.append(front)
                    next(panel for panel in panels if panel in group).raise_()
        for area in (LEFT, RIGHT):
            groups = self.groups(area)
            if not any(panel in wanted for group in groups for panel in group):
                continue
            for group in groups:
                if not group[0].minimised and not any(panel in wanted for panel in group):
                    self._folded += group
                    self._set_folded(self._front(group), True)
        self.refresh_marks()

    def _unfocus(self) -> None:
        for panels, _ in self._modules.values():
            for panel in panels:
                panel.set_mark(None)
        for panel in self._folded:
            if panel.minimised:
                self._set_folded(panel, False)
        for panel in self._unfolded:
            if not panel.minimised:
                self._set_folded(panel, True)
        for panel in reversed(self._covered):
            if panel.shown:
                panel.raise_()
        for panel in self._fetched:
            panel.hide()
        self._forget()

    def _forget(self) -> None:
        self._fetched, self._unfolded, self._folded, self._covered = [], [], [], []

    def _keep(self, panel: Panel) -> None:
        """Brukeren har selv ordnet panelet, så det skal ikke settes tilbake."""
        group = self.group(panel)
        for changed in (self._fetched, self._unfolded, self._folded, self._covered):
            changed[:] = [other for other in changed if other not in group]

    # Oppsettet

    def start(self) -> None:
        """Hent oppsettet fra forrige gang, eller vis standardoppsettet."""
        self.reset()
        settings = QgsSettings()
        state = settings.value(STATE)
        if state is None or not self.window.restoreState(state, VERSION):
            return
        self._later = None
        # Et oppsett fra før kan ha paneler som var egne vinduer.
        for panel in self.all.values():
            if panel.isFloating():
                panel.setFloating(False)
        for key in _names(settings.value(MINIMISED, "[]")):
            if key in self.all:
                self.all[key].set_minimised(True)
        self._agree()

    def save(self) -> None:
        settings = QgsSettings()
        # Det åpne moduler har endret, huskes ikke. Det gjøres på nytt neste gang.
        self._unfocus()
        settings.setValue(STATE, self.window.saveState(VERSION))
        settings.setValue(MINIMISED, json.dumps([key for key, panel in self.all.items() if panel.minimised]))
        self._focus_all()

    def standard(self) -> None:
        """«Standardoppsett» i menyen. Det gjelder også det som ligger i midten, mellom panelene."""
        self.reset()
        for also in self.also_reset:
            also()
        self._focus_all()

    def reset(self) -> None:
        """Vis alle panelene på plassene de har fra starten."""
        self._put_away = []
        self._forget()
        for panel in self.all.values():
            panel.set_minimised(False)
            self.window.removeDockWidget(panel)
        for area, groups in self._default.items():
            self._lay_out(area, groups)
        for groups in self._default.values():
            groups[0][0].raise_()
        self._fit_default()

    def _fit_default(self) -> None:
        """Størrelsene virker først når vinduet vises, så da settes de på nytt."""
        for area, groups in self._default.items():
            firsts = [group[0] for group in groups]
            self.window.resizeDocks(firsts, [self._sizes[panel][1] for panel in firsts], Qt.Orientation.Vertical)
            self.window.resizeDocks(firsts[:1], [self._sizes[firsts[0]][0]], Qt.Orientation.Horizontal)
            # Skriften er høyere på noen maskiner, så det nederste panelet får plassen innholdet trenger.
            last = firsts[-1]
            if self.window.isVisible() and last is not firsts[0]:
                self.window.layout().activate()
                self._give_height(last, min(last.natural_height, self.window.centralWidget().height() // 2))
        self._later = None if self.window.isVisible() else self._fit_default

    def window_shown(self) -> None:
        QTimer.singleShot(0, self._fit_late)

    def _fit_late(self) -> None:
        self._unfocus()
        if self._later:
            self._later()
        self._focus_all()

    def groups(self, area: object) -> list[list[Panel]]:
        """Panelene som vises på en side, ovenfra og ned eller fra venstre. Hver liste er faner på samme plass."""
        found, seen = [], set()
        for panel in self.all.values():
            if panel in seen or not panel.shown or self.window.dockWidgetArea(panel) != area:
                continue
            group = self.group(panel)
            seen.update(group)
            front = self._front(group)
            found.append((front.y() if area in (LEFT, RIGHT) else front.x(), len(found), group))
        return [group for _, _, group in sorted(found, key=lambda entry: entry[:2])]

    def group(self, panel: Panel) -> list[Panel]:
        """Panelet og fanene på samme plass, i rekkefølgen de ble lagt til."""
        others = self.window.tabifiedDockWidgets(panel)
        return [p for p in self.all.values() if p is panel or (p in others and p.shown)]

    def drop(self, panel: Panel, place: Place) -> None:
        self.move(panel, *place)

    def move(self, panel: Panel, area: object, target: Panel | None = None, where: str = "under") -> None:
        """Flytt panelet til en side av vinduet, eller over, under eller som fane på ``target``."""
        self._keep(panel)
        front = target if where == "fane" else panel
        old = [p for p in self.group(panel) if p is not panel]
        panel.set_minimised(False)
        panel.show()
        groups = [[p for p in group if p is not panel] for group in self.groups(area)]
        groups = [group for group in groups if group]
        fronts = [p for p in self.all.values() if p.shown and p is not panel and not p.visibleRegion().isEmpty()]
        heights = {p: p.height() for p in fronts}
        width = next((p.width() for p in fronts if self.window.dockWidgetArea(p) == area), self._sizes[panel][0])
        place = next((n for n, group in enumerate(groups) if target in group), len(groups) - 1)
        if where == "fane" and target:
            for other in groups[place]:
                other.set_minimised(False)
            groups[place].append(panel)
        else:
            groups.insert(place if where == "over" else place + 1, [panel])
        self.window.removeDockWidget(panel)
        for other in (p for group in groups for p in group if p is not panel):
            self.window.removeDockWidget(other)
        self._lay_out(area, groups)
        for other in fronts:
            other.raise_()
        if front is not panel or len(self.group(panel)) > 1:
            panel.raise_()
        if old and not any(p in fronts for p in old):
            old[0].raise_()
        if area in (LEFT, RIGHT):
            self.window.resizeDocks([panel], [width], Qt.Orientation.Horizontal)
            known = [group[0] for group in groups if group[0] in heights]
            self.window.resizeDocks(known, [heights[p] for p in known], Qt.Orientation.Vertical)
            if where != "fane":
                self._give_height(panel, min(self._sizes[panel][1], self.window.centralWidget().height() // 2))

    def _lay_out(self, area: object, groups: list[list[Panel]]) -> None:
        for group in groups:
            self.window.addDockWidget(area, group[0])
            group[0].show()
        # Fanene kommer til slutt, ellers havner det neste panelet blant dem.
        for group in groups:
            for before, panel in zip(group, group[1:]):
                self.window.tabifyDockWidget(before, panel)
                panel.show()
            group[0].raise_()

    def minimise(self, panel: Panel, on: bool) -> None:
        self._keep(panel)
        self._set_folded(panel, on)

    def _set_folded(self, panel: Panel, on: bool) -> None:
        group = self.group(panel)
        for other in group:
            other.set_minimised(on)
        # Ellers regner Qt ut de nye grensene for høyden først etter at vi har bedt om en.
        self.window.layout().invalidate()
        self.window.layout().activate()
        if not on and panel._height > HEADER:
            self._give_height(panel, panel._height)

    def _give_height(self, panel: Panel, height: int) -> None:
        """Gi panelet høyden, og ta den fra de andre på samme side."""
        area = self.window.dockWidgetArea(panel)
        fronts = [panel if panel in group else self._front(group) for group in self.groups(area)]
        others = [p for p in fronts if p is not panel and not p.minimised]
        if area not in (LEFT, RIGHT) or not others:
            self.window.resizeDocks([panel], [height], Qt.Orientation.Vertical)
            return
        room = sum(p.height() for p in others) + panel.height()
        asked = height
        # Noen versjoner av Qt regner fanene med i høyden, og andre ikke. Avviket minker for hver runde.
        for _ in range(8):
            rest = max(room - height, LEAST)
            total = max(sum(p.height() for p in others), 1)
            heights = [max(p.height() * rest // total, HEADER) for p in others]
            self.window.resizeDocks([panel, *others], [asked, *heights], Qt.Orientation.Vertical)
            self.window.layout().activate()
            if abs(panel.height() - height) <= 1:
                break
            asked += height - panel.height()

    @staticmethod
    def _front(group: list[Panel]) -> Panel:
        """Fanen som ligger foran de andre på samme plass."""
        return next((panel for panel in group if not panel.visibleRegion().isEmpty()), group[0])

    def _agree(self) -> None:
        """Faner på samme plass er minimert samtidig."""
        for panel in self.all.values():
            if panel.minimised:
                for other in self.group(panel):
                    other.set_minimised(True)

    def toggle_all(self) -> None:
        """Skjul alle panelene så kartet får hele vinduet, eller hent dem fram igjen."""
        shown = [panel for panel in self.all.values() if panel.shown]
        front = [panel for panel in shown if not panel.visibleRegion().isEmpty()]
        if shown:
            self._put_away = [*(panel for panel in shown if panel not in front), *front]
            for panel in shown:
                panel.hide()
            return
        for panel in self._put_away or self.all.values():
            panel.show()
        for panel in self._put_away:
            panel.raise_()
        self._put_away = []

    # Menyene

    def fill_menu(self, menu: QMenu) -> None:
        """Hvilke paneler som vises, med hake på dem som er framme."""
        for panel in self.all.values():
            action = menu.addAction(panel.name)
            action.setCheckable(True)
            action.setChecked(panel.shown)
            action.triggered.connect(lambda on, panel=panel: self.show(panel) if on else panel.hide())
        menu.addSeparator()
        menu.addAction("Standardoppsett", self.standard)

    def move_menu(self, panel: Panel) -> QMenu:
        menu = QMenu(self.window)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        area = self.window.dockWidgetArea(panel)
        for side, text in AREAS.items():
            menu.addAction(f"Fest {text}", lambda side=side: self.move(panel, side)).setEnabled(side != area or len(self.groups(side)) > 1)
        tabs = menu.addMenu("Legg som fane på")
        for other in self.all.values():
            if other.shown and other not in self.group(panel):
                where = self.window.dockWidgetArea(other)
                tabs.addAction(other.name, lambda other=other, where=where: self.move(panel, where, other, "fane"))
        tabs.setEnabled(bool(tabs.actions()))
        menu.addSeparator()
        menu.addAction("Åpne" if panel.minimised else "Minimer", panel.toggle)
        menu.addAction("Skjul", panel.hide)
        menu.addSeparator()
        self.fill_menu(menu.addMenu("Paneler"))
        return menu

    # Flytting med musen

    def drag(self, panel: Panel, at: QPoint) -> Place | None:
        """Marker der panelet havner når det slippes her. None når det ikke er noe sted."""
        found = self._place_at(panel, at)
        if found is None:
            self._target.hide()
            return None
        place, mark = found
        self._target.setGeometry(mark)
        self._target.raise_()
        self._target.show()
        return place

    def end_drag(self) -> None:
        self._target.hide()

    def _place_at(self, panel: Panel, at: QPoint) -> tuple[Place, QRect] | None:
        for area in AREAS:
            for group in self.groups(area):
                front = self._front(group)
                rect = front.geometry()
                if not rect.contains(at):
                    continue
                if group == [panel]:
                    return None
                upright = area in (LEFT, RIGHT)
                share = (at.y() - rect.y()) / rect.height() if upright else (at.x() - rect.x()) / rect.width()
                # En minimert linje er for lav til tre deler, så der er det bare over og under.
                edge = 0.5 if front.minimised else 0.3
                where = "over" if share < edge else "under" if share >= 1 - edge else "fane"
                if where == "fane" and panel in group:
                    return None
                target = next(p for p in group if p is not panel)
                return (area, target, where), _part(rect, where, upright)
        middle = self.window.centralWidget().geometry()
        if not middle.contains(at):
            return None
        gaps = {
            LEFT: (at.x() - middle.left()) / middle.width(),
            RIGHT: (middle.right() - at.x()) / middle.width(),
            BOTTOM: (middle.bottom() - at.y()) / middle.height(),
            TOP: (at.y() - middle.top()) / middle.height(),
        }
        area = min(gaps, key=gaps.get)
        if gaps[area] > 0.25:
            return None
        mark = QRect(middle)
        width, height = min(self._sizes[panel][0], middle.width() // 2), middle.height() // 3
        if area == LEFT:
            mark.setWidth(width)
        elif area == RIGHT:
            mark.setLeft(mark.right() - width)
        elif area == TOP:
            mark.setHeight(height)
        else:
            mark.setTop(mark.bottom() - height)
        return (area, None, "under"), mark


def _part(rect: QRect, where: str, upright: bool) -> QRect:
    if where == "fane":
        return QRect(rect)
    part = QRect(rect)
    if upright:
        part.setHeight(max(rect.height() // 2, 4))
    else:
        part.setWidth(rect.width() // 2)
    if where == "under":
        part.moveBottomRight(rect.bottomRight())
    return part


def _names(text: str) -> list[str]:
    try:
        names = json.loads(text)
    except (TypeError, ValueError):
        return []
    return [name for name in names if isinstance(name, str)] if isinstance(names, list) else []
