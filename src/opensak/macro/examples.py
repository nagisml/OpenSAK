"""
src/opensak/macro/examples.py — example macros shipped with OpenSAK.

The examples live in macros/examples (bundled by opensak.spec). They are
never run from there: "Open example" first copies them into the user's
macros folder, which macros may read by default, so relative paths such as
the CSV next to an example resolve without any extra folder permission.

A copy the user didn't edit follows the shipped version: refresh_examples(),
run when OpenSAK starts, replaces it after an update (#1533). An edited copy
is never touched; opening the example from the menu offers the original.
"""

from __future__ import annotations

import functools
import logging
import shutil
import sys
from datetime import datetime
from pathlib import Path

from opensak.macro.example_hashes import PAST_EXAMPLE_HASHES
from opensak.macro.permissions import macros_dir

logger = logging.getLogger(__name__)

# The source_hash() of each copy as OpenSAK wrote it, by file name: a copy
# that still has this hash was not edited (#1533).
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
    """Remember *hashes* (file name → source_hash()) as written by OpenSAK."""
    from opensak.settings_store import get_store

    before = _installed_hashes()
    after = {**before, **hashes}
    if after != before:
        get_store().set(INSTALLED_KEY, after)


def refresh_examples() -> list[str]:
    """Bring the copies in <macros>/examples up to date with the shipped
    examples (#1533); returns the names of those replaced.

    Only a copy that is exactly as OpenSAK once wrote it is replaced. An
    edited copy, an example the user never opened, and the data files stay
    as they are. A file that can't be read or written is logged and skipped.
    """
    from opensak.macro.repository import _write_atomic

    recorded = _installed_hashes()
    current: dict[str, str] = {}
    replaced = []
    for name in list_examples():
        copy = _installed_dir() / name
        if not copy.is_file():
            continue
        try:
            shipped = _hash(_bundled(name))
            have = _hash(copy)
            if have != shipped:
                if have != recorded.get(name) and have not in PAST_EXAMPLE_HASHES.get(name, ()):
                    continue        # the user's own version
                _write_atomic(copy, _bundled(name).read_bytes())
                replaced.append(name)
            current[name] = shipped
        except (OSError, UnicodeDecodeError) as exc:
            logger.warning("example macro %s not updated: %s", name, exc)
    _record_installed(current)
    if replaced:
        logger.info("example macros updated: %s", ", ".join(replaced))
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
