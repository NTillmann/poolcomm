"""HTML parsing for PoolComm responses."""

import re
from datetime import datetime

from .exceptions import ParseError
from .models import (
    Alarm,
    PoolReading,
    PoolUnit,
    UnitType,
    WarningThresholds,
)


def extract_viewstate_tokens(html: str) -> dict[str, str]:
    """Extract ASP.NET ViewState tokens from HTML.
    
    Returns dict with keys: __VIEWSTATE, __VIEWSTATEGENERATOR, __EVENTVALIDATION
    """
    tokens = {}
    
    # More flexible patterns - attributes can be in any order
    for key in ("__VIEWSTATE", "__VIEWSTATEGENERATOR", "__EVENTVALIDATION"):
        # Try id first, then name (some forms use name instead)
        pattern = rf'id="{key}"[^>]*value="([^"]*)"'
        match = re.search(pattern, html)
        if not match:
            # Try value before id
            pattern = rf'value="([^"]*)"[^>]*id="{key}"'
            match = re.search(pattern, html)
        if not match:
            # Try name attribute
            pattern = rf'name="{key}"[^>]*value="([^"]*)"'
            match = re.search(pattern, html)
        
        if match:
            tokens[key] = match.group(1)
        elif key == "__VIEWSTATEGENERATOR":
            # This one is sometimes missing
            tokens[key] = ""
        else:
            raise ParseError(f"Could not find {key} in response", html[:1000])
    
    return tokens


def form_field_names(html: str) -> dict[str, str]:
    """Map each form control's own ID to the full name the server expects.

    ASP.NET prefixes control names with their naming containers, and the prefix
    style depends on the site's configuration (legacy ``_ctl0:cph:txtX`` versus
    current ``ctl00$cph$txtX``). PoolComm switched styles in December 2026, so
    names are read from the served form instead of being hardcoded.
    """
    names = re.findall(r'<(?:input|select|textarea)\b[^>]*\bname="([^"]+)"', html)
    return {re.split(r"[$:]", name)[-1]: name for name in names}


def postback_targets(html: str) -> dict[str, str]:
    """Map each postback control's own ID to its ``__EVENTTARGET`` value.

    Covers controls that post back without a form field of their own, such as
    link buttons (``href="javascript:__doPostBack('ctl00$cph$btnX','')"``).
    """
    targets = re.findall(r"__doPostBack\(\\?(?:'|&#39;)([^'&\\]+)", html)
    return {re.split(r"[$:]", target)[-1]: target for target in targets}


def parse_login_error(html: str) -> str | None:
    """Extract the login error message, or None when the page shows none."""
    match = re.search(r'class="error"[^>]*>(.*?)</span>', html, re.DOTALL)
    if not match:
        return None
    message = re.sub(r"<[^>]*>", " ", match.group(1))
    return " ".join(message.split()) or None


def parse_account_units(html: str) -> list[PoolUnit]:
    """Parse unit list from AccountUnits.aspx."""
    units = []
    
    # Find unit blocks
    unit_pattern = r"href=['\"]UnitDetail\.aspx\?UnitID=(\d+)['\"][^>]*>([^<]+)</a>"
    
    for match in re.finditer(unit_pattern, html):
        unit_id = int(match.group(1))
        name = match.group(2).strip()
        
        unit = PoolUnit(unit_id=unit_id, name=name)
        
        # Try to find last warning for this unit
        # Look for warning text near this unit's block
        warning_pattern = rf"UnitID={unit_id}.*?Last warning:</strong>\s*([^<]+)"
        warning_match = re.search(warning_pattern, html, re.DOTALL | re.IGNORECASE)
        if warning_match:
            try:
                unit.last_warning = _parse_datetime(warning_match.group(1).strip())
            except ValueError:
                pass
        
        units.append(unit)
    
    return units


def parse_unit_detail(html: str, unit_id: int) -> PoolUnit:
    """Parse unit details from UnitDetail.aspx."""
    unit = PoolUnit(unit_id=unit_id, name="")
    
    # Name
    name_match = re.search(r'id="cphMobileContainer_lblMblClient">([^<]+)</span>', html)
    if name_match:
        unit.name = name_match.group(1).strip()
    
    # Serial/Type/Version
    details_match = re.search(
        r'lblUnitDetails"[^>]*>(\d+)\s+<i>Type:</i>\s*(\w+)\s+<i>Version:</i>\s*(\d+)',
        html
    )
    if details_match:
        unit.serial = details_match.group(1)
        type_str = details_match.group(2)
        unit.unit_type = UnitType.POOL_CONTROLLER if type_str == "PoolController" else UnitType.UNKNOWN
        unit.version = int(details_match.group(3))
    
    # Address fields
    unit.address = _extract_input_value(html, "txtAddress1")
    unit.address2 = _extract_input_value(html, "txtAddress2")
    unit.city = _extract_input_value(html, "txtCity")
    unit.zip_code = _extract_input_value(html, "txtZip")
    
    # State (select)
    unit.state = _extract_selected_option(html, "selState")
    unit.country = _extract_selected_option(html, "selCountry")
    unit.timezone = _extract_selected_option(html, "selTimeZone")
    
    # Daylight savings checkbox - find the specific element and check if it's checked
    dls_match = re.search(r'<input[^>]*chkDaylightSavings[^>]*>', html)
    unit.daylight_savings = dls_match is not None and 'checked' in dls_match.group(0)
    
    # Parse thresholds
    unit.thresholds = _parse_thresholds(html)
    
    return unit


def _parse_thresholds(html: str) -> WarningThresholds | None:
    """Parse warning thresholds from unit detail page."""
    try:
        # pH Level: min, max, delay
        ph_min = float(_extract_input_value(html, "txtMblValue1_0") or "7.0")
        ph_max = float(_extract_input_value(html, "txtMblValue2_0") or "8.5")
        ph_delay = int(_extract_input_value(html, "txtMblDelay_0") or "10")
        
        # ORP Level: min, max, delay
        orp_min = int(_extract_input_value(html, "txtMblValue1_1") or "525")
        orp_max = int(_extract_input_value(html, "txtMblValue2_1") or "875")
        orp_delay = int(_extract_input_value(html, "txtMblDelay_1") or "10")
        
        # Setpoints
        ph_setpoint = float(_extract_input_value(html, "txtMblValue1_2") or "7.5")
        orp_setpoint = int(_extract_input_value(html, "txtMblValue1_3") or "650")
        
        return WarningThresholds(
            ph_min=ph_min,
            ph_max=ph_max,
            ph_delay_minutes=ph_delay,
            orp_min=orp_min,
            orp_max=orp_max,
            orp_delay_minutes=orp_delay,
            ph_setpoint=ph_setpoint,
            orp_setpoint=orp_setpoint,
        )
    except (ValueError, TypeError):
        return None


def parse_data_report(html: str) -> list[PoolReading]:
    """Parse readings from data report view."""
    readings = []
    
    # Find datareport div content
    report_match = re.search(r"<div id='datareport'>(.*?)</section", html, re.DOTALL)
    if not report_match:
        return readings
    
    content = report_match.group(1)
    
    # Split by blocks
    blocks = content.split("<div class='block'>")[1:]
    
    for block in blocks:
        try:
            reading = _parse_reading_block(block)
            if reading:
                readings.append(reading)
        except (ValueError, AttributeError):
            continue
    
    return readings


def _parse_reading_block(block: str) -> PoolReading | None:
    """Parse a single reading block."""
    # Get timestamp
    header_match = re.search(r"<div class='header'>([^<]+)</div>", block)
    if not header_match:
        return None
    
    timestamp = _parse_datetime(header_match.group(1).strip())
    
    # Extract row values
    def get_value(label: str) -> str | None:
        # Match value, handling possible anchor tags
        pattern = rf"<strong>{re.escape(label)}\s*</strong></div><div class='right'>([^<]*(?:<a[^>]*>([^<]*)</a>)?)"
        match = re.search(pattern, block)
        if not match:
            return None
        # Prefer text inside anchor if present, otherwise raw text
        if match.group(2):
            return match.group(2).strip()
        return match.group(1).strip() or None
    
    def get_bool(label: str) -> bool:
        val = get_value(label)
        return val is not None and val.lower() == "yes"
    
    ph_str = get_value("pH")
    orp_str = get_value("ORP")
    
    if not ph_str or not orp_str:
        return None
    
    return PoolReading(
        timestamp=timestamp,
        ph=float(ph_str),
        orp=int(orp_str),
        ph_tank_low=get_bool("pH Tank Low"),
        orp_tank_low=get_bool("ORP Tank Low"),
        ph_overfeed=get_bool("pH Overfeed"),
        orp_overfeed=get_bool("ORP Overfeed"),
        no_flow=get_bool("No Flow"),
        service_request=get_bool("Service Request"),
        warning=get_value("Warning Description"),
        warning_sent=get_bool("Warning Sent"),
    )


def parse_alarms(html: str, unit_id: int) -> list[Alarm]:
    """Parse alarms from unit log view."""
    alarms = []
    
    # Find log entries - structure varies, look for common patterns
    # This is a simplified parser; actual log format may need adjustment
    log_match = re.search(r"<div id=['\"]log['\"]>(.*?)</div>", html, re.DOTALL)
    if not log_match:
        return alarms
    
    content = log_match.group(1)
    
    # Look for timestamp + description patterns
    entry_pattern = r"(\d+/\d+/\d+\s+\d+:\d+:\d+\s+[AP]M)[^<]*<[^>]*>([^<]+)"
    
    for match in re.finditer(entry_pattern, content):
        try:
            timestamp = _parse_datetime(match.group(1).strip())
            description = match.group(2).strip()
            
            if description and description.lower() != "no warning":
                alarms.append(Alarm(
                    timestamp=timestamp,
                    description=description,
                    unit_id=unit_id,
                ))
        except ValueError:
            continue
    
    return alarms


def _extract_input_value(html: str, field_id: str) -> str | None:
    """Extract value from an input field by partial ID match."""
    pattern = rf'id="[^"]*{re.escape(field_id)}[^"]*"\s+[^>]*value="([^"]*)"'
    match = re.search(pattern, html)
    if not match:
        # Try alternate order
        pattern = rf'value="([^"]*)"\s+[^>]*id="[^"]*{re.escape(field_id)}[^"]*"'
        match = re.search(pattern, html)
    return match.group(1) if match else None


def _extract_selected_option(html: str, select_id: str) -> str | None:
    """Extract selected option value from a select element."""
    # Find the select element
    select_pattern = rf'id="[^"]*{re.escape(select_id)}[^"]*"[^>]*>(.*?)</select>'
    select_match = re.search(select_pattern, html, re.DOTALL)
    if not select_match:
        return None
    
    select_content = select_match.group(1)
    
    # Find selected option
    option_match = re.search(r'selected="selected"\s+value="([^"]*)"', select_content)
    if not option_match:
        option_match = re.search(r'value="([^"]*)"\s+selected', select_content)
    
    return option_match.group(1) if option_match else None


def _parse_datetime(date_str: str) -> datetime:
    """Parse datetime from PoolComm format."""
    # Try multiple formats
    formats = [
        "%m/%d/%Y %I:%M:%S %p",  # 1/31/2026 2:05:00 AM
        "%m/%d/%Y %I:%M %p",      # 1/31/2026 2:05 AM
    ]
    
    for fmt in formats:
        try:
            return datetime.strptime(date_str, fmt)
        except ValueError:
            continue
    
    raise ValueError(f"Could not parse datetime: {date_str}")
