LOCATIONS_BY_BOUNDS = """
query LocationsByBounds(
  $sw: GeoLocationInput!
  $ne: GeoLocationInput!
  $filters: LocationFilterInput
) {
  locationsByBounds(
    sw: $sw
    ne: $ne
    filters: $filters
  ) {
    id
    lat
    lng
    chargeStations {
      id
      status
      power
    }
  }
}
"""


LOCATION = """
query Location($locationId: ID!) {
  location(id: $locationId) {
    id
    name
    directions
    lat
    lng
    chargeStations {
      id
      name
      status
      online
      enabled
      vendor
      model
      power
      connectors {
        id
        available
        preparing
        status
        plug {
          id
          shortName
          iconUrl
          iconNoLabelUrl
        }
        activeChargeSession {
          id
          currentState
          startTime
          stateOfCharge
          totalConsumption
          chargeRate {
            valueKw
          }
        }
      }
    }
  }
}
"""


LOCATION_FIELDS = """
fragment LocationFields on Location {
  id
  name
  directions
  lat
  lng
  chargeStations {
    id
    name
    status
    online
    enabled
    vendor
    model
    power
    connectors {
      id
      available
      preparing
      status
      plug {
        id
        shortName
        iconUrl
        iconNoLabelUrl
      }
      activeChargeSession {
        id
        currentState
        startTime
        stateOfCharge
        totalConsumption
        chargeRate {
          valueKw
        }
      }
    }
  }
}
"""


def locations_batch(location_count: int) -> str:
    variables = ", ".join(f"$location{index}: ID!" for index in range(location_count))
    locations = "\n".join(
        f"  location{index}: location(id: $location{index}) {{ ...LocationFields }}"
        for index in range(location_count)
    )
    return f"query Locations({variables}) {{\n{locations}\n}}\n{LOCATION_FIELDS}"


CHARGE_STATION = """
query ChargeStation($stationId: ID!) {
  chargeStation(id: $stationId) {
    id
    name
    chargeBoxIdentity
    status
    online
    enabled
    vendor
    model
    firmwareVersion
    publicNote
    power
    chargingExperience
    chargeExperience
    location {
      id
      name
      directions
      lat
      lng
    }
    connectors {
      id
      available
      preparing
      status
      plug {
        id
        shortName
        iconUrl
        iconNoLabelUrl
      }
      activeChargeSession {
        id
        currentState
        startTime
        stateOfCharge
        startMeterValue
        totalConsumption
        chargeRate {
          valueKw
        }
      }
    }
    pricingPlan {
      name
      pricingStrategies {
        description
      }
    }
    idleFee {
      pricePerMinute {
        amount
        currency
        formatted
      }
      gracePeriodDuration {
        formatted
      }
    }
  }
}
"""


CHARGE_STATION_FIELDS = """
fragment ChargeStationFields on ChargeStation {
  id
  name
  chargeBoxIdentity
  status
  online
  enabled
  vendor
  model
  firmwareVersion
  publicNote
  power
  chargingExperience
  chargeExperience
  location {
    id
    name
    directions
    lat
    lng
  }
  connectors {
    id
    available
    preparing
    status
    plug {
      id
      shortName
      iconUrl
      iconNoLabelUrl
    }
    activeChargeSession {
      id
      currentState
      startTime
      stateOfCharge
      totalConsumption
      chargeRate {
        valueKw
      }
    }
  }
  pricingPlan {
    name
    pricingStrategies {
      description
    }
  }
  idleFee {
    pricePerMinute {
      amount
      currency
      formatted
    }
    gracePeriodDuration {
      formatted
    }
  }
}
"""


def charge_stations_batch(station_count: int) -> str:
    variables = ", ".join(f"$station{index}: ID!" for index in range(station_count))
    stations = "\n".join(
        f"  station{index}: chargeStation(id: $station{index}) "
        "{ ...ChargeStationFields }"
        for index in range(station_count)
    )
    return (
        f"query ChargeStations({variables}) {{\n{stations}\n}}\n{CHARGE_STATION_FIELDS}"
    )


CONNECTOR = """
query Connector($connectorId: ID!) {
  connector(id: $connectorId) {
    id
    available
    preparing
    status
    plug {
      id
      shortName
      iconUrl
      iconNoLabelUrl
    }
    chargeStation {
      id
      name
      status
      power
    }
    activeChargeSession {
      id
      currentState
      startTime
      stateOfCharge
      startMeterValue
      totalConsumption
      chargeRate {
        valueKw
      }
    }
  }
}
"""


PLUGS = """
query Plugs {
  plugs {
    id
    shortName
    iconUrl
    iconNoLabelUrl
  }
}
"""


VEHICLE_MAKES = """
query VehicleMakes {
  vehicleMakes {
    id
    name
  }
}
"""


NETWORKS = """
query Networks {
  networks {
    id
    name
  }
}
"""
