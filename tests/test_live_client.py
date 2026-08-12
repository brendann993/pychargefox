from __future__ import annotations

import os
import random
import unittest
from pathlib import Path

from chargefox import (
    Bounds,
    ChargefoxClient,
    ChargefoxGraphQLError,
    ChargefoxHTTPError,
    ChargefoxParseError,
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

    async def test_live_api_resolves_a_location_and_station_from_map_results(
        self,
    ) -> None:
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

            location = None
            station = None
            selected_location = None
            last_error = None
            for location_summary in random.sample(locations, k=len(locations)):
                try:
                    candidate = await client.get_location(location_summary.id)
                except (
                    ChargefoxHTTPError,
                    ChargefoxGraphQLError,
                    ChargefoxParseError,
                ) as exc:
                    last_error = exc
                    continue

                if not candidate.charge_stations:
                    continue

                selected_location = location_summary
                location = candidate
                station = random.choice(candidate.charge_stations)
                break

            if location is None or station is None or selected_location is None:
                self.fail(
                    f"No map location resolved to a station; last error: {last_error}"
                )

        self.assertEqual(location.id, selected_location.id)
        self.assertIsNotNone(station.status)
        self.assertIsNotNone(station.power_kw)
        self.assertIsNotNone(location.latitude)
        self.assertIsNotNone(location.longitude)
