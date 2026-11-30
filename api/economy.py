def format_number(value):
    """Formats raw monetary values into human-readable strings (e.g. 1.5K, 2.3M)."""
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    elif value >= 1_000:
        return f"{value / 1_000:.1f}K"
    return str(int(value))


class Economy:
    """Manages player finances, available upgrades, and passive revenue generation."""

    def __init__(self, starting_countries=None):
        self.starting_countries = starting_countries or []
        self.money = 1000000.0
        self.upgrades = {
            "ticket_price": {
                "title": "Ticket Prices",
                "desc": "+25% revenue",
                "cost": 20,
                "base_cost": 20,
                "level": 0,
            },
            "flight_speed": {
                "title": "Engine Tuning",
                "desc": "+20% speed",
                "cost": 50,
                "base_cost": 50,
                "level": 0,
            },
            "marketing": {
                "title": "Airline Ads",
                "desc": "+$2/s",
                "cost": 100,
                "base_cost": 100,
                "level": 0,
            },
            "unlock_se": {
                "title": "Unlock Sweden",
                "desc": "Stockholm (ARN)",
                "cost": 300,
                "base_cost": 300,
                "level": 0,
                "max": 1,
                "country": "SE",
            },
            "unlock_no": {
                "title": "Unlock Norway",
                "desc": "Oslo (OSL)",
                "cost": 1000,
                "base_cost": 1000,
                "level": 0,
                "max": 1,
                "country": "NO",
            },
            "unlock_dk": {
                "title": "Unlock Denmark",
                "desc": "Copenhagen (CPH)",
                "cost": 3000,
                "base_cost": 3000,
                "level": 0,
                "max": 1,
                "country": "DK",
            },
        }

        # Mark default starting countries as already unlocked in upgrades
        if starting_countries:
            for upgrade_id, upgrade in self.upgrades.items():
                if "country" in upgrade and upgrade["country"] in starting_countries:
                    upgrade["level"] = 1

    def reset_upgrades(self):
        """Resets upgrade levels and prices back to initial values upon rebirth."""
        for upgrade_id, upgrade in self.upgrades.items():
            is_starting_country = (
                "country" in upgrade
                and upgrade["country"] in self.starting_countries
            )
            upgrade["level"] = 1 if is_starting_country else 0
            upgrade["cost"] = upgrade["base_cost"]
        self.sync_unlocked_country_upgrades()

    def sync_unlocked_country_upgrades(self):
        """Marks country unlock upgrades as owned when their country is unlocked."""
        world_map = getattr(self, "_world_map", None)
        if not world_map:
            return

        for upgrade in self.upgrades.values():
            country = upgrade.get("country")
            if country and world_map.is_unlocked(country):
                upgrade["level"] = 1

    def buy_upgrade(self, upgrade_id, on_unlock_callback=None):
        """Attempts to purchase the specified upgrade using current funds."""
        upgrade = self.upgrades.get(upgrade_id)
        if not upgrade or (upgrade.get("max") and upgrade["level"] >= upgrade["max"]):
            return False

        if self.money >= upgrade["cost"]:
            self.money -= upgrade["cost"]
            upgrade["level"] += 1
            if not upgrade.get("max"):
                upgrade["cost"] = int(upgrade["cost"] * 1.35)
            if "country" in upgrade and on_unlock_callback:
                on_unlock_callback(upgrade["country"])
            return True
        return False

    def update(self, delta_time):
        """Updates passive income based on airline ad marketing level."""
        marketing_level = self.upgrades["marketing"]["level"]
        if marketing_level > 0:
            multiplier = (
                self.rebirth.money_multiplier()
                if hasattr(self, "rebirth")
                else 1.0
            )
            self.money += marketing_level * 2 * delta_time * multiplier