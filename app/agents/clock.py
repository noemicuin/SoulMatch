"""Local time for the persona agent, from the timezone the user's browser reports.

The browser sends an IANA timezone name (for example ``America/New_York``). Only names the
timezone database knows are accepted. Anything else means no time is given to the agent.
"""

from datetime import UTC, datetime
from functools import lru_cache
from zoneinfo import ZoneInfo, available_timezones

MAX_TZ_LENGTH = 64


@lru_cache(maxsize=1)
def _known_zones() -> frozenset[str]:
    return frozenset(available_timezones())


def valid_timezone(name: object) -> str | None:
    """Return ``name`` if it is a known timezone, else None."""
    if not isinstance(name, str) or not name or len(name) > MAX_TZ_LENGTH:
        return None
    return name if name in _known_zones() else None


def part_of_day(hour: int) -> str:
    if 5 <= hour < 8:
        return "early morning"
    if 8 <= hour < 12:
        return "morning"
    if 12 <= hour < 17:
        return "afternoon"
    if 17 <= hour < 21:
        return "evening"
    return "late night"


def part_of_week(weekday: int) -> str:
    """``weekday`` is 0 for Monday through 6 for Sunday."""
    if weekday == 0:
        return "start of the week"
    if weekday in (1, 2, 3):
        return "midweek"
    if weekday == 4:
        return "end of the week"
    return "weekend"


def describe_local_time(tz_name: object, now: datetime | None = None) -> str:
    """For example "Tuesday 9:42 PM (late night, midweek)". Empty when the timezone is unknown."""
    zone = valid_timezone(tz_name)
    if zone is None:
        return ""
    local = (now or datetime.now(UTC)).astimezone(ZoneInfo(zone))
    clock = local.strftime("%I:%M %p").lstrip("0")
    return f"{local.strftime('%A')} {clock} ({part_of_day(local.hour)}, {part_of_week(local.weekday())})"
