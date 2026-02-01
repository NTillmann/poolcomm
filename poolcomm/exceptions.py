"""Exceptions for PoolComm API."""


class PoolCommError(Exception):
    """Base exception for PoolComm errors."""


class AuthenticationError(PoolCommError):
    """Failed to authenticate with PoolComm."""


class SessionExpiredError(PoolCommError):
    """Session has expired, re-authentication required."""


class ParseError(PoolCommError):
    """Failed to parse response from PoolComm."""

    def __init__(self, message: str, html: str | None = None):
        super().__init__(message)
        self.html = html


class UnitNotFoundError(PoolCommError):
    """Requested unit ID not found."""

    def __init__(self, unit_id: int):
        super().__init__(f"Unit {unit_id} not found")
        self.unit_id = unit_id


class NetworkError(PoolCommError):
    """Network communication error."""
