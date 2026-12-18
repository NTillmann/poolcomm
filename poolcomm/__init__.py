"""PoolComm API client library.

A Python library for accessing Hayward PoolComm pool controller data.

Example:
    async with PoolCommClient(username, password) as client:
        units = await client.get_units()
        reading = await client.get_latest_reading(units[0].unit_id)
        print(f"pH: {reading.ph}, ORP: {reading.orp}")
"""

from .client import PoolCommClient
from .exceptions import (
    AuthenticationError,
    NetworkError,
    ParseError,
    PoolCommError,
    SessionExpiredError,
    UnitNotFoundError,
)
from .models import (
    Alarm,
    PoolReading,
    PoolUnit,
    UnitType,
    WarningThresholds,
)

__version__ = "0.1.2"

__all__ = [
    # Client
    "PoolCommClient",
    # Models
    "Alarm",
    "PoolReading",
    "PoolUnit",
    "UnitType",
    "WarningThresholds",
    # Exceptions
    "PoolCommError",
    "AuthenticationError",
    "NetworkError",
    "ParseError",
    "SessionExpiredError",
    "UnitNotFoundError",
]
