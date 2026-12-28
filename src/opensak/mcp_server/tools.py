"""
src/opensak/mcp_server/tools.py — the tools `opensak mcp` offers.

Read tools (always):
  list_databases, list_saved_filters, search_caches, get_cache, get_stats.
Write tools (only with --allow-write; not even listed otherwise):
  set_corrected_coordinates, set_user_note, set_user_flag.

Searches use OpenSAK's filter engine (opensak.filters.engine), so a saved
filter and the simple criteria select exactly the caches OpenSAK would.
Results are kept small, because they go into the model's context: a search
returns one compact row per cache and pages through long results; the full
listing, logs and waypoints of a cache come from get_cache.

Tool names, descriptions and messages are English on purpose: they are read
by the model, not shown to the user.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any, Optional

from opensak.mcp_server.databases import Databases
from opensak.mcp_server.protocol import Tool, ToolError

logger = logging.getLogger(__name__)

SEARCH_DEFAULT_LIMIT = 50
SEARCH_MAX_LIMIT = 500
LOGS_DEFAULT = 5
LOGS_MAX = 50
DESCRIPTION_DEFAULT_CHARS = 20_000
LOG_TEXT_MAX_CHARS = 4_000
SET_FLAG_MAX_CODES = 10_000

# Where corrected coordinates set through MCP come from (UserNote.corrected_source, #1140).
CORRECTED_SOURCE = "mcp"


# ── Argument helpers ────────────────────────────────────────────────────────

def _str(args: dict[str, Any], key: str, required: bool = False) -> Optional[str]:
    value = args.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise ToolError(f"{key} is required")
        return None
    if not isinstance(value, str):
        raise ToolError(f"{key} must be a string")
    return value.strip()


def _num(args: dict[str, Any], key: str, low: float, high: float) -> Optional[float]:
    value = args.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ToolError(f"{key} must be a number")
    if not low <= value <= high:
        raise ToolError(f"{key} must be between {low:g} and {high:g}")
    return float(value)


def _int(args: dict[str, Any], key: str, default: int, low: int, high: int) -> int:
    value = args.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ToolError(f"{key} must be an integer")
    if not low <= value <= high:
        raise ToolError(f"{key} must be between {low} and {high}")
    return value


def _bool(args: dict[str, Any], key: str) -> Optional[bool]:
    value = args.get(key)
    if value is None:
        return None
    if not isinstance(value, bool):
        raise ToolError(f"{key} must be true or false")
    return value


def _str_list(args: dict[str, Any], key: str) -> Optional[list[str]]:
    value = args.get(key)
    if value is None:
        return None
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ToolError(f"{key} must be a list of strings")
    cleaned = [v.strip() for v in value if v.strip()]
    return cleaned or None


def _gc_code(args: dict[str, Any], key: str = "gc_code") -> str:
    code = _str(args, key, required=True)
    assert code is not None
    return code.upper()


def _iso(value: Any) -> Optional[str]:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return None


def _round(value: Optional[float], digits: int) -> Optional[float]:
    return None if value is None else round(float(value), digits)


def _coords_text(lat: Optional[float], lon: Optional[float]) -> Optional[str]:
    if lat is None or lon is None:
        return None
    from opensak.coords import FORMAT_DMM, format_coords
    return format_coords(lat, lon, FORMAT_DMM)


def _parse_coordinates(args: dict[str, Any]) -> tuple[float, float]:
    """latitude + longitude, or coordinates as text in any format OpenSAK
    reads (DMM, DMS, DD, UTM, MGRS, Swiss grid, …)."""
    text = _str(args, "coordinates")
    lat = _num(args, "latitude", -90, 90)
    lon = _num(args, "longitude", -180, 180)
    if text is not None:
        if lat is not None or lon is not None:
            raise ToolError("give either coordinates or latitude/longitude, not both")
        from opensak.coord_formats import parse_any
        parsed = parse_any(text)
        if parsed is None:
            raise ToolError(f"cannot read the coordinates {text!r} — give e.g. "
                            "'N 47° 22.123 E 008° 32.456' or latitude/longitude")
        return parsed[0], parsed[1]
    if lat is None or lon is None:
        raise ToolError("give coordinates, or both latitude and longitude")
    return lat, lon


def _html_to_text(html: str) -> str:
    """The readable text of a cache description."""
    if "<" not in html:
        return html.strip()
    try:
        import lxml.html
        root = lxml.html.fragment_fromstring(html, create_parent="div")
    except Exception:
        return html.strip()
    for element in root.iter():
        if element.tag in ("br", "p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"):
            element.tail = "\n" + (element.tail or "")
    lines = (line.strip() for line in root.text_content().splitlines())
    text = "\n".join(lines)
    while "\n\n\n" in text:
        text = text.replace("\n\n\n", "\n\n")
    return text.strip()


def _clip(text: Optional[str], limit: int) -> tuple[Optional[str], bool]:
    if text is None or len(text) <= limit:
        return text, False
    return text[:limit] + " …", True


# ── Tools ───────────────────────────────────────────────────────────────────

_DATABASE = {
    "type": "string",
    "description": "Database name from list_databases. Default: the server's database.",
}


class OpenSakTools:
    """The tools, bound to the databases they may use."""

    def __init__(self, databases: Databases, allow_write: bool = False):
        self.databases = databases
        self.allow_write = allow_write

    def tools(self) -> list[Tool]:
        tools = [
            Tool(
                "list_databases", "List databases",
                "List OpenSAK's geocache databases. The one marked default is used "
                "when a tool gets no database.",
                {"type": "object", "properties": {}},
                self.list_databases,
            ),
            Tool(
                "list_saved_filters", "List saved filters",
                "List the filters saved in OpenSAK. Their names can be used as "
                "saved_filter in search_caches.",
                {"type": "object", "properties": {}},
                self.list_saved_filters,
            ),
            Tool(
                "search_caches", "Search caches",
                "Search the caches of a database. All criteria are combined with AND; "
                "saved_filter applies a filter saved in OpenSAK first. Returns one "
                "compact row per cache (coordinates are the corrected ones when the "
                "cache has them), sorted by distance from the database's centre unless "
                "sort or near says otherwise, and has_more; use offset to page. total "
                "is the number of matches when it was counted anyway, else null; ask "
                "for it with include_total (slower on large databases). "
                "Use get_cache for a cache's description, hint, logs and waypoints. "
                "Cache type and container names are those get_stats lists "
                "(e.g. 'Traditional Cache', 'Unknown Cache', 'Micro').",
                {
                    "type": "object",
                    "properties": {
                        "database": _DATABASE,
                        "saved_filter": {"type": "string",
                                         "description": "Name of a saved filter to apply."},
                        "text": {"type": "string",
                                 "description": "Text the cache name or GC code contains."},
                        "gc_codes": {"type": "array", "items": {"type": "string"},
                                     "description": "Only these GC codes."},
                        "cache_types": {"type": "array", "items": {"type": "string"}},
                        "containers": {"type": "array", "items": {"type": "string"}},
                        "difficulty_min": {"type": "number", "minimum": 1, "maximum": 5},
                        "difficulty_max": {"type": "number", "minimum": 1, "maximum": 5},
                        "terrain_min": {"type": "number", "minimum": 1, "maximum": 5},
                        "terrain_max": {"type": "number", "minimum": 1, "maximum": 5},
                        "found": {"type": "boolean",
                                  "description": "true: only caches the user found; "
                                                 "false: only those not found."},
                        "available_only": {"type": "boolean",
                                           "description": "Leave out disabled and archived caches."},
                        "user_flag": {"type": "boolean"},
                        "corrected": {"type": "boolean",
                                      "description": "true: only caches with corrected "
                                                     "coordinates (solved); false: only without."},
                        "country": {"type": "string"},
                        "state": {"type": "string"},
                        "owner": {"type": "string", "description": "Text the owner name contains."},
                        "near": {
                            "type": "object",
                            "description": "Only caches within radius_km of this point; "
                                           "results are then sorted by distance from it.",
                            "properties": {
                                "latitude": {"type": "number", "minimum": -90, "maximum": 90},
                                "longitude": {"type": "number", "minimum": -180, "maximum": 180},
                                "radius_km": {"type": "number", "exclusiveMinimum": 0},
                            },
                            "required": ["latitude", "longitude", "radius_km"],
                        },
                        "sort": {"type": "string",
                                 "description": "Sort field, e.g. name, gc_code, difficulty, "
                                                "terrain, distance (from the database's centre), "
                                                "hidden_date, favorite_points, found_date."},
                        "descending": {"type": "boolean"},
                        "limit": {"type": "integer", "minimum": 1, "maximum": SEARCH_MAX_LIMIT,
                                  "default": SEARCH_DEFAULT_LIMIT},
                        "offset": {"type": "integer", "minimum": 0, "default": 0},
                        "include_total": {"type": "boolean", "default": False,
                                          "description": "Count all matches."},
                    },
                },
                self.search_caches,
            ),
            Tool(
                "get_cache", "Get cache details",
                "Everything OpenSAK has on one cache: listing, decoded hint, attributes, "
                "waypoints, corrected coordinates, user note, trackables and the most "
                "recent logs.",
                {
                    "type": "object",
                    "properties": {
                        "gc_code": {"type": "string", "description": "e.g. GC12345"},
                        "database": _DATABASE,
                        "logs": {"type": "integer", "minimum": 0, "maximum": LOGS_MAX,
                                 "default": LOGS_DEFAULT,
                                 "description": "How many recent logs to include."},
                        "description_format": {"type": "string", "enum": ["text", "html"],
                                               "default": "text"},
                        "max_description_chars": {"type": "integer", "minimum": 0,
                                                  "default": DESCRIPTION_DEFAULT_CHARS},
                    },
                    "required": ["gc_code"],
                },
                self.get_cache,
            ),
            Tool(
                "get_stats", "Database statistics",
                "Counts for a database: caches found / not found, available / disabled "
                "/ archived, solved (corrected), flagged, and per cache type and container.",
                {"type": "object", "properties": {"database": _DATABASE}},
                self.get_stats,
            ),
        ]
        if self.allow_write:
            tools += self._write_tools()
        return tools

    def _write_tools(self) -> list[Tool]:
        return [
            Tool(
                "set_corrected_coordinates", "Set corrected coordinates",
                "Set a cache's corrected coordinates (e.g. a solved mystery's final), "
                "or remove them with clear = true. Coordinates as text in any common "
                "format, or latitude/longitude in decimal degrees. Fails while the "
                "database is open in OpenSAK.",
                {
                    "type": "object",
                    "properties": {
                        "gc_code": {"type": "string"},
                        "coordinates": {"type": "string",
                                        "description": "e.g. 'N 47° 22.123 E 008° 32.456'"},
                        "latitude": {"type": "number", "minimum": -90, "maximum": 90},
                        "longitude": {"type": "number", "minimum": -180, "maximum": 180},
                        "clear": {"type": "boolean"},
                        "database": _DATABASE,
                    },
                    "required": ["gc_code"],
                },
                self.set_corrected_coordinates, read_only=False,
            ),
            Tool(
                "set_user_note", "Set user note",
                "Replace a cache's user note, or append to it with append = true. "
                "Fails while the database is open in OpenSAK.",
                {
                    "type": "object",
                    "properties": {
                        "gc_code": {"type": "string"},
                        "note": {"type": "string"},
                        "append": {"type": "boolean", "default": False},
                        "database": _DATABASE,
                    },
                    "required": ["gc_code", "note"],
                },
                self.set_user_note, read_only=False, destructive=True, idempotent=False,
            ),
            Tool(
                "set_user_flag", "Set user flag",
                "Set or clear the user flag on caches. Fails while the database is "
                "open in OpenSAK.",
                {
                    "type": "object",
                    "properties": {
                        "gc_codes": {"type": "array", "items": {"type": "string"},
                                     "maxItems": SET_FLAG_MAX_CODES},
                        "flagged": {"type": "boolean"},
                        "database": _DATABASE,
                    },
                    "required": ["gc_codes", "flagged"],
                },
                self.set_user_flag, read_only=False,
            ),
        ]

    # ── Read tools ──────────────────────────────────────────────────────────

    def list_databases(self, args: dict[str, Any]) -> dict[str, Any]:
        try:
            default = self.databases.default()
        except ToolError:
            default = None
        rows = []
        for db in self.databases.listed():
            modified = db.modified if db.exists else None
            rows.append({
                "name": db.name,
                "default": default is not None and db.path == default.path,
                "exists": db.exists,
                "size_mb": round(db.size_mb, 1),
                "modified": _iso(modified),
            })
        return {"databases": rows, "write_tools": self.allow_write}

    def list_saved_filters(self, args: dict[str, Any]) -> dict[str, Any]:
        from opensak.filters.engine import FilterProfile

        names = []
        for path in FilterProfile.list_profiles():
            try:
                names.append(FilterProfile.load(path).name)
            except Exception:
                logger.warning("mcp: cannot read saved filter %s", path, exc_info=True)
        return {"saved_filters": sorted(names, key=str.casefold)}

    def search_caches(self, args: dict[str, Any]) -> dict[str, Any]:
        from opensak.filters.engine import (
            AvailableFilter, CacheTypeFilter, ContainerFilter, CountryFilter,
            DifficultyFilter, DistanceFilter, FilterSet, FoundFilter,
            GcCodeFilter, HasCorrectedFilter, NameFilter, NoCorrectedFilter,
            NotFoundFilter, OwnerFilter, SortSpec, StateFilter, TerrainFilter,
            UserFlagFilter, apply_filters_auto, is_sort_field,
        )

        limit = _int(args, "limit", SEARCH_DEFAULT_LIMIT, 1, SEARCH_MAX_LIMIT)
        offset = _int(args, "offset", 0, 0, 10**9)
        filters = FilterSet()
        sort: Optional[SortSpec] = None

        saved = _str(args, "saved_filter")
        if saved is not None:
            from opensak.cli.common import Fail, load_saved_filter
            try:
                profile = load_saved_filter(saved)
            except Fail as exc:
                raise ToolError(str(exc)) from None
            filters.add(profile.filterset)
            sort = profile.sort

        text = _str(args, "text")
        if text is not None:
            filters.add(FilterSet("OR").add(NameFilter(text)).add(GcCodeFilter(text)))
        codes = _str_list(args, "gc_codes")
        if codes is not None:
            filters.add(GcCodeFilter(";".join(c.upper() for c in codes), op="in_list"))
        types = _str_list(args, "cache_types")
        if types is not None:
            filters.add(CacheTypeFilter(types))
        containers = _str_list(args, "containers")
        if containers is not None:
            filters.add(ContainerFilter(containers))
        d_min, d_max = _num(args, "difficulty_min", 1, 5), _num(args, "difficulty_max", 1, 5)
        if d_min is not None or d_max is not None:
            filters.add(DifficultyFilter(d_min or 1.0, d_max or 5.0))
        t_min, t_max = _num(args, "terrain_min", 1, 5), _num(args, "terrain_max", 1, 5)
        if t_min is not None or t_max is not None:
            filters.add(TerrainFilter(t_min or 1.0, t_max or 5.0))
        found = _bool(args, "found")
        if found is not None:
            filters.add(FoundFilter() if found else NotFoundFilter())
        if _bool(args, "available_only"):
            filters.add(AvailableFilter())
        flagged = _bool(args, "user_flag")
        if flagged is not None:
            filters.add(UserFlagFilter(flagged))
        corrected = _bool(args, "corrected")
        if corrected is not None:
            filters.add(HasCorrectedFilter() if corrected else NoCorrectedFilter())
        for key, cls in (("country", CountryFilter), ("state", StateFilter)):
            value = _str(args, key)
            if value is not None:
                filters.add(cls(value, op="equals"))
        owner = _str(args, "owner")
        if owner is not None:
            filters.add(OwnerFilter(owner))

        near = args.get("near")
        center: Optional[tuple[float, float]] = None
        if near is not None:
            if not isinstance(near, dict):
                raise ToolError("near must be an object with latitude, longitude, radius_km")
            lat = _num(near, "latitude", -90, 90)
            lon = _num(near, "longitude", -180, 180)
            radius = _num(near, "radius_km", 0, 40_100)
            if lat is None or lon is None or not radius:
                raise ToolError("near needs latitude, longitude and radius_km > 0")
            center = (lat, lon)
            filters.add(DistanceFilter(lat, lon, op="at_most", dist1_km=radius))

        include_total = bool(_bool(args, "include_total"))
        sort_field = _str(args, "sort")
        if sort_field is not None:
            if not is_sort_field(sort_field):
                raise ToolError(f"unknown sort field {sort_field!r}")
            sort = SortSpec(sort_field, not bool(_bool(args, "descending")))
        elif sort is not None and _bool(args, "descending") is not None:
            sort = SortSpec(sort.field, not _bool(args, "descending"))
        elif sort is None:
            # Sorted in SQL, so a page doesn't need every match loaded.
            sort = SortSpec("distance", not bool(_bool(args, "descending")))

        with self.databases.reading(args.get("database")) as (db, session):
            # One row more than the page tells whether there are more. The
            # engine pushes the LIMIT into SQL when the filters and the sort
            # allow it; a search near a point needs every match to sort them.
            wanted = None if (include_total or center is not None) else offset + limit + 1
            try:
                caches = apply_filters_auto(session, filters, sort, limit=wanted,
                                            push_limit=wanted is not None)
            except ValueError as exc:
                raise ToolError(f"invalid search: {exc}") from None
            total = len(caches) if wanted is None or len(caches) < wanted else None
            distances: dict[int, float] = {}
            if center is not None:
                distances = _distances_from(center, caches)
                if sort_field is None:
                    caches = sorted(caches, key=lambda c: distances.get(c.id, 0.0))
            page = caches[offset:offset + limit]
            corrected_coords = _corrected_coords(session, [c.id for c in page])
            rows = [_summary(c, corrected_coords.get(c.id), distances.get(c.id), center)
                    for c in page]
        return {
            "database": db.name,
            "total": total,
            "offset": offset,
            "returned": len(rows),
            "has_more": len(caches) > offset + limit,
            "caches": rows,
        }

    def get_cache(self, args: dict[str, Any]) -> dict[str, Any]:
        from sqlalchemy.orm import selectinload

        from opensak.db.models import Cache, Log

        code = _gc_code(args)
        log_count = _int(args, "logs", LOGS_DEFAULT, 0, LOGS_MAX)
        fmt = _str(args, "description_format") or "text"
        if fmt not in ("text", "html"):
            raise ToolError("description_format must be 'text' or 'html'")
        max_chars = _int(args, "max_description_chars", DESCRIPTION_DEFAULT_CHARS, 0, 10**7)

        with self.databases.reading(args.get("database")) as (db, session):
            cache = (session.query(Cache)
                     .options(selectinload(Cache.waypoints), selectinload(Cache.attributes),
                              selectinload(Cache.trackables), selectinload(Cache.user_note))
                     .filter(Cache.gc_code == code)
                     .one_or_none())
            if cache is None:
                raise ToolError(f"{code} is not in database {db.name!r}")
            logs = (session.query(Log).filter(Log.cache_id == cache.id)
                    .order_by(Log.log_date.desc(), Log.id.desc())
                    .limit(log_count).all()) if log_count else []
            return {"database": db.name, **_details(cache, logs, fmt, max_chars)}

    def get_stats(self, args: dict[str, Any]) -> dict[str, Any]:
        from sqlalchemy import text

        with self.databases.reading(args.get("database")) as (db, session):
            row = session.execute(text(
                "SELECT COUNT(*),"
                " COALESCE(SUM(found = 1), 0),"
                " COALESCE(SUM(archived = 1), 0),"
                " COALESCE(SUM(archived = 0 AND available = 0), 0),"
                " COALESCE(SUM(archived = 0 AND available = 1), 0),"
                " COALESCE(SUM(user_flag = 1), 0)"
                " FROM caches")).one()
            solved = session.execute(text(
                "SELECT COUNT(*) FROM user_notes WHERE is_corrected = 1")).scalar_one()

            def grouped(column: str) -> dict[str, int]:
                rows = session.execute(text(
                    f"SELECT COALESCE({column}, ''), COUNT(*) FROM caches "
                    f"GROUP BY 1 ORDER BY 2 DESC"))
                return {str(name) or "(none)": int(count) for name, count in rows}

            by_type, by_container = grouped("cache_type"), grouped("container")
        total, found, archived, disabled, available, flagged = (int(v) for v in row)
        return {
            "database": db.name,
            "caches": total,
            "found": found,
            "not_found": total - found,
            "available": available,
            "disabled": disabled,
            "archived": archived,
            "corrected": int(solved),
            "user_flagged": flagged,
            "by_type": by_type,
            "by_container": by_container,
        }

    # ── Write tools ─────────────────────────────────────────────────────────

    def set_corrected_coordinates(self, args: dict[str, Any]) -> dict[str, Any]:
        from opensak.db.corrected_coords import set_corrected_coords
        from opensak.utils.types import GcCode

        code = _gc_code(args)
        if _bool(args, "clear"):
            if any(args.get(k) is not None for k in ("coordinates", "latitude", "longitude")):
                raise ToolError("give either clear = true or coordinates, not both")
            lat: Optional[float] = None
            lon: Optional[float] = None
        else:
            lat, lon = _parse_coordinates(args)
        with self.databases.writing(args.get("database")) as db:
            if not set_corrected_coords(GcCode(code), lat, lon, source=CORRECTED_SOURCE):
                raise ToolError(f"{code} is not in database {db.name!r}")
        return {
            "database": db.name,
            "gc_code": code,
            "corrected": lat is not None,
            "latitude": lat,
            "longitude": lon,
            "coordinates": _coords_text(lat, lon),
        }

    def set_user_note(self, args: dict[str, Any]) -> dict[str, Any]:
        from opensak.db.database import get_session
        from opensak.db.models import Cache, UserNote

        code = _gc_code(args)
        note = args.get("note")
        if not isinstance(note, str):
            raise ToolError("note must be a string")
        append = bool(_bool(args, "append"))
        with self.databases.writing(args.get("database")) as db:
            with get_session() as session:
                cache = session.query(Cache).filter(Cache.gc_code == code).one_or_none()
                if cache is None:
                    raise ToolError(f"{code} is not in database {db.name!r}")
                row = cache.user_note
                if row is None:
                    row = UserNote(cache_id=cache.id)
                    session.add(row)
                old = row.note or ""
                row.note = (old + ("\n" if old else "") + note) if append else note
                result = row.note
        return {"database": db.name, "gc_code": code, "note": result}

    def set_user_flag(self, args: dict[str, Any]) -> dict[str, Any]:
        from opensak.db.user_flags import set_user_flag

        codes = _str_list(args, "gc_codes")
        if not codes:
            raise ToolError("gc_codes must name at least one cache")
        if len(codes) > SET_FLAG_MAX_CODES:
            raise ToolError(f"at most {SET_FLAG_MAX_CODES} GC codes per call")
        flagged = _bool(args, "flagged")
        if flagged is None:
            raise ToolError("flagged is required")
        with self.databases.writing(args.get("database")) as db:
            changed = set_user_flag([c.upper() for c in codes], flagged)
        return {"database": db.name, "flagged": flagged, "changed": changed}


# ── Rows ────────────────────────────────────────────────────────────────────

def _distances_from(center: tuple[float, float], caches: list) -> dict[int, float]:
    from opensak.filters.engine import distance_km_batch

    if not caches:
        return {}
    values = distance_km_batch(center[0], center[1],
                               [c.latitude for c in caches], [c.longitude for c in caches])
    return {c.id: float(d) for c, d in zip(caches, values)}


def _corrected_coords(session: Any, cache_ids: list[int]) -> dict[int, tuple[float, float]]:
    from opensak.db.models import UserNote

    if not cache_ids:
        return {}
    rows = (session.query(UserNote.cache_id, UserNote.corrected_lat, UserNote.corrected_lon)
            .filter(UserNote.cache_id.in_(cache_ids), UserNote.is_corrected == True)  # noqa: E712
            .all())
    return {cid: (lat, lon) for cid, lat, lon in rows if lat is not None and lon is not None}


def _summary(cache: Any, corrected: Optional[tuple[float, float]],
             distance: Optional[float], center: Optional[tuple[float, float]]) -> dict[str, Any]:
    lat, lon = corrected if corrected else (cache.latitude, cache.longitude)
    row: dict[str, Any] = {
        "gc_code": cache.gc_code,
        "name": cache.name,
        "type": cache.cache_type,
        "container": cache.container,
        "difficulty": cache.difficulty,
        "terrain": cache.terrain,
        "latitude": _round(lat, 6),
        "longitude": _round(lon, 6),
        "corrected": corrected is not None,
        "found": bool(cache.found),
        "status": _status(cache),
        "owner": cache.owner_name or cache.placed_by,
        "country": cache.country,
        "state": cache.state,
        "favorite_points": cache.favorite_points,
        "user_flag": bool(cache.user_flag),
    }
    if center is not None:
        row["distance_km"] = _round(distance, 3)
    else:
        row["distance_km_from_centre"] = _round(cache.distance, 3)
    return row


def _status(cache: Any) -> str:
    if cache.archived:
        return "archived"
    return "available" if cache.available else "disabled"


def _details(cache: Any, logs: list, fmt: str, max_chars: int) -> dict[str, Any]:
    from opensak.hint_detect import split_hint

    note = cache.user_note
    corrected = bool(note and note.is_corrected
                     and note.corrected_lat is not None and note.corrected_lon is not None)
    descriptions = []
    for text, is_html in ((cache.short_description, cache.short_desc_html),
                          (cache.long_description, cache.long_desc_html)):
        if text:
            descriptions.append(_html_to_text(text) if (is_html and fmt == "text") else text)
    description, clipped = _clip("\n\n".join(descriptions), max_chars)
    hint = split_hint(cache.encoded_hints or "")[0] or None
    return {
        "gc_code": cache.gc_code,
        "name": cache.name,
        "url": cache.url,
        "type": cache.cache_type,
        "container": cache.container,
        "difficulty": cache.difficulty,
        "terrain": cache.terrain,
        "status": _status(cache),
        "premium_only": bool(cache.premium_only),
        "owner": cache.owner_name,
        "placed_by": cache.placed_by,
        "hidden_date": _iso(cache.hidden_date),
        "country": cache.country,
        "state": cache.state,
        "county": cache.county,
        "elevation_m": cache.elevation,
        "favorite_points": cache.favorite_points,
        "latitude": cache.latitude,
        "longitude": cache.longitude,
        "coordinates": _coords_text(cache.latitude, cache.longitude),
        "corrected_coordinates": {
            "latitude": note.corrected_lat,
            "longitude": note.corrected_lon,
            "coordinates": _coords_text(note.corrected_lat, note.corrected_lon),
            "source": note.corrected_source,
        } if corrected and note is not None else None,
        "found": bool(cache.found),
        "found_date": _iso(cache.found_date),
        "dnf": bool(cache.dnf),
        "user_flag": bool(cache.user_flag),
        "user_note": note.note if note is not None and note.note else None,
        "gc_note": cache.gc_note,
        "user_data": {f"user_data_{i}": v for i in range(1, 5)
                      if (v := getattr(cache, f"user_data_{i}"))},
        "hint": hint,
        "description": description,
        "description_truncated": clipped,
        "attributes": [{"id": a.attribute_id, "name": a.name, "on": bool(a.is_on)}
                       for a in cache.attributes],
        "waypoints": [{
            "prefix": w.prefix,
            "code": w.wp_code,
            "type": w.wp_type,
            "name": w.name,
            "latitude": w.latitude,
            "longitude": w.longitude,
            "coordinates": _coords_text(w.latitude, w.longitude),
            "description": w.description,
            "comment": w.comment,
        } for w in cache.waypoints],
        "trackables": [{"ref": t.ref, "name": t.name} for t in cache.trackables],
        "log_count": cache.log_count,
        "last_log_date": _iso(cache.last_log_date),
        "logs": [{
            "date": _iso(log.log_date),
            "type": log.log_type,
            "finder": log.finder,
            "text": _clip(log.text, LOG_TEXT_MAX_CHARS)[0],
        } for log in logs],
    }
