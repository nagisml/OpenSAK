"""
src/opensak/macro/examples.py — example macros shipped with OpenSAK.

The examples live in macros/examples (bundled by opensak.spec). They are
never run from there: "Open example" first copies them into the user's
macros folder, which macros may read by default, so relative paths such as
the CSV next to an example resolve without any extra folder permission.

The copies follow the shipped versions: refresh_examples(), run when OpenSAK
starts, replaces a copy when OpenSAK ships a new version of it (#1533). If the
user had edited it, that version is kept as a .bak file and the user is told.
"""

from __future__ import annotations

import functools
import logging
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

from opensak.macro.example_hashes import PAST_EXAMPLE_HASHES
from opensak.macro.permissions import macros_dir

logger = logging.getLogger(__name__)

# The source_hash() of the shipped version each copy comes from, by file name
# (#1533): a copy that still has this hash was not edited, and a shipped
# example with another hash is a new version.
INSTALLED_KEY = "macros.examples_installed"


def bundled_examples_dir() -> Path:
    """Where the shipped examples are: inside the PyInstaller bundle, or
    macros/examples in a source checkout."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", "")) / "macros" / "examples"
    return Path(__file__).resolve().parents[3] / "macros" / "examples"


def list_examples() -> list[str]:
    """File names of the shipped example macros, sorted."""
    folder = bundled_examples_dir()
    if not folder.is_dir():
        return []
    return sorted(p.name for p in folder.glob("*.lua"))


@functools.lru_cache(maxsize=1)
def shipped_hashes() -> frozenset[str]:
    """db_access.source_hash() of every shipped example, as shipped: a
    copy with one of these hashes is unchanged, wherever it is."""
    from opensak.macro.db_access import read_macro_source, source_hash

    hashes = set()
    for name in list_examples():
        try:
            hashes.add(source_hash(read_macro_source(bundled_examples_dir() / name)))
        except (OSError, UnicodeDecodeError):
            pass
    return frozenset(hashes)


def _installed_dir() -> Path:
    return macros_dir() / "examples"


def _bundled(name: str) -> Path:
    source = bundled_examples_dir() / name
    if source.suffix != ".lua" or not source.is_file():
        raise FileNotFoundError(f"no example macro named {name!r}")
    return source


def example_differs(name: str) -> bool:
    """True if the user's copy of example *name* exists and is not the
    shipped version — edited by the user, or updated in a later release."""
    installed = _installed_dir() / name
    try:
        return installed.read_bytes() != _bundled(name).read_bytes()
    except FileNotFoundError:
        return False


def _hash(path: Path) -> str:
    from opensak.macro.db_access import read_macro_source, source_hash

    return source_hash(read_macro_source(path))


def _installed_hashes() -> dict[str, str]:
    from opensak.settings_store import get_store

    stored = get_store().get(INSTALLED_KEY)
    return dict(stored) if isinstance(stored, dict) else {}


def _record_installed(hashes: dict[str, str]) -> None:
    """Remember *hashes* (file name → source_hash() of the shipped version)."""
    from opensak.settings_store import get_store

    before = _installed_hashes()
    after = {**before, **hashes}
    if after != before:
        get_store().set(INSTALLED_KEY, after)


def _outdated(name: str, have: str, shipped: str, recorded: Optional[str]) -> bool:
    """True if OpenSAK ships another version of example *name* than the one
    the user's copy (hashing to *have*) comes from."""
    if have == shipped:
        return False
    past = PAST_EXAMPLE_HASHES.get(name, frozenset())
    if have in past:
        return True
    if recorded is not None:
        return recorded != shipped
    # Edited before copies were recorded: which version it comes from is not
    # known, unless there has only been this one.
    return past != {shipped}


def _back_up(copy: Path) -> Path:
    """Copy *copy* to a timestamped .bak next to it."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = copy.with_name(f"{copy.name}.{stamp}.bak")
    shutil.copy2(copy, backup)
    return backup


def refresh_examples() -> dict[str, Optional[Path]]:
    """Bring the copies in <macros>/examples up to date with the shipped
    examples (#1533); returns the names of those replaced, each with the
    backup of the user's edited version (None if it was not edited).

    A copy is replaced once for each new version OpenSAK ships, so an edit
    of the current version stays. An example the user never opened and the
    data files are left alone. A file that can't be read or written is
    logged and skipped, and tried again next time.
    """
    from opensak.macro.repository import _write_atomic

    recorded = _installed_hashes()
    current: dict[str, str] = {}
    replaced: dict[str, Optional[Path]] = {}
    for name in list_examples():
        copy = _installed_dir() / name
        if not copy.is_file():
            continue
        try:
            shipped = _hash(_bundled(name))
            try:
                have = _hash(copy)
            except UnicodeDecodeError:
                have = ""               # edited, in another encoding
            if _outdated(name, have, shipped, recorded.get(name)):
                known = {recorded.get(name), *PAST_EXAMPLE_HASHES.get(name, ())}
                backup = None if have in known else _back_up(copy)
                try:
                    _write_atomic(copy, _bundled(name).read_bytes())
                except OSError:
                    if backup is not None and copy.is_file():
                        backup.unlink(missing_ok=True)      # nothing was replaced
                    raise
                replaced[name] = backup
            current[name] = shipped
        except (OSError, UnicodeDecodeError) as exc:
            logger.warning("example macro %s not updated: %s", name, exc)
    _record_installed(current)
    for name, backup in replaced.items():
        logger.info("example macro %s updated%s", name,
                    f", edited version kept as {backup.name}" if backup else "")
    return replaced


def install_example(name: str, restore: bool = False) -> Path:
    """Copy example *name* and the data files the examples use (everything
    that is not a .lua) into <macros>/examples and return the copied macro.

    Files already there are left alone, so a user's edits survive opening
    the same example again. With *restore*, a copy of the macro that
    differs from the shipped one is renamed to a timestamped .bak next to
    it and replaced by the shipped version (data files stay untouched).
    """
    source = _bundled(name)
    target_dir = _installed_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    if restore and example_differs(name):
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        (target_dir / name).replace(target_dir / f"{name}.{stamp}.bak")
    files = [source] + [
        p for p in source.parent.iterdir() if p.is_file() and p.suffix != ".lua"
    ]
    for file in files:
        target = target_dir / file.name
        if not target.exists():
            shutil.copy2(file, target)
            if file == source:
                _record_installed({name: _hash(target)})
    return target_dir / name
