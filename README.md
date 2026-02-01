# poolcomm

Python client library for [Hayward PoolComm](https://www.poolcomm.com) pool controller API.

## Installation

```bash
pip install poolcomm
```

## Usage

```python
import asyncio
from poolcomm import PoolCommClient

async def main():
    async with PoolCommClient("username", "password") as client:
        # Get all pool units
        units = await client.get_units()
        print(f"Found {len(units)} unit(s)")
        
        for unit in units:
            print(f"  {unit.name} (ID: {unit.unit_id})")
        
        # Get latest reading
        reading = await client.get_latest_reading(units[0].unit_id)
        print(f"pH: {reading.ph}, ORP: {reading.orp}")
        
        # Check for issues
        if reading.has_any_issue:
            print("⚠️ Issue detected!")
            if reading.ph_tank_low:
                print("  - pH tank low")
            if reading.orp_tank_low:
                print("  - ORP tank low")

asyncio.run(main())
```

## API Reference

### PoolCommClient

Main client class. Use as async context manager.

#### Methods

| Method | Description |
|--------|-------------|
| `get_units()` | Get all pool units for the account |
| `get_unit_details(unit_id)` | Get full details for a unit |
| `get_latest_reading(unit_id)` | Get most recent reading |
| `get_readings(unit_id, start, end)` | Get readings in date range |
| `get_thresholds(unit_id)` | Get warning threshold config |
| `get_alarms(unit_id, start, end)` | Get warning alarms in date range |

### Models

#### PoolReading

| Field | Type | Description |
|-------|------|-------------|
| `timestamp` | `datetime` | Reading timestamp |
| `ph` | `float` | pH level |
| `orp` | `int` | ORP in mV |
| `ph_tank_low` | `bool` | pH chemical tank low |
| `orp_tank_low` | `bool` | ORP chemical tank low |
| `ph_overfeed` | `bool` | pH overfeed condition |
| `orp_overfeed` | `bool` | ORP overfeed condition |
| `no_flow` | `bool` | No water flow detected |
| `service_request` | `bool` | Service requested |
| `warning` | `str \| None` | Warning description |

#### PoolUnit

| Field | Type | Description |
|-------|------|-------------|
| `unit_id` | `int` | Unique unit ID |
| `name` | `str` | Unit/facility name |
| `serial` | `str` | Serial number |
| `address` | `str` | Street address |
| `city` | `str` | City |
| `state` | `str` | State code |
| `thresholds` | `WarningThresholds` | Warning config |

### Exceptions

| Exception | Description |
|-----------|-------------|
| `PoolCommError` | Base exception |
| `AuthenticationError` | Login failed |
| `SessionExpiredError` | Session timed out |
| `ParseError` | Failed to parse response |
| `UnitNotFoundError` | Unit ID not found |
| `NetworkError` | Network communication error |

## Home Assistant Integration

This library is designed to work with Home Assistant. See [poolcomm-ha](https://github.com/NTillmann/poolcomm-ha) for the custom component.

## Note

This is an unofficial library. It works by scraping the PoolComm web interface, so it may break if Hayward changes their website.

## License

MIT
