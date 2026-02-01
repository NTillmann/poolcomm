"""Constants for PoolComm API."""

from datetime import datetime

BASE_URL = "https://www.poolcomm.com"
MOBILE_URL = f"{BASE_URL}/mobile"

LOGIN_URL = f"{MOBILE_URL}/login.aspx"
ACCOUNT_UNITS_URL = f"{MOBILE_URL}/AccountUnits.aspx"
UNIT_DETAIL_URL = f"{MOBILE_URL}/UnitDetail.aspx"
UNIT_LOG_URL = f"{MOBILE_URL}/UnitLog.aspx"

# Default polling interval (matches site's hourly data)
DEFAULT_POLL_INTERVAL_MINUTES = 15

# Session timeout (conservative estimate)
SESSION_TIMEOUT_MINUTES = 15


def format_datetime(dt: datetime) -> str:
    """Format datetime for PoolComm API (no leading zeros).
    
    Returns format like: 1/31/2026 2:05 AM
    """
    hour = dt.hour % 12
    if hour == 0:
        hour = 12
    ampm = "AM" if dt.hour < 12 else "PM"
    return f"{dt.month}/{dt.day}/{dt.year} {hour}:{dt.minute:02d} {ampm}"


# Backwards compat alias
DATE_FORMAT = format_datetime
