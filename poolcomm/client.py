"""PoolComm API client."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

import aiohttp

from .const import (
    ACCOUNT_UNITS_URL,
    LOGIN_URL,
    SESSION_TIMEOUT_MINUTES,
    UNIT_DETAIL_URL,
    UNIT_LOG_URL,
    format_datetime,
)
from .exceptions import (
    AuthenticationError,
    NetworkError,
    ParseError,
    SessionExpiredError,
    UnitNotFoundError,
)
from .models import Alarm, PoolReading, PoolUnit, WarningThresholds
from .parser import (
    extract_viewstate_tokens,
    form_field_names,
    parse_account_units,
    parse_alarms,
    parse_data_report,
    parse_login_error,
    parse_unit_detail,
    postback_targets,
)


def build_postback(
    html: str,
    fields: dict[str, str],
    event_target: str,
    optional: dict[str, str] | None = None,
) -> dict[str, str]:
    """Build the form data for a postback on the page ``html``.

    ``fields``, ``optional`` and ``event_target`` use the controls' own IDs
    (``txtMobilePW``); their full names are taken from the page, so a change in
    the site's naming scheme does not break the client. ``optional`` values are
    posted only for controls the page has: a value for a control the page lacks
    would be ignored by the server anyway.

    Raises:
        ParseError: The page has no control for one of ``fields`` or the target.
    """
    names = form_field_names(html)
    targets = postback_targets(html)
    present = {c: v for c, v in (optional or {}).items() if c in names}
    missing = [control for control in fields if control not in names]
    if event_target not in targets and event_target not in names:
        missing.append(event_target)
    if missing:
        raise ParseError(
            f"PoolComm page has no control {', '.join(missing)}; the site has changed",
            html,
        )
    return {
        **extract_viewstate_tokens(html),
        "__EVENTTARGET": targets.get(event_target)
        or names[event_target].replace(":", "$"),
        "__EVENTARGUMENT": "",
        **{names[control]: value for control, value in {**present, **fields}.items()},
    }


class PoolCommClient:
    """Async client for PoolComm API.
    
    Usage:
        async with PoolCommClient(username, password) as client:
            units = await client.get_units()
            reading = await client.get_latest_reading(units[0].unit_id)
    """
    
    def __init__(self, username: str, password: str) -> None:
        """Initialize client with credentials.
        
        Args:
            username: PoolComm username
            password: PoolComm password
        """
        self._username = username
        self._password = password
        self._session: aiohttp.ClientSession | None = None
        self._authenticated = False
        self._last_auth_time: datetime | None = None
        self._lock = asyncio.Lock()
    
    async def __aenter__(self) -> PoolCommClient:
        """Enter async context."""
        self._session = aiohttp.ClientSession()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Exit async context and close session."""
        if self._session:
            await self._session.close()
            self._session = None
        self._authenticated = False
    
    async def _ensure_session(self) -> aiohttp.ClientSession:
        """Ensure we have an active session."""
        if self._session is None:
            self._session = aiohttp.ClientSession()
        return self._session
    
    async def _ensure_authenticated(self) -> None:
        """Ensure we're authenticated, login if needed."""
        async with self._lock:
            # Check if session might have expired
            if self._authenticated and self._last_auth_time:
                elapsed = datetime.now() - self._last_auth_time
                if elapsed > timedelta(minutes=SESSION_TIMEOUT_MINUTES):
                    self._authenticated = False
            
            if not self._authenticated:
                await self._login()
    
    async def _login(self) -> None:
        """Perform login."""
        session = await self._ensure_session()
        
        try:
            # GET login page for tokens
            async with session.get(LOGIN_URL) as resp:
                html = await resp.text()
            
            data = build_postback(
                html,
                {
                    "txtMobileUserID": self._username,
                    "txtMobilePW": self._password,
                },
                "btnMobile",
            )

            async with session.post(LOGIN_URL, data=data, allow_redirects=True) as resp:
                html = await resp.text()
                final_url = str(resp.url)

            # A rejected login returns the login page with an error message. No
            # message means the server did not process the form at all.
            if "login.aspx" in final_url.lower():
                if error_msg := parse_login_error(html):
                    raise AuthenticationError(error_msg)
                raise ParseError(
                    "PoolComm returned the login page without an error message; "
                    "the login form has changed",
                    html,
                )

            self._authenticated = True
            self._last_auth_time = datetime.now()
            
        except aiohttp.ClientError as e:
            raise NetworkError(f"Network error during login: {e}") from e
    
    async def _get_page(self, url: str, _retry: bool = True) -> str:
        """GET a page as an authenticated user, logging in again if needed."""
        await self._ensure_authenticated()
        session = await self._ensure_session()
        
        try:
            async with session.get(url) as resp:
                html = await resp.text()
                
                # Check if we got redirected to login (session expired)
                if "login.aspx" in str(resp.url).lower():
                    async with self._lock:
                        self._authenticated = False
                    if _retry:
                        # Re-authenticate and retry once
                        return await self._get_page(url, _retry=False)
                    raise SessionExpiredError("Session expired")
                
                return html
                
        except aiohttp.ClientError as e:
            raise NetworkError(f"Network error: {e}") from e
    
    async def _postback(
        self,
        url: str,
        html: str,
        fields: dict[str, str],
        event_target: str,
        optional: dict[str, str] | None = None,
    ) -> str:
        """Post back the form of page ``html`` (fetched from ``url``).

        Args:
            url: URL the page was fetched from
            html: The page whose form is posted back
            fields: Form values by control ID
            event_target: ID of the control that raises the postback
            optional: Form values posted only if the page has the control

        Returns:
            Response HTML
        """
        session = await self._ensure_session()
        data = build_postback(html, fields, event_target, optional)

        try:
            async with session.post(url, data=data, allow_redirects=True) as resp:
                html = await resp.text()

                if "login.aspx" in str(resp.url).lower():
                    async with self._lock:
                        self._authenticated = False
                    raise SessionExpiredError("Session expired")

                return html

        except aiohttp.ClientError as e:
            raise NetworkError(f"Network error: {e}") from e

    async def get_units(self) -> list[PoolUnit]:
        """Get all pool units for this account.
        
        Returns:
            List of PoolUnit objects
        """
        html = await self._get_page(ACCOUNT_UNITS_URL)
        return parse_account_units(html)
    
    async def get_unit_details(self, unit_id: int) -> PoolUnit:
        """Get detailed information for a specific unit.
        
        Args:
            unit_id: The unit ID
            
        Returns:
            PoolUnit with full details including thresholds
        """
        url = f"{UNIT_DETAIL_URL}?UnitID={unit_id}"
        html = await self._get_page(url)
        
        unit = parse_unit_detail(html, unit_id)
        if not unit.name:
            raise UnitNotFoundError(unit_id)
        
        return unit
    
    async def get_thresholds(self, unit_id: int) -> WarningThresholds:
        """Get warning thresholds for a unit.
        
        Args:
            unit_id: The unit ID
            
        Returns:
            WarningThresholds configuration
        """
        unit = await self.get_unit_details(unit_id)
        if not unit.thresholds:
            raise ParseError("Could not parse thresholds")
        return unit.thresholds
    
    async def get_latest_reading(self, unit_id: int) -> PoolReading:
        """Get the most recent reading for a unit.
        
        Note: Readings are hourly, so this may be up to ~59 minutes old.
        
        Args:
            unit_id: The unit ID
            
        Returns:
            Most recent PoolReading
        """
        readings = await self.get_readings(unit_id, limit=1)
        if not readings:
            raise ParseError("No readings available")
        return readings[0]
    
    async def get_readings(
        self,
        unit_id: int,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int | None = None,
    ) -> list[PoolReading]:
        """Get readings for a unit within a date range.
        
        Args:
            unit_id: The unit ID
            start: Start of date range (default: 7 days ago)
            end: End of date range (default: now)
            limit: Maximum number of readings to return
            
        Returns:
            List of PoolReading objects, newest first
        """
        # Default to last 7 days
        if end is None:
            end = datetime.now()
        if start is None:
            start = end - timedelta(days=7)
        
        url = f"{UNIT_DETAIL_URL}?UnitID={unit_id}"
        
        # Get page and switch to data view
        html = await self._get_page(url)
        
        html = await self._postback(
            url,
            html,
            {"ddlMenu": "data"},
            "ddlMenu",
            optional={
                "txtMblStart": format_datetime(start),
                "txtMblStop": format_datetime(end),
            },
        )
        
        readings = parse_data_report(html)
        
        if limit:
            readings = readings[:limit]
        
        return readings
    
    async def get_alarms(
        self,
        unit_id: int,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[Alarm]:
        """Get warning alarms for a unit within a date range.
        
        Args:
            unit_id: The unit ID
            start: Start of date range (default: 7 days ago)
            end: End of date range (default: now)
            
        Returns:
            List of Alarm objects
        """
        if end is None:
            end = datetime.now()
        if start is None:
            start = end - timedelta(days=7)
        
        url = f"{UNIT_DETAIL_URL}?UnitID={unit_id}"
        
        # Get page and switch to log view
        html = await self._get_page(url)
        
        html = await self._postback(
            url,
            html,
            {"ddlMenu": "log"},
            "ddlMenu",
            optional={
                "txtMblStart": format_datetime(start),
                "txtMblStop": format_datetime(end),
            },
        )
        
        return parse_alarms(html, unit_id)
    
    async def close(self) -> None:
        """Close the client session."""
        if self._session:
            await self._session.close()
            self._session = None
        self._authenticated = False
