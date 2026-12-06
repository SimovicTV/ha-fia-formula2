"""Small, testable parser for FIA's legacy ASP.NET SignalR feed payloads."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

WEATHER_KEYS = {
    "airtemp": "air_temperature",
    "tracktemp": "track_temperature",
    "humidity": "humidity",
    "pressure": "pressure",
    "windspeed": "wind_speed",
    "winddir": "wind_direction",
    "rainfall": "rainfall",
}


def as_number(value: Any) -> float | int | None:
    """Convert a feed value to a numeric value without guessing units."""
    if value is None or value == "" or value == ".":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return int(number) if number.is_integer() else number


def parse_clock(value: Any) -> int | None:
    """Parse FIA HH:MM:SS (or MM:SS) time into seconds."""
    if not isinstance(value, str):
        return None
    try:
        parts = value.split(":")
        if len(parts) not in (2, 3):
            return None
        total = 0
        for part in parts:
            total = total * 60 + int(part)
        return total if total >= 0 else None
    except (TypeError, ValueError):
        return None


def _timestamp(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _value_object(value: Any) -> dict:
    if isinstance(value, dict):
        return value
    return {"Value": value} if value is not None else {}


def fresh_state() -> dict[str, Any]:
    """Return the initial coordinator state."""
    return {
        "connected": False,
        "last_message": None,
        "session_name": None,
        "session_status": None,
        "session_timestamp": None,
        "track_status": None,
        "track_status_code": None,
        "track_timestamp": None,
        "clock_running": None,
        "remaining_seconds": None,
        "remaining_timestamp": None,
        "remaining_received_monotonic": None,
        "race_name": None,
        "circuit": None,
        "round": None,
        "season": None,
        "country": None,
        "country_code": None,
        "date": None,
        "current_lap": None,
        "_lap_lines": {},
        "_leader_id": None,
        "weather": {key: None for key in WEATHER_KEYS.values()},
        "weather_timestamps": {},
        "last_error": None,
    }


def _is_newer(previous: str | None, current: str | None) -> bool:
    """Compare ISO-like FIA timestamps, accepting missing timestamps."""
    if not previous or not current:
        return True
    try:
        p = datetime.fromisoformat(previous.replace("Z", "+00:00"))
        c = datetime.fromisoformat(current.replace("Z", "+00:00"))
        if p.tzinfo is None:
            p = p.replace(tzinfo=timezone.utc)
        if c.tzinfo is None:
            c = c.replace(tzinfo=timezone.utc)
        return c >= p
    except ValueError:
        return current >= previous


def apply_race_details(state: dict, timestamp: Any, details: Any) -> tuple[bool, bool]:
    """Apply event/session metadata; return (changed, event_identity_changed)."""
    if not isinstance(details, dict):
        return False, False
    if not _is_newer(state.get("race_details_timestamp"), _timestamp(timestamp)):
        return False, False
    old_event = (
        state.get("season"),
        state.get("round"),
        state.get("race_name"),
        state.get("circuit"),
        state.get("country"),
    )
    old_session = state.get("session_name")
    metadata_changed = False
    for source, target in (
        ("Season", "season"),
        ("Round", "round"),
        ("Race", "race_name"),
        ("Circuit", "circuit"),
        ("Country", "country"),
        ("CountryCode", "country_code"),
        ("Date", "date"),
        ("Session", "session_name"),
    ):
        if source in details and state.get(target) != details[source]:
            state[target] = details[source]
            metadata_changed = True
    new_event = (
        state.get("season"),
        state.get("round"),
        state.get("race_name"),
        state.get("circuit"),
        state.get("country"),
    )
    event_known = all(value is not None for value in old_event[:4])
    event_changed = event_known and old_event != new_event
    session_changed = event_known and old_session is not None and old_session != state.get("session_name")
    state["race_details_timestamp"] = _timestamp(timestamp)
    # Initial metadata must notify the coordinator too; identity changes are
    # reported separately so first data does not clear already received feeds.
    return metadata_changed or event_changed or session_changed, event_changed or session_changed, event_changed


def _reset_session_values(state: dict, *, reset_weather: bool) -> None:
    """Clear values that must not leak from the previous session/event."""
    state["current_lap"] = None
    state["_lap_lines"] = {}
    state["_leader_id"] = None
    state["session_status"] = None
    state["session_timestamp"] = None
    state["track_status"] = None
    state["track_status_code"] = None
    state["track_timestamp"] = None
    state["clock_running"] = None
    state["remaining_seconds"] = None
    state["remaining_timestamp"] = None
    state["remaining_received_monotonic"] = None
    if reset_weather:
        state["weather"] = {key: None for key in WEATHER_KEYS.values()}
        state["weather_timestamps"] = {}


def _apply_race_details_to_state(state: dict, timestamp: Any, details: Any) -> bool:
    """Apply details and reset session-dependent values on an event switch."""
    changed, identity_changed, event_changed = apply_race_details(state, timestamp, details)
    if identity_changed:
        _reset_session_values(state, reset_weather=event_changed)
    return changed or identity_changed


def apply_weather_delta(state: dict, timestamp: Any, key: Any, value: Any) -> bool:
    """Update one Weather field, preserving all other known values."""
    target = WEATHER_KEYS.get(str(key).lower())
    if target is None:
        return False
    stamp = _timestamp(timestamp)
    previous = state["weather_timestamps"].get(target)
    if not _is_newer(previous, stamp):
        return False
    number = as_number(value)
    if number is None:
        return False
    state["weather"][target] = number
    if stamp:
        state["weather_timestamps"][target] = stamp
    return True


def _apply_time(state: dict, args: list, monotonic_now: float) -> bool:
    if len(args) < 3:
        return False
    timestamp, running, remaining = args[:3]
    if not _is_newer(state.get("remaining_timestamp"), _timestamp(timestamp)):
        return False
    seconds = parse_clock(remaining)
    if seconds is None or not isinstance(running, bool):
        return False
    state["clock_running"] = running
    state["remaining_seconds"] = seconds
    state["remaining_timestamp"] = _timestamp(timestamp)
    state["remaining_received_monotonic"] = monotonic_now
    return True


def _apply_session(state: dict, args: list) -> bool:
    if len(args) < 2:
        return False
    timestamp, value = args[:2]
    if not _is_newer(state.get("session_timestamp"), _timestamp(timestamp)):
        return False
    obj = _value_object(value)
    state["session_status"] = obj.get("Value")
    state["session_timestamp"] = _timestamp(timestamp)
    return True


def _apply_track(state: dict, args: list) -> bool:
    if len(args) < 2:
        return False
    timestamp, value = args[:2]
    if not _is_newer(state.get("track_timestamp"), _timestamp(timestamp)):
        return False
    obj = _value_object(value)
    state["track_status_code"] = str(obj.get("Value")) if obj.get("Value") is not None else None
    state["track_status"] = obj.get("Message") or obj.get("Value")
    state["track_timestamp"] = _timestamp(timestamp)
    return True


def _extract_lap(state: dict, line: Any, fallback_id: Any = None) -> bool:
    """Cache only numeric position/lap values to identify the current P1 line."""
    if not isinstance(line, dict):
        return False
    driver = line.get("driver")
    racing_number = driver.get("RacingNumber") if isinstance(driver, dict) else fallback_id
    if racing_number is None:
        return False

    line_id = str(racing_number)
    cache = state.setdefault("_lap_lines", {})
    cached = cache.setdefault(line_id, {})
    changed = False

    if line.get("Number") not in (None, "", "."):
        try:
            position = int(line["Number"])
        except (TypeError, ValueError):
            position = None
        if position is not None and cached.get("position") != position:
            cached["position"] = position
            changed = True
        if position == 1:
            state["_leader_id"] = line_id
        elif state.get("_leader_id") == line_id:
            state["_leader_id"] = None

    laps = line.get("laps")
    if isinstance(laps, dict):
        laps = laps.get("Value")
    lap_count = as_number(laps)
    if lap_count is not None and cached.get("laps") != int(lap_count):
        cached["laps"] = int(lap_count)
        changed = True

    leader_id = state.get("_leader_id")
    leader = cache.get(leader_id) if leader_id else None
    if leader and leader.get("position") == 1 and leader.get("laps") is not None:
        leader_laps = leader["laps"]
        if state.get("current_lap") != leader_laps:
            state["current_lap"] = leader_laps
            changed = True
    return changed


def _apply_data_payload(state: dict, payload: Any) -> bool:
    """Process only the non-driver metadata and leader lap counter."""
    if isinstance(payload, list):
        if len(payload) < 2:
            return False
        feed = payload[1] if isinstance(payload[1], dict) else {}
        lines = payload[2] if len(payload) > 2 else feed.get("lines", [])
        feed = deepcopy(feed)
        feed["lines"] = lines
    elif isinstance(payload, dict):
        feed = payload
    else:
        return False

    changed = False
    if feed.get("UpdateType") == "new":
        state["current_lap"] = None
        state["_lap_lines"] = {}
        state["_leader_id"] = None
        state["session_status"] = None
        state["session_timestamp"] = None
        state["track_status"] = None
        state["track_status_code"] = None
        state["track_timestamp"] = None
        state["clock_running"] = None
        state["remaining_seconds"] = None
        state["remaining_timestamp"] = None
        state["remaining_received_monotonic"] = None
        changed = True
    if feed.get("Session") and not state.get("session_name"):
        state["session_name"] = feed["Session"]
        changed = True

    lines = feed.get("lines")
    if isinstance(lines, dict):
        iterator = lines.items()
    elif isinstance(lines, list):
        iterator = ((None, line) for line in lines)
    else:
        iterator = ()
    for line_key, line in iterator:
        changed = _extract_lap(state, line, line_key) or changed
    return changed


def apply_snapshot(state: dict, snapshot: Any, monotonic_now: float) -> bool:
    """Apply the initial GetData2 response (R object)."""
    if not isinstance(snapshot, dict):
        return False
    changed = False
    if "data" in snapshot:
        changed = _apply_data_payload(state, snapshot["data"]) or changed
    if "racedetailsfeed" in snapshot:
        feed = snapshot["racedetailsfeed"]
        if isinstance(feed, list) and len(feed) >= 2:
            changed = _apply_race_details_to_state(state, feed[0], feed[1]) or changed
    if "sessionfeed" in snapshot:
        feed = snapshot["sessionfeed"]
        if isinstance(feed, list):
            changed = _apply_session(state, feed) or changed
    if "trackfeed" in snapshot:
        feed = snapshot["trackfeed"]
        if isinstance(feed, list):
            changed = _apply_track(state, feed) or changed
    if "timefeed" in snapshot and isinstance(snapshot["timefeed"], list):
        changed = _apply_time(state, snapshot["timefeed"], monotonic_now) or changed
    if "weatherfeed" in snapshot:
        feed = snapshot["weatherfeed"]
        if isinstance(feed, list) and len(feed) >= 2 and isinstance(feed[1], dict):
            for key, value in feed[1].items():
                changed = apply_weather_delta(state, feed[0], key, value) or changed
    return changed


def apply_hub_message(state: dict, message: dict, monotonic_now: float) -> bool:
    """Apply a classic SignalR persistentResponse message."""
    changed = False
    if isinstance(message.get("R"), dict):
        changed = apply_snapshot(state, message["R"], monotonic_now) or changed

    for item in message.get("M", []) or []:
        if not isinstance(item, dict):
            continue
        method = str(item.get("M", "")).lower()
        args = item.get("A", [])
        if not isinstance(args, list):
            continue
        if method == "weatherfeed" and len(args) >= 3:
            changed = apply_weather_delta(state, args[0], args[1], args[2]) or changed
        elif method == "timefeed":
            changed = _apply_time(state, args, monotonic_now) or changed
        elif method == "sessionfeed":
            changed = _apply_session(state, args) or changed
        elif method == "trackfeed":
            changed = _apply_track(state, args) or changed
        elif method == "racedetailsfeed" and len(args) >= 2:
            details_changed = _apply_race_details_to_state(state, args[0], args[1])
            changed = details_changed or changed
        elif method in ("data", "datafeed"):
            payload = args[2] if len(args) >= 3 else (args[1] if len(args) >= 2 else (args[0] if args else None))
            changed = _apply_data_payload(state, payload) or changed

    if message.get("M") or message.get("R"):
        state["last_message"] = datetime.now(timezone.utc).isoformat()
    return changed
