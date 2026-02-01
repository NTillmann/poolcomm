"""Data models for PoolComm API."""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class UnitType(Enum):
    """Pool controller type."""
    POOL_CONTROLLER = "PoolController"
    UNKNOWN = "Unknown"


@dataclass
class PoolReading:
    """A single pool reading at a point in time."""
    
    timestamp: datetime
    ph: float
    orp: int
    ph_tank_low: bool = False
    orp_tank_low: bool = False
    ph_overfeed: bool = False
    orp_overfeed: bool = False
    no_flow: bool = False
    service_request: bool = False
    warning: str | None = None
    warning_sent: bool = False

    @property
    def has_warning(self) -> bool:
        """Check if there's an active warning."""
        if not self.warning:
            return False
        return self.warning.lower() not in ("no warning", "")

    @property
    def has_any_issue(self) -> bool:
        """Check if any issue flags are set."""
        return any([
            self.ph_tank_low,
            self.orp_tank_low,
            self.ph_overfeed,
            self.orp_overfeed,
            self.no_flow,
            self.service_request,
            self.has_warning,
        ])


@dataclass
class WarningThresholds:
    """Warning threshold configuration for a pool unit."""
    
    ph_min: float
    ph_max: float
    ph_delay_minutes: int
    orp_min: int
    orp_max: int
    orp_delay_minutes: int
    ph_setpoint: float
    orp_setpoint: int


@dataclass
class PoolUnit:
    """A pool unit/controller."""
    
    unit_id: int
    name: str
    serial: str | None = None
    unit_type: UnitType = UnitType.UNKNOWN
    version: int | None = None
    
    # Location
    address: str | None = None
    address2: str | None = None
    city: str | None = None
    state: str | None = None
    zip_code: str | None = None
    country: str | None = None
    timezone: str | None = None
    daylight_savings: bool = True
    
    # Status
    last_warning: datetime | None = None
    thresholds: WarningThresholds | None = None

    @property
    def full_address(self) -> str:
        """Format full address string."""
        parts = [self.address]
        if self.address2:
            parts.append(self.address2)
        if self.city or self.state or self.zip_code:
            city_line = ", ".join(filter(None, [self.city, self.state]))
            if self.zip_code:
                city_line += f" {self.zip_code}"
            parts.append(city_line)
        return "\n".join(filter(None, parts))


@dataclass
class Alarm:
    """A warning alarm event."""
    
    timestamp: datetime
    description: str
    unit_id: int
