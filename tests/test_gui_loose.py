"""Kartvinduet med data der flatene ikke er dannet."""

import pytest

pytest.importorskip("qgis.gui")

from conftest import FILE  # noqa: E402
from loose_data import FRAME, curve, document, point  # noqa: E402
from qgis.core import QgsApplication  # noqa: E402
from qgis.PyQt.QtCore import QEvent, Qt  # noqa: E402
from qgis.PyQt.QtGui import QFont, QFontInfo, QRawFont  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402
from test_gui import areas, choices, click, draw, message, move_mouse, move_point, pixel, right_click, shown  # noqa: E402

from ardig import fysak  # noqa: E402
from ardig.form import dissolve_surfaces  # noqa: E402
from ardig.gui.editing.quick_classes import MARKED, NUMBER  # noqa: E402
from ardig.gui.view import style  # noqa: E402
from ardig.gui.view.panels import mark_swatch  # noqa: E402
from ardig.sosi import Document  # noqa: E402

FIELD = "..ARTRESLAG 98\n..ARSKOGBON 98\n..ARGRUNNF 44\n"


@pytest.fixture
def loose(window, tmp_path):
    """To områder på 10 daa. Bare det vestre har et punkt."""
    path = tmp_path / "uten_flater.sos"
    middle = curve(2, (0, 10000), (10000, 10000), extra="..ARAVGRTYPE 3000\n")
    document(FRAME, middle, point(3, 5000, 5000, extra=FIELD)).write(path)
    assert window.open(path)
    window.canvas.refresh()
    return window


@pytest.fixture
def mixed(window, tmp_path):
    """Som ``loose``, men med en fritekst på grensen, og et punkt uten arealtype."""
    path = tmp_path / "blandet.sos"
    middle = curve(2, (0, 10000), (10000, 10000), extra="..ARAVGRTYPE 3000\n..STRENG \"sjekk grensen\"\n")
    other = ".PUNKT 4:\n..OBJTYPE Fastmerke\n..STRENG hei\n..NØ\n5000 15000\n"
    document(FRAME, middle, point(3, 5000, 5000, extra=FIELD), other).write(path)
    assert window.open(path)
    window.activateWindow()
    window.canvas.refresh()
    return window


def points(window) -> dict[int, tuple[int, int]]:
    return {g.serial: g.coordinates[0] for g in window.workspace.session.document.groups if g.name == "PUNKT"}


def visible(window) -> set[str]:
    actions = (window.editing.split, window.editing.merge, window.editing.redraw, window.editing.island, window.editing.boundary, window.editing.new_point)
    return {action.text().strip() for action in actions if action.isVisible()}


def test_file_without_surfaces_is_drawn_like_in_fysak(loose):
    assert message(loose).startswith("0 flater, 0 feil. 1 punkt uten flate")
    assert loose.workspace.layers.fysak and loose.canvas.canvasColor().name() == style.FYSAK_CANVAS
    assert [stroke.name for stroke in loose.workspace.layers.strokes] == ["Uten tegneregel", "Mot vann"]
    assert visible(loose) == {"Tegn om", "Ny grense", "Nytt punkt"}
    assert loose.editing.form.text() == "Dann flater"


def test_files_with_surfaces_look_as_before(window):
    assert not window.workspace.layers.fysak and window.workspace.layers.points.featureCount() == 0
    assert visible(window) == {"Del flate", "Slå sammen flater", "Tegn om", "Ny flate"}
    assert window.editing.form.text() == "Fjern flater" and not window.editing.delete.isEnabled()


def test_every_sign_is_in_the_font_that_comes_with_ardig(loose):
    # Uten skriften bytter Qt til en annen, og da kommer bokstaver i stedet for symboler.
    raw = QRawFont(str(style.SIGN_FONT), 20)
    signs = [sign for known in fysak._SIGNS.values() for sign in known.values()]
    assert raw.isValid() and all(raw.supportsCharacter(ord(s.text)) for s in signs if s.text and not s.plain)
    assert QFontInfo(QFont(fysak.FONT)).family() == fysak.FONT


def test_points_are_found_and_selected_from_a_search(loose):
    loose.workflow.search.field.setText("fulldyrka jord")
    loose.workflow.search.search()
    loose.workflow.select_hits.trigger()
    assert [loose.workspace.session.document.groups[i].serial for i in loose.workspace.chosen] == [3]


def test_selected_point_can_be_edited_with_lists_and_quick_classes(loose):
    click(loose, 6600050, 100050)
    assert "Punkt 3" in shown(loose) and choices(loose)[0] == "Fulldyrka jord"
    QTest.keyClick(loose.canvas, Qt.Key.Key_3, Qt.KeyboardModifier.AltModifier)
    assert loose.workspace.session.document.by_serial[3].values("ARTYPE") == ["23"]
    assert message(loose).startswith("Punkt 3 er endret")
    loose.editing.undo()
    assert loose.workspace.session.document.by_serial[3].values("ARTYPE") == ["21"]


def test_only_black_boundaries_are_left_with_one_key(loose):
    loose.view.plain.trigger()
    assert [layer.name() for layer in loose.canvas.layers()] == ["Grenser"]
    assert [stroke.name for stroke in loose.workspace.layers.strokes] == ["Grense"]
    click(loose, 6600050, 100050)
    assert "Punkt 3" in shown(loose)
    QTest.keyClick(loose.canvas, Qt.Key.Key_3, Qt.KeyboardModifier.AltModifier)
    assert loose.workspace.session.document.by_serial[3].values("ARTYPE") == ["23"]
    assert [layer.name() for layer in loose.canvas.layers()] == ["Grenser"]
    loose.view.plain.trigger()
    assert [stroke.name for stroke in loose.workspace.layers.strokes] == ["Uten tegneregel", "Mot vann"]
    assert loose.workspace.layers.points in loose.canvas.layers()


def test_points_are_dragged(loose):
    move_point(loose, (6600050, 100050), (6600050, 100055), (6600030, 100070))
    n, e = points(loose)[3]
    assert (n, e) == (pytest.approx(3000, abs=60), pytest.approx(7000, abs=60))
    loose.editing.undo()
    assert points(loose) == {3: (5000, 5000)}


def test_new_point_needs_a_class_and_can_be_deleted(loose):
    loose.editing.new_point.trigger()
    click(loose, 6600050, 100150)
    assert message(loose).startswith("Velg klassen til punktet først")
    QTest.keyClick(loose.canvas, Qt.Key.Key_2, Qt.KeyboardModifier.AltModifier)
    click(loose, 6600050, 100150)
    assert set(points(loose)) == {3, 4}
    assert loose.workspace.session.document.by_serial[4].values("ARTYPE") == ["22"]
    QTest.keyClick(loose.canvas, Qt.Key.Key_Escape)
    loose.workspace.select(loose.workspace.session.document.groups.index(loose.workspace.session.document.by_serial[4]))
    loose.editing.delete.trigger()
    assert set(points(loose)) == {3}
    loose.editing.delete.trigger()
    assert message(loose).startswith("Velg en grense eller et punkt først")


def sign_colors(window, n, e) -> set[str]:
    """Fargene i kartet rundt dette stedet, uten bakgrunnen."""
    image, middle = window.canvas.grab().toImage(), pixel(window, n, e)
    near = (image.pixelColor(middle.x() + x, middle.y() + y).name() for x in range(10, 80) for y in range(-12, 12))
    return {color for color in near if color in ("#ffff00", "#ff0080")}


def marked(window) -> list[int]:
    items = window.editing.quick.list
    return [items.item(row).data(NUMBER) for row in range(items.count()) if items.item(row).data(MARKED)]


def test_sign_of_the_chosen_class_follows_the_pointer(loose):
    editing, key = loose.editing, Qt.Key
    sign = editing.point_tool._sign
    move_mouse(loose, (6600050, 100150))
    editing.new_point.trigger()
    assert not sign.isVisible() and marked(loose) == []
    # Signaturen kommer med tasten, uten at musen må flyttes.
    QTest.keyClick(loose.canvas, key.Key_1, Qt.KeyboardModifier.AltModifier)
    assert sign_colors(loose, 6600050, 100150) == {"#ffff00"} and [s.text for s in editing.point_tool.signs] == ["=", "j"]
    assert marked(loose) == [1] and editing.class_label.text().startswith("Nye punkt blir: 21, 98, 98, 44 (Fulldyrka jord")
    # Samme tast en gang til beholder klassen, for et punkt må ha en.
    QTest.keyClick(loose.canvas, key.Key_1, Qt.KeyboardModifier.AltModifier)
    assert marked(loose) == [1] and sign.isVisible()
    QTest.keyClick(loose.canvas, key.Key_9, Qt.KeyboardModifier.AltModifier)
    assert sign_colors(loose, 6600050, 100150) == {"#ff0080"} and marked(loose) == [9]
    move_mouse(loose, (6600030, 100130))
    place = sign.place
    assert (place.x(), place.y()) == (pytest.approx(100130, abs=1), pytest.approx(6600030, abs=1))
    # Punktet får signaturen som ble vist.
    shown_signs = editing.point_tool.signs
    click(loose, 6600030, 100130)
    assert fysak.point_signs(loose.workspace.session.document.by_serial[4]) == shown_signs and sign.isVisible()
    QgsApplication.sendEvent(loose.canvas, QEvent(QEvent.Type.Leave))
    assert not sign.isVisible()
    move_mouse(loose, (6600040, 100140))
    assert sign.isVisible()
    QTest.keyClick(loose.canvas, key.Key_Escape)
    assert not sign.isVisible() and marked(loose) == [] and editing.class_label.text() == ""
    # Neste gang begynner verktøyet med den samme klassen.
    editing.new_point.trigger()
    assert sign.isVisible() and marked(loose) == [9]


def test_uncertain_classification_is_seen_in_the_sign(loose):
    move_mouse(loose, (6600050, 100150))
    loose.editing.new_point.trigger()
    QTest.keyClick(loose.canvas, Qt.Key.Key_1, Qt.KeyboardModifier.AltModifier)
    tool = loose.editing.point_tool
    loose.workspace.session.registration = {"KLASSIFISERINGSMETODE": "uAnnen"}
    assert {sign.color for sign in tool.signs} == {fysak.ORANGE}


def test_new_boundary_is_drawn_and_deleted(loose):
    loose.editing.boundary.trigger()
    draw(loose, (6600050, 100000), (6600050, 100100))
    right_click(loose)
    new = [g for g in loose.workspace.session.document.groups if g.name == "KURVE" and g.values("OPPHAV") == ["nibio"]]
    assert len(new) == 1 and loose.editing.boundary.isChecked()
    QTest.keyClick(loose.canvas, Qt.Key.Key_Escape)
    assert not loose.editing.boundary.isChecked()
    click(loose, 6600050, 100080)
    assert loose.workspace.curve == new[0].serial
    loose.editing.delete.trigger()
    assert new[0].serial not in loose.workspace.session.document.by_serial and loose.workspace.curve is None


@pytest.mark.parametrize("button", ["venstre", "høyre", "forslag"])
def test_new_boundary_snaps_to_its_own_start(loose, button):
    loose.editing.boundary.trigger()
    corners = [(6600030, 100030), (6600030, 100070), (6600070, 100070), (6600070, 100030)]
    draw(loose, *corners)
    near = (6600030.3, 100030.3)
    move_mouse(loose, near)
    tool = loose.canvas.mapTool()
    assert tool.snap(tool.toMapCoordinates(pixel(loose, *near))) == (tool._points[0], True)
    if button == "venstre":
        draw(loose, near)
    elif button == "høyre":
        right_click(loose, *near)
    else:  # Et forslag som kommer nær startpunktet, slutter på det, og lukker ringen.
        found, on_boundary = tool.stops_at(tool.toMapCoordinates(pixel(loose, *near)), 1.5)
        assert on_boundary and found == tool._points[0]
        assert tool.gap(tool.toMapCoordinates(pixel(loose, *near)), 1.5) < 1
        tool._accept([found])
    (new,) = [g for g in loose.workspace.session.document.groups if g.name == "KURVE" and g.values("OPPHAV") == ["nibio"]]
    assert len(new.coordinates) == 5 and new.coordinates[0] == new.coordinates[-1]
    assert not tool.drawing


def test_forming_reports_places_and_can_be_undone(loose):
    before = loose.workspace.session.document
    loose.editing.form.trigger()
    assert areas(loose) == {3: pytest.approx(10000)}
    assert message(loose) == (
        "1 flate er dannet. 1 grense er delt der de møter andre. 1 sted må rettes, se «Topologi»"
    )
    assert not loose.workspace.layers.fysak and loose.workspace.layers.points.featureCount() == 0
    assert loose.topology.panel.isVisible()
    loose.topology.next_fault.trigger()
    assert message(loose) == "Området på 10,00 daa mangler punkt"
    assert loose.canvas.extent().center().x() > 100100
    # Resten kan rettes og dannes uten å begynne på nytt.
    assert loose.editing.new_point.isEnabled()
    loose.editing.new_point.trigger()
    QTest.keyClick(loose.canvas, Qt.Key.Key_1, Qt.KeyboardModifier.AltModifier)
    click(loose, 6600050, 100150)
    loose.editing.form.trigger()
    assert list(areas(loose).values()) == pytest.approx([10000, 10000])
    assert not loose.editing._incomplete and loose.editing.form.text() == "Fjern flater"
    while loose.workspace.session.can_undo:
        loose.editing.undo()
    assert loose.workspace.session.document is before and areas(loose) == {} and loose.workspace.layers.fysak


def test_surfaces_are_dissolved_and_formed(window):
    before = areas(window)
    window.editing.form.trigger()
    assert message(window) == "3 flater er gjort om til punkt" and areas(window) == {}
    assert window.workspace.layers.fysak and window.workspace.layers.points.featureCount() == 3
    # Grensene kan flyttes og tegnes om uten flater.
    move_point(window, (6600060, 100099), (6600060, 100095), (6600060, 100080))
    assert "Ikke" not in message(window)
    window.editing.undo()
    window.editing.redraw.trigger()
    draw(window, (6600020, 100101), (6600030, 100110), (6600080, 100099))
    right_click(window)
    assert (3000, 11000) in {(round(n, -2), round(e, -2)) for g in window.workspace.session.document.groups for n, e in g.coordinates}
    window.editing.undo()
    window.editing.form.trigger()
    assert areas(window) == before


def test_worklist_and_scan_work_without_surfaces(loose):
    loose.workflow.worklist_panel.suggestion.click()
    document = loose.workspace.session.document
    assert document.groups[loose.workspace.selected].serial == 3
    loose.workflow.scan_action.trigger()
    assert loose.workflow.scan.cells and loose.workflow.scan.share == 0
    loose.workflow.scan_action.trigger()


def test_dissolved_file_is_saved_and_opened(window, tmp_path):
    window.editing.form.trigger()
    path = tmp_path / "ny.sos"
    window.workspace.session.save_as(path)
    assert path.read_text("utf-8") == dissolve_surfaces(Document.read(FILE))[0].text
    assert window.open(path) and window.workspace.layers.points.featureCount() == 3
    move_mouse(window, (6600050, 100050))
    assert "Punkt 5" in shown(window)


def test_controls_are_drawn_until_they_no_longer_apply(window, tmp_path):
    path = tmp_path / "kontroll.sos"
    changed = point(3, 5000, 5000, extra=FIELD + "..ARTYPE_VAR 22\n..ARTYPE_NY 21\n..ARTYPE_GML 30\n..KARTID 012\n")
    document(FRAME, changed).write(path)
    assert window.open(path)
    controls = window.workspace.layers.controls
    assert [m.name for m in controls.used] == ["Endret til fulldyrka"] and controls.fills.featureCount() == 0
    window.editing.form.trigger()
    names = {m.name for m in controls.used}
    assert names == {"Endret til fulldyrka", "Nytt jordbruksareal", "Ny arealtype, nederst", "Gammel arealtype, øverst"}
    assert controls.fills.featureCount() == 1 and controls.marks in window.canvas.layers()
    window.view.remarks.trigger()
    assert controls.marks not in window.canvas.layers() and controls.fills not in window.canvas.layers()
    window.view.remarks.trigger()
    click(window, 6600050, 100050)
    QTest.keyClick(window.canvas, Qt.Key.Key_2, Qt.KeyboardModifier.AltModifier)  # samme type som før
    assert "Endret til fulldyrka" not in {m.name for m in controls.used}
    window.editing.undo()
    window.editing.undo()
    assert [m.name for m in controls.used] == ["Endret til fulldyrka"] and controls.fills.featureCount() == 0


def test_every_control_has_a_symbol_and_a_swatch(window):
    marks = [mark for mark in vars(fysak).values() if isinstance(mark, fysak.Mark)]
    marks += [*fysak._CHANGED_FIELD.values(), *fysak._NODES.values(), fysak.Mark("Tegn", fysak.BLACK, fysak.SIGN, 5, "=")]
    for mark in marks:
        assert style.control_symbol(mark).symbolLayerCount() and not mark_swatch(mark, 1).isNull()


def features(part) -> list[tuple]:
    found = [(f["serie"], f["streng"], f.geometry().asPoint()) for f in part.layer.getFeatures()]
    return [(serial, text, round(place.y()), round(place.x())) for serial, text, place in found]


def test_texts_on_boundaries_are_in_the_map(mixed):
    layers = mixed.workspace.layers
    assert features(layers.curve_texts) == [(2, "<div>sjekk grensen</div>", 6600050, 100100)]
    assert layers.curve_texts.layer in mixed.canvas.layers()
    mixed.view.texts.trigger()
    assert layers.curve_texts.layer not in mixed.canvas.layers() and not layers.others.layer.labelsEnabled()
    mixed.view.texts.trigger()
    assert layers.curve_texts.layer in mixed.canvas.layers() and layers.others.layer.labelsEnabled()
    click(mixed, 6600020, 100100)
    mixed.editing.surface.text.setFocus()
    mixed.editing.surface.text.selectAll()
    QTest.keyClicks(mixed.editing.surface.text, "ny")
    QTest.keyClick(mixed.editing.surface.text, Qt.Key.Key_Return)
    assert features(layers.curve_texts) == [(2, "<div>ny</div>", 6600050, 100100)]
    mixed.editing.delete.trigger()
    assert features(layers.curve_texts) == []


def test_points_without_an_area_type_are_in_the_map(mixed):
    layers, surface = mixed.workspace.layers, mixed.editing.surface
    assert features(layers.others) == [(4, "<div>hei</div>", 6600050, 100150)] and layers.points.featureCount() == 1
    assert layers.others.layer in mixed.canvas.layers()
    move_mouse(mixed, (6600050, 100150))
    assert {"Fastmerke", "Punkt 4", "hei"} <= set(shown(mixed))
    click(mixed, 6600050, 100150)
    assert [mixed.workspace.session.document.groups[i].serial for i in mixed.workspace.chosen] == [4]
    assert "kan ikke endres" not in message(mixed) and len(mixed.workspace._marks) == 1
    assert surface.text.text() == "hei" and surface.others.fields["OBJTYPE"].text() == "Fastmerke"
    new = surface.others.new
    new.name.setText("HØYDE")
    new.value.setText("12.5")
    new.commit()
    assert mixed.workspace.session.document.by_serial[4].values("HØYDE") == ["12.5"]
    assert len(mixed.workspace.chosen) == 1 and "HØYDE" in surface.others.fields

    mixed.workspace.select(None)
    mixed.workflow.search.field.setText("høyde = 12.5")
    mixed.workflow.search.search()
    mixed.workflow.select_hits.trigger()
    assert [mixed.workspace.session.document.groups[i].serial for i in mixed.workspace.chosen] == [4]
    assert message(mixed).startswith("1 punkt er valgt")
    assert mixed.editing.delete.isEnabled()
    mixed.editing.delete.trigger()
    assert features(layers.others) == [] and 4 not in mixed.workspace.session.document.by_serial


def test_a_point_that_gets_an_area_type_gets_a_sign(mixed):
    layers = mixed.workspace.layers
    click(mixed, 6600050, 100150)
    mixed.editing.surface.others.new.added.emit("ARTYPE", "21")
    assert features(layers.others) == [] and layers.points.featureCount() == 2
    mixed.editing.undo()
    assert len(features(layers.others)) == 1 and layers.points.featureCount() == 1


def test_text_is_copied_from_a_point_without_an_area_type(mixed):
    click(mixed, 6600020, 100100)
    mixed.editing.copy.trigger()
    click(mixed, 6600050, 100150)
    assert mixed.workspace.session.document.by_serial[2].values("STRENG") == ["hei"]
    assert features(mixed.workspace.layers.curve_texts) == [(2, "<div>hei</div>", 6600050, 100100)]


def test_one_surface_at_a_time(loose):
    editing = loose.editing
    assert editing.form_one.isVisible() and not editing.dissolve_one.isVisible()
    editing.form_one.trigger()
    click(loose, 6600050, 100150)  # det østre området har ikke noe punkt
    assert "mangler punkt" in message(loose) and not loose.workspace.session.can_undo
    click(loose, 6600050, 100050)
    assert message(loose).startswith("Flate 3 er dannet, på 10")
    assert [g.serial for g in loose.workspace.session.document.groups if g.name == "FLATE"] == [3]
    assert loose.workspace.layers.surfaces.featureCount() == 1 and loose.workspace.selected is not None
    assert editing.dissolve_one.isVisible() and not editing.form_one.isChecked()  # det var det siste punktet

    editing.dissolve_one.trigger()
    assert loose.workspace.layers.surfaces.featureCount() == 0 and 3 in points(loose)


def test_selected_surfaces_become_points_and_surfaces_again(window, tmp_path):
    path = tmp_path / "tre.sos"
    lines = [curve(n, (0, e), (10000, e), extra="..ARAVGRTYPE 3000\n") for n, e in ((2, 7000), (3, 14000))]
    inside = [point(n, 5000, e, extra=FIELD) for n, e in ((4, 3000), (5, 10000), (6, 17000))]
    document(FRAME, *lines, *inside).write(path)
    assert window.open(path)
    window.canvas.refresh()
    editing, places = window.editing, (100030, 100100, 100170)
    editing.form.trigger()
    assert window.workspace.layers.surfaces.featureCount() == 3

    for number, e in enumerate(places):
        click(window, 6600050, e, Qt.KeyboardModifier.ControlModifier if number else Qt.KeyboardModifier.NoModifier)
    editing.dissolve_one.trigger()
    assert window.workspace.layers.surfaces.featureCount() == 0 and len(window.workspace.chosen) == 3

    editing.form_one.trigger()
    assert window.workspace.layers.surfaces.featureCount() == 3 and len(window.workspace.chosen) == 3
    assert not editing.form_one.isChecked() and message(window).startswith("3 flater er dannet")
    editing.undo()  # alle tre i ett steg
    assert window.workspace.layers.surfaces.featureCount() == 0


def test_surface_forming_is_in_the_topology_module(loose):
    listed = {function.action for function in loose.topology.functions}
    assert {loose.editing.form, loose.editing.form_one, loose.editing.dissolve_one, loose.topology.check} <= listed
    assert loose.control.functions and not listed & {function.action for function in loose.editing.functions}


@pytest.mark.parametrize("unformed", [False, True])
def test_information_is_written_with_the_free_text(window, tmp_path, unformed):
    path = tmp_path / "begge.sos"
    both = '..STRENG "EVE <se> her"\n..INFORMASJON "i felt"\n..INFORMASJON "og bekk"\n'
    middle = curve(2, (0, 10000), (10000, 10000), extra="..ARAVGRTYPE 3000\n" + both)
    other = ".PUNKT 4:\n..OBJTYPE Fastmerke\n..INFORMASJON hei\n..NØ\n5000 15000\n"
    document(FRAME, middle, point(3, 5000, 5000, extra=FIELD + both), other).write(path)
    assert window.open(path)
    if unformed:
        window.view.unformed.trigger()
    layers = window.workspace.layers
    blue = '<div style="color:#4d80ff">{}</div>'.format
    written = "<div>EVE &lt;se&gt; her</div>" + blue("i felt") + blue("og bekk")
    assert [f["streng"] for f in layers.points.getFeatures()] == [written]
    assert [f["streng"] for f in layers.curve_texts.layer.getFeatures()] == [written]
    assert [f["streng"] for f in layers.others.layer.getFeatures()] == [blue("hei")]
    window.view.texts.trigger()
    rules = layers.points.labeling().rootRule().children()
    assert [rule.settings().fieldName for rule in rules] == ["dato"]


def test_long_information_is_kept_in_the_map(window, tmp_path):
    path = tmp_path / "lang.sos"
    words = " ".join(["kontroll"] * 25)
    middle = curve(2, (0, 10000), (10000, 10000), extra=f'..ARAVGRTYPE 3000\n..INFORMASJON "{words}"\n')
    document(FRAME, middle, point(3, 5000, 5000, extra=FIELD)).write(path)
    assert window.open(path)
    ((_, text, *_),) = features(window.workspace.layers.curve_texts)
    assert text.count("kontroll") == 25


def test_new_boundary_that_crosses_itself_can_be_finished(loose):
    loose.editing.boundary.trigger()
    draw(loose, (6600030, 100030), (6600070, 100070), (6600070, 100030), (6600030, 100070))
    assert loose.canvas.mapTool().valid, message(loose)
    right_click(loose)
    new = [g for g in loose.workspace.session.document.groups if g.name == "KURVE" and g.values("OPPHAV") == ["nibio"]]
    assert len(new) == 3 and not loose.canvas.mapTool().drawing
    ends = [(g.coordinates[0], g.coordinates[-1]) for g in new]
    assert ends[0][1] == ends[1][0] == ends[1][1] == ends[2][0]


def test_redraw_extends_a_loose_end_to_the_right_click(window, tmp_path):
    path = tmp_path / "los_ende.sos"
    document(curve(1, (1000, 1000), (1000, 3000))).write(path)
    assert window.open(path)
    window.canvas.refresh()
    window.editing.redraw.trigger()
    draw(window, (6600010, 100030), (6600012, 100040))
    assert "forlenger grensen" in message(window)
    right_click(window, 6600011, 100050)
    (line,) = (g for g in window.workspace.session.document.groups if g.name == "KURVE")
    assert len(line.coordinates) == 4 and abs(line.coordinates[-1][1] - 5000) < 100
