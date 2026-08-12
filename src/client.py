from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any, Self

import aiohttp

from .const import (
    DEFAULT_GRAPHQL_URL,
    DEFAULT_LOCATION_BATCH_SIZE,
    DEFAULT_MAX_CONCURRENT_REQUESTS,
    DEFAULT_MAX_RATE_LIMIT_RETRIES,
    DEFAULT_MIN_REQUEST_INTERVAL,
    DEFAULT_RATE_LIMIT_RETRY_DELAY,
    DEFAULT_REQUEST_TIMEOUT,
    DEFAULT_STATION_BATCH_SIZE,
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
    charge_stations_batch,
    locations_batch,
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
        location_batch_size: int = DEFAULT_LOCATION_BATCH_SIZE,
        station_batch_size: int = DEFAULT_STATION_BATCH_SIZE,
    ):
        if max_concurrent_requests < 1:
            raise ValueError("max_concurrent_requests must be at least 1")
        if max_rate_limit_retries < 0:
            raise ValueError("max_rate_limit_retries cannot be negative")
        if rate_limit_retry_delay < 0:
            raise ValueError("rate_limit_retry_delay cannot be negative")
        if min_request_interval < 0:
            raise ValueError("min_request_interval cannot be negative")
        if location_batch_size < 1:
            raise ValueError("location_batch_size must be at least 1")
        if station_batch_size < 1:
            raise ValueError("station_batch_size must be at least 1")

        self._bearer_token = bearer_token
        self._session = session
        self._base_url = base_url
        self._timeout = timeout
        self._max_concurrent_requests = max_concurrent_requests
        self._max_rate_limit_retries = max_rate_limit_retries
        self._rate_limit_retry_delay = rate_limit_retry_delay
        self._min_request_interval = min_request_interval
        self._location_batch_size = location_batch_size
        self._station_batch_size = station_batch_size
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
        locations = await self.get_locations_by_bounds(bounds, filters)
        station_ids = [
            station.id for location in locations for station in location.charge_stations
        ]
        return await self.get_charge_stations(station_ids)

    async def get_locations_with_details_by_bounds(
        self,
        bounds: Bounds,
        filters: LocationFilter | None = None,
    ) -> list[Location]:
        location_summaries = await self.get_locations_by_bounds(bounds, filters)
        location_ids = list(
            dict.fromkeys(location.id for location in location_summaries)
        )
        batches = [
            location_ids[index : index + self._location_batch_size]
            for index in range(0, len(location_ids), self._location_batch_size)
        ]
        semaphore = asyncio.Semaphore(self._max_concurrent_requests)

        async def get_batch(batch: list[str]) -> list[Location | BaseException]:
            async with semaphore:
                return await self._get_locations_batch(batch)

        batch_results = await asyncio.gather(*(get_batch(batch) for batch in batches))
        results = [result for batch in batch_results for result in batch]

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

        return locations

    async def _get_locations_batch(
        self, location_ids: list[str]
    ) -> list[Location | BaseException]:
        variables = {
            f"location{index}": location_id
            for index, location_id in enumerate(location_ids)
        }
        try:
            payload = await self._graphql(
                locations_batch(len(location_ids)),
                variables=variables,
                allow_partial_data=True,
            )
        except ChargefoxError:
            return await self._get_locations_individually(location_ids)

        results: list[Location | BaseException | None] = [None] * len(location_ids)
        failed: list[tuple[int, str]] = []
        for index, location_id in enumerate(location_ids):
            location = payload.get(f"location{index}")
            if location is None:
                failed.append((index, location_id))
            else:
                results[index] = Location.from_graphql(location)

        retries = await self._get_locations_individually(
            [location_id for _, location_id in failed]
        )
        for (index, _), retry in zip(failed, retries, strict=True):
            results[index] = retry

        return [result for result in results if result is not None]

    async def _get_locations_individually(
        self, location_ids: list[str]
    ) -> list[Location | BaseException]:
        return list(
            await asyncio.gather(
                *(self.get_location(location_id) for location_id in location_ids),
                return_exceptions=True,
            )
        )

    async def get_charge_stations(self, station_ids: list[str]) -> list[ChargeStation]:
        if not station_ids:
            return []

        unique_station_ids = list(dict.fromkeys(station_ids))
        batches = [
            unique_station_ids[index : index + self._station_batch_size]
            for index in range(0, len(unique_station_ids), self._station_batch_size)
        ]
        semaphore = asyncio.Semaphore(self._max_concurrent_requests)

        async def get_batch(batch: list[str]) -> list[ChargeStation | BaseException]:
            async with semaphore:
                return await self._get_charge_stations_batch(batch)

        batch_results = await asyncio.gather(*(get_batch(batch) for batch in batches))
        results = [result for batch in batch_results for result in batch]

        stations: list[ChargeStation] = []
        failures: list[ChargefoxError] = []
        for result in results:
            if isinstance(result, ChargefoxError):
                failures.append(result)
            elif isinstance(result, BaseException):
                raise result
            else:
                stations.append(result)

        if failures and not stations:
            raise failures[0]

        return stations

    async def _get_charge_stations_batch(
        self, station_ids: list[str]
    ) -> list[ChargeStation | BaseException]:
        variables = {
            f"station{index}": station_id
            for index, station_id in enumerate(station_ids)
        }
        try:
            payload = await self._graphql(
                charge_stations_batch(len(station_ids)),
                variables=variables,
                allow_partial_data=True,
            )
        except ChargefoxError:
            return await self._get_charge_stations_individually(station_ids)

        results: list[ChargeStation | BaseException | None] = [None] * len(station_ids)
        failed: list[tuple[int, str]] = []
        for index, station_id in enumerate(station_ids):
            station = payload.get(f"station{index}")
            if station is None:
                failed.append((index, station_id))
            else:
                results[index] = ChargeStation.from_graphql(station)

        retries = await self._get_charge_stations_individually(
            [station_id for _, station_id in failed]
        )
        for (index, _), retry in zip(failed, retries, strict=True):
            results[index] = retry

        return [result for result in results if result is not None]

    async def _get_charge_stations_individually(
        self, station_ids: list[str]
    ) -> list[ChargeStation | BaseException]:
        return list(
            await asyncio.gather(
                *(self.get_charge_station(station_id) for station_id in station_ids),
                return_exceptions=True,
            )
        )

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
        *,
        allow_partial_data: bool = False,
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
            if allow_partial_data and isinstance(payload.get("data"), Mapping):
                return dict(payload["data"])
            raise ChargefoxGraphQLError(errors)

        data = payload.get("data")
        if not isinstance(data, Mapping):
            raise ChargefoxParseError("Chargefox response did not include data")

        return dict(data)
