"""«Lærte forslag» i kartvinduet, med et etterlignet nett."""

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("qgis.gui")

from test_gui_suggestion import drawing, wait  # noqa: E402, F401


def test_the_choice_changes_where_the_suggestions_come_from(drawing, window, application, monkeypatch):  # noqa: F811
    from ardig.gui.editing import suggestion

    tool, editing = drawing, window.editing
    assert wait(application, lambda: not tool._suggestion._running)
    assert not editing.learned.isChecked()  # Av fra start.
    usual = list(tool._suggestion.points)
    monkeypatch.setattr(suggestion, "suggest", lambda _net, _picture, tail, _style: [(tail[-1][0], tail[-1][1] + 7)])
    messages = []
    window.editing.workspace.message.connect(messages.append)
    editing.learned.trigger()
    assert "0 av minst 25" in messages[-1]
    assert tool._suggestion.points == usual  # Ikke tegnet nok ennå.
    editing.learner._net = object()
    tool.propose()
    assert [(point.x(), point.y()) for point in tool._suggestion.points] == [(100150, 6600022)]
    assert tool._suggestion._attempts[-1]["laert"]
    assert tool._suggestion._bands[0].strokeColor() == suggestion.LEARNED_COLOR
    editing.learned.trigger()
    assert tool._suggestion.points == usual
    assert "laert" not in tool._suggestion._attempts[-1]
    assert tool._suggestion._bands[0].strokeColor() != suggestion.LEARNED_COLOR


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
