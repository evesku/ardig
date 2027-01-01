"""«Endre alle treff» i kartvinduet."""

import pytest

pytest.importorskip("qgis.core")

from ardig.details import detail  # noqa: E402


def search(window, text):
    panel = window.workflow.search
    panel.field.setText(text)
    panel.search()
    return panel


def dates(window):
    groups = window.workspace.session.document.by_serial
    return {serial: detail(groups[serial], "DATAFANGSTDATO") for serial in (1, 2, 5)}


def test_all_hits_are_filled_in_and_undone_in_one_step(window):
    panel = search(window, "mangler påkrevd")
    window.workflow.edit_hits.trigger()
    assert not panel.bulk.isHidden()
    assert not panel.bulk.apply.isEnabled()
    panel.bulk.fields["DATAFANGSTDATO"].setText("15.06.2026")
    assert "4 grenser" in panel.bulk.preview.text()
    assert "3 flater" in panel.bulk.preview.text()
    assert panel.bulk.apply.text() == "Endre 3 flater og 4 grenser"
    before = window.workspace.session.document
    panel.bulk.apply.click()
    assert dates(window) == {1: "20260615", 2: "20260615", 5: "20260615"}
    assert panel.bulk.isHidden()
    window.editing.undo()
    assert window.workspace.session.document is before


def test_a_new_search_closes_the_form(window):
    panel = search(window, "flater")
    window.workflow.edit_hits.trigger()
    assert not panel.bulk.isHidden()
    search(window, "grenser")
    assert panel.bulk.isHidden()
