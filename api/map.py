"""Headless world map: airport geographic data and country unlock state.

The old Pygame/SVG renderer (camera, zoom, layers, tooltips, screen/SVG
coordinate conversion) was removed. Map rendering is the frontend's job;
this module only keeps the data the game rules need.

Airports are tuples as returned by database.fetch_large_airports():
    (latitude_deg, longitude_deg, ident, name, iso_country)
"""

import math

EARTH_RADIUS_KM = 6371.0


def parse_coordinate(value):
    """Parses a coordinate that may be a string with a decimal comma."""
    return float(str(value).replace(",", "."))


def distance_km(airport_a, airport_b):
    """Great-circle (haversine) distance between two airports in kilometres."""
    latitude_a = math.radians(parse_coordinate(airport_a[0]))
    longitude_a = math.radians(parse_coordinate(airport_a[1]))
    latitude_b = math.radians(parse_coordinate(airport_b[0]))
    longitude_b = math.radians(parse_coordinate(airport_b[1]))
    haversine = (
        math.sin((latitude_b - latitude_a) / 2) ** 2
        + math.cos(latitude_a)
        * math.cos(latitude_b)
        * math.sin((longitude_b - longitude_a) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(haversine))


def airport_to_dict(airport):
    """JSON representation of an airport tuple."""
    if not airport:
        return None
    return {
        "id": airport[2],
        "name": airport[3],
        "latitude": parse_coordinate(airport[0]),
        "longitude": parse_coordinate(airport[1]),
        "country": airport[4],
    }


class WorldMap:
    """Airport list plus the set of unlocked countries."""

    def __init__(self, airports, unlocked_countries=None):
        self.airports = list(airports)
        self.unlocked_countries = (
            set(unlocked_countries) if unlocked_countries is not None else None
        )

    def unlock_country(self, country_id):
        """Unlocks a country code (used as the Economy unlock callback)."""
        if self.unlocked_countries is None:
            return
        self.unlocked_countries.add(country_id)

    def is_unlocked(self, country_id):
        return self.unlocked_countries is None or country_id in self.unlocked_countries

    def find_airport(self, airport_id):
        """Locates the airport tuple matching the given ICAO identifier."""
        return next(
            (airport for airport in self.airports if airport[2] == airport_id),
            None,
        )
