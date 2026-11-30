"""Headless game container: wires the existing systems together.

Game rules live in Economy, Rebirth, Plane and BotPlane; this class only
creates them the same way the old main.py did, advances time, and turns the
state into JSON-friendly dicts.
"""

import os

import database
import save_manager
from economy import Economy
from map import WorldMap, airport_to_dict
from plane import Plane
from rebirth import Rebirth

STARTING_COUNTRIES = ["FI"]
AUTO_SAVE_INTERVAL = 15.0  # seconds, same as the old main loop


def database_config_from_env():
    """Database connection settings from environment variables (only those set)."""
    config = {
        "host": os.environ.get("DB_HOST"),
        "port": os.environ.get("DB_PORT"),
        "user": os.environ.get("DB_USER"),
        "password": os.environ.get("DB_PASSWORD"),
        "database": os.environ.get("DB_NAME"),
    }
    if config["port"] is not None:
        config["port"] = int(config["port"])
    return {key: value for key, value in config.items() if value is not None}


def _find_starting_airport(airports):
    """Helsinki-Vantaa (EFHK), else any Finnish airport, else the first airport."""
    for airport in airports:
        if airport[2] == "EFHK":
            return airport
    for airport in airports:
        if airport[4] == "FI":
            return airport
    return airports[0] if airports else None


def _upgrades_to_dict(upgrades):
    return {
        upgrade_id: {
            "title": upgrade.get("title"),
            "description": upgrade.get("desc"),
            "cost": upgrade.get("cost"),
            "level": upgrade.get("level"),
            "max": upgrade.get("max"),
            "country": upgrade.get("country"),
        }
        for upgrade_id, upgrade in upgrades.items()
    }


def _plane_to_dict(plane):
    return {
        "current_airport": plane.current_airport[2] if plane.current_airport else None,
        "origin": plane.origin[2] if plane.is_flying and plane.origin else None,
        "destination": plane.destination[2] if plane.is_flying and plane.destination else None,
        "is_flying": plane.is_flying,
        "progress": plane.progress,
        "distance_km": plane.flight_distance if plane.is_flying else 0.0,
        "distance_flown_km": plane.distance_flown if plane.is_flying else 0.0,
        "last_earnings": plane.last_earnings,
    }


class Game:
    def __init__(self, airports=None, save_path=save_manager.SAVE_FILE):
        self.save_path = save_path
        if airports is None:
            airports = database.fetch_large_airports(**database_config_from_env())

        self.world_map = WorldMap(airports, unlocked_countries=STARTING_COUNTRIES)
        self.economy = Economy(starting_countries=STARTING_COUNTRIES)
        self.rebirth = Rebirth(self.economy)
        self.economy.rebirth = self.rebirth
        self.economy._world_map = self.world_map  # Back-reference so bots can query airports
        self.plane = Plane(_find_starting_airport(self.world_map.airports))
        self.rebirth.ensure_bots()

        # Persisted dev-console flag (the console itself was a Pygame overlay)
        self.cheater_tagged = False
        self._auto_save_timer = 0.0

    # ── persistence ──────────────────────────────────────────────────────────

    def load(self):
        save_data = save_manager.load_game(self.save_path)
        if not save_data:
            return False
        return save_manager.apply_save(
            save_data, self.economy, self.world_map, self.plane, dev_console=self
        )

    def save(self):
        return save_manager.save_game(
            self.save_path,
            economy=self.economy,
            world_map=self.world_map,
            plane=self.plane,
            dev_console=self,
        )

    # ── simulation ───────────────────────────────────────────────────────────

    def update(self, delta_time):
        """Advances the simulation by real elapsed seconds (old main-loop order)."""
        self.economy.update(delta_time)
        self.plane.update(delta_time, self.economy)
        for bot in self.rebirth.bots:
            bot.update(delta_time)

        self._auto_save_timer += delta_time
        if self._auto_save_timer >= AUTO_SAVE_INTERVAL:
            self._auto_save_timer = 0.0
            self.save()

    # ── actions ──────────────────────────────────────────────────────────────

    def buy_upgrade(self, upgrade_id):
        return self.economy.buy_upgrade(upgrade_id, self.world_map.unlock_country)

    def buy_rebirth_upgrade(self, upgrade_id):
        return self.rebirth.buy_upgrade(upgrade_id)

    def perform_rebirth(self):
        if not self.rebirth.can_rebirth():
            return False
        self.rebirth.perform_rebirth()
        return True

    def _flight_destination(self, airport_id):
        """Destination allowed by the old map UI: unlocked and not the current airport."""
        airport = self.world_map.find_airport(airport_id)
        if not airport or not self.world_map.is_unlocked(airport[4]):
            return None
        if self.plane.current_airport and airport[2] == self.plane.current_airport[2]:
            return None
        return airport

    def flight_info(self, airport_id):
        airport = self._flight_destination(airport_id)
        if not airport or not self.plane.current_airport:
            return None
        distance, ticket_level, earnings = self.plane.get_flight_info(airport, self.economy)
        return {
            "origin": self.plane.current_airport[2],
            "destination": airport[2],
            "distance_km": distance,
            "ticket_level": ticket_level,
            "earnings": earnings,
        }

    def start_flight(self, airport_id):
        airport = self._flight_destination(airport_id)
        if not airport:
            return False
        return self.plane.start_flight(airport, self.economy)

    # ── JSON views ───────────────────────────────────────────────────────────

    def unlocked_countries(self):
        return sorted(self.world_map.unlocked_countries or [])

    def state(self):
        return {
            "money": self.economy.money,
            "upgrades": _upgrades_to_dict(self.economy.upgrades),
            "rebirth": {
                "count": self.rebirth.rebirth_count,
                "points": self.rebirth.rb_points,
                "can_rebirth": self.rebirth.can_rebirth(),
                "rebirths_available": int(self.economy.money // 1000) if self.rebirth.can_rebirth() else 0,
                "rb_per_rebirth": self.rebirth.rb_per_rebirth(),
                "money_multiplier": self.rebirth.money_multiplier(),
                "upgrades": _upgrades_to_dict(self.rebirth.upgrades),
            },
            "unlocked_countries": self.unlocked_countries(),
            "flight": _plane_to_dict(self.plane),
            "bots": [{"id": bot.id, **_plane_to_dict(bot)} for bot in self.rebirth.bots],
            "cheater_tagged": self.cheater_tagged,
        }

    def map_state(self):
        return {
            "airports": [airport_to_dict(airport) for airport in self.world_map.airports],
            "unlocked_countries": self.unlocked_countries(),
        }

    def airport(self, airport_id):
        return airport_to_dict(self.world_map.find_airport(airport_id))
