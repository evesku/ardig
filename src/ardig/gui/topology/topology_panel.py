"""Panelet «Topologi»: finn feilene, se hva en retting gjør i kartet, og utfør den."""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from itertools import pairwise

from qgis.core import Qgis, QgsPointXY, QgsSettings
from qgis.gui import QgsMapCanvas, QgsRubberBand
from qgis.PyQt.QtCore import QLocale, QSize, Qt, QTimer, pyqtSignal
from qgis.PyQt.QtGui import QAction, QColor
from qgis.PyQt.QtWidgets import (
    QButtonGroup,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QRadioButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ...evaluation import FAILURES, affected_groups
from ...faults import (
    CLOSE,
    CROSSING,
    GAP,
    KINDS,
    MISSING_NODE,
    NEARBY,
    OVERLAP,
    OVERSHOOT,
    SLIVER,
    SPIKE,
    TOLERANCE,
    Fault,
    Fix,
    Kind,
    find_faults,
    fix_all,
)
from ...repair import NODE, PIECE, Step, apply_steps, workable
from ...session import Session
from ...sosi import Document, SosiError
from ...split import _near_segment
from ...topology import CURVES, NE, is_area_point
from ..common import ALLOWED, REJECTED, reason
from ..keys import FieldKey, KeyLine

SETTING = "ardig/topologi_toleranse"
NEARBY_SETTING = "ardig/topologi_tett"
HEIGHT = 90
WAIT = 400
"""Millisekunder fra en retting til feilene letes opp på nytt, så brukeren først kommer videre til den neste."""
NEAR, FAR = 150, 2000
"""Fjerneste målestokk for de små feilene, og for de andre."""
DETAILS = {GAP, OVERSHOOT, CROSSING, MISSING_NODE, SLIVER, OVERLAP, SPIKE, CLOSE}
ENTRY = Qt.ItemDataRole.UserRole


class TopologyPanel(QWidget):
    visited = pyqtSignal(object, float)
    """Stedet kartet skal vise, og den fjerneste målestokken feilen synes i."""
    repaired = pyqtSignal(object)
    """Resultatet av rettingen, som en ``ToolRun``."""
    message = pyqtSignal(str)
    changed = pyqtSignal()
    """Listen er en annen enn før."""

    def __init__(self, canvas: QgsMapCanvas, check: QAction, following: QAction, previous: QAction, fix: QAction, other: QAction, everything: QAction):
        super().__init__()
        self._session: Session | None = None
        self._canvas = canvas
        self.faults: list[Fault] | None = None
        """Feilene som ble funnet sist, eller None før den første kontrollen."""
        self.stale = False
        """Om filen er endret siden feilene ble funnet."""
        self._open: Kind | None = None
        """Slaget som er brettet ut i listen."""
        self._chosen: Fault | Kind | None = None
        self._steps: list[Step] = []
        """Rettingen som vises i kartet."""
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(WAIT)
        self._timer.timeout.connect(self._again)

        self._rings = self._band(Qgis.GeometryType.Point, REJECTED, 2)
        self._lines = self._band(Qgis.GeometryType.Line, ALLOWED, 6)
        self._lines.setOpacity(0.35)
        self._old = self._band(Qgis.GeometryType.Line, REJECTED, 2, Qt.PenStyle.DashLine)
        self._new = self._band(Qgis.GeometryType.Line, ALLOWED, 4)
        self._gone = self._band(Qgis.GeometryType.Point, REJECTED, 3)
        self._gone.setIcon(QgsRubberBand.IconType.ICON_X)
        self._added = self._band(Qgis.GeometryType.Point, ALLOWED, 3)
        for band, size in ((self._rings, 18), (self._gone, 14), (self._added, 10)):
            band.setIconSize(size)

        self.check_button = QPushButton("Finn feil")
        self.check_button.clicked.connect(check.trigger)
        self.check_button.setToolTip(check.toolTip())
        self.check_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.tolerance = QDoubleSpinBox()
        self.tolerance.setLocale(QLocale(QLocale.Language.NorwegianBokmal))
        self.tolerance.setRange(0, 20)
        self.tolerance.setDecimals(2)
        self.tolerance.setSingleStep(0.25)
        self.tolerance.setSuffix(" m")
        self.tolerance.setValue(QgsSettings().value(SETTING, float(TOLERANCE), type=float))
        self.tolerance.setKeyboardTracking(False)
        self.tolerance.setAccessibleName("Største glippe")
        self.tolerance.setToolTip("En løs ende knyttes til en grense som er høyst så langt unna")
        self.tolerance.valueChanged.connect(self._tolerance_changed)
        # Knappene i Qt 6 er bredere, og panelet skal få plass der det er smalest.
        self.check_button.setMinimumWidth(80)
        self.tolerance.setMinimumWidth(70)
        limit = QLabel("Glippe til")
        limit.setObjectName("muted")
        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(self.check_button, 1)
        top.addWidget(limit)
        top.addWidget(self.tolerance)

        self.nearby = QDoubleSpinBox()
        self.nearby.setLocale(QLocale(QLocale.Language.NorwegianBokmal))
        self.nearby.setRange(0, 5)
        self.nearby.setDecimals(2)
        self.nearby.setSingleStep(0.05)
        self.nearby.setSuffix(" m")
        self.nearby.setValue(QgsSettings().value(NEARBY_SETTING, float(NEARBY), type=float))
        self.nearby.setKeyboardTracking(False)
        self.nearby.setAccessibleName("Tette punkt under")
        self.nearby.setToolTip("Punkt på en grense som er nærmere hverandre enn dette, meldes")
        self.nearby.valueChanged.connect(self._nearby_changed)
        self.nearby.setMinimumWidth(70)
        close = QLabel("Tette punkt under")
        close.setObjectName("muted")
        second = QHBoxLayout()
        second.setSpacing(6)
        second.addStretch(1)
        second.addWidget(close)
        second.addWidget(self.nearby)

        self.status = QLabel()
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        steps = QHBoxLayout()
        steps.setSpacing(2)
        steps.addWidget(self.status, 1)
        for action in (previous, following):
            button = QToolButton()
            button.setDefaultAction(action)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            button.setIconSize(QSize(18, 18))
            steps.addWidget(button)

        self.list = QListWidget()
        self.list.setMinimumHeight(HEIGHT)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.itemClicked.connect(lambda item: self.choose(item.data(ENTRY)))

        self.details = QLabel()
        self.details.setWordWrap(True)
        self._options = QVBoxLayout()
        self._options.setSpacing(2)
        self._group = QButtonGroup(self)
        self.fix_button = QPushButton("Rett")
        self.fix_button.clicked.connect(fix.trigger)
        self.fix_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._keys = KeyLine((other, "Annet valg"))
        self.all_button = QPushButton("Rett alt")
        self.all_button.clicked.connect(everything.trigger)
        self.all_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.all_button.setToolTip(everything.toolTip())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addLayout(top)
        layout.addLayout(second)
        layout.addLayout(steps)
        # Rettingen står over listen, så den alltid synes.
        layout.addWidget(self.details)
        layout.addLayout(self._options)
        layout.addWidget(self._keys)
        layout.addWidget(self.fix_button)
        layout.addWidget(self.all_button)
        layout.addWidget(self.list, 1)
        self._bottom = QHBoxLayout()
        layout.addLayout(self._bottom)
        layout.addStretch()
        FieldKey(self.check_button, check)
        FieldKey(self.fix_button, fix)
        FieldKey(self.all_button, everything)
        self._fill()

    def _band(self, geometry, color, width: int, style=Qt.PenStyle.SolidLine) -> QgsRubberBand:
        band = QgsRubberBand(self._canvas, geometry)
        band.setColor(color)
        band.setWidth(width)
        band.setLineStyle(style)
        if geometry == Qgis.GeometryType.Point:
            band.setIcon(QgsRubberBand.IconType.ICON_CIRCLE)
            band.setFillColor(QColor(0, 0, 0, 0))
        return band

    def add_button(self, action: QAction) -> None:
        button = QToolButton()
        button.setDefaultAction(action)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._bottom.addWidget(button)
        self._bottom.addStretch(1)

    # Filen

    def open(self, session: Session) -> None:
        self.close_document()
        self._session = session

    def close_document(self) -> None:
        self._timer.stop()
        self._session, self.faults, self.stale = None, None, False
        self._open = self._chosen = None
        self._fill()

    def update_document(self) -> None:
        """Filen er endret, så det som vises kan være galt."""
        if self.faults is None:
            return
        self.stale = True
        self._preview([])
        self._show_status()

    def show_marks(self, on: bool) -> None:
        for band in (self._rings, self._lines, self._old, self._new, self._gone, self._added):
            band.setVisible(on)

    # Finne

    def find(self) -> bool:
        """Let gjennom hele filen. False når den ikke kan kontrolleres."""
        self._timer.stop()
        if not self._session:
            return False
        self.setCursor(Qt.CursorShape.WaitCursor)
        try:
            limits = Decimal(str(self.tolerance.value())), Decimal(str(self.nearby.value()))
            self.faults = find_faults(self._session.document, *limits)
        except SosiError as error:
            self.faults = None
            self.message.emit(f"Topologien kan ikke kontrolleres. {reason(error)}")
        finally:
            self.unsetCursor()
        self.stale = False
        if isinstance(self._chosen, Fault):
            place = self._chosen.kind, self._chosen.ne
            self._chosen = next((f for f in self.faults or () if (f.kind, f.ne) == place), None)
        elif self._chosen and not self._safe(self._chosen):
            self._chosen = None
        self._fill()
        return self.faults is not None

    def _again(self) -> None:
        if self.isVisible():
            self.find()
        elif self.faults is not None:
            self.stale = True  # Skiftet brukeren til noe annet, venter det til brukeren er tilbake.
            self._show_status()

    def _tolerance_changed(self, value: float) -> None:
        QgsSettings().setValue(SETTING, value)
        if self.faults is not None:
            self.find()

    def _nearby_changed(self, value: float) -> None:
        QgsSettings().setValue(NEARBY_SETTING, value)
        if self.faults is not None:
            self.find()

    def recheck(self) -> None:
        """Filen er endret av et verktøy her, så let opp feilene på nytt om litt."""
        if self.faults is not None:
            self._timer.start()

    def _safe(self, kind: Kind) -> list[Fix]:
        return [fault.safe for fault in self.faults or () if fault.kind is kind and fault.safe]

    # Velge

    def step(self, forward: bool = True) -> None:
        """Gå til den neste eller forrige feilen. Etter den siste kommer den første."""
        if self.faults is None or self.stale:
            before = self._chosen
            if not self.find():
                return
            if isinstance(before, Fault) and self._chosen is None:
                self._chosen = before  # Den er rettet, så fortsett fra stedet den hadde.
        if not self.faults:
            self.message.emit("Ingen feil i topologien")
            return
        self.choose(self.faults[self._next(forward)])

    def _next(self, forward: bool) -> int:
        count, chosen = len(self.faults), self._chosen
        if isinstance(chosen, Kind):
            first = next((i for i, fault in enumerate(self.faults) if fault.kind is chosen), 0)
            return first if forward else (first - 1) % count
        if chosen is None:
            return 0 if forward else count - 1
        if chosen in self.faults:
            return (self.faults.index(chosen) + (1 if forward else -1)) % count

        def order(fault: Fault) -> tuple:
            return KINDS.index(fault.kind), -fault.ne[0], fault.ne[1]

        later = next((i for i, fault in enumerate(self.faults) if order(fault) > order(chosen)), count)
        return later % count if forward else (later - 1) % count

    def choose(self, entry: Fault | Kind) -> None:
        """Vis en feil i kartet, eller alle av samme slag, sammen med rettingen."""
        self._chosen = entry
        self._open = entry.kind if isinstance(entry, Fault) else None if self._open is entry else entry
        self._fill()
        if isinstance(entry, Fault):
            self.visited.emit(self._map_point(entry.ne), NEAR if entry.kind in DETAILS else FAR)
            self.message.emit(entry.message)

    def other_choice(self) -> None:
        """Vis den neste av rettingene som er mulige."""
        buttons = self._group.buttons()
        if len(buttons) > 1:
            buttons[(self._group.checkedId() + 1) % len(buttons)].click()

    # Rette

    def repair(self) -> None:
        """Utfør rettingen som vises i kartet, og gå til den neste feilen."""
        if not self._session:
            return
        if self.stale:
            self.find()
            self.message.emit("Filen var endret, så feilene er funnet på nytt. Se over rettingen, og prøv igjen")
            return
        if not self._steps:
            self.message.emit("Velg en feil som kan rettes først")
            return
        chosen, several = self._chosen, isinstance(self._chosen, Kind)
        number = 0 if several else self.faults.index(chosen)
        try:
            result = self._session.run("rett-topologi", {"retting": self._steps})
        except FAILURES as error:
            self.message.emit(f"Ikke rettet. {reason(error)}")
            return
        self.repaired.emit(result)
        if several:
            self.find()
            left = len(self._safe(chosen))
            text = f"{chosen.name}: rettet samlet"
            self.message.emit(f"{text}. {left} gjenstår" if left else text)
            return
        # Resten av feilene gjelder fortsatt, så den neste kan vises før alt er kontrollert på nytt.
        self.stale = False
        self.faults.remove(chosen)
        self._chosen = None
        if self.faults:
            self.choose(self.faults[number % len(self.faults)])
        else:
            self._fill()
        self.message.emit(f"Rettet: {chosen.message}")
        self._timer.start()

    def repair_all(self) -> None:
        """Utfør alle rettingene som er gitt, i ett steg som kan angres."""
        if not self._session:
            return
        self.setCursor(Qt.CursorShape.WaitCursor)
        try:
            limits = Decimal(str(self.tolerance.value())), Decimal(str(self.nearby.value()))
            steps, count = fix_all(self._session.document, *limits)
            result = self._session.run("rett-topologi", {"retting": steps}) if steps else None
        except FAILURES as error:
            self.message.emit(f"Ikke rettet. {reason(error)}")
            return
        finally:
            self.unsetCursor()
        if result:
            self.repaired.emit(result)
        self._chosen = None
        if not self.find():
            return
        text = f"Rettet {count} feil. Ctrl+Z angrer alt" if count else "Ingen feil kan rettes uten at du velger"
        if self.faults:
            text += f". {len(self.faults)} gjenstår, og må rettes én om gangen"
        self.message.emit(text)

    def _preview(self, steps: list[Step]) -> None:
        """Vis hva stegene gjør: det nye i blått, og det som forsvinner i rødt."""
        self._steps = steps
        for band in (self._lines, self._old, self._new):
            band.reset(Qgis.GeometryType.Line)
        for band in (self._gone, self._added):
            band.reset(Qgis.GeometryType.Point)
        if isinstance(self._chosen, Fault):
            self._draw(self._lines, self._chosen.lines)
        if not steps:
            return
        before = self._session.document
        try:
            after = apply_steps(before, steps)
        except FAILURES as error:
            self._steps = []
            self.message.emit(f"Kan ikke rettes slik. {reason(error)}")
            return
        nodes = {step.values for step in steps if step.name == NODE}
        cuts = nodes | {place for step in steps if step.name == PIECE for place in (step.values[:2], step.values[2:4])}
        (lines, gone), (new, added) = _parts(before, after)
        # En grense som bare får et nytt punkt, er den samme linjen som før.
        old = {part for segment in lines - new for part in _divided(segment, cuts)}
        self._draw(self._old, old - new)
        self._draw(self._new, new - old - lines)
        for band, places in ((self._gone, gone - added), (self._added, added - gone | nodes)):
            for ne in places:
                band.addPoint(self._map_point(ne))

    def _draw(self, band: QgsRubberBand, lines: Iterable[Iterable[NE]]) -> None:
        for number, line in enumerate(line for line in lines if len(tuple(line)) > 1):
            for ne in line:
                band.addPoint(self._map_point(ne), True, number)

    def _map_point(self, ne: NE) -> QgsPointXY:
        north, east = self._session.document.to_world(ne)
        return QgsPointXY(float(east), float(north))

    # Listen

    def _fill(self) -> None:
        place = self.list.verticalScrollBar().value()
        self.list.clear()
        faults = self.faults or []
        for kind in KINDS:
            found = [fault for fault in faults if fault.kind is kind]
            if not found:
                continue
            opened = kind is self._open
            item = QListWidgetItem(f"{'▾' if opened else '▸'} {kind.name} ({len(found)})")
            font = item.font()
            font.setBold(True)
            item.setFont(font)
            item.setToolTip(kind.help)
            self._add(item, kind)
            for fault in found if opened else ():
                item = QListWidgetItem(f"     {fault.message}")
                item.setToolTip(fault.message)
                self._add(item, fault)
        self.list.setVisible(bool(faults))
        self.list.verticalScrollBar().setValue(place)
        if self.list.currentItem():
            self.list.scrollToItem(self.list.currentItem())
        self._rings.reset(Qgis.GeometryType.Point)
        for fault in faults:
            self._rings.addPoint(self._map_point(fault.ne))
        self._show_choices()
        self.all_button.setVisible(any(fault.safe for fault in faults))
        self._show_status()
        self.changed.emit()

    def _add(self, item: QListWidgetItem, entry: Fault | Kind) -> None:
        item.setData(ENTRY, entry)
        self.list.addItem(item)
        if entry is self._chosen:
            self.list.setCurrentItem(item)

    def _show_choices(self) -> None:
        for button in self._group.buttons():
            self._group.removeButton(button)
            self._options.removeWidget(button)
            button.hide()
            button.deleteLater()
        chosen, steps, label = self._chosen, [], "Rett"
        text = ""
        if isinstance(chosen, Kind):
            text, fixes = chosen.help, self._safe(chosen)
            if fixes:
                possible = workable(self._session.document, [fix.steps for fix in fixes])
                steps = [step for found in possible for step in found]
                label = f"Rett {len(possible)} samlet" if len(possible) > 1 else "Rett"
                text += f". {len(possible)} kan rettes samlet, slik kartet viser" if possible else ""
            else:
                text += ". Disse må rettes én om gangen"
        elif isinstance(chosen, Fault):
            text = chosen.message
            if len(chosen.fixes) > 1:
                for number, fix in enumerate(chosen.fixes):
                    button = QRadioButton(fix.label)
                    button.setToolTip(fix.label)
                    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                    button.setChecked(number == 0)
                    button.clicked.connect(lambda _on, steps=fix.steps: self._pick(steps))
                    self._group.addButton(button, number)
                    self._options.addWidget(button)
            elif chosen.fixes:
                label = chosen.fixes[0].label
            else:
                text += ". Rett det ved å tegne en grense, eller sett et punkt"
            steps = list(chosen.fixes[0].steps) if chosen.fixes else []
        self.details.setText(text)
        self.details.setVisible(bool(text))
        self.fix_button.setText(label)
        self.fix_button.setToolTip(label)
        self._keys.setVisible(len(self._group.buttons()) > 1)
        self._preview([] if self.stale else steps)
        self.fix_button.setVisible(bool(self._steps))

    def _pick(self, steps: tuple[Step, ...]) -> None:
        self._preview(list(steps))
        self.fix_button.setVisible(bool(self._steps))

    def _show_status(self) -> None:
        if self.faults is None:
            text = "Finner glipper, løse ender, doble grenser og områder som ikke kan bli flater."
        elif self.stale:
            text = "Filen er endret siden feilene ble funnet"
        elif self.faults:
            text = f"{len(self.faults)} feil"
            if count := sum(bool(fault.safe) for fault in self.faults):
                text += f", {count} kan rettes samlet"
        else:
            text = "Ingen feil i topologien"
        self.status.setText(text)


def _divided(segment: tuple[NE, NE], places: Iterable[NE]) -> Iterable[tuple[NE, NE]]:
    a, b = segment
    line = [a, *sorted(place for place in places if _near_segment(place, a, b)), b]
    # Endene er sortert mot nord og så øst, og da ligger også stedene mellom dem i den rekkefølgen.
    return [(min(pair), max(pair)) for pair in pairwise(line)]


def _parts(before: Document, after: Document) -> tuple:
    """Linjestykkene og punktene til områdene, før og etter, i det som er endret."""
    changed = affected_groups(before, after)

    def parts(document: Document) -> tuple[set[tuple[NE, NE]], set[NE]]:
        indexes = range(len(document.groups)) if changed is None else changed
        groups = [document.groups[index] for index in indexes if index < len(document.groups)]
        lines = [group.coordinates for group in groups if group.name in CURVES]
        points = [group.coordinates for group in groups if group.name == "FLATE" or is_area_point(group)]
        return {(min(pair), max(pair)) for line in lines for pair in pairwise(line)}, {ne for found in points for ne in found}

    return parts(before), parts(after)
