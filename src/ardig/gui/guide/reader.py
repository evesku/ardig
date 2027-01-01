"""Vinduet «Dokumentasjon»: innholdsliste, søk og teksten."""

from __future__ import annotations

from pathlib import Path

from qgis.PyQt.QtCore import Qt, QUrl
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .pages import Chapter
from .view import PageView

MISSING = "# Fant ikke dokumentasjonen\n\nDen ligger i mappen `docs`, som skal følge med ARDig."


class Reader(QDialog):
    def __init__(self, chapters: list[Chapter], parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Dokumentasjon")
        self.setObjectName("guide")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.chapters = {chapter.path: chapter for chapter in chapters}
        self.current: Path | None = None
        """Siden som vises."""

        self.find = QLineEdit()
        self.find.setObjectName("find")
        self.find.setPlaceholderText("Søk i dokumentasjonen")
        self.find.setAccessibleName("Søk i dokumentasjonen")
        self.find.setClearButtonEnabled(True)
        self.find.textChanged.connect(self._search)
        self.contents = QListWidget()
        self.contents.setObjectName("contents")
        self.rows: dict[Path, QListWidgetItem] = {}
        group = ""
        for chapter in chapters:
            if chapter.group != group:
                group = chapter.group
                heading = QListWidgetItem(group)
                heading.setFlags(Qt.ItemFlag.NoItemFlags)
                self.contents.addItem(heading)
            row = self.rows[chapter.path] = QListWidgetItem(chapter.title)
            row.setData(Qt.ItemDataRole.UserRole, str(chapter.path))
            self.contents.addItem(row)
        self.contents.currentItemChanged.connect(self._chosen)
        self.page = PageView()
        self.page.anchorClicked.connect(self._follow)

        side = QVBoxLayout()
        side.addWidget(self.find)
        side.addWidget(self.contents, 1)
        layout = QHBoxLayout(self)
        left = QWidget()
        left.setLayout(side)
        left.setFixedWidth(250)
        side.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(left)
        layout.addWidget(self.page, 1)
        self.resize(960, 680)
        if chapters:
            self.open_page(chapters[0].path)
        else:
            self.page.show_text(MISSING)

    def open_page(self, path: Path, name: str = "") -> None:
        """Vis siden, ved overskriften ``name`` når den er oppgitt."""
        chapter = self.chapters.get(path)
        if path != self.current:
            # Sider utenfor oversikten, som de om utvikling, kan nås med en lenke.
            text = chapter.text if chapter else path.read_text("utf-8")
            self.current = path
            self.page.show_text(text)
        self.contents.blockSignals(True)
        self.contents.setCurrentItem(self.rows.get(path))
        self.contents.blockSignals(False)
        self.page.mark(self.find.text().strip())
        if name:
            self.page.go_to(name)
        elif not self.find.text().strip():
            self.page.verticalScrollBar().setValue(0)

    def _chosen(self, row: QListWidgetItem | None, _before=None) -> None:
        if row and (path := row.data(Qt.ItemDataRole.UserRole)):
            self.open_page(Path(path))

    def _search(self, query: str) -> None:
        """Vis bare sidene som har alle ordene, og gå til den første."""
        words = query.lower().split()
        hits = []
        for path, chapter in self.chapters.items():
            found = all(word in chapter.text.lower() for word in words)
            self.rows[path].setHidden(not found)
            if found:
                hits.append(path)
        if words and hits:
            # Siden som vises blir stående så lenge den har treff.
            self.open_page(self.current if self.current in hits else hits[0])
        else:
            self.page.mark(query.strip())

    def _follow(self, link: QUrl) -> None:
        if link.scheme() in ("http", "https"):
            QDesktopServices.openUrl(link)
            return
        target = (self.current.parent / link.path()).resolve() if link.path() else self.current
        if target.suffix == ".md" and target.is_file():
            self.open_page(target, link.fragment())
