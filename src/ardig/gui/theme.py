"""Farger, ikoner og stil for vinduet, i lys og mørk utgave."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from qgis.PyQt.QtCore import QByteArray, QRectF, Qt
from qgis.PyQt.QtGui import QColor, QFont, QIcon, QPainter, QPalette, QPixmap
from qgis.PyQt.QtSvg import QSvgRenderer
from qgis.PyQt.QtWidgets import QApplication

FONTS = ["Segoe UI Variable Text", "Segoe UI", "Inter", "Noto Sans"]
SIZE = 9.5
CHECK = (Path(__file__).parent / "icons" / "check.svg").as_posix()


@dataclass(frozen=True)
class Theme:
    name: str
    panel: str
    """Verktøylinje, sidepanel og statuslinje."""
    raised: str
    """Knapper og lister som ligger oppå panelet."""
    hover: str
    line: str
    text: str
    muted: str
    disabled: str
    accent: str
    accent_soft: str
    """Bak knapper som er slått på."""
    warning: str
    warning_soft: str
    canvas: str


LIGHT = Theme(
    name="lys",
    panel="#fbfcfb",
    raised="#ffffff",
    hover="#edf1ef",
    line="#dbe2df",
    text="#17211e",
    muted="#5a6863",
    disabled="#a3aeaa",
    accent="#0d6b62",
    accent_soft="#d9ece8",
    warning="#a63d00",
    warning_soft="#fdeadd",
    canvas="#eef1ef",
)
DARK = Theme(
    name="mørk",
    panel="#1a201f",
    raised="#242c2a",
    hover="#2d3734",
    line="#35403d",
    text="#e7edea",
    muted="#9daca6",
    disabled="#5d6a66",
    accent="#4db8a8",
    accent_soft="#1f4540",
    warning="#ffa66b",
    warning_soft="#43291a",
    canvas="#121716",
)

# Strekene i ikonene, tegnet på et rutenett på 24 × 24.
ICONS = {
    "open": "M3 18.5V6a1.5 1.5 0 0 1 1.5-1.5h4.6L11.5 7h7A1.5 1.5 0 0 1 20 8.5V10 M3 18.5 5.8 11a1.5 1.5 0 0 1 1.4-1H21a1 1 0 0 1 .9 1.3l-2.3 7.2a1.5 1.5 0 0 1-1.4 1H4a1 1 0 0 1-1-1Z",
    "save": "M12 3.5v11 M7.5 10.2 12 14.7l4.5-4.5 M4 15.5v3A1.5 1.5 0 0 0 5.5 20h13a1.5 1.5 0 0 0 1.5-1.5v-3",
    "undo": "M8.5 5 4 9.5 8.5 14 M4 9.5h10a5.25 5.25 0 0 1 0 10.5h-3",
    "redo": "M15.5 5 20 9.5 15.5 14 M20 9.5H10a5.25 5.25 0 0 0 0 10.5h3",
    "fit": "M4 9V5.5A1.5 1.5 0 0 1 5.5 4H9 M15 4h3.5A1.5 1.5 0 0 1 20 5.5V9 M20 15v3.5a1.5 1.5 0 0 1-1.5 1.5H15 M9 20H5.5A1.5 1.5 0 0 1 4 18.5V15",
    "plus": "M12 5v14 M5 12h14",
    "minus": "M5 12h14",
    "area": "M4.5 8.5 11 4l8.5 4-1.5 10.5-11 1.5Z M9 12.5h6",
    "hide": "M2.5 12C5 7.5 8.3 5.5 12 5.5S19 7.5 21.5 12C19 16.5 15.7 18.5 12 18.5S5 16.5 2.5 12Z M12 9.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5Z M4.5 20 19.5 4",
    "vertices": "M3.5 15.5h5v5h-5Z M15.5 3.5h5v5h-5Z M8.5 15.5l7-7",
    "split": "M9 4.5 3 7.5v10l6 2Z M15 4.5l6 3v10l-6 2Z M7 12H5 M17 12h2 M5.8 10.8 4.6 12l1.2 1.2 M18.2 10.8l1.2 1.2-1.2 1.2",
    "merge": "M11 4.5 3 8v9l8 2.5Z M13 4.5 21 8v9l-8 2.5Z M5 12h4 M19 12h-4 M7.8 10.6 9.2 12l-1.4 1.4 M16.2 10.6 14.8 12l1.4 1.4",
    "redraw": "M3 16.5h3.5c4 0 2.5-9 6.5-9s3 9 7 9h1 M6.5 16.5v.1 M9 16.5h.1 M12 16.5h.1 M15 16.5h.1",
    "remove_point": "M2 15 7 11.3 M11 8.3 17 4 M9 7a2.8 2.8 0 1 0 0 5.6 2.8 2.8 0 0 0 0-5.6Z M15 19h7",
    "split_boundary": "M2 12h7 M15 12h7 M9 9.5v5 M15 9.5v5 M9.5 5h-3 M8 3.5 6.5 5 8 6.5 M14.5 5h3 M16 3.5 17.5 5 16 6.5",
    "island": "M4.5 8.5 11 4l8.5 4-1.5 10.5-11 1.5Z M9.5 10l4.5-.8 1 4.3-4.5 1.5Z",
    "form": "M4.5 8.5 11 4l8.5 4-1.5 10.5-11 1.5Z M12 12v.1",
    "unformed": "M3.5 8.5h17 M9 3.5v17 M14.8 14.5v.1",
    "make_one": "M2.5 7 9 2.5l8 4-1.5 9.5-10.5 1Z M9.5 10v.1 M18.5 15.5v7 M15 19h7",
    "drop_one": "M2.5 7 9 2.5l8 4-1.5 9.5-10.5 1Z M9.5 10v.1 M15 19h7",
    "make_all": "M2 7 6.5 3.5l5 3-1 6.5-7 .5Z M13 6l5-2.5 3.5 5-3 4.5-5-2Z M7 9v.1 M17 8v.1 M18.5 15.5v7 M15 19h7",
    "drop_all": "M2 7 6.5 3.5l5 3-1 6.5-7 .5Z M13 6l5-2.5 3.5 5-3 4.5-5-2Z M7 9v.1 M17 8v.1 M15 19h7",
    "join_boundary": "M2 12h20 M12 9.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5Z M5 5h4 M7.5 3.5 9 5 7.5 6.5 M19 5h-4 M16.5 3.5 15 5l1.5 1.5",
    "add_point": "M2 15 7 11.3 M11 8.3 17 4 M9 7a2.8 2.8 0 1 0 0 5.6 2.8 2.8 0 0 0 0-5.6Z M18.5 15.5v7 M15 19h7",
    "set_node": "M3 3 7.5 7.5 M10.5 10.5 15 15 M15 3 10.5 7.5 M7.5 10.5 3 15 M9 6.8a2.2 2.2 0 1 0 0 4.4 2.2 2.2 0 0 0 0-4.4Z M18.5 15.5v7 M15 19h7",
    "remove_node": "M3 3 7.5 7.5 M10.5 10.5 15 15 M15 3 10.5 7.5 M7.5 10.5 3 15 M9 6.8a2.2 2.2 0 1 0 0 4.4 2.2 2.2 0 0 0 0-4.4Z M15 19h7",
    "knot": "M2.5 19 9.5 13.5 M14.5 13.5 21.5 19 M12 10a2.2 2.2 0 1 0 0 4.4 2.2 2.2 0 0 0 0-4.4Z M4 5h5 M7.5 3.5 9 5 7.5 6.5 M20 5h-5 M16.5 3.5 15 5l1.5 1.5",
    "loosen": "M2.5 19 8.5 13 M15.5 13 21.5 19 M8.5 13v.1 M15.5 13v.1 M10 5H5 M6.5 3.5 5 5l1.5 1.5 M14 5h5 M17.5 3.5 19 5l-1.5 1.5",
    "delete_line": "M2.5 14.5h.1 M2.5 14.5 8 6l5 5 6-8 M15 19h7",
    "delete_point": "M10 3v14 M3 10h14 M10 6.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7Z M15 19h7",
    "texts": "M4 5h16v11h-8.5L7.5 19.5V16H4Z M8 9h8 M8 12h5",
    "signs": "M4.5 8.5 11 4l8.5 4-1.5 10.5-11 1.5Z M9.5 10.5h5 M9.5 13.5h5",
    "boundary": "M2.5 14.5h.1 M2.5 14.5 8 6l5 5 6-8 M18.5 15.5v7 M15 19h7",
    "point": "M10 3v14 M3 10h14 M10 6.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7Z M18.5 15.5v7 M15 19h7",
    "remark": "M12 4 21 19.5H3Z M12 10v4.5 M12 17v.1",
    "previous": "m6 15 6-6 6 6",
    "next": "m6 9 6 6 6-6",
    "learn": "M4 19c3-9 5-9 8-5s5 2 8-7 M16 7h4v4",
    "follow": "M12 8a4 4 0 1 1 0 8a4 4 0 1 1 0-8Z M12 3v3 M12 18v3 M3 12h3 M18 12h3",
    "extension": "M4 8.5h4.2a2.3 2.3 0 1 1 4.6 0H17v4.2a2.3 2.3 0 1 1 0 4.6V20H4Z",
    "keyboard": "M4 6h16a1.5 1.5 0 0 1 1.5 1.5v9A1.5 1.5 0 0 1 20 18H4a1.5 1.5 0 0 1-1.5-1.5v-9A1.5 1.5 0 0 1 4 6Z M6.5 10v.1 M10.2 10v.1 M13.8 10v.1 M17.5 10v.1 M8 14h8",
    "edit": "M4.5 19.5l1-4.2L16 4.8a1.6 1.6 0 0 1 2.3 0l.9.9a1.6 1.6 0 0 1 0 2.3L8.7 18.5Z M14 7l3 3",
    "copy": "M9 8.5h9.5a1.5 1.5 0 0 1 1.5 1.5v9a1.5 1.5 0 0 1-1.5 1.5H9A1.5 1.5 0 0 1 7.5 19v-9A1.5 1.5 0 0 1 9 8.5Z M4 15.5V5a1.5 1.5 0 0 1 1.5-1.5H16",
    "check": "m4.5 12.5 5 5 10-11",
    "back": "M15 5.5 8.5 12l6.5 6.5",
    "skip": "M9 5.5 15.5 12 9 18.5",
    "restart": "M5 5v5h5 M5.6 10A7.5 7.5 0 1 1 4.5 14",
    "scan": "M3.5 5h17v14h-17Z M9.2 5v14 M14.8 5v14 M3.5 12h17",
    "compare": "M3.5 5h17v14h-17Z M12 5v14 M6 15l2-3 1.5 2 M14.5 15l2-3 1.5 2",
    "relief": "M2.5 19 9 6.5l4 7.5 2.5-4L21.5 19Z",
    "trees": "M7.5 4 3 12h3l-3 5h9l-3-5h3Z M7.5 17v3.5 M17 7l-3.5 6h2l-2.5 4h8l-2.5-4h2Z M17 17v3.5",
    "street": "M12 3a2.3 2.3 0 1 0 0 4.6 2.3 2.3 0 0 0 0-4.6Z M7.5 14.5v-3a2.5 2.5 0 0 1 2.5-2.5h4a2.5 2.5 0 0 1 2.5 2.5v3 M9.7 12.5V21h4.6v-8.5",
    "search": "M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13Z M15.3 15.3 20.5 20.5",
    "list": "M4 7l1.5 1.5L8 5.5 M4 16l1.5 1.5L8 14.5 M11.5 7.5h8.5 M11.5 16.5h8.5",
    "select": "M4 6.5h1.5 M4 12h1.5 M4 17.5h1.5 M9 6.5h11 M9 12h11 M9 17.5h11",
    "close": "M6.5 6.5l11 11 M17.5 6.5l-11 11",
    "info": "M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17Z M12 11v5.5 M12 7.8v.1",
    "legend": "M4 5.5h4v4H4Z M4 14.5h4v4H4Z M12 7.5h8 M12 16.5h8",
    "more": "M12 5.5v.1 M12 12v.1 M12 18.5v.1",
    "panels": "M3.5 5h17v14h-17Z M9 5v14 M9 12h11.5",
    "eye": "M2.5 12C5 7.5 8.3 5.5 12 5.5S19 7.5 21.5 12C19 16.5 15.7 18.5 12 18.5S5 16.5 2.5 12Z M12 9.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5Z",
    "layers": "M12 3.5 21 8.5l-9 5-9-5Z M3.5 12.5l8.5 4.7 8.5-4.7 M3.5 16.3l8.5 4.7 8.5-4.7",
    "settings": "M4 7h8.5 M17.5 7H20 M15 4.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5Z M4 17h2.5 M11.5 17H20 M9 14.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5Z",
    "moon": "M20 14.2A8.3 8.3 0 1 1 9.8 4a6.6 6.6 0 0 0 10.2 10.2Z",
    "sun": "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8Z M12 2.5v2 M12 19.5v2 M2.5 12h2 M19.5 12h2 M5.3 5.3l1.4 1.4 M17.3 17.3l1.4 1.4 M5.3 18.7l1.4-1.4 M17.3 6.7l1.4-1.4",
}


def icon(name: str, theme: Theme, size: int = 20) -> QIcon:
    result = QIcon()
    states = (
        (QIcon.Mode.Normal, QIcon.State.Off, theme.text),
        (QIcon.Mode.Normal, QIcon.State.On, theme.accent),
        (QIcon.Mode.Disabled, QIcon.State.Off, theme.disabled),
    )
    for mode, state, color in states:
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
            f'<path d="{ICONS[name]}" fill="none" stroke="{color}" stroke-width="1.7"'
            ' stroke-linecap="round" stroke-linejoin="round"/></svg>'
        )
        renderer = QSvgRenderer(QByteArray(svg.encode()))
        for ratio in (1, 2, 3):
            pixmap = QPixmap(size * ratio, size * ratio)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            renderer.render(painter, QRectF(0, 0, size * ratio, size * ratio))
            painter.end()
            pixmap.setDevicePixelRatio(ratio)
            result.addPixmap(pixmap, mode, state)
    return result


def apply(application: QApplication, theme: Theme) -> None:
    """Fargene gjelder hele programmet, også dialogene fra QGIS."""
    # Byttes stilen ut mens vinduet er i bruk, kan Qt krasje. Bare fargene skal endres.
    if application.style().objectName().lower() != "fusion":
        application.setStyle("Fusion")
    font = QFont()
    font.setFamilies(FONTS)
    font.setPointSizeF(SIZE)
    application.setFont(font)
    application.setPalette(_palette(theme))


def _palette(theme: Theme) -> QPalette:
    role, palette = QPalette.ColorRole, QPalette()
    for target, color in (
        (role.Window, theme.panel),
        (role.Base, theme.raised),
        (role.AlternateBase, theme.hover),
        (role.Button, theme.raised),
        (role.ToolTipBase, theme.raised),
        (role.WindowText, theme.text),
        (role.Text, theme.text),
        (role.ButtonText, theme.text),
        (role.ToolTipText, theme.text),
        (role.PlaceholderText, theme.muted),
        (role.Link, theme.accent),
        (role.Highlight, theme.accent),
        (role.HighlightedText, theme.panel),
    ):
        palette.setColor(target, QColor(color))
    for target in (role.WindowText, role.Text, role.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, target, QColor(theme.disabled))
    # Qt tegner en skygge i denne fargen under grå tekst i menyene. Den skal ikke synes.
    palette.setColor(QPalette.ColorGroup.Disabled, role.Light, QColor(theme.panel))
    return palette


def stylesheet(t: Theme) -> str:
    return f"""
    QToolBar {{ background: {t.panel}; border: 0; border-bottom: 1px solid {t.line}; padding: 4px; spacing: 2px; }}
    #pairline {{ background: {t.line}; margin: 4px 0; }}
    QToolBar::separator {{ background: {t.line}; width: 1px; margin: 6px; }}
    #modulebutton::menu-indicator {{ image: none; }}
    #moduler {{ border-bottom: 0; padding: 4px 2px; border-right: 1px solid {t.line}; }}
    #modulebutton {{ padding: 5px 0; }}
    #modulebutton[bottom="true"] {{ padding: 3px 0; }}
    #modulebutton, #modulebutton:checked {{ background: transparent; color: {t.text}; border-left: 3px solid transparent; border-radius: 0; }}
    #modulebutton:checked {{ color: {t.accent}; border-left-color: {t.accent}; }}
    #modulebutton:hover {{ background: {t.hover}; }}
    #modulebutton[active="true"] {{ background: {t.accent_soft}; color: {t.accent}; }}
    QToolButton {{ font-size: {SIZE}pt; color: {t.text}; border: 0; border-radius: 6px; padding: 6px 10px; }}
    QToolButton:hover {{ background: {t.hover}; }}
    QToolButton:pressed, QToolButton:checked {{ background: {t.accent_soft}; color: {t.accent}; }}
    QToolButton:focus {{ border: 1px solid {t.accent}; padding: 5px 9px; }}
    QToolButton:disabled {{ color: {t.disabled}; }}

    #moduletools, #moduletoolrows {{ background: {t.panel}; }}
    #toolrow {{ background: {t.panel}; border-bottom: 1px solid {t.line}; }}
    #toolrow QToolButton {{ padding-left: 6px; }}
    #toolrow QToolButton::menu-button {{ border: 0; width: 14px; }}
    #rowname {{ color: {t.muted}; font-weight: 600; padding-right: 6px; }}
    #rowgroup {{ color: {t.muted}; font-weight: 600; min-width: 90px; padding-right: 6px; }}

    QMainWindow::separator {{ background: {t.line}; width: 4px; height: 4px; }}
    QMainWindow::separator:hover {{ background: {t.accent}; }}
    #side {{ background: {t.panel}; }}
    #panelheader {{ background: {t.hover}; }}
    #panelheader QToolButton {{ padding: 0; border-radius: 4px; }}
    #panelheader QToolButton:hover {{ background: {t.accent_soft}; }}
    #panelheader[marked="true"] {{ background: {t.accent_soft}; }}
    #side[marked="true"] {{ border: 2px solid {t.accent}; }}
    #toolrow #panelbutton {{ border: 1px solid {t.accent}; color: {t.accent}; padding: 4px 8px; }}
    #toolrow #panelbutton:checked {{ background: {t.accent}; color: {t.panel}; }}
    #droptarget {{ background: {t.accent_soft}; border: 2px solid {t.accent}; }}
    QMainWindow > QTabBar {{ background: {t.panel}; }}
    QMainWindow > QTabBar::tab {{ background: {t.panel}; color: {t.muted}; border: 0; border-bottom: 2px solid {t.line}; padding: 3px 6px; min-height: 32px; }}
    QMainWindow > QTabBar::tab:hover {{ background: {t.hover}; }}
    QMainWindow > QTabBar::tab:selected {{ color: {t.accent}; border-bottom-color: {t.accent}; }}
    #rule {{ background: {t.line}; }}
    #heading {{ font-size: 10pt; font-weight: 600; color: {t.text}; }}
    #error {{ color: {t.warning}; }}
    #file {{ font-weight: 600; }}
    #closefile {{ padding: 0; margin: 0; }}
    #muted, #hint {{ color: {t.muted}; }}
    #key {{ color: {t.muted}; font-size: 7.5pt; font-weight: 400; }}
    #key:disabled {{ color: {t.disabled}; }}
    #kind {{ font-size: 11pt; font-weight: 600; }}
    #area {{ font-size: 23pt; font-weight: 600; }}
    #remark {{ background: {t.warning_soft}; color: {t.warning}; border-radius: 6px; padding: 8px 10px; }}

    #guide #find {{ background: {t.raised}; color: {t.text}; border: 1px solid {t.line}; border-radius: 6px; padding: 6px 8px; }}
    #guide #find:focus {{ border-color: {t.accent}; }}
    #command {{ background: {t.panel}; border: 1px solid {t.line}; border-radius: 10px; }}
    #command #find {{ background: {t.raised}; color: {t.text}; border: 1px solid {t.accent}; border-radius: 6px; padding: 7px 9px; }}
    #command QListWidget {{ background: transparent; border: 0; outline: 0; }}
    #command QListWidget::item {{ border-radius: 5px; }}
    #command QListWidget::item:hover {{ background: {t.hover}; }}
    #command QListWidget::item:selected {{ background: {t.accent_soft}; }}
    #command #name {{ color: {t.text}; }}
    #command #name:disabled {{ color: {t.disabled}; }}
    #contents {{ background: transparent; border: 0; outline: 0; }}
    #contents::item {{ padding: 4px 8px; border-radius: 5px; color: {t.text}; }}
    #contents::item:hover {{ background: {t.hover}; }}
    #contents::item:selected {{ background: {t.accent_soft}; }}
    #contents::item:disabled {{ color: {t.muted}; background: transparent; }}
    #page {{ background: {t.raised}; color: {t.text}; border: 1px solid {t.line}; border-radius: 8px; }}
    #help QPushButton {{ background: {t.raised}; color: {t.text}; border: 1px solid {t.line}; border-radius: 6px; padding: 6px 12px; }}
    #help QPushButton:hover {{ background: {t.hover}; }}
    #help QPushButton:focus {{ border-color: {t.accent}; }}

    #compare, #relief {{ background: {t.panel}; border-right: 1px solid {t.line}; }}
    #compare QPushButton {{ background: {t.raised}; color: {t.text}; border: 1px solid {t.line}; border-radius: 6px; padding: 5px 12px; }}
    #compare QPushButton:hover {{ background: {t.hover}; }}
    #compare QPushButton:focus {{ border-color: {t.accent}; }}
    #compare QPushButton:disabled {{ color: {t.disabled}; background: transparent; }}

    #compass, #compass:hover {{ background: {t.panel}; border: 1px solid {t.line}; border-radius: 17px; padding: 0; }}

    #side QScrollArea, #sidebody {{ background: transparent; }}
    #side #fold, #side #fold:checked {{ background: transparent; padding: 0; }}
    #side #fold:hover, #side #fold:focus {{ background: {t.hover}; border: 0; }}
    #optional {{ color: {t.text}; font-size: 8.5pt; font-weight: 600; border-top: 1px solid {t.line}; }}
    #active {{ color: {t.accent}; font-weight: 600; }}

    #side QProgressBar {{ background: {t.line}; border: 0; border-radius: 3px; }}
    #side QProgressBar::chunk {{ background: {t.accent}; border-radius: 3px; }}
    #side QLineEdit, #shortcuts #find {{ background: {t.raised}; color: {t.text}; border: 1px solid {t.line}; border-radius: 6px; padding: 6px 8px; }}
    #side QLineEdit#compact {{ padding: 3px 6px; }}
    #side QLineEdit:focus, #shortcuts #find:focus {{ border-color: {t.accent}; }}
    #hits {{ background: transparent; border: 0; outline: 0; }}
    #hits::item {{ padding: 2px 6px; border-radius: 5px; color: {t.text}; }}
    #hits::item:hover {{ background: {t.hover}; }}
    #hits::item:selected {{ background: {t.accent_soft}; }}
    #side QListWidget {{ background: transparent; border: 0; outline: 0; }}
    #side QListWidget::item {{ padding: 2px 6px; border-radius: 5px; color: {t.text}; }}
    #side #quick::item {{ padding: 2px; }}
    #side QListWidget::item:hover {{ background: {t.hover}; }}
    #side QListWidget::item:selected {{ background: {t.accent_soft}; }}
    #side QListWidget::item:disabled {{ color: {t.disabled}; }}
    #legend::item:hover {{ background: transparent; }}
    #side QListWidget::indicator {{ width: 16px; height: 16px; border: 1px solid {t.muted}; border-radius: 4px; background: {t.raised}; }}
    #side QListWidget::indicator:checked {{ background: #0d6b62; border-color: #0d6b62; image: url("{CHECK}"); }}
    #side QPushButton, #shortcuts QPushButton {{ background: {t.raised}; color: {t.text}; border: 1px solid {t.line}; border-radius: 6px; padding: 6px 12px; }}
    #side QPushButton:hover, #shortcuts QPushButton:hover {{ background: {t.hover}; }}
    #side QPushButton:focus, #shortcuts QPushButton:focus {{ border-color: {t.accent}; }}
    #side QPushButton:disabled, #shortcuts QPushButton:disabled {{ color: {t.disabled}; background: transparent; }}
    #side QSlider {{ min-height: 20px; }}
    #side QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background: {t.line}; }}
    #side QSlider::sub-page:horizontal {{ border-radius: 2px; background: {t.accent}; }}
    #side QSlider::handle:horizontal {{ width: 14px; height: 14px; margin: -6px 0; border-radius: 8px; background: {t.raised}; border: 1px solid {t.accent}; }}
    #side QSlider::sub-page:horizontal:disabled {{ background: {t.disabled}; }}
    #side QSlider::handle:horizontal:disabled {{ border-color: {t.disabled}; }}

    #side QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
    #side QScrollBar::handle:vertical {{ background: {t.line}; border-radius: 3px; min-height: 30px; }}
    #side QScrollBar::handle:vertical:hover {{ background: {t.muted}; }}
    #side QScrollBar::add-line:vertical, #side QScrollBar::sub-line:vertical {{ height: 0; }}
    #side QScrollBar::add-page:vertical, #side QScrollBar::sub-page:vertical {{ background: transparent; }}

    #mapbuttons {{ background: {t.panel}; border: 1px solid {t.line}; border-radius: 8px; }}
    #mapbuttons QToolButton {{ padding: 7px; border-radius: 6px; }}
    #mapbuttons QToolButton:focus {{ padding: 6px; }}

    #legendbox, #supportbox, #layerbox {{ background: {t.panel}; border: 1px solid {t.line}; border-radius: 8px; }}
    #legendbox QListWidget {{ background: transparent; border: 0; outline: 0; }}
    #legendbox QListWidget::item {{ padding: 2px 0; color: {t.text}; }}

    #layersign {{ background: {t.warning_soft}; border: 2px solid {t.warning}; border-radius: 8px; }}
    #layersign QLabel {{ color: {t.warning}; }}

    QStatusBar {{ background: {t.panel}; color: {t.muted}; border-top: 1px solid {t.line}; }}
    QStatusBar::item {{ border: 0; }}
    QStatusBar QLabel {{ color: {t.muted}; padding: 3px 10px; }}
    QToolTip {{ background: {t.raised}; color: {t.text}; border: 1px solid {t.line}; padding: 4px 6px; }}
    """
