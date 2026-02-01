"""PoolComm API client."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any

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
    parse_account_units,
    parse_alarms,
    parse_data_report,
    parse_login_error,
    parse_unit_detail,
)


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
            
            tokens = extract_viewstate_tokens(html)
            
            # POST login
            data = {
                **tokens,
                "__EVENTTARGET": "_ctl0$cphMobileContainer$btnMobile",
                "__EVENTARGUMENT": "",
                "_ctl0:cphMobileContainer:txtMobileUserID": self._username,
                "_ctl0:cphMobileContainer:txtMobilePW": self._password,
            }
            
            async with session.post(LOGIN_URL, data=data, allow_redirects=True) as resp:
                html = await resp.text()
                final_url = str(resp.url)
            
            # Check for login failure
            if "login.aspx" in final_url.lower():
                error_msg = parse_login_error(html) or "Invalid credentials"
                raise AuthenticationError(error_msg)
            
            self._authenticated = True
            self._last_auth_time = datetime.now()
            
        except aiohttp.ClientError as e:
            raise NetworkError(f"Network error during login: {e}") from e
    
    async def _get_with_tokens(self, url: str, _retry: bool = True) -> tuple[str, dict[str, str]]:
        """GET a page and extract ViewState tokens.
        
        Returns:
            Tuple of (html, tokens)
        """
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
                        return await self._get_with_tokens(url, _retry=False)
                    raise SessionExpiredError("Session expired")
                
                tokens = extract_viewstate_tokens(html)
                return html, tokens
                
        except aiohttp.ClientError as e:
            raise NetworkError(f"Network error: {e}") from e
    
    async def _post_with_tokens(
        self,
        url: str,
        tokens: dict[str, str],
        data: dict[str, Any],
        event_target: str | None = None,
    ) -> str:
        """POST with ViewState tokens.
        
        Args:
            url: URL to POST to
            tokens: ViewState tokens from previous GET
            data: Additional form data
            event_target: Optional __EVENTTARGET value
        
        Returns:
            Response HTML
        """
        session = await self._ensure_session()
        
        post_data = {
            **tokens,
            "__EVENTARGUMENT": "",
            **data,
        }
        
        if event_target:
            post_data["__EVENTTARGET"] = event_target
        
        try:
            async with session.post(url, data=post_data, allow_redirects=True) as resp:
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
        html, _ = await self._get_with_tokens(ACCOUNT_UNITS_URL)
        return parse_account_units(html)
    
    async def get_unit_details(self, unit_id: int) -> PoolUnit:
        """Get detailed information for a specific unit.
        
        Args:
            unit_id: The unit ID
            
        Returns:
            PoolUnit with full details including thresholds
        """
        url = f"{UNIT_DETAIL_URL}?UnitID={unit_id}"
        html, _ = await self._get_with_tokens(url)
        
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
        html, tokens = await self._get_with_tokens(url)
        
        html = await self._post_with_tokens(
            url,
            tokens,
            {
                "_ctl0:cphMobileContainer:mblNav:ddlMenu": "data",
                "_ctl0:cphMobileContainer:txtMblStart": format_datetime(start),
                "_ctl0:cphMobileContainer:txtMblStop": format_datetime(end),
            },
            event_target="_ctl0$cphMobileContainer$mblNav$ddlMenu",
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
        html, tokens = await self._get_with_tokens(url)
        
        html = await self._post_with_tokens(
            url,
            tokens,
            {
                "_ctl0:cphMobileContainer:mblNav:ddlMenu": "log",
                "_ctl0:cphMobileContainer:txtMblStart": format_datetime(start),
                "_ctl0:cphMobileContainer:txtMblStop": format_datetime(end),
            },
            event_target="_ctl0$cphMobileContainer$mblNav$ddlMenu",
        )
        
        return parse_alarms(html, unit_id)
    
    async def close(self) -> None:
        """Close the client session."""
        if self._session:
            await self._session.close()
            self._session = None
        self._authenticated = False
