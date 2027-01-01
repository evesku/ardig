"""Grensene mellom modulene i ARDig. Leser bare importene, så QGIS trengs ikke."""

import ast
from pathlib import Path

ROOT = Path(__file__).parent.parent / "src" / "ardig"

MODULES = {
    # Virker uten QGIS, og kjenner ingen moduler.
    "kjerne": """__init__ builtin cli copying details edges evaluation extensions faults form habits island learned loose merge newparts node patterns properties
        redraw repair rules session shadows sosi split suggestion_log topology""",
    # Det flere moduler i vinduet deler.
    "felles": "gui.__init__ gui.common gui.edge_picture gui.header gui.journal gui.keys gui.native gui.theme gui.vertices",
    # Filen som er åpen og det som er valgt, og formen modulene har.
    "arbeidsflate": "gui.module gui.workspace",
    # Kartlagene som tegner filen, og farger og prøver flere moduler viser.
    "kartbilde": "fysak gui.view.control_layers gui.view.layers gui.view.node_layer gui.view.panels gui.view.signatures gui.view.style",
    "filer": """gui.files.__init__ gui.files.backup gui.files.progress gui.files.file_label gui.files.module""",
    "redigering": """gui.editing.__init__ gui.editing.copy_tool gui.editing.island_tool gui.editing.line_tool gui.editing.loose_tools
        gui.editing.merge_tool gui.editing.module gui.editing.move_tool gui.editing.learner gui.editing.pattern_model gui.editing.properties_panel
        gui.editing.quick_classes gui.editing.redraw_tool gui.editing.remove_point_tool gui.editing.registration_panel gui.editing.split_boundary_tool
        gui.editing.split_tool
        gui.editing.suggestion
        gui.editing.surface_panel""",
    "topologi": """gui.topology.__init__ gui.topology.join_tool gui.topology.module
        gui.topology.topology_panel""",
    "kontroll": """gui.control.__init__ gui.control.module gui.control.remarks_panel""",
    "arbeidsflyt": """query scan worklist gui.workflow.__init__ gui.workflow.approved_layers gui.workflow.bulk_panel gui.workflow.module
        gui.workflow.scan_panel gui.workflow.search_panel gui.workflow.worklist_panel""",
    "visning": """gui.view.__init__ gui.view.module""",
    "visualisering": """gui.visualisation.__init__ gui.visualisation.arrange gui.visualisation.background
        gui.visualisation.background_module
        gui.visualisation.compare_panel gui.visualisation.heights gui.visualisation.layer_mode gui.visualisation.module
        gui.visualisation.nib
        gui.visualisation.photo_dates gui.visualisation.projects
        gui.visualisation.relief_panel gui.visualisation.scene gui.visualisation.street_view
        gui.visualisation.support""",
    "hjelp": "gui.guide.__init__ gui.guide.finder gui.guide.help_window gui.guide.module gui.guide.pages gui.guide.reader gui.guide.view",
    "innstillinger": """gui.settings.__init__ gui.settings.docks gui.settings.extension_tools
        gui.settings.module gui.settings.module_bar gui.settings.module_tools gui.settings.pick_tool
        gui.settings.shortcuts gui.settings.tool_form""",
    # Setter modulene sammen, og kan bruke alt.
    "vindu": "gui.__main__ gui.errors gui.redrawing gui.replay gui.trail gui.window",
}
OWNER = {file: module for module, files in MODULES.items() for file in files.split()}
SHARED = {
    "kjerne": set(),
    "felles": {"kjerne"},
    "kartbilde": {"kjerne", "felles"},
    "arbeidsflate": {"kjerne", "felles", "kartbilde"},
}
"""Det disse kan bruke. De andre modulene kan bruke alle fire, men ikke hverandre."""


def files() -> dict[str, Path]:
    return {".".join(path.relative_to(ROOT).with_suffix("").parts): path for path in ROOT.rglob("*.py")}


def imports(name: str, path: Path, known) -> set[str]:
    """Filene i ARDig som denne filen importerer, også inni funksjoner."""
    found = set()
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.Import):
            targets = [alias.name.split(".") for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = ["ardig", *name.split(".")][: -node.level] if node.level else []
            base += node.module.split(".") if node.module else []
            targets = [[*base, alias.name] for alias in node.names]
        else:
            continue
        for package, *rest in targets:
            if package != "ardig":
                continue
            # Det siste leddet kan være en fil, en pakke eller et navn i filen.
            for parts in (rest, [*rest, "__init__"], rest[:-1], [*rest[:-1], "__init__"]):
                if ".".join(parts) in known:
                    found.add(".".join(parts))
                    break
    return found - {name}


def test_every_file_belongs_to_a_module():
    assert files().keys() == OWNER.keys()


def test_modules_only_use_what_they_may():
    known = files()
    crossing = set()
    for name, path in known.items():
        module = OWNER[name]
        if module == "vindu":
            continue
        allowed = SHARED.get(module, SHARED.keys()) | {module}
        crossing |= {(name, used) for used in imports(name, path, known) if OWNER[used] not in allowed}
    assert not crossing


def test_the_core_does_not_need_qgis():
    for name, path in files().items():
        if name.startswith("gui"):
            continue
        lines = path.read_text("utf-8").splitlines()
        assert not [line for line in lines if line.split()[:1] in (["import"], ["from"]) and "qgis" in line], name
