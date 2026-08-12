from __future__ import annotations

import os
import unittest
from pathlib import Path

from chargefox import (
    Bounds,
    ChargefoxClient,
)
from chargefox.const import DEFAULT_GRAPHQL_URL


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(Path(".env"))
_load_dotenv(Path(".env.local"))

RUN_LIVE_TESTS = os.environ.get("CHARGEFOX_RUN_LIVE_TESTS") == "1"
GRAPHQL_URL = os.environ.get("CHARGEFOX_GRAPHQL_URL", DEFAULT_GRAPHQL_URL)


@unittest.skipUnless(
    RUN_LIVE_TESTS,
    "Set CHARGEFOX_RUN_LIVE_TESTS=1 to run live tests.",
)
class ChargefoxLiveClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_live_api_returns_plugs_and_vehicle_makes(self) -> None:
        async with ChargefoxClient(base_url=GRAPHQL_URL) as client:
            plugs = await client.get_plugs()
            vehicle_makes = await client.get_vehicle_makes()

        self.assertGreater(len(plugs), 0)
        self.assertGreater(len(vehicle_makes), 0)
        self.assertTrue(plugs[0].id)
        self.assertTrue(plugs[0].short_name)
        self.assertTrue(vehicle_makes[0].id)
        self.assertTrue(vehicle_makes[0].name)

    async def test_live_api_hydrates_stations_from_map_results(self) -> None:
        bounds = Bounds(
            south=-32.5,
            west=115.0,
            north=-31.0,
            east=116.5,
        )

        async with ChargefoxClient(base_url=GRAPHQL_URL) as client:
            locations = await client.get_locations_by_bounds(bounds)
            if not locations:
                self.skipTest("No locations were returned for the configured bounds.")

            expected_station_count = sum(
                len(location.charge_stations) for location in locations
            )
            stations = await client.get_charge_stations_by_bounds(bounds)

        self.assertGreater(len(stations), 0)
        self.assertEqual(len(stations), expected_station_count)
        self.assertTrue(all(station.status is not None for station in stations))
