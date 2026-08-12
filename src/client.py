from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any, Self

import aiohttp

from .const import (
    DEFAULT_GRAPHQL_URL,
    DEFAULT_MAX_CONCURRENT_REQUESTS,
    DEFAULT_MAX_RATE_LIMIT_RETRIES,
    DEFAULT_MIN_REQUEST_INTERVAL,
    DEFAULT_RATE_LIMIT_RETRY_DELAY,
    DEFAULT_REQUEST_TIMEOUT,
)
from .exceptions import (
    ChargefoxConnectionError,
    ChargefoxError,
    ChargefoxGraphQLError,
    ChargefoxHTTPError,
    ChargefoxParseError,
)
from .graphql import (
    CHARGE_STATION,
    CONNECTOR,
    LOCATION,
    LOCATIONS_BY_BOUNDS,
    NETWORKS,
    PLUGS,
    VEHICLE_MAKES,
)
from .models import (
    Bounds,
    ChargeStation,
    Connector,
    Location,
    LocationFilter,
    LocationSummary,
    Network,
    Plug,
    VehicleMake,
)


class ChargefoxClient:
    def __init__(
        self,
        bearer_token: str | None = None,
        session: aiohttp.ClientSession | None = None,
        *,
        base_url: str = DEFAULT_GRAPHQL_URL,
        timeout: float = DEFAULT_REQUEST_TIMEOUT,
        max_concurrent_requests: int = DEFAULT_MAX_CONCURRENT_REQUESTS,
        max_rate_limit_retries: int = DEFAULT_MAX_RATE_LIMIT_RETRIES,
        rate_limit_retry_delay: float = DEFAULT_RATE_LIMIT_RETRY_DELAY,
        min_request_interval: float = DEFAULT_MIN_REQUEST_INTERVAL,
    ):
        if max_concurrent_requests < 1:
            raise ValueError("max_concurrent_requests must be at least 1")
        if max_rate_limit_retries < 0:
            raise ValueError("max_rate_limit_retries cannot be negative")
        if rate_limit_retry_delay < 0:
            raise ValueError("rate_limit_retry_delay cannot be negative")
        if min_request_interval < 0:
            raise ValueError("min_request_interval cannot be negative")

        self._bearer_token = bearer_token
        self._session = session
        self._base_url = base_url
        self._timeout = timeout
        self._max_concurrent_requests = max_concurrent_requests
        self._max_rate_limit_retries = max_rate_limit_retries
        self._rate_limit_retry_delay = rate_limit_retry_delay
        self._min_request_interval = min_request_interval
        self._request_gate = asyncio.Lock()
        self._next_request_at = 0.0
        self._owns_session = session is None

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if (
            self._owns_session
            and self._session is not None
            and not self._session.closed
        ):
            await self._session.close()

    async def get_locations_by_bounds(
        self,
        bounds: Bounds,
        filters: LocationFilter | None = None,
    ) -> list[LocationSummary]:
        payload = await self._graphql(
            LOCATIONS_BY_BOUNDS,
            variables={
                **bounds.to_graphql_input(),
                **({"filters": filters.to_graphql_input()} if filters else {}),
            },
        )

        return [
            LocationSummary.from_graphql(location)
            for location in payload["locationsByBounds"]
        ]

    async def get_charge_stations_by_bounds(
        self,
        bounds: Bounds,
        filters: LocationFilter | None = None,
    ) -> list[ChargeStation]:
        location_summaries = await self.get_locations_by_bounds(bounds, filters)
        semaphore = asyncio.Semaphore(self._max_concurrent_requests)

        async def get_location(location_id: str) -> Location:
            async with semaphore:
                return await self.get_location(location_id)

        results = await asyncio.gather(
            *(get_location(location.id) for location in location_summaries),
            return_exceptions=True,
        )

        locations: list[Location] = []
        failures: list[ChargefoxError] = []
        for result in results:
            if isinstance(result, ChargefoxError):
                failures.append(result)
            elif isinstance(result, BaseException):
                raise result
            else:
                locations.append(result)

        if failures and not locations:
            raise failures[0]

        stations: list[ChargeStation] = []
        seen_station_ids: set[str] = set()
        for location in locations:
            for station in location.charge_stations:
                if station.id in seen_station_ids:
                    continue

                seen_station_ids.add(station.id)
                stations.append(station)

        return stations

    async def get_charge_stations(self, station_ids: list[str]) -> list[ChargeStation]:
        if not station_ids:
            return []

        unique_station_ids = list(dict.fromkeys(station_ids))
        stations = await asyncio.gather(
            *(self.get_charge_station(station_id) for station_id in unique_station_ids)
        )
        return list(stations)

    async def get_location(self, location_id: str) -> Location:
        payload = await self._graphql(LOCATION, variables={"locationId": location_id})
        location = payload.get("location")
        if location is None:
            raise ChargefoxParseError("Chargefox response returned no location data")

        return Location.from_graphql(location)

    async def get_charge_station(self, station_id: str) -> ChargeStation:
        payload = await self._graphql(
            CHARGE_STATION, variables={"stationId": station_id}
        )
        charge_station = payload.get("chargeStation")
        if charge_station is None:
            raise ChargefoxParseError(
                "Chargefox response returned no charge station data"
            )

        return ChargeStation.from_graphql(charge_station)

    async def get_connector(self, connector_id: str) -> Connector:
        payload = await self._graphql(
            CONNECTOR, variables={"connectorId": connector_id}
        )
        connector = payload.get("connector")
        if connector is None:
            raise ChargefoxParseError("Chargefox response returned no connector data")

        return Connector.from_graphql(connector)

    async def get_plugs(self) -> list[Plug]:
        payload = await self._graphql(PLUGS)
        return [Plug.from_graphql(plug) for plug in payload["plugs"]]

    async def get_vehicle_makes(self) -> list[VehicleMake]:
        payload = await self._graphql(VEHICLE_MAKES)
        return [
            VehicleMake.from_graphql(vehicle_make)
            for vehicle_make in payload["vehicleMakes"]
        ]

    async def get_networks(self) -> list[Network]:
        payload = await self._graphql(NETWORKS)
        return [Network.from_graphql(network) for network in payload["networks"]]

    async def _ensure_session(self) -> aiohttp.ClientSession:
        if self._session is not None:
            return self._session

        timeout = aiohttp.ClientTimeout(total=self._timeout)
        self._session = aiohttp.ClientSession(timeout=timeout)
        return self._session

    async def _wait_for_request_slot(self) -> None:
        async with self._request_gate:
            loop = asyncio.get_running_loop()
            delay = self._next_request_at - loop.time()
            if delay > 0:
                await asyncio.sleep(delay)

            self._next_request_at = loop.time() + self._min_request_interval

    async def _defer_requests(self, delay: float) -> None:
        async with self._request_gate:
            retry_at = asyncio.get_running_loop().time() + max(delay, 0.0)
            self._next_request_at = max(self._next_request_at, retry_at)

    async def _graphql(
        self,
        query: str,
        variables: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        session = await self._ensure_session()
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        if self._bearer_token:
            headers["Authorization"] = f"Bearer {self._bearer_token}"

        for attempt in range(self._max_rate_limit_retries + 1):
            await self._wait_for_request_slot()
            try:
                async with session.post(
                    self._base_url,
                    json={
                        "query": query,
                        "variables": variables or {},
                    },
                    headers=headers,
                ) as response:
                    response_text = await response.text()

                    if (
                        response.status == 429
                        and attempt < self._max_rate_limit_retries
                    ):
                        retry_after = response.headers.get("Retry-After")
                        try:
                            delay = float(retry_after) if retry_after else None
                        except ValueError:
                            delay = None

                        if delay is None:
                            delay = self._rate_limit_retry_delay * (2**attempt)

                        await self._defer_requests(delay)
                        continue

                    if response.status >= 400:
                        raise ChargefoxHTTPError(
                            f"Chargefox request failed with HTTP {response.status}",
                            status_code=response.status,
                            response_text=response_text,
                        )

                    try:
                        payload = await response.json()
                    except (aiohttp.ContentTypeError, ValueError) as exc:
                        raise ChargefoxParseError(
                            "Chargefox returned invalid JSON"
                        ) from exc

                    break

            except aiohttp.ClientError as exc:
                raise ChargefoxConnectionError("Chargefox request failed") from exc

        if errors := payload.get("errors"):
            raise ChargefoxGraphQLError(errors)

        data = payload.get("data")
        if not isinstance(data, Mapping):
            raise ChargefoxParseError("Chargefox response did not include data")

        return dict(data)
