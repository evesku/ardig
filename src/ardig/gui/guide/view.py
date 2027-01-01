"""Feltet som viser en side fra dokumentasjonen."""

from __future__ import annotations

from qgis.PyQt.QtGui import QTextCursor, QTextDocument, QTextTable
from qgis.PyQt.QtWidgets import QTextBrowser

from .pages import anchor


class PageView(QTextBrowser):
    def __init__(self):
        super().__init__()
        self.setObjectName("page")
        # Lenkene peker på filer i ``docs``, så vinduet må selv finne siden.
        self.setOpenLinks(False)
        self.document().setDocumentMargin(16)

    def show_text(self, text: str) -> None:
        self.document().setMarkdown(text, QTextDocument.MarkdownFeature.MarkdownDialectGitHub)
        # Uten luft i rutene gror tabellene sammen.
        for frame in self.document().rootFrame().childFrames():
            if isinstance(frame, QTextTable):
                shape = frame.format()
                shape.setCellPadding(5)
                shape.setCellSpacing(0)
                frame.setFormat(shape)
        self.verticalScrollBar().setValue(0)

    def go_to(self, name: str) -> None:
        """Rull til overskriften med dette navnet."""
        block = self.document().begin()
        while block.isValid():
            if block.blockFormat().headingLevel() and anchor(block.text()) == name:
                self._to_top(block)
                return
            block = block.next()

    def mark(self, query: str) -> None:
        """Merk alle stedene teksten står, og rull til det første."""
        found, cursor = [], QTextCursor(self.document())
        while query:
            cursor = self.document().find(query, cursor)
            if cursor.isNull():
                break
            hit = QTextBrowser.ExtraSelection()
            hit.cursor = cursor
            hit.format.setBackground(self.palette().highlight())
            hit.format.setForeground(self.palette().highlightedText())
            found.append(hit)
        self.setExtraSelections(found)
        if found:
            self._to_top(found[0].cursor.block())

    def _to_top(self, block) -> None:
        top = self.document().documentLayout().blockBoundingRect(block).top()
        self.verticalScrollBar().setValue(int(top) - 8)
