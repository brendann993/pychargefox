from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any


def _as_float(value: Any) -> float | None:
    if value is None:
        return None

    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _as_int(value: Any) -> int | None:
    if value is None:
        return None

    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _as_bool(value: Any) -> bool | None:
    if value is None:
        return None

    if isinstance(value, bool):
        return value

    return bool(value)


def _as_datetime(value: Any) -> datetime | None:
    if value is None or not isinstance(value, str):
        return None

    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _as_mapping(value: Any) -> Mapping[str, Any] | None:
    if isinstance(value, Mapping):
        return value

    return None


class ChargingSpeed(StrEnum):
    STANDARD = "standard"
    FAST = "fast"
    ULTRA_RAPID = "ultra_rapid"


@dataclass(slots=True)
class Bounds:
    south: float
    west: float
    north: float
    east: float

    def to_graphql_input(self) -> dict[str, dict[str, float]]:
        return {
            "sw": {"lat": self.south, "lng": self.west},
            "ne": {"lat": self.north, "lng": self.east},
        }


@dataclass(slots=True)
class LocationFilter:
    charging_speeds: list[ChargingSpeed] | None = None
    plug_ids: list[str] | None = None
    network_ids: list[str] | None = None

    def to_graphql_input(self) -> dict[str, list[str]]:
        payload: dict[str, list[str]] = {}

        if self.charging_speeds:
            payload["chargingSpeeds"] = [speed.value for speed in self.charging_speeds]

        if self.plug_ids:
            payload["plugIds"] = list(self.plug_ids)

        if self.network_ids:
            payload["networkIds"] = list(self.network_ids)

        return payload


@dataclass(slots=True)
class StationSummary:
    id: str
    status: str | None
    power_kw: float | None

    @classmethod
    def from_graphql(cls, data: Mapping[str, Any]) -> StationSummary:
        return cls(
            id=str(data["id"]),
            status=data.get("status"),
            power_kw=_as_float(data.get("power")),
        )


@dataclass(slots=True)
class LocationSummary:
    id: str
    latitude: float
    longitude: float
    charge_stations: list[StationSummary]

    @classmethod
    def from_graphql(cls, data: Mapping[str, Any]) -> LocationSummary:
        return cls(
            id=str(data["id"]),
            latitude=float(data["lat"]),
            longitude=float(data["lng"]),
            charge_stations=[
                StationSummary.from_graphql(charge_station)
                for charge_station in data.get("chargeStations", [])
            ],
        )


@dataclass(slots=True)
class Money:
    amount: float | None = None
    currency: str | None = None
    formatted: str | None = None

    @classmethod
    def from_graphql(cls, data: Mapping[str, Any] | None) -> Money | None:
        if data is None:
            return None

        return cls(
            amount=_as_float(data.get("amount")),
            currency=data.get("currency"),
            formatted=data.get("formatted"),
        )


@dataclass(slots=True)
class Duration:
    formatted: str | None = None

    @classmethod
    def from_graphql(cls, data: Mapping[str, Any] | None) -> Duration | None:
        if data is None:
            return None

        return cls(formatted=data.get("formatted"))


@dataclass(slots=True)
class PricingStrategy:
    description: str | None = None

    @classmethod
    def from_graphql(cls, data: Mapping[str, Any]) -> PricingStrategy:
        return cls(description=data.get("description"))


@dataclass(slots=True)
class PricingPlan:
    name: str | None = None
    pricing_strategies: list[PricingStrategy] = field(default_factory=list)

    @classmethod
    def from_graphql(cls, data: Mapping[str, Any] | None) -> PricingPlan | None:
        if data is None:
            return None

        return cls(
            name=data.get("name"),
            pricing_strategies=[
                PricingStrategy.from_graphql(pricing_strategy)
                for pricing_strategy in data.get("pricingStrategies", [])
            ],
        )


@dataclass(slots=True)
class IdleFee:
    price_per_minute: Money | None = None
    grace_period_duration: Duration | None = None

    @classmethod
    def from_graphql(cls, data: Mapping[str, Any] | None) -> IdleFee | None:
        if data is None:
            return None

        return cls(
            price_per_minute=Money.from_graphql(data.get("pricePerMinute")),
            grace_period_duration=Duration.from_graphql(
                data.get("gracePeriodDuration")
            ),
        )


@dataclass(slots=True)
class Address:
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_graphql(cls, data: Mapping[str, Any] | None) -> Address | None:
        if data is None:
            return None

        return cls(raw=dict(data))


@dataclass(slots=True)
class Plug:
    id: str
    short_name: str
    icon_url: str | None = None
    icon_no_label_url: str | None = None

    @classmethod
    def from_graphql(cls, data: Mapping[str, Any]) -> Plug:
        return cls(
            id=str(data["id"]),
            short_name=data.get("shortName") or "",
            icon_url=data.get("iconUrl"),
            icon_no_label_url=data.get("iconNoLabelUrl"),
        )


@dataclass(slots=True)
class ChargeRate:
    value_kw: float | None = None

    @classmethod
    def from_graphql(cls, data: Mapping[str, Any] | None) -> ChargeRate | None:
        if data is None:
            return None

        return cls(value_kw=_as_float(data.get("valueKw")))


@dataclass(slots=True)
class ChargeSession:
    id: str
    current_state: str | None = None
    start_time: datetime | None = None
    state_of_charge: str | None = None
    start_meter_value: float | None = None
    total_consumption: float | None = None
    charge_rate: ChargeRate | None = None

    @classmethod
    def from_graphql(cls, data: Mapping[str, Any]) -> ChargeSession:
        return cls(
            id=str(data["id"]),
            current_state=data.get("currentState"),
            start_time=_as_datetime(data.get("startTime")),
            state_of_charge=data.get("stateOfCharge"),
            start_meter_value=_as_float(data.get("startMeterValue")),
            total_consumption=_as_float(data.get("totalConsumption")),
            charge_rate=ChargeRate.from_graphql(_as_mapping(data.get("chargeRate"))),
        )


@dataclass(slots=True)
class Connector:
    id: str
    available: bool | None = None
    preparing: bool | None = None
    status: str | None = None
    plug: Plug | None = None
    active_charge_session: ChargeSession | None = None
    charge_station: ChargeStation | None = None

    @classmethod
    def from_graphql(cls, data: Mapping[str, Any]) -> Connector:
        return cls(
            id=str(data["id"]),
            available=_as_bool(data.get("available")),
            preparing=_as_bool(data.get("preparing")),
            status=data.get("status"),
            plug=Plug.from_graphql(_as_mapping(data.get("plug")))
            if data.get("plug")
            else None,
            active_charge_session=(
                ChargeSession.from_graphql(data["activeChargeSession"])
                if data.get("activeChargeSession")
                else None
            ),
            charge_station=(
                ChargeStation.from_graphql(
                    data["chargeStation"], include_connectors=False
                )
                if data.get("chargeStation")
                else None
            ),
        )


@dataclass(slots=True)
class Network:
    id: str | None = None
    name: str | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_graphql(cls, data: Mapping[str, Any]) -> Network:
        return cls(
            id=data.get("id"),
            name=data.get("name"),
            raw=dict(data),
        )


@dataclass(slots=True)
class VehicleMake:
    id: str
    name: str

    @classmethod
    def from_graphql(cls, data: Mapping[str, Any]) -> VehicleMake:
        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
        )


@dataclass(slots=True)
class ChargeStation:
    id: str
    name: str | None = None
    charge_box_identity: str | None = None
    status: str | None = None
    online: bool | None = None
    enabled: bool | None = None
    vendor: str | None = None
    model: str | None = None
    firmware_version: str | None = None
    public_note: str | None = None
    power_kw: float | None = None
    location: Location | None = None
    pricing_plan: PricingPlan | None = None
    idle_fee: IdleFee | None = None
    connectors: list[Connector] = field(default_factory=list)
    charging_experience: str | None = None
    charge_experience: str | None = None

    @classmethod
    def from_graphql(
        cls,
        data: Mapping[str, Any],
        *,
        include_connectors: bool = True,
    ) -> ChargeStation:
        location = None
        if data.get("location"):
            location = Location.from_graphql(
                data["location"],
                include_charge_stations=False,
            )

        connectors: list[Connector] = []
        if include_connectors:
            connectors = [
                Connector.from_graphql(connector)
                for connector in data.get("connectors", [])
            ]

        return cls(
            id=str(data["id"]),
            name=data.get("name"),
            charge_box_identity=data.get("chargeBoxIdentity"),
            status=data.get("status"),
            online=_as_bool(data.get("online")),
            enabled=_as_bool(data.get("enabled")),
            vendor=data.get("vendor"),
            model=data.get("model"),
            firmware_version=data.get("firmwareVersion"),
            public_note=data.get("publicNote"),
            power_kw=_as_float(data.get("power")),
            location=location,
            pricing_plan=PricingPlan.from_graphql(_as_mapping(data.get("pricingPlan"))),
            idle_fee=IdleFee.from_graphql(_as_mapping(data.get("idleFee"))),
            connectors=connectors,
            charging_experience=data.get("chargingExperience"),
            charge_experience=data.get("chargeExperience"),
        )


@dataclass(slots=True)
class Location:
    id: str
    name: str | None = None
    directions: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    address: Address | None = None
    charge_stations: list[ChargeStation] = field(default_factory=list)

    @classmethod
    def from_graphql(
        cls,
        data: Mapping[str, Any],
        *,
        include_charge_stations: bool = True,
    ) -> Location:
        charge_stations: list[ChargeStation] = []
        if include_charge_stations:
            charge_stations = [
                ChargeStation.from_graphql(charge_station)
                for charge_station in data.get("chargeStations", [])
            ]

        return cls(
            id=str(data["id"]),
            name=data.get("name"),
            directions=data.get("directions"),
            latitude=_as_float(data.get("lat")),
            longitude=_as_float(data.get("lng")),
            address=Address.from_graphql(_as_mapping(data.get("address"))),
            charge_stations=charge_stations,
        )
