"""Dokumentasjonen henger sammen og følger koden. Leser bare filer, så QGIS trengs ikke."""

import ast
import re
from pathlib import Path

from ardig.extensions import core_registry

ROOT = Path(__file__).parent.parent
DOCS = ROOT / "docs"
SOURCE = ROOT / "src" / "ardig"
PAGES = [ROOT / "README.md", ROOT / "CLAUDE.md", *sorted(DOCS.rglob("*.md"))]
LINK = re.compile(r"\]\(([^)\s]+)\)")
# Slik tastene heter i brukerveiledningen.
NAMES = {"|": r"\|", "Del": "Delete", "Space": "Mellomrom", "Shift+Space": "Shift+Mellomrom",
         "Ctrl+Return": "Ctrl+Enter", "PgUp": "Page Up", "PgDown": "Page Down"}


def text(path: Path) -> str:
    return path.read_text("utf-8")


def anchors(path: Path) -> set[str]:
    """Navnene GitHub gir overskriftene."""
    plain = re.sub(r"```.*?```", "", text(path), flags=re.DOTALL)
    return {re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")
            for title in re.findall(r"^#+ (.+)$", plain, re.MULTILINE)}


def test_links():
    broken = []
    for page in PAGES:
        for link in LINK.findall(text(page)):
            if "://" in link:
                continue
            file, _, anchor = link.partition("#")
            target = (page.parent / file).resolve() if file else page
            if not target.exists() or (anchor and anchor not in anchors(target)):
                broken.append(f"{page.relative_to(ROOT)}: {link}")
    assert not broken


def test_every_page_is_listed():
    index = DOCS / "README.md"
    listed = {(DOCS / link.partition("#")[0]).resolve() for link in LINK.findall(text(index))}
    assert not [page for page in DOCS.rglob("*.md") if page != index and page.resolve() not in listed]


def shortcuts():
    """Navnet og tastene til funksjonene med fast navn og tast i koden."""
    for path in sorted((SOURCE / "gui").rglob("*.py")):
        for node in ast.walk(ast.parse(text(path))):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            keys = [word.value.value for word in node.keywords
                    if word.arg in ("default", "alternative") and isinstance(word.value, ast.Constant)
                    and isinstance(word.value.value, str) and word.value.value]
            name = node.args[0]
            if keys and isinstance(name, ast.Constant) and isinstance(name.value, str) and not name.value.startswith("-"):
                yield name.value, keys


def test_shortcuts_are_documented():
    page = text(DOCS / "brukerveiledning" / "hurtigtaster.md")
    rows = dict(re.findall(r"^\| (.+?) \| (.+?) \|$", page, re.MULTILINE))
    found = list(shortcuts())
    assert len(found) > 50
    missing = [f"{name}: {key}" for name, keys in found for key in keys
               if NAMES.get(key, key) not in rows.get(name, "").split(" eller ")]
    assert not missing


def test_commands_are_documented():
    page = text(DOCS / "referanse" / "kommandolinjen.md")
    commands = ["kontroll", "topologi", "pluginer", *core_registry().tools]
    assert not [name for name in commands if f"| `{name}` |" not in page]


def test_architecture_names_every_part():
    page = text(DOCS / "utvikling" / "arkitektur.md")
    core = [path.name for path in SOURCE.glob("*.py") if path.name != "__init__.py"]
    modules = [f"gui/{path.parent.name}" for path in (SOURCE / "gui").glob("*/module.py")]
    assert not [name for name in core + modules if name not in page]
