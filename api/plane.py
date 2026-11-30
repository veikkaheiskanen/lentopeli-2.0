"""Headless flight logic for the player's plane (and, via subclassing, bot planes).

Distance conversion
-------------------
The original Pygame game measured flights in SVG map units of a Mercator
world map (1009.7 units across 359.6 degrees of longitude) and moved the
plane 0.06 units per rendered frame at a fixed 60 FPS. Earnings were
    int(distance_units * 2 * (1 + 0.25 * ticket_level)) * money_multiplier

Flights now use real great-circle distance in km. To keep the existing
balance, km are converted back into the old distance unit with
KM_PER_DISTANCE_UNIT. Measured over large Nordic airport pairs
(FI/SE/NO/DK), one old SVG unit corresponded to 17.9-22.3 km, median ~20.1,
so 20 km is used. The formulas themselves are unchanged.
"""

from map import distance_km

# Calibrated: ~20 km per old SVG map unit at Nordic latitudes (see above).
KM_PER_DISTANCE_UNIT = 20.0

# Old speed was 0.06 SVG units per frame at 60 FPS -> 3.6 units/s -> 72 km/s.
BASE_SPEED_KM_PER_S = 0.06 * 60 * KM_PER_DISTANCE_UNIT

# Old game refused flights shorter than 1 SVG unit.
MIN_FLIGHT_KM = 1 * KM_PER_DISTANCE_UNIT


def flight_earnings(flight_distance_km, economy):
    """Earnings for a flight: unchanged formula, applied to the old distance unit."""
    distance_units = flight_distance_km / KM_PER_DISTANCE_UNIT
    ticket_level = economy.upgrades["ticket_price"]["level"]
    base_earnings = int(distance_units * 2 * (1 + 0.25 * ticket_level))
    multiplier = economy.rebirth.money_multiplier()
    return int(base_earnings * multiplier)


def flight_speed_km_per_s(economy):
    """Flight speed including the flight_speed (+20% per level) upgrade."""
    speed_level = economy.upgrades["flight_speed"]["level"]
    return BASE_SPEED_KM_PER_S * (1 + 0.20 * speed_level)


class Plane:
    """Represents the player's primary paper airplane."""

    def __init__(self, starting_airport):
        self.current_airport = starting_airport
        self.is_flying = False
        self.flight_distance = 0.0  # km
        self.distance_flown = 0.0  # km
        self.origin = None
        self.destination = None
        self.last_earnings = 0

    @property
    def progress(self):
        """Fraction (0..1) of the current flight completed."""
        if not self.is_flying or self.flight_distance <= 0:
            return 0.0
        return min(self.distance_flown / self.flight_distance, 1.0)

    def get_flight_info(self, destination_airport, economy):
        """Calculates distance (km), ticket level and expected earnings for a flight."""
        distance = distance_km(self.current_airport, destination_airport)
        ticket_level = economy.upgrades["ticket_price"]["level"]
        return distance, ticket_level, flight_earnings(distance, economy)

    def start_flight(self, destination_airport, economy):
        """Initiates a flight toward the chosen destination airport."""
        if self.is_flying or not self.current_airport:
            return False

        flight_distance = distance_km(self.current_airport, destination_airport)

        # Do not start flight if plane is already at the destination
        if flight_distance < MIN_FLIGHT_KM:
            return False

        self.flight_distance = flight_distance
        self.distance_flown = 0.0
        self.origin = self.current_airport
        self.destination = destination_airport
        self.is_flying = True
        return True

    def update(self, delta_time, economy):
        """Advances the flight by real elapsed time; returns earnings on landing, else 0."""
        if not self.is_flying:
            return 0

        self.distance_flown += flight_speed_km_per_s(economy) * delta_time
        if self.distance_flown < self.flight_distance:
            return 0

        self.is_flying = False
        self.current_airport = self.destination
        self.distance_flown = self.flight_distance

        earnings = flight_earnings(self.flight_distance, economy)
        economy.money += earnings
        self.last_earnings = earnings
        return earnings
