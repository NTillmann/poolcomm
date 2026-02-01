#!/usr/bin/env python3
"""Live test script for poolcomm library.

Usage:
    python test_live.py <username> <password>
"""

import asyncio
import sys
from datetime import datetime, timedelta

# Add local package to path for testing
sys.path.insert(0, ".")

from poolcomm import PoolCommClient, PoolCommError


async def main(username: str, password: str) -> None:
    print("=" * 60)
    print("PoolComm Library Test")
    print("=" * 60)
    
    try:
        async with PoolCommClient(username, password) as client:
            # Test 1: Get units
            print("\n📋 Getting units...")
            units = await client.get_units()
            print(f"   Found {len(units)} unit(s)")
            
            if not units:
                print("   No units found!")
                return
            
            for unit in units:
                print(f"   - {unit.name} (ID: {unit.unit_id})")
                if unit.last_warning:
                    print(f"     Last warning: {unit.last_warning}")
            
            unit_id = units[0].unit_id
            
            # Test 2: Get unit details
            print(f"\n🏠 Getting details for unit {unit_id}...")
            details = await client.get_unit_details(unit_id)
            print(f"   Name: {details.name}")
            print(f"   Serial: {details.serial}")
            print(f"   Type: {details.unit_type.value} v{details.version}")
            print(f"   Address: {details.address}, {details.city}, {details.state} {details.zip_code}")
            print(f"   Timezone: {details.timezone} (DST: {details.daylight_savings})")
            
            if details.thresholds:
                t = details.thresholds
                print(f"   Thresholds:")
                print(f"     pH: {t.ph_min} - {t.ph_max} (setpoint: {t.ph_setpoint})")
                print(f"     ORP: {t.orp_min} - {t.orp_max} (setpoint: {t.orp_setpoint})")
            
            # Test 3: Get latest reading
            print(f"\n📊 Getting latest reading...")
            reading = await client.get_latest_reading(unit_id)
            print(f"   Timestamp: {reading.timestamp}")
            print(f"   pH: {reading.ph}")
            print(f"   ORP: {reading.orp} mV")
            print(f"   pH Tank Low: {reading.ph_tank_low}")
            print(f"   ORP Tank Low: {reading.orp_tank_low}")
            print(f"   Service Request: {reading.service_request}")
            print(f"   Warning: {reading.warning or 'None'}")
            
            if reading.has_any_issue:
                print("   ⚠️ ISSUE DETECTED")
            else:
                print("   ✅ All OK")
            
            # Test 4: Get historical readings
            print(f"\n📈 Getting last 24h readings...")
            end = datetime.now()
            start = end - timedelta(hours=24)
            readings = await client.get_readings(unit_id, start=start, end=end)
            print(f"   Found {len(readings)} readings")
            
            if readings:
                phs = [r.ph for r in readings]
                orps = [r.orp for r in readings]
                print(f"   pH range: {min(phs):.1f} - {max(phs):.1f}")
                print(f"   ORP range: {min(orps)} - {max(orps)} mV")
            
            # Test 5: Get alarms
            print(f"\n🚨 Getting alarms (last 30 days)...")
            start = datetime.now() - timedelta(days=30)
            alarms = await client.get_alarms(unit_id, start=start)
            print(f"   Found {len(alarms)} alarm(s)")
            for alarm in alarms[:5]:
                print(f"   - {alarm.timestamp}: {alarm.description}")
            
            print("\n" + "=" * 60)
            print("✅ All tests passed!")
            print("=" * 60)
            
    except PoolCommError as e:
        print(f"\n❌ Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(f"Usage: {sys.argv[0]} <username> <password>")
        sys.exit(1)
    
    asyncio.run(main(sys.argv[1], sys.argv[2]))
