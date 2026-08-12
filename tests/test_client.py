from __future__ import annotations

import unittest
from typing import Self
from unittest.mock import AsyncMock, patch

from chargefox import (
    Bounds,
    ChargefoxClient,
    ChargefoxGraphQLError,
    ChargefoxHTTPError,
    ChargeStation,
)


class FakeResponse:
    def __init__(
        self,
        status: int,
        payload: dict[str, object],
        text: str = "",
        headers: dict[str, str] | None = None,
    ):
        self.status = status
        self._payload = payload
        self._text = text
        self.headers = headers or {}

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        return None

    async def text(self) -> str:
        return self._text

    async def json(self) -> dict[str, object]:
        return self._payload


class FakeSession:
    def __init__(self, response: FakeResponse):
        self.response = response
        self.requests: list[dict[str, object]] = []
        self.closed = False

    def post(self, url, *, json, headers):
        self.requests.append({"url": url, "json": json, "headers": headers})
        return self.response

    async def close(self) -> None:
        self.closed = True


class QueueSession:
    def __init__(self, responses: list[FakeResponse]):
        self.responses = responses
        self.requests: list[dict[str, object]] = []
        self.closed = False

    def post(self, url, *, json, headers):
        self.requests.append({"url": url, "json": json, "headers": headers})
        return self.responses.pop(0)

    async def close(self) -> None:
        self.closed = True


class ChargefoxClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_graphql_adds_bearer_auth_header_and_parses_data(self) -> None:
        response = FakeResponse(status=200, payload={"data": {"ok": True}})
        session = FakeSession(response)
        client = ChargefoxClient(
            "secret-token", session=session, base_url="https://example.test/graphql"
        )

        result = await client._graphql("query { ok }", {"value": 1})

        self.assertEqual(result, {"ok": True})
        self.assertEqual(len(session.requests), 1)
        request = session.requests[0]
        self.assertEqual(request["url"], "https://example.test/graphql")
        self.assertEqual(
            request["json"], {"query": "query { ok }", "variables": {"value": 1}}
        )
        self.assertEqual(
            request["headers"],
            {
                "Authorization": "Bearer secret-token",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
        )

    async def test_graphql_raises_graphql_error(self) -> None:
        response = FakeResponse(status=200, payload={"errors": [{"message": "boom"}]})
        session = FakeSession(response)
        client = ChargefoxClient(
            "secret-token", session=session, base_url="https://example.test/graphql"
        )

        with self.assertRaises(ChargefoxGraphQLError) as captured:
            await client._graphql("query { ok }")

        self.assertEqual(str(captured.exception), "boom")

    async def test_graphql_omits_auth_header_without_bearer_token(self) -> None:
        response = FakeResponse(status=200, payload={"data": {"ok": True}})
        session = FakeSession(response)
        client = ChargefoxClient(
            session=session, base_url="https://example.test/graphql"
        )

        result = await client._graphql("query { ok }")

        self.assertEqual(result, {"ok": True})
        self.assertEqual(
            session.requests[0]["headers"],
            {
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
        )

    async def test_graphql_retries_rate_limit_using_retry_after(self) -> None:
        session = QueueSession(
            [
                FakeResponse(
                    status=429,
                    payload={},
                    text="Rate limited",
                    headers={"Retry-After": "2.5"},
                ),
                FakeResponse(status=200, payload={"data": {"ok": True}}),
            ]
        )
        client = ChargefoxClient(session=session)

        with patch("chargefox.client.asyncio.sleep", new_callable=AsyncMock) as sleep:
            result = await client._graphql("query { ok }")

        self.assertEqual(result, {"ok": True})
        self.assertEqual(len(session.requests), 2)
        sleep.assert_awaited_once_with(2.5)

    async def test_graphql_raises_after_rate_limit_retries_are_exhausted(self) -> None:
        session = QueueSession(
            [
                FakeResponse(status=429, payload={}, text="Rate limited"),
                FakeResponse(status=429, payload={}, text="Rate limited"),
            ]
        )
        client = ChargefoxClient(
            session=session,
            max_rate_limit_retries=1,
            rate_limit_retry_delay=0,
        )

        with (
            patch("chargefox.client.asyncio.sleep", new_callable=AsyncMock),
            self.assertRaises(ChargefoxHTTPError) as captured,
        ):
            await client._graphql("query { ok }")

        self.assertEqual(captured.exception.status_code, 429)
        self.assertEqual(len(session.requests), 2)

    async def test_get_charge_stations_by_bounds_hydrates_locations_and_deduplicates(
        self,
    ) -> None:
        responses = [
            FakeResponse(
                status=200,
                payload={
                    "data": {
                        "locationsByBounds": [
                            {
                                "id": "location-1",
                                "lat": -32.0,
                                "lng": 115.5,
                                "chargeStations": [
                                    {
                                        "id": "station-1",
                                        "status": "AVAILABLE",
                                        "power": "124",
                                    },
                                    {
                                        "id": "station-2",
                                        "status": "OCCUPIED",
                                        "power": "99",
                                    },
                                ],
                            },
                            {
                                "id": "location-2",
                                "lat": -31.9,
                                "lng": 115.6,
                                "chargeStations": [
                                    {
                                        "id": "station-2",
                                        "status": "OCCUPIED",
                                        "power": "99",
                                    },
                                ],
                            },
                        ]
                    }
                },
            ),
            FakeResponse(
                status=200,
                payload={
                    "data": {
                        "station0": {
                            "id": "station-1",
                            "name": "Station 1",
                            "status": "AVAILABLE",
                            "vendor": "ABB",
                            "model": "TERRA",
                            "power": "124",
                            "location": {
                                "id": "location-1",
                                "name": "Location 1",
                                "lat": -32.0,
                                "lng": 115.5,
                            },
                            "connectors": [],
                        },
                        "station1": {
                            "id": "station-2",
                            "name": "Station 2",
                            "status": "OCCUPIED",
                            "power": "99",
                            "location": {
                                "id": "location-1",
                                "name": "Location 1",
                                "lat": -32.0,
                                "lng": 115.5,
                            },
                            "connectors": [],
                        },
                    }
                },
            ),
        ]
        session = QueueSession(responses)
        client = ChargefoxClient(
            "secret-token", session=session, base_url="https://example.test/graphql"
        )

        stations = await client.get_charge_stations_by_bounds(
            bounds=Bounds(south=-33.0, west=115.0, north=-31.0, east=116.0)
        )

        self.assertEqual(
            [station.id for station in stations], ["station-1", "station-2"]
        )
        self.assertEqual(stations[0].location.id, "location-1")
        self.assertEqual(stations[0].location.name, "Location 1")
        self.assertEqual(stations[0].location.latitude, -32.0)
        self.assertEqual(stations[0].location.charge_stations, [])
        self.assertEqual(stations[1].location.id, "location-1")
        self.assertEqual(stations[0].vendor, "ABB")
        self.assertEqual(stations[0].model, "TERRA")
        self.assertEqual(len(session.requests), 2)
        self.assertEqual(
            session.requests[0]["json"]["variables"],
            {
                "sw": {"lat": -33.0, "lng": 115.0},
                "ne": {"lat": -31.0, "lng": 116.0},
            },
        )
        self.assertEqual(
            session.requests[1]["json"]["variables"],
            {"station0": "station-1", "station1": "station-2"},
        )

    async def test_get_locations_with_details_by_bounds_returns_parent_locations(
        self,
    ) -> None:
        responses = [
            FakeResponse(
                status=200,
                payload={
                    "data": {
                        "locationsByBounds": [
                            {
                                "id": "location-1",
                                "lat": -32.0,
                                "lng": 115.5,
                                "chargeStations": [],
                            }
                        ]
                    }
                },
            ),
            FakeResponse(
                status=200,
                payload={
                    "data": {
                        "location0": {
                            "id": "location-1",
                            "name": "Location 1",
                            "directions": "Near the entrance",
                            "lat": -32.0,
                            "lng": 115.5,
                            "chargeStations": [
                                {
                                    "id": "station-1",
                                    "status": "AVAILABLE",
                                    "connectors": [],
                                }
                            ],
                        }
                    }
                },
            ),
        ]
        client = ChargefoxClient(session=QueueSession(responses))

        locations = await client.get_locations_with_details_by_bounds(
            Bounds(south=-33.0, west=115.0, north=-31.0, east=116.0)
        )

        self.assertEqual(len(locations), 1)
        self.assertEqual(locations[0].name, "Location 1")
        self.assertEqual(locations[0].directions, "Near the entrance")
        self.assertEqual(locations[0].charge_stations[0].id, "station-1")

    async def test_get_charge_stations_returns_empty_list_for_no_ids(self) -> None:
        session = FakeSession(FakeResponse(status=200, payload={"data": {}}))
        client = ChargefoxClient(
            "secret-token", session=session, base_url="https://example.test/graphql"
        )

        stations = await client.get_charge_stations([])

        self.assertEqual(stations, [])
        self.assertEqual(session.requests, [])

    async def test_get_charge_stations_batches_selected_ids_and_retries_failed_alias(
        self,
    ) -> None:
        responses = [
            FakeResponse(
                status=200,
                payload={
                    "errors": [{"message": "Invalid input", "path": ["station1"]}],
                    "data": {
                        "station0": {
                            "id": "station-1",
                            "status": "AVAILABLE",
                            "connectors": [],
                        },
                        "station1": None,
                    },
                },
            ),
            FakeResponse(
                status=200,
                payload={
                    "data": {
                        "chargeStation": {
                            "id": "station-2",
                            "status": "OCCUPIED",
                            "connectors": [],
                        }
                    }
                },
            ),
        ]
        session = QueueSession(responses)
        client = ChargefoxClient(session=session)

        stations = await client.get_charge_stations(
            ["station-1", "station-2", "station-1"]
        )

        self.assertEqual(
            [station.id for station in stations], ["station-1", "station-2"]
        )
        self.assertEqual(len(session.requests), 2)
        self.assertEqual(
            session.requests[0]["json"]["variables"],
            {"station0": "station-1", "station1": "station-2"},
        )
        self.assertEqual(
            session.requests[1]["json"]["variables"], {"stationId": "station-2"}
        )

    async def test_get_charge_stations_by_bounds_returns_partial_results(self) -> None:
        responses = [
            FakeResponse(
                status=200,
                payload={
                    "data": {
                        "locationsByBounds": [
                            {
                                "id": "location-1",
                                "lat": -32.0,
                                "lng": 115.5,
                                "chargeStations": [{"id": "station-1"}],
                            },
                            {
                                "id": "location-2",
                                "lat": -31.9,
                                "lng": 115.6,
                                "chargeStations": [{"id": "station-2"}],
                            },
                        ]
                    }
                },
            ),
            FakeResponse(
                status=200,
                payload={
                    "errors": [
                        {
                            "message": "Invalid input",
                            "path": ["station0"],
                        }
                    ],
                    "data": {
                        "station0": None,
                        "station1": {
                            "id": "station-2",
                            "status": "AVAILABLE",
                            "power": "50",
                            "connectors": [],
                        },
                    },
                },
            ),
            FakeResponse(status=500, payload={}, text="Internal server error"),
        ]
        session = QueueSession(responses)
        client = ChargefoxClient("secret-token", session=session)

        stations = await client.get_charge_stations_by_bounds(
            Bounds(south=-33.0, west=115.0, north=-31.0, east=116.0)
        )

        self.assertEqual([station.id for station in stations], ["station-2"])
        self.assertEqual(len(session.requests), 3)

    async def test_get_charge_stations_by_bounds_raises_when_all_stations_fail(
        self,
    ) -> None:
        responses = [
            FakeResponse(
                status=200,
                payload={
                    "data": {
                        "locationsByBounds": [
                            {
                                "id": "location-1",
                                "lat": -32.0,
                                "lng": 115.5,
                                "chargeStations": [{"id": "station-1"}],
                            }
                        ]
                    }
                },
            ),
            FakeResponse(status=500, payload={}, text="Internal server error"),
            FakeResponse(status=500, payload={}, text="Internal server error"),
        ]
        client = ChargefoxClient("secret-token", session=QueueSession(responses))

        with self.assertRaises(ChargefoxHTTPError):
            await client.get_charge_stations_by_bounds(
                Bounds(south=-33.0, west=115.0, north=-31.0, east=116.0)
            )


class ChargefoxModelTests(unittest.TestCase):
    def test_charge_station_parses_nested_graphql_fields(self) -> None:
        station = ChargeStation.from_graphql(
            {
                "id": "station-1",
                "name": "Station 1",
                "chargeBoxIdentity": "box-1",
                "status": "AVAILABLE",
                "online": True,
                "enabled": True,
                "vendor": "ABB",
                "model": "TERRA",
                "firmwareVersion": "1.0.0",
                "publicNote": None,
                "power": "124",
                "chargingExperience": "plug_in_first",
                "chargeExperience": "plug-in-first",
                "connectors": [
                    {
                        "id": "connector-1",
                        "available": False,
                        "preparing": False,
                        "status": "occupied",
                        "plug": {
                            "id": "plug-1",
                            "shortName": "CCS 2",
                            "iconUrl": None,
                            "iconNoLabelUrl": None,
                        },
                        "activeChargeSession": {
                            "id": "session-1",
                            "currentState": "charging",
                            "startTime": "2026-08-11T12:37:01+10:00",
                            "stateOfCharge": "62%",
                            "startMeterValue": "0",
                            "totalConsumption": 35568.0,
                            "chargeRate": {"valueKw": 87},
                        },
                    }
                ],
                "pricingPlan": {
                    "name": "Fixed Price (75c)",
                    "pricingStrategies": [
                        {"description": "$0.75 per kWh (at all times)"}
                    ],
                },
                "idleFee": {
                    "pricePerMinute": {
                        "amount": 1.0,
                        "currency": "AUD",
                        "formatted": "$1.00",
                    },
                    "gracePeriodDuration": {"formatted": "10mins"},
                },
            }
        )

        self.assertEqual(station.id, "station-1")
        self.assertEqual(station.power_kw, 124.0)
        self.assertEqual(station.connectors[0].plug.short_name, "CCS 2")
        self.assertEqual(
            station.connectors[0].active_charge_session.charge_rate.value_kw, 87.0
        )
        self.assertEqual(station.pricing_plan.name, "Fixed Price (75c)")
        self.assertEqual(station.idle_fee.price_per_minute.formatted, "$1.00")
