"""tests/unit-tests/test_example_refresh_1533.py — example macros follow updates.

#1533: OpenSAK copies an example into the user's macros folder once and left
that copy alone for good, so the Macro manager kept showing (and running) the
old version after an update. Copies are now replaced at start-up when OpenSAK
ships a new version; an edited one is kept as a .bak file and the user is told.
"""

import re
from pathlib import Path
from typing import Iterator

import pytest

from opensak import bootstrap
from opensak.macro import examples, repository
from opensak.macro.db_access import read_macro_source, source_hash
from opensak.macro.example_hashes import PAST_EXAMPLE_HASHES
from opensak.macro.metadata import discover_macros

OLD = "-- Name: Demo\n-- Version: 1\nprint(1)\n"
NEW = "-- Name: Demo\n-- Version: 2\nprint(2)\n"
MINE = OLD + "-- mine\n"


@pytest.fixture
def macros(tmp_path, monkeypatch) -> Path:
    folder = tmp_path / "macros"
    folder.mkdir()
    monkeypatch.setattr("opensak.config.get_macros_dir", lambda: folder)
    return folder


@pytest.fixture
def shipped(tmp_path, monkeypatch) -> Iterator[Path]:
    """The folder of shipped examples: demo.lua (OLD) and its data file."""
    folder = tmp_path / "shipped"
    folder.mkdir()
    (folder / "demo.lua").write_text(OLD, encoding="utf-8")
    (folder / "demo.csv").write_text("code\n", encoding="utf-8")
    monkeypatch.setattr(examples, "bundled_examples_dir", lambda: folder)
    examples.shipped_hashes.cache_clear()
    yield folder
    examples.shipped_hashes.cache_clear()


def _update(shipped: Path, text: str = NEW) -> None:
    (shipped / "demo.lua").write_text(text, encoding="utf-8")


def test_unedited_copy_is_updated_and_seen_by_the_manager(macros, shipped):
    copy = examples.install_example("demo.lua")
    _update(shipped)
    assert examples.refresh_examples() == {"demo.lua": None}
    assert copy.read_text(encoding="utf-8") == NEW
    assert [m.version for m in discover_macros(macros)] == ["2"]
    assert sorted(p.name for p in copy.parent.iterdir()) == ["demo.csv", "demo.lua"]
    assert examples.refresh_examples() == {}

    _update(shipped, OLD + "-- 3\n")            # and again at the next update
    assert examples.refresh_examples() == {"demo.lua": None}


def test_copy_made_before_copies_were_recorded(macros, shipped, monkeypatch):
    """A copy from v1.24.0-beta.2 or older is known by its hash."""
    monkeypatch.setitem(PAST_EXAMPLE_HASHES, "demo.lua", frozenset({source_hash(OLD)}))
    copy = macros / "examples" / "demo.lua"
    copy.parent.mkdir()
    copy.write_bytes(OLD.replace("\n", "\r\n").encode())      # line endings don't matter
    _update(shipped)
    assert examples.refresh_examples() == {"demo.lua": None}
    assert copy.read_text(encoding="utf-8") == NEW


def test_edit_of_the_current_version_is_kept(macros, shipped):
    copy = examples.install_example("demo.lua")
    copy.write_text(MINE, encoding="utf-8")
    assert examples.refresh_examples() == {}
    assert examples.refresh_examples() == {}
    assert copy.read_text(encoding="utf-8") == MINE
    assert not list(copy.parent.glob("*.bak"))


def test_edited_copy_is_backed_up_and_replaced_once_per_new_version(macros, shipped):
    copy = examples.install_example("demo.lua")
    copy.write_text(MINE, encoding="utf-8")
    _update(shipped)
    backup = examples.refresh_examples()["demo.lua"]
    assert backup is not None and backup.parent == copy.parent
    assert re.fullmatch(r"demo\.lua\.\d{8}-\d{6}\.bak", backup.name)
    assert backup.read_text(encoding="utf-8") == MINE
    assert copy.read_text(encoding="utf-8") == NEW
    assert [m.version for m in discover_macros(macros)] == ["2"]     # not the .bak

    copy.write_text(MINE, encoding="utf-8")     # the user puts the edit back
    assert examples.refresh_examples() == {}
    assert copy.read_text(encoding="utf-8") == MINE


@pytest.mark.parametrize("past, replaced", [
    ([OLD], False),             # the only version there has been: nothing new
    (["print(0)\n", OLD], True),        # may come from the older one
])
def test_edited_before_copies_were_recorded(macros, shipped, monkeypatch, past, replaced):
    monkeypatch.setitem(PAST_EXAMPLE_HASHES, "demo.lua",
                        frozenset(source_hash(s) for s in past))
    copy = macros / "examples" / "demo.lua"
    copy.parent.mkdir()
    copy.write_text(MINE, encoding="utf-8")
    result = examples.refresh_examples()
    assert list(result) == (["demo.lua"] if replaced else [])
    assert copy.read_text(encoding="utf-8") == (OLD if replaced else MINE)
    assert examples.refresh_examples() == {}


def test_edited_copy_in_another_encoding_is_backed_up(macros, shipped):
    copy = examples.install_example("demo.lua")
    copy.write_bytes(b"-- caf\xe9\n")
    _update(shipped)
    backup = examples.refresh_examples()["demo.lua"]
    assert backup is not None and backup.read_bytes() == b"-- caf\xe9\n"


def test_restored_copy_is_updated_again(macros, shipped):
    copy = examples.install_example("demo.lua")
    copy.write_text("-- mine", encoding="utf-8")
    examples.install_example("demo.lua", restore=True)
    _update(shipped)
    assert examples.refresh_examples() == {"demo.lua": None}


def test_data_files_other_macros_and_unopened_examples_are_left_alone(macros, shipped):
    (shipped / "other.lua").write_text("print(1)", encoding="utf-8")
    examples.install_example("demo.lua")
    csv = macros / "examples" / "demo.csv"
    csv.write_text("code\nGC1\n", encoding="utf-8")
    own = macros / "demo.lua"
    own.write_text(OLD, encoding="utf-8")
    _update(shipped)
    examples.refresh_examples()
    assert csv.read_text(encoding="utf-8") == "code\nGC1\n"
    assert own.read_text(encoding="utf-8") == OLD
    assert not (macros / "examples" / "other.lua").exists()


@pytest.mark.parametrize("text", [OLD, MINE])
def test_a_failed_write_is_tried_again_next_time(macros, shipped, monkeypatch, text):
    (shipped / "other.lua").write_text(OLD, encoding="utf-8")
    copy = examples.install_example("demo.lua")
    examples.install_example("other.lua")
    copy.write_text(text, encoding="utf-8")
    _update(shipped)
    (shipped / "other.lua").write_text(NEW, encoding="utf-8")
    write = repository._write_atomic

    def refuse(target, data):
        if target == copy:
            raise PermissionError("locked")
        write(target, data)

    with monkeypatch.context() as m:
        m.setattr(repository, "_write_atomic", refuse)
        assert examples.refresh_examples() == {"other.lua": None}    # the others go on
    assert copy.read_text(encoding="utf-8") == text
    assert not list(copy.parent.glob("*.bak"))
    assert list(examples.refresh_examples()) == ["demo.lua"]


def test_past_hashes_know_the_examples_of_1_23_0():
    """puzzle_helper.lua as in v1.23.0: without the line #1484 added."""
    source = read_macro_source(examples.bundled_examples_dir() / "puzzle_helper.lua")
    old = "".join(line for line in source.splitlines(keepends=True)
                  if not line.startswith("-- Headless:"))
    assert old != source
    assert source_hash(old) in PAST_EXAMPLE_HASHES["puzzle_helper.lua"]


def test_start_up_step(macros, shipped, monkeypatch):
    from opensak.utils import flags

    copy = examples.install_example("demo.lua")
    _update(shipped)
    monkeypatch.setattr(flags, "lua_macros", False)
    assert bootstrap.refresh_example_macros() == []
    assert copy.read_text(encoding="utf-8") == OLD
    monkeypatch.setattr(flags, "lua_macros", True)
    assert bootstrap.refresh_example_macros() == []     # not edited: no notice
    assert copy.read_text(encoding="utf-8") == NEW
    copy.write_text(MINE, encoding="utf-8")
    _update(shipped, OLD + "-- 3\n")
    [backup] = bootstrap.refresh_example_macros()
    assert backup.read_text(encoding="utf-8") == MINE

    def fail():
        raise RuntimeError("boom")

    monkeypatch.setattr(examples, "refresh_examples", fail)
    assert bootstrap.refresh_example_macros() == []     # logged, never raised


def test_notice_names_the_backups_and_their_folder(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox, QWidget

    from opensak.gui.mainwindow import MainWindow
    from opensak.lang import load_language

    load_language("en")
    shown = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: shown.append(box.text()))
    parent = QWidget()
    MainWindow.show_example_macros_notice(
        parent, [tmp_path / "a.lua.1.bak", tmp_path / "b.lua.2.bak"])  # type: ignore[arg-type]
    [text] = shown
    assert "a.lua.1.bak\nb.lua.2.bak" in text and str(tmp_path) in text
