import os
from pathlib import Path

import pytest

from ardig.extensions import load_registry
from ardig.gui.vertices import VertexFinder
from ardig.session import Session, write_file
from ardig.sosi import Document, SosiError
from ardig.topology import EditRejected

FILE = Path(__file__).parent / "data" / "to_flater.sos"
MOVE = {"kurve": 1, "punkt": 3, "til": (6600060, 100090)}


@pytest.fixture
def session(tmp_path):
    path = tmp_path / "inn.sos"
    path.write_bytes(FILE.read_bytes())
    return Session(path, load_registry()[0])


def test_undo_and_redo(session):
    original = session.document
    session.run("flytt", MOVE)
    moved = session.document
    assert session.previous is original
    assert session.modified and session.can_undo and not session.can_redo
    session.undo()
    assert session.document is original and not session.modified
    session.redo()
    assert session.document is moved
    session.undo()
    session.run("endre", {"objekt": 5, "sett": ["ARTYPE=22"]})
    assert not session.can_redo


def test_backup_content_is_unsaved_until_it_is_saved(session, tmp_path):
    session.run("flytt", MOVE)
    content = session.document.to_bytes()
    restored = Session(session.path, session.registry, content=content)
    assert restored.modified and not restored.can_undo and restored.problems == []
    # Originalen kan være borte, men navnet på den er fortsatt opptatt.
    session.path.unlink()
    with pytest.raises(SosiError, match="overskrevet"):
        restored.save_as(session.path)
    restored.save_as(tmp_path / "ny.sos")
    assert not restored.modified and (tmp_path / "ny.sos").read_bytes() == content


def test_preview_and_rejected_moves_change_nothing(session):
    original = session.document
    session.preview("flytt", MOVE)
    with pytest.raises(EditRejected):
        session.run("flytt", MOVE | {"til": (6600060, 100150)})
    assert session.document is original and not session.can_undo


def test_save_never_replaces_the_original(session, tmp_path):
    session.run("flytt", MOVE)
    with pytest.raises(SosiError, match="Originalfilen"):
        session.save_as(session.path)
    assert session.path.read_bytes() == FILE.read_bytes()
    out = tmp_path / "ut.sos"
    session.save_as(out)
    assert Document.read(out).text == session.document.text
    assert not session.modified
    assert sorted(p.name for p in tmp_path.iterdir()) == ["inn.sos", "ut.sos"]


@pytest.mark.skipif(os.name != "posix", reason="Windows har ikke disse rettighetene")
def test_files_keep_their_access(tmp_path):
    file = tmp_path / "ut.sos"
    old = os.umask(0o027)
    try:
        write_file(file, b"ny")
        assert file.stat().st_mode & 0o777 == 0o640
        for mode in (0o664, 0o600, 0o444):
            file.chmod(mode)
            write_file(file, b"endret", sync=True)
            assert file.stat().st_mode & 0o777 == mode
        write_file(file, b"kopi", private=True)
        assert file.stat().st_mode & 0o777 == 0o600
    finally:
        os.umask(old)


def test_a_failed_save_leaves_the_file_as_it_was(tmp_path, monkeypatch):
    file = tmp_path / "ut.sos"
    file.write_bytes(b"a\n")

    def full(_file):
        raise OSError("disken er full")

    monkeypatch.setattr(os, "fsync", full)
    with pytest.raises(OSError, match="full"):
        write_file(file, b"b\n", sync=True)
    assert file.read_bytes() == b"a\n" and list(tmp_path.iterdir()) == [file]


def test_vertex_finder(session):
    finder = VertexFinder(session.document)
    assert finder.nearest(6600059, 100098, 5) == (1, 2)
    assert finder.nearest(6600059, 100090, 5) is None
    before = session.document
    session.run("flytt", MOVE)
    index = session.document.groups.index(session.document.by_serial[1])
    finder.update(session.document, [index])
    assert finder.nearest(6600059, 100090, 5) == (1, 2)
    assert finder.nearest(6600060, 100099, 5) is None
    finder.update(before, [index])
    assert finder.nearest(6600060, 100099, 5) == (1, 2)
