"""One place that says what time it is on campus.

Times are stored as naive local times in the campus time zone,
America/Chicago, the same zone spike S-01 asked Open-Meteo for (P2 section 8).
Tests replace ``now`` to move time forward without waiting.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

CAMPUS_TZ = ZoneInfo("America/Chicago")


def now() -> datetime:
    return datetime.now(CAMPUS_TZ).replace(tzinfo=None, microsecond=0)
