"""Valget «Bildemodell i forslagene», med en etterligning av modellen."""

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("qgis.gui")

from test_gui_suggestion import drawing, wait  # noqa: E402, F401


@pytest.fixture
def model(window, tmp_path, monkeypatch):
    """Modellen finnes på maskinen, og ser en kant langs øst 100150."""
    from ardig import patterns
    from ardig.gui.editing import module, pattern_model

    class Model:
        looks = 0

        def __init__(self, _file):
            pass

        def look(self, _picture, place):
            Model.looks += 1
            left = place[0] - patterns.VIEW / 2
            east = left + (np.arange(30) + 0.5) * patterns.VIEW / 30
            values = np.tile(np.where(east < 100150, -60, 60)[None, :, None], (30, 1, 1)).astype(np.float32)
            return patterns.Traits(values, left, place[1] + patterns.VIEW / 2)

    monkeypatch.setattr(patterns, "Model", Model)
    monkeypatch.setattr(pattern_model, "model_folder", lambda: tmp_path / "modeller")
    monkeypatch.setattr(module, "patterns_available", lambda: True)
    window.editing.model.file.parent.mkdir()
    window.editing.model.file.write_bytes(b"modell")
    return Model


@pytest.fixture
def without_colors(monkeypatch):
    """Fargene gir aldri noe forslag."""
    from ardig.gui.editing import suggestion

    real = suggestion.choices
    monkeypatch.setattr(suggestion, "choices", lambda p, line, style, traits=None: real(p, line, style, traits) if traits else [])
    monkeypatch.setattr(suggestion, "sideways", lambda *_: [])  # Søket til siden bruker også bare fargene.
    monkeypatch.setattr(suggestion, "choices_in_shade", lambda *_: ([], False))  # Også skyggehjelpen.


def test_it_is_off_from_the_start(window):
    assert not window.editing.use_model.isChecked()


def test_the_model_is_used_only_where_the_colors_give_nothing(window, model, drawing, application, without_colors):  # noqa: F811
    from ardig.gui.editing.suggestion import COLOR

    drawing.propose()
    assert not drawing._suggestion.points
    window.editing.use_model.trigger()
    assert wait(application, lambda: drawing._suggestion.points)
    assert all(abs(point.x() - 100150) < 2.5 for point in drawing._suggestion.points)
    assert drawing._suggestion._bands[0].strokeColor() == COLOR
    window.editing.use_model.trigger()
    assert not drawing._suggestion.points


def test_the_suggestions_from_the_colors_stay_the_same(window, model, drawing, application):  # noqa: F811
    before = list(drawing._suggestion.points)
    window.editing.use_model.trigger()
    assert drawing._suggestion.points == before


def test_a_model_that_fails_gives_no_suggestion_and_says_so(window, model, drawing, application, without_colors, monkeypatch):  # noqa: F811
    def fail(*_):
        raise RuntimeError("feil")

    said = []
    window.workspace.message.connect(said.append)
    monkeypatch.setattr(model, "look", fail)
    window.editing.use_model.trigger()
    assert wait(application, lambda: any("virket ikke" in text for text in said))
    assert not drawing._suggestion.points
    assert not drawing._suggestion._looking


def test_closing_the_file_while_the_model_is_looking(window, model, drawing, application, without_colors):  # noqa: F811
    window.editing.use_model.trigger()
    assert window.close_file()
    application.processEvents()
    assert not window.editing.model._jobs


def test_it_asks_before_the_model_is_fetched(window, model, monkeypatch):
    editing = window.editing
    editing.model.file.unlink()
    fetched = []
    monkeypatch.setattr(editing.model, "fetch", lambda: fetched.append(1))
    monkeypatch.setattr(editing, "_may_fetch", lambda: False)
    editing.use_model.trigger()
    assert not fetched and not editing.use_model.isChecked()
    monkeypatch.setattr(editing, "_may_fetch", lambda: True)
    editing.use_model.trigger()
    assert fetched and not editing.use_model.isChecked()
    editing.model.fetched.emit()
    assert editing.use_model.isChecked()


def test_only_the_right_file_is_kept(window, model, monkeypatch):
    from ardig import patterns

    editing = window.editing
    editing.model.file.unlink()
    failed = []
    editing.model.failed.connect(failed.append)
    editing.model._read(200, b"noe annet")
    editing.model._read(None, b"")
    assert len(failed) == 2 and not editing.model.present
    monkeypatch.setattr(patterns, "genuine", lambda _content: True)
    editing.model._read(200, b"modell")
    assert editing.model.present


def test_without_onnxruntime_it_says_what_is_missing(window, model, monkeypatch):
    from ardig.gui.editing import module

    said = []
    monkeypatch.setattr(module, "patterns_available", lambda: False)
    monkeypatch.setattr(window.editing, "error", lambda title, _text: said.append(title))
    window.editing.use_model.trigger()
    assert said and not window.editing.use_model.isChecked()
