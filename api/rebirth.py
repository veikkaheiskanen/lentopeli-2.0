import random

from plane import Plane


class Rebirth:
    """Manages the prestige/rebirth mechanic and rebirth point upgrades."""

    def __init__(self, economy):
        self.economy = economy
        self.rebirth_count = 0
        self.rb_points = 0
        self.upgrades = {
            "money_mult": {
                "title": "Money Multiplier",
                "desc": "+1x all income",
                "cost": 1,
                "level": 0,
            },
            "rb_mult": {
                "title": "RB Multiplier",
                "desc": "+1 RB per rebirth",
                "cost": 2,
                "level": 0,
            },
            "flight_bots": {
                "title": "Flight Bots",
                "desc": "+1 NPC plane earning money",
                "cost": 3,
                "level": 0,
            },
        }
        self.bots = []  # List of active BotPlane instances

    def can_rebirth(self):
        """Checks if player meets minimum cash requirement ($1000) to perform rebirth."""
        return self.economy.money >= 1000

    def rb_per_rebirth(self):
        """Calculates how many Rebirth Points (RB) a single rebirth action yields."""
        return 1 + self.upgrades["rb_mult"]["level"]

    def perform_rebirth(self):
        """Resets money and standard upgrades (including prices) while awarding Rebirth Points."""
        if self.can_rebirth():
            rebirths_gained = int(self.economy.money // 1000)
            self.rebirth_count += rebirths_gained
            self.rb_points += rebirths_gained * self.rb_per_rebirth()
            self.economy.money = 0.0
            self.economy.reset_upgrades()

    def buy_upgrade(self, upgrade_id):
        """Purchases a rebirth upgrade using Rebirth Points (RB)."""
        upgrade = self.upgrades.get(upgrade_id)
        if not upgrade:
            return False
        if self.rb_points >= upgrade["cost"]:
            self.rb_points -= upgrade["cost"]
            upgrade["level"] += 1
            if upgrade_id == "money_mult":
                upgrade["cost"] *= 2
            else:
                upgrade["cost"] = int(upgrade["cost"] * 1.8)
            if upgrade_id == "flight_bots":
                self._spawn_bot()
            return True
        return False

    def _spawn_bot(self):
        """Instantiates and spawns a new autonomous bot plane."""
        world_map = getattr(self.economy, "_world_map", None)
        if world_map and world_map.airports:
            bot = BotPlane(world_map, self.economy)
            self.bots.append(bot)

    def ensure_bots(self):
        """Ensures active bot count matches the flight_bots upgrade level."""
        world_map = getattr(self.economy, "_world_map", None)
        if not world_map:
            return
        target_bot_count = self.upgrades["flight_bots"]["level"]
        while len(self.bots) < target_bot_count:
            self._spawn_bot()

    def money_multiplier(self):
        """Income multiplier: 1.0x base + 1.0x per money_mult level."""
        return 1.0 + self.upgrades["money_mult"]["level"]


# ─────────────────────────────────────────────────────────────────────────────
# Bot planes – NPC aircraft that fly autonomously between unlocked airports
# ─────────────────────────────────────────────────────────────────────────────


class BotPlane(Plane):
    """An autonomous NPC plane that flies between random unlocked airports."""

    def __init__(self, world_map, economy):
        self.world_map = world_map
        self.economy = economy
        # Stable index of this bot (frontend may use it e.g. for colouring)
        self.id = len(economy.rebirth.bots) if hasattr(economy, "rebirth") else 0
        super().__init__(self._random_airport())
        self.idle_timer = random.uniform(0.5, 2.0)  # Initial wait before flight

    def _random_airport(self):
        """Selects a random airport within unlocked countries."""
        unlocked_countries = self.world_map.unlocked_countries or set()
        candidate_airports = [
            airport
            for airport in self.world_map.airports
            if airport[4] in unlocked_countries
        ]
        return random.choice(candidate_airports) if candidate_airports else None

    def _pick_destination(self):
        """Selects a random unlocked destination airport different from current location."""
        unlocked_countries = self.world_map.unlocked_countries or set()
        candidate_airports = [
            airport
            for airport in self.world_map.airports
            if airport[4] in unlocked_countries
            and (
                not self.current_airport
                or airport[2] != self.current_airport[2]
            )
        ]
        return random.choice(candidate_airports) if candidate_airports else None

    def update(self, delta_time):
        """Updates bot idle timing, flight progress, and revenue generation."""
        if not self.is_flying:
            self.idle_timer -= delta_time
            if self.idle_timer <= 0:
                destination = self._pick_destination()
                if destination:
                    self.start_flight(destination, self.economy)
                else:
                    self.idle_timer = 2.0
            return 0

        earnings = super().update(delta_time, self.economy)
        if not self.is_flying:
            self.idle_timer = random.uniform(1.0, 3.0)
        return earnings
