"""
src/opensak/macro/program_settings.py — the OpenSAK settings a macro can read
(#1492).

opensak.program_settings() returns the settings listed in PROGRAM_SETTINGS and
nothing else. opensak.json also holds data a macro has no business with (the
PQ e-mail account, folders, the database list, the macros' own approvals), so
this is an allowlist: a new setting stays hidden until it is added here.

The values come from AppSettings, not from the JSON file, so a setting the
user never changed has its default and an invalid value is corrected. The key
names are part of the macro API and independent of the keys in opensak.json.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

from opensak.config import get_language

if TYPE_CHECKING:
    from opensak.gui.settings import AppSettings

SettingValue = str | int | float | bool


@dataclass(frozen=True)
class ProgramSetting:
    """One key of opensak.program_settings(), with its documentation."""

    name: str
    # Lua Language Server type
    type: str
    description: str
    read: Callable[[AppSettings], SettingValue]


# A new key needs a new API version once a release has shipped the current
# one: add it to `changed` of program_settings in runtime.API.
PROGRAM_SETTINGS: tuple[ProgramSetting, ...] = (
    # -- Account
    ProgramSetting("gc_username", "string",
                   'The geocaching name ("" if not set).',
                   lambda s: s.gc_username.strip()),
    ProgramSetting("gc_finder_id", "string",
                   'The numeric finder ID as text ("" if not set).',
                   lambda s: s.gc_finder_id.strip()),
    # -- Display
    ProgramSetting("use_miles", "boolean",
                   "True to show distances in miles and elevations in feet, "
                   "false for km and metres. The API itself always uses km and "
                   "metres.",
                   lambda s: s.use_miles),
    ProgramSetting("coord_format", '"dd"|"dmm"|"dms"',
                   "Coordinate format, as `opensak.coords.format()` takes it.",
                   lambda s: s.coord_format.value),
    ProgramSetting("date_format", '"locale"|"dmy"|"mdy"|"ymd"',
                   'Date format: "locale" is the short date of the operating '
                   'system, "dmy" dd.mm.yyyy, "mdy" mm/dd/yyyy, "ymd" yyyy-mm-dd.',
                   lambda s: s.date_format.value),
    ProgramSetting("language", "string",
                   'Code of the display language, e.g. "en" or "de_CH".',
                   lambda s: get_language()),
    ProgramSetting("theme", "string",
                   '"auto" (follows the operating system), "light" or "dark".',
                   lambda s: s.theme),
    ProgramSetting("text_size", '"small"|"medium"|"large"',
                   "Text and icon size.",
                   lambda s: s.text_size.value),
    ProgramSetting("icon_set", '"official"|"classic"',
                   "Cache type icons: Geocaching.com's or OpenSAK's own.",
                   lambda s: s.icon_set),
    ProgramSetting("distance_method", '"haversine"|"vincenty"',
                   "How OpenSAK calculates the distance of the caches, as "
                   "`opensak.coords.distance()` takes it.",
                   lambda s: s.distance_method),
    ProgramSetting("decode_hints", "boolean",
                   "Whether hints are shown decoded.",
                   lambda s: s.default_decode_hints),
    # -- Map
    ProgramSetting("map_provider", "string",
                   'Web site that opens coordinates: "google" or "osm".',
                   lambda s: s.map_provider),
    ProgramSetting("map_enabled", "boolean",
                   "Whether the map shows the caches.",
                   lambda s: s.map_enabled),
    ProgramSetting("map_max_caches", "integer",
                   "Most caches on the map, nearest first (0 = no limit).",
                   lambda s: s.map_max_caches),
    ProgramSetting("map_labels", '"off"|"name"|"gc_code"',
                   "Label under each cache on the map.",
                   lambda s: s.map_labels),
    ProgramSetting("map_clustering", "boolean",
                   "Whether the map groups nearby caches.",
                   lambda s: s.map_clustering),
    ProgramSetting("map_cluster_radius", "integer",
                   "Radius of these groups in pixels.",
                   lambda s: s.map_cluster_radius),
    ProgramSetting("map_separation_radius_km", "number",
                   "Radius of the separation circles in km (0 = none).",
                   lambda s: s.map_separation_radius_km),
    ProgramSetting("map_nearby_radius_km", "number",
                   "Radius in km around the selected cache in which the map "
                   "shows other caches; saved per database, this is the active "
                   "one's.",
                   lambda s: s.map_nearby_radius_km),
    ProgramSetting("map_nearby_max_caches", "integer",
                   "Most caches shown in that radius; saved per database too.",
                   lambda s: s.map_nearby_max_caches),
)


def read_program_settings() -> dict[str, SettingValue]:
    """The current value of every setting in PROGRAM_SETTINGS."""
    from opensak.gui.settings import get_settings

    settings = get_settings()
    return {p.name: p.read(settings) for p in PROGRAM_SETTINGS}
