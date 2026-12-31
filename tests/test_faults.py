"""Finne og rette feil i topologien."""

from pathlib import Path

import pytest
from loose_data import FRAME, curve, document, point

from ardig import faults as f
from ardig.cli import main
from ardig.evaluation import run_tool
from ardig.extensions import load_registry
from ardig.faults import find_faults
from ardig.form import dissolve_surfaces, form_surfaces
from ardig.repair import Step, apply_steps, parse_step, workable
from ardig.sosi import Document, SosiError
from ardig.topology import check

FILE = Path(__file__).parent / "data" / "to_flater.sos"
HALVES = point(10, 5000, 5000), point(11, 5000, 15000)


def kinds(doc, tolerance=1) -> list:
    return [fault.kind for fault in find_faults(doc, tolerance)]


def fixed(doc, number=0, kind=None, tolerance=1) -> Document:
    """Rett den første feilen av slaget med rettingen med dette nummeret, og les resultatet på nytt."""
    fault = next(fault for fault in find_faults(doc, tolerance) if kind in (None, fault.kind))
    registry, _ = load_registry()
    result = run_tool(registry, "rett-topologi", doc, {"retting": list(fault.fixes[number].steps)})
    return Document(result.document.text)


def coordinates(doc) -> list:
    return [group.coordinates for group in doc.groups if group.name == "KURVE"]


def test_correct_data_has_no_faults():
    original = Document.read(FILE)
    assert find_faults(original) == [] and find_faults(dissolve_surfaces(original)[0]) == []


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_gap_is_closed_with_a_node_on_the_other_boundary(eol):
    # Den midterste grensen mangler 40 cm på å nå rammen.
    doc = Document(document(FRAME, curve(2, (0, 10000), (9960, 10000)), *HALVES).text.replace("\n", eol))
    assert kinds(doc) == [f.GAP, f.MISSING_NODE, f.MANY_POINTS]
    gap = find_faults(doc)[0]
    assert gap.message == "Grense 2 mangler 0,40 m på å møte en annen" and gap.safe
    after = fixed(doc, kind=f.GAP)
    assert after.by_serial[2].coordinates == ((0, 10000), (10000, 10000))
    assert kinds(after) == [f.MISSING_NODE]
    after = fixed(after)
    assert kinds(after) == [] and after.text.count("\r\n") == (after.text.count("\n") if eol == "\r\n" else 0)
    assert form_surfaces(after).formed == (10, 11)


def test_tolerance_decides_what_a_gap_is():
    doc = document(FRAME, curve(2, (0, 10000), (9960, 10000)))
    assert f.GAP in kinds(doc, 0.4) and f.GAP not in kinds(doc, 0.39)
    assert f.LOOSE in kinds(doc, 0.39) and f.LOOSE in kinds(doc, 0)


def test_two_loose_ends_are_one_gap():
    doc = document(FRAME, curve(2, (0, 10000), (5000, 10000)), curve(3, (5030, 10040), (10000, 10000)))
    assert kinds(doc).count(f.GAP) == 1
    after = fixed(doc, kind=f.GAP)
    assert after.by_serial[2].coordinates[-1] == after.by_serial[3].coordinates[0]
    assert f.GAP not in kinds(after) and f.LOOSE not in kinds(after)


def test_ring_that_is_almost_closed_is_closed():
    doc = document(curve(1, (0, 0), (10000, 0), (10000, 20000), (0, 20000), (0, 30)), point(2, 500, 500))
    assert kinds(doc) == [f.GAP, f.LOST_POINT]
    after = fixed(doc)
    assert kinds(after) == [] and form_surfaces(after).formed == (2,)


def test_ends_are_not_joined_across_another_boundary():
    # Punktet på den andre siden av grense 3 er innenfor toleransen, men grense 3 ligger imellom.
    doc = document(
        curve(1, (0, 0), (0, 5000)),
        curve(2, (0, 5080), (0, 9000)),
        curve(3, (-3000, 5040), (3000, 5040)),
    )
    steps = [step for fault in find_faults(doc) if fault.kind is f.GAP for step in fault.fixes[0].steps]
    assert Step("ende", (1, 1, 0, 5040)) in steps and Step("ende", (2, 0, 0, 5040)) in steps


def test_overshoot_is_cut_and_the_object_keeps_its_identity():
    line = curve(2, (-50, 10000), (5000, 10000), (10050, 10000), extra="..IDENT\n...LOKALID a-1\n")
    doc = document(FRAME, line, *HALVES)
    assert kinds(doc) == [f.OVERSHOOT] * 2
    registry, _ = load_registry()
    steps = [{"retting": list(fault.safe.steps)} for fault in find_faults(doc)]
    after = Document(run_tool(registry, "rett-topologi", doc, steps[0], more=steps[1:]).document.text)
    assert kinds(after) == [] and form_surfaces(after).formed == (10, 11)
    assert after.by_serial[2].coordinates == ((0, 10000), (5000, 10000), (10000, 10000))
    assert after.text.count("LOKALID a-1") == 1


def test_loose_end_can_be_deleted_back_to_the_node():
    doc = document(FRAME, curve(2, (0, 10000), (10000, 10000), (5000, 15000)))
    loose = next(fault for fault in find_faults(doc) if fault.kind is f.LOOSE)
    assert loose.message == "Grense 2 har en løs ende" and not loose.safe
    after = fixed(doc, kind=f.LOOSE)
    assert after.by_serial[2].coordinates == ((0, 10000), (10000, 10000)) and f.LOOSE not in kinds(after)


def test_boundary_alone_is_reported_once():
    doc = document(FRAME, curve(2, (3000, 3000), (6000, 6000)), point(3, 100, 100))
    assert [fault.message for fault in find_faults(doc)] == ["Grense 2 møter ingen andre grenser"]
    assert 2 not in fixed(doc).by_serial


def test_equal_double_boundaries_are_safe_to_fix_and_different_ones_are_a_choice():
    line = (0, 10000), (5000, 10100), (10000, 10000)
    doc = document(FRAME, curve(2, *line), curve(3, *reversed(line)), *HALVES)
    double = next(fault for fault in find_faults(doc) if fault.kind is f.OVERLAP)
    assert double.safe and len(double.fixes) == 1
    assert set(fixed(doc, kind=f.OVERLAP).by_serial) & {2, 3} == {2}

    doc = document(FRAME, curve(2, *line, extra="..KVALITET 1\n"), curve(3, *reversed(line), extra="..KVALITET 2\n"))
    double = next(fault for fault in find_faults(doc) if fault.kind is f.OVERLAP)
    assert not double.safe
    assert [fix.label for fix in double.fixes] == ["Behold 2 (KVALITET 1)", "Behold 3 (KVALITET 2)"]
    assert set(fixed(doc, 1, f.OVERLAP).by_serial) & {2, 3} == {3}


def test_partly_double_boundary_is_removed_only_where_it_is_double():
    doc = document(FRAME, curve(2, (0, 5000), (0, 10000), (10000, 10000)), *HALVES)
    after = fixed(doc, kind=f.OVERLAP)
    assert f.OVERLAP not in kinds(after)
    while faults := find_faults(after):
        after = fixed(after, kind=faults[0].kind)
    assert form_surfaces(after).formed == (10, 11)


def test_surfaces_follow_when_a_double_boundary_is_removed():
    """To flater som har hver sin utgave av den felles grensen."""
    doc = document(
        curve(1, (0, 10000), (0, 0), (10000, 0), (10000, 10000)),
        curve(2, (0, 10000), (10000, 10000)),
        curve(3, (10000, 10000), (0, 10000)),
        curve(4, (0, 10000), (0, 20000), (10000, 20000), (10000, 10000)),
        ".FLATE 5:\n..ARTYPE 21\n..REF :1 :-2\n..NØ\n5000 5000\n",
        ".FLATE 6:\n..ARTYPE 30\n..REF :4 :3\n..NØ\n5000 15000\n",
    )
    assert check(doc) == [] and kinds(doc) == [f.OVERLAP]
    after = fixed(doc)
    assert check(after) == [] and kinds(after) == [] and 3 not in after.by_serial
    assert after.by_serial[6].rings == ((4, -2),)


def test_repeated_points_are_removed_with_their_marks():
    repeated = ".KURVE 2:\n..NØ\n0 10000 ...KP 1\n..NØ\n0 10000\n5000 10000\n5000 10000\n..NØ\n10000 10000 ...KP 1\n"
    doc = document(FRAME, repeated)
    fault = next(fault for fault in find_faults(doc) if fault.kind is f.REPEATED)
    assert fault.message == "Grense 2 har 2 punkt for mye"
    after = fixed(doc, kind=f.REPEATED).by_serial[2]
    assert after.coordinates == ((0, 10000), (5000, 10000), (10000, 10000))
    assert [p.kp for p in after.points] == [1, None, 1]


def test_boundary_without_length_is_deleted():
    doc = document(FRAME, curve(2, (0, 0), (0, 0)), point(3, 100, 100))
    assert kinds(doc) == [f.EMPTY] and kinds(fixed(doc)) == []


def test_sliver_between_two_boundaries_is_removed_by_choosing_one():
    first = curve(2, (0, 10000), (10000, 10000))
    second = curve(3, (0, 10000), (5000, 10010), (10000, 10000))
    doc = document(FRAME, first, second, *HALVES)
    sliver = next(fault for fault in find_faults(doc) if fault.kind is f.SLIVER)
    assert sliver.message == "Smal rest på 5,00 m²" and not sliver.safe and len(sliver.fixes) == 2
    for number, gone in enumerate((3, 2)):
        after = fixed(doc, number, f.SLIVER)
        assert gone not in after.by_serial and f.SLIVER not in kinds(after)


def test_boundary_with_the_same_area_on_both_sides_is_found():
    # En bro fra rammen til en øy.
    island = curve(2, (4000, 4000), (4000, 6000), (6000, 6000), (6000, 4000), (4000, 4000))
    doc = document(FRAME, island, curve(3, (0, 0), (4000, 4000)), point(4, 100, 5000), point(5, 5000, 5000))
    assert kinds(doc) == [f.SAME_SIDE]
    assert form_surfaces(fixed(doc)).formed == (4, 5)


def test_points_are_compared_before_they_are_removed():
    doc = document(FRAME, point(2, 100, 100), point(3, 200, 200), point(4, -900, 100))
    assert kinds(doc) == [f.MANY_POINTS, f.LOST_POINT]
    assert find_faults(doc)[0].safe and 3 not in fixed(doc).by_serial
    assert 4 not in fixed(doc, kind=f.LOST_POINT).by_serial

    doc = document(FRAME, point(2, 100, 100), point(3, 200, 200, 30))
    many = find_faults(doc)[0]
    assert not many.safe and [fix.label for fix in many.fixes] == ["Behold 2 (ARTYPE 21)", "Behold 3 (ARTYPE 30)"]
    assert 2 not in fixed(doc, 1).by_serial


def test_area_without_a_point_has_nothing_to_choose():
    doc = document(FRAME, curve(2, (0, 10000), (10000, 10000)), point(3, 100, 100))
    missing = [fault for fault in find_faults(doc) if fault.kind is f.NO_POINT]
    assert [fault.message for fault in missing] == ["Området på 10,00 daa mangler punkt"] and not missing[0].fixes


@pytest.mark.parametrize("mark", ["..LTEMA 9101", "..OBJTYPE KantUtsnitt"])
def test_area_inside_the_edge_of_the_map_needs_no_point(mark):
    def outline(edge: str):
        return document(FRAME.replace("\n", f"\n{edge}\n", 1))

    assert kinds(outline("..OBJTYPE ArealressursGrense")) == [f.NO_POINT]
    assert kinds(outline(mark)) == []
    with_point = document(FRAME.replace("\n", f"\n{mark}\n", 1), point(2, 100, 100))
    assert kinds(with_point) == [] and form_surfaces(with_point).formed == (2,)


def test_area_partly_bounded_by_the_edge_of_the_map_still_needs_a_point():
    frame = FRAME.replace("\n", "\n..LTEMA 9101\n", 1)
    doc = document(frame, curve(2, (0, 10000), (10000, 10000)), point(3, 100, 100))
    assert kinds(doc).count(f.NO_POINT) == 1
    assert [place.message for place in form_surfaces(doc).places] == ["Området på 10,00 daa mangler punkt"]


def test_point_outside_its_surface_is_moved_inside():
    doc = document(FRAME, ".FLATE 2:\n..ARTYPE 21\n..REF :1\n..NØ\n-500 -500\n")
    assert kinds(doc) == [f.SURFACE] and find_faults(doc)[0].safe
    assert check(fixed(doc)) == [] and kinds(fixed(doc)) == []


def test_overlapping_surfaces_and_a_boundary_through_a_surface():
    twice = ".FLATE {}:\n..ARTYPE 21\n..REF :1\n..NØ\n{} 500\n"
    doc = document(FRAME, twice.format(2, 100), twice.format(3, 200))
    assert kinds(doc) == [f.SHARED]
    assert fixed(doc, 1).by_serial[3].name == "PUNKT"

    doc = document(FRAME, curve(4, (0, 0), (10000, 20000)), twice.format(2, 100))
    through = next(fault for fault in find_faults(doc) if fault.kind is f.SAME_SIDE)
    assert through.message == "Grense 4 går gjennom flate 2"


def test_removing_a_boundary_in_use_makes_the_surfaces_points():
    doc = form_surfaces(document(FRAME, curve(2, (0, 10000), (10000, 10000)), curve(3, (0, 10000), (5000, 10010), (10000, 10000)), *HALVES)).document
    sliver = next(fault for fault in find_faults(doc) if fault.kind is f.SLIVER)
    label = sliver.fixes[0].label
    assert "Flate" in label and label.endswith("blir til punkt") and not sliver.safe
    after = fixed(doc, kind=f.SLIVER)
    assert form_surfaces(after).places == ()


def test_fixes_that_would_break_a_surface_are_left_out():
    doc = document(FRAME, ".FLATE 2:\n..ARTYPE 21\n..REF :1\n..NØ\n500 500\n")
    bad, missing = (Step("flatepunkt", (2, -5, -5)),), (Step("slett", (99,)),)
    good = (Step("flatepunkt", (2, 600, 600)),)
    assert workable(doc, [bad, missing, good]) == [good]


def test_boundaries_with_heights_are_not_cut():
    doc = document(FRAME, ".KURVE 2:\n..NØH\n0 10000 5\n10000 10000 5\n")
    assert apply_steps(doc, [parse_step("knutepunkt:0,10000")]).by_serial[1].coordinates[0] == (0, 0)
    crossing = document(FRAME, ".KURVE 2:\n..NØH\n-100 10000 5\n10000 10000 5\n")
    with pytest.raises(SosiError, match="høyder"):
        find_faults(crossing)


def test_command_line_lists_faults_and_repairs_them(tmp_path, capsys):
    path, new = tmp_path / "feil.sos", tmp_path / "ny.sos"
    document(FRAME, curve(2, (0, 10000), (9960, 10000)), *HALVES).write(path)
    assert main(["topologi", str(path)]) == 1
    text = capsys.readouterr().out
    assert "Feil i topologien: 3" in text and "Glippe: Grense 2 mangler 0,40 m" in text
    steps = [line.split("--retting ")[1].split() for line in text.splitlines() if "Knytt sammen" in line or "Lag" in line]
    assert main(["rett-topologi", str(path), str(new), "--retting", *steps[0], *steps[1]]) == 0
    assert main(["topologi", str(new)]) == 0
    with pytest.raises(SystemExit):
        main(["rett-topologi", str(path), str(new), "--retting", "tull:1"])


def test_vertices_close_together_are_one_too_many():
    # Et ekstra punkt 4 cm fra det forrige, midt på den midterste grensen.
    doc = document(FRAME, curve(2, (0, 10000), (5000, 10000), (5004, 10000), (10000, 10000)), *HALVES)
    fault = next(fault for fault in find_faults(doc) if fault.kind is f.CLOSE)
    assert fault.message == "To punkt på grense 2 ligger 0,04 m fra hverandre" and fault.safe
    assert f.CLOSE not in [fault.kind for fault in find_faults(doc, 1, 0.03)]
    after = fixed(doc, kind=f.CLOSE)
    assert after.by_serial[2].coordinates == ((0, 10000), (5000, 10000), (10000, 10000))


def test_nodes_close_together_are_gathered_at_one_of_them():
    # To grenser møter rammen 5 cm fra hverandre.
    doc = form_surfaces(
        document(
            FRAME,
            curve(2, (0, 10000), (5000, 10000), (5000, 0)),
            curve(3, (5000, 10000), (5005, 10000), (5005, 20000)),
            curve(4, (5005, 10000), (10000, 10000)),
            point(10, 2000, 5000),
            point(11, 8000, 5000),
            point(12, 2000, 15000),
            point(13, 8000, 15000),
        )
    )
    assert len(doc.formed) == 4
    fault = next(fault for fault in find_faults(doc.document) if fault.kind is f.CLOSE)
    assert fault.safe is None and [fix.label for fix in fault.fixes] == ["Samle i punktet mot sør", "Samle i punktet mot nord"]
    after = fixed(doc.document, kind=f.CLOSE)
    assert kinds(after) == [] and not check(after)
    assert len([group for group in after.groups if group.name == "KURVE"]) == len(
        [group for group in doc.document.groups if group.name == "KURVE"]
    ) - 1


def test_spike_is_removed():
    doc = document(FRAME, curve(2, (0, 10000), (5000, 10000), (5000, 13000), (5050, 10000), (10000, 10000)), *HALVES)
    fault = next(fault for fault in find_faults(doc) if fault.kind is f.SPIKE)
    assert fault.message == "Grense 2 går ut i en spiss" and fault.safe
    after = fixed(doc, kind=f.SPIKE)
    assert after.by_serial[2].coordinates == ((0, 10000), (5000, 10000), (5050, 10000), (10000, 10000))


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_loose_end_can_be_accepted_and_is_not_reported_again(eol):
    doc = Document(document(FRAME, curve(2, (0, 10000), (5000, 10000))).text.replace("\n", eol))
    fault = next(fault for fault in find_faults(doc) if fault.kind is f.LOOSE)
    assert fault.fixes[-1].label == "Merk enden som lovlig (KP 999)" and not fault.fixes[-1].safe
    after = fixed(doc, len(fault.fixes) - 1, kind=f.LOOSE)
    assert after.by_serial[2].points[-1].kp == 999 and f.LOOSE not in kinds(after)
    # Knyttes den sammen likevel, er den ikke løs lenger.
    joined = apply_steps(after, [Step("ende", (2, 1, 10000, 10000))])
    assert joined.by_serial[2].points[-1].kp == 1


def test_loose_ends_are_joined_where_the_user_points():
    doc = document(curve(1, (0, 0), (0, 4900)), curve(2, (60, 5000), (5000, 5000)))
    after = apply_steps(doc, f.join_ends(doc, (20, 4950), 1))
    assert after.by_serial[1].coordinates[-1] == after.by_serial[2].coordinates[0] == (30, 4950)
    with pytest.raises(SosiError, match="Ingen løse ender"):
        f.join_ends(doc, (8000, 8000), 1)
    with pytest.raises(SosiError, match="bare én løs ende"):
        f.join_ends(doc, (0, 0), 1)
    # En grense som går forbi, tar imot enden.
    across = document(curve(1, (0, 0), (0, 4900)), curve(2, (-5000, 4960), (5000, 4960)))
    joined = apply_steps(across, f.join_ends(across, (0, 4900), 1))
    assert joined.by_serial[1].coordinates[-1] == (0, 4960) and (0, 4960) in [
        curve.coordinates[0] for curve in joined.groups if curve.name == "KURVE"
    ]


def test_everything_that_is_given_is_fixed_at_once():
    # En glippe som først må lukkes før knutepunktet kan lages, og en løs ende der brukeren må velge.
    doc = document(FRAME, curve(2, (0, 10000), (9960, 10000)), curve(3, (0, 5000), (3000, 5000)), *HALVES)
    steps, count = f.fix_all(doc)
    after = apply_steps(doc, steps)
    assert count >= 2 and not [fault for fault in find_faults(after) if fault.safe]
    assert f.LOOSE in kinds(after) and f.GAP not in kinds(after)
    assert f.fix_all(after) == ([], 0)


def test_a_file_with_only_points_can_be_checked():
    assert [fault.kind.name for fault in find_faults(document(point(1, 5000, 5000)), 1)] == ["Punkt utenfor område"]
