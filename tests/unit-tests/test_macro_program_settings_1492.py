"""tests/unit-tests/test_macro_program_settings_1492.py —
opensak.program_settings() (#1492).

A macro reads the user's OpenSAK settings, e.g. the distance unit. Only the
settings on the allowlist are visible; private ones never are.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from opensak.config import set_language
from opensak.gui.settings import get_settings
from opensak.macro import MacroRuntime
from opensak.macro.api_docs import render_api_compact, render_api_markdown, render_lua_stub
from opensak.macro.headless import HeadlessHost
from opensak.macro.program_settings import PROGRAM_SETTINGS, read_program_settings
from opensak.macro.runtime import API, API_VERSION
from opensak.settings_store import get_store
from opensak.utils.types import CoordFormat, DateFormat, TextSize

DUMP = ("for k, v in pairs(opensak.program_settings()) do\n"
        "    print(k .. '=' .. tostring(v))\n"
        "end")


def _run(source: str, host=None) -> list[str]:
    out: list[str] = []
    MacroRuntime(host or MagicMock(), output=out.append).run(source)
    return out


def _dump(host=None) -> dict[str, str]:
    return dict(line.split("=", 1) for line in _run(DUMP, host))


def test_settings_never_changed_have_their_defaults():
    values = _dump()
    assert set(values) == {p.name for p in PROGRAM_SETTINGS}
    assert values["gc_username"] == "" and values["gc_finder_id"] == ""
    assert values["use_miles"] == "false"
    assert values["coord_format"] == "dmm"
    assert values["date_format"] == "locale"
    assert values["language"] == "en"
    assert values["map_enabled"] == "true"
    assert values["map_max_caches"] == "2000"


def test_returns_the_values_set_in_settings():
    s = get_settings()
    s.gc_username, s.gc_finder_id = "Tester", "999"
    s.use_miles = True
    s.coord_format, s.date_format = CoordFormat.DMS, DateFormat.YMD
    s.text_size, s.theme = TextSize.LARGE, "dark"
    s.icon_set, s.distance_method = "classic", "vincenty"
    s.default_decode_hints = True
    s.map_provider, s.map_labels = "osm", "gc_code"
    s.map_enabled = s.map_clustering = False
    s.map_max_caches, s.map_cluster_radius = 0, 80
    s.map_separation_radius_km = 0.5
    s.map_nearby_radius_km, s.map_nearby_max_caches = 3.5, 42
    set_language("de_CH")
    assert _dump() == {
        "gc_username": "Tester", "gc_finder_id": "999",
        "use_miles": "true", "coord_format": "dms", "date_format": "ymd",
        "language": "de_CH", "theme": "dark", "text_size": "large",
        "icon_set": "classic", "distance_method": "vincenty", "decode_hints": "true",
        "map_provider": "osm", "map_enabled": "false", "map_max_caches": "0",
        "map_labels": "gc_code", "map_clustering": "false", "map_cluster_radius": "80",
        "map_separation_radius_km": "0.5", "map_nearby_radius_km": "3.5",
        "map_nearby_max_caches": "42",
    }


@pytest.mark.parametrize("p", PROGRAM_SETTINGS, ids=lambda p: p.name)
def test_values_have_the_documented_lua_type(p):
    expected = {"boolean": "boolean", "integer": "integer", "number": "float"}.get(
        p.type, "string")
    assert _run(f"local v = opensak.program_settings().{p.name}\n"
                "print(math.type(v) or type(v))") == [expected]


def test_an_invalid_stored_value_comes_back_corrected():
    get_store().set("display.coord_format", "nonsense")
    get_store().set("display.use_miles", "true")
    values = _dump()
    assert (values["coord_format"], values["use_miles"]) == ("dmm", "true")


def test_private_settings_are_not_visible():
    secret = "do-not-show"
    store = get_store()
    for key in ("pq_email.host", "pq_email.username", "paths.last_import_dir",
                "databases.active", "databases.dir", "backup.dir",
                "display.map_api_keys", "user.gc_home_location"):
        store.set(key, secret)
    store.set("search.where_history", [secret])
    store.set("macros.approvals", [{"macro": secret}])
    assert secret not in "\n".join(_run(DUMP))


def test_the_allowlist_changes_only_on_purpose():
    # The keys are macro API: removing or renaming one breaks macros, and a
    # new one must not hold private data.
    assert set(read_program_settings()) == {
        "gc_username", "gc_finder_id", "use_miles", "coord_format", "date_format",
        "language", "theme", "text_size", "icon_set", "distance_method",
        "decode_hints", "map_provider", "map_enabled", "map_max_caches",
        "map_labels", "map_clustering", "map_cluster_radius",
        "map_separation_radius_km", "map_nearby_radius_km", "map_nearby_max_caches",
    }


def test_a_change_in_settings_applies_to_the_next_call():
    assert _dump()["use_miles"] == "false"
    get_settings().use_miles = True
    assert _dump()["use_miles"] == "true"


def test_changing_the_table_changes_no_setting():
    assert _run("opensak.program_settings().use_miles = true\n"
                "print(opensak.program_settings().use_miles)") == ["false"]
    assert get_settings().use_miles is False


def test_coord_format_and_distance_method_fit_the_coords_functions():
    get_settings().coord_format = CoordFormat.DD
    get_settings().distance_method = "vincenty"
    out = _run("local s = opensak.program_settings()\n"
               "print(opensak.coords.format(47.5, 8.5, s.coord_format)\n"
               "      == opensak.coords.format(47.5, 8.5, 'dd'))\n"
               "print(opensak.coords.distance(47, 8, 48, 9, s.distance_method)\n"
               "      == opensak.coords.distance(47, 8, 48, 9, 'vincenty'))")
    assert out == ["true", "true"]


def test_works_headless():
    get_settings().use_miles = True
    assert _dump(HeadlessHost())["use_miles"] == "true"


def test_registered_in_api_6_without_permission():
    func = next(f for f in API if f.name == "program_settings")
    assert func.since == 6 <= API_VERSION
    assert func.flag is None


def test_the_documented_example_runs():
    func = next(f for f in API if f.name == "program_settings")
    assert _run(func.example)[0].endswith(" km")
    get_settings().use_miles = True
    assert _run(func.example)[0].endswith(" mi")


def test_every_key_is_in_the_docs_and_the_stub():
    markdown, compact, stub = render_api_markdown(), render_api_compact(), render_lua_stub()
    assert "---@class opensak.ProgramSettings" in stub
    assert "---@return opensak.ProgramSettings" in stub
    for p in PROGRAM_SETTINGS:
        assert f"| `{p.name}` |" in markdown
        assert f"- `{p.name}` (" in compact
        assert f"---@field {p.name} {p.type} " in stub
