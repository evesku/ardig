"""Det lærte forslaget i kartvinduet, med et etterlignet nett."""

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("qgis.gui")

from test_gui_suggestion import drawing, wait  # noqa: E402, F401


def test_the_learned_suggestion_is_shown_beside_the_usual_one(drawing, window, application, monkeypatch, tmp_path):  # noqa: F811
    from ardig import suggestion_log
    from ardig.gui.editing import suggestion

    tool = drawing
    assert wait(application, lambda: not tool._suggestion._running)
    usual = list(tool._suggestion.points)
    assert [name for name, _, _ in tool._suggestion.ways] == ["gul"]  # Ikke tegnet nok ennå.
    # Det lærte går en annen vei enn kanten.
    monkeypatch.setattr(suggestion, "suggest", lambda _net, _picture, tail, _style: [(tail[-1][0] + 20, tail[-1][1])])
    window.editing.learner._net = object()
    tool.propose()
    assert [name for name, _, _ in tool._suggestion.ways] == ["gul", "rosa"]
    assert tool._suggestion.points == usual  # Det gule er valgt først.
    assert tool._suggestion._bands[1].strokeColor() == suggestion.LEARNED_COLOR
    tool.next_suggestion()
    assert [(point.x(), point.y()) for point in tool._suggestion.points] == [(100170, 6600015)]
    tool.take_suggestion()
    tool._suggestion.save(tool.path())
    (record,) = suggestion_log.read([tmp_path / "forslag" / suggestion_log.FILE])
    attempt = next(kept for kept in record["forsok"] if kept["godtatt"])
    assert attempt["valgt"] == "rosa" and attempt["vist"] == [[100170, 6600015]] and attempt["laert"]
    colours = suggestion_log.by_colour([record])
    assert colours["rosa"].chosen == 1 and colours["gul"].chosen == 0


def test_a_learned_suggestion_like_the_usual_one_is_only_logged(drawing, window, application, monkeypatch):  # noqa: F811
    from ardig.gui.editing import suggestion

    tool = drawing
    assert wait(application, lambda: not tool._suggestion._running)
    monkeypatch.setattr(suggestion, "suggest", lambda _net, _picture, tail, _style: [(tail[-1][0], tail[-1][1] + 20)])
    window.editing.learner._net = object()
    tool.propose()
    assert [name for name, _, _ in tool._suggestion.ways] == ["gul"]
    attempt = tool._suggestion._attempts[-1]
    assert attempt["lik"] == "gul" and set(attempt["valg"]) == {"gul", "rosa"}


def test_a_finished_line_is_learned_from(drawing, window):  # noqa: F811
    from qgis.core import QgsPointXY

    tool, learner = drawing, window.editing.learner
    line = [*tool._points, QgsPointXY(100150, 6600030)]
    tool._suggestion.save(line)
    learner._worker.shutdown(wait=True)
    learner._worker = None
    assert len(learner._memory.files()) == 1
    assert not tool._suggestion._seen_places


def test_a_cancelled_line_is_not_learned_from(drawing, window):  # noqa: F811
    drawing.cancel()
    assert window.editing.learner._worker is None
    assert not drawing._suggestion._seen_places


def test_it_is_trained_again_after_some_new_lines(window, monkeypatch):
    from ardig.gui.editing import learner as module

    learner, trained = window.editing.learner, []
    monkeypatch.setattr(module, "examples", lambda *_: module.Memory)
    numbers = []
    monkeypatch.setattr(learner._memory, "add", lambda _: numbers.append(len(numbers) + 1))
    monkeypatch.setattr(learner._memory, "files", lambda: [module.suggestion.folder() / f"linje-{n:06d}.npz" for n in numbers])
    monkeypatch.setattr(learner._memory, "learn", lambda _stop: trained.append(len(numbers)))
    for _ in range(module.LINES + module.NEW):
        learner._run([], [])
    assert trained == [module.LINES, module.LINES + module.NEW]
