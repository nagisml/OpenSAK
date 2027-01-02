"""tests/unit-tests/test_example_refresh_1533.py — example macros follow updates.

#1533: OpenSAK copies an example into the user's macros folder once and left
that copy alone for good, so the Macro manager kept showing (and running) the
old version after an update. Copies the user didn't edit are now replaced at
start-up; edited ones never are.
"""

from pathlib import Path
from typing import Iterator

import pytest

from opensak import bootstrap
from opensak.macro import examples
from opensak.macro.db_access import read_macro_source, source_hash
from opensak.macro.example_hashes import PAST_EXAMPLE_HASHES
from opensak.macro.metadata import discover_macros

OLD = "-- Name: Demo\n-- Version: 1\nprint(1)\n"
NEW = "-- Name: Demo\n-- Version: 2\nprint(2)\n"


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
    assert examples.refresh_examples() == ["demo.lua"]
    assert copy.read_text(encoding="utf-8") == NEW
    assert [m.version for m in discover_macros(macros)] == ["2"]
    assert sorted(p.name for p in copy.parent.iterdir()) == ["demo.csv", "demo.lua"]
    assert examples.refresh_examples() == []

    _update(shipped, OLD + "-- 3\n")            # and again at the next update
    assert examples.refresh_examples() == ["demo.lua"]


def test_copy_made_before_copies_were_recorded(macros, shipped, monkeypatch):
    """A copy from v1.24.0-beta.2 or older is known by its hash."""
    monkeypatch.setitem(PAST_EXAMPLE_HASHES, "demo.lua", frozenset({source_hash(OLD)}))
    copy = macros / "examples" / "demo.lua"
    copy.parent.mkdir()
    copy.write_bytes(OLD.replace("\n", "\r\n").encode())      # line endings don't matter
    _update(shipped)
    assert examples.refresh_examples() == ["demo.lua"]
    assert copy.read_text(encoding="utf-8") == NEW


def test_edited_copy_is_kept(macros, shipped):
    copy = examples.install_example("demo.lua")
    copy.write_text(OLD + "-- mine\n", encoding="utf-8")
    _update(shipped)
    assert examples.refresh_examples() == []
    examples.install_example("demo.lua")        # opening it doesn't record it as ours
    assert examples.refresh_examples() == []
    assert copy.read_text(encoding="utf-8") == OLD + "-- mine\n"


def test_restored_copy_is_updated_again(macros, shipped):
    copy = examples.install_example("demo.lua")
    copy.write_text("-- mine", encoding="utf-8")
    examples.install_example("demo.lua", restore=True)
    _update(shipped)
    assert examples.refresh_examples() == ["demo.lua"]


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


def test_unreadable_copy_does_not_stop_the_others(macros, shipped):
    (shipped / "bad.lua").write_text("print(1)", encoding="utf-8")
    examples.install_example("bad.lua")
    examples.install_example("demo.lua")
    (macros / "examples" / "bad.lua").write_bytes(b"\xff\xfe\xff")
    _update(shipped)
    assert examples.refresh_examples() == ["demo.lua"]
    assert (macros / "examples" / "bad.lua").read_bytes() == b"\xff\xfe\xff"


def test_a_failed_write_is_tried_again_next_time(macros, shipped, monkeypatch):
    examples.install_example("demo.lua")
    _update(shipped)

    def refuse(*_):
        raise PermissionError("locked")

    with monkeypatch.context() as m:
        m.setattr("opensak.macro.repository._write_atomic", refuse)
        assert examples.refresh_examples() == []
    assert examples.refresh_examples() == ["demo.lua"]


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
    bootstrap.refresh_example_macros()
    assert copy.read_text(encoding="utf-8") == OLD
    monkeypatch.setattr(flags, "lua_macros", True)
    bootstrap.refresh_example_macros()
    assert copy.read_text(encoding="utf-8") == NEW

    def fail():
        raise RuntimeError("boom")

    monkeypatch.setattr(examples, "refresh_examples", fail)
    bootstrap.refresh_example_macros()          # logged, never raised
