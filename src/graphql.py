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
          startMeterValue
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
