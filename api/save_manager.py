import json
import os
import tempfile


SAVE_FILE = "savegame.json"


def save_game(save_path=SAVE_FILE, economy=None, world_map=None, plane=None, dev_console=None):
    try:
        data = {
            "version": 1,
            "economy": {
                "money": economy.money if economy else 100,
                "upgrades": {
                    uid: {
                        "level": u.get("level", 0),
                        "cost": u.get("cost", 0)
                    }
                    for uid, u in (economy.upgrades.items() if economy else [])
                }
            },
            "rebirth": None,
            "map": {
                "unlocked_countries": list(world_map.unlocked_countries) if (world_map and world_map.unlocked_countries is not None) else []
            },
            "plane": None,
            "dev_console": {
                "cheater_tagged": dev_console.cheater_tagged if dev_console else False
            }
        }

        if economy and hasattr(economy, "rebirth"):
            rb = economy.rebirth
            data["rebirth"] = {
                "rebirth_count": rb.rebirth_count,
                "rb_points": rb.rb_points,
                "upgrades": {
                    uid: {
                        "level": u.get("level", 0),
                        "cost": u.get("cost", 0)
                    }
                    for uid, u in rb.upgrades.items()
                }
            }

        if plane:
            current_icao = None
            if plane.current_airport:
                current_icao = plane.current_airport[2]
            elif plane.destination:
                current_icao = plane.destination[2]

            # Geographic game state only (the old SVG pixel "position" is no longer saved)
            data["plane"] = {
                "current_airport_icao": current_icao
            }

        dir_name = os.path.dirname(os.path.abspath(save_path))
        with tempfile.NamedTemporaryFile("w", dir=dir_name, delete=False, encoding="utf-8") as tf:
            json.dump(data, tf, indent=2, ensure_ascii=False)
            temp_name = tf.name

        os.replace(temp_name, save_path)
        return True
    except Exception as e:
        print(f"Pelin tallennus epäonnistui: {e}")
        return False


def load_game(save_path=SAVE_FILE):
    if not os.path.exists(save_path):
        return None
    try:
        with open(save_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data
    except Exception as e:
        print(f"Tallennustiedoston lukeminen epäonnistui: {e}")
        return None


def apply_save(save_data, economy, world_map, plane, dev_console=None):
    if not save_data:
        return False

    try:
        econ_data = save_data.get("economy", {})
        if "money" in econ_data and economy:
            economy.money = econ_data["money"]

        upgrades_data = econ_data.get("upgrades", {})
        if economy and upgrades_data:
            for uid, saved_u in upgrades_data.items():
                if uid in economy.upgrades:
                    if "level" in saved_u:
                        economy.upgrades[uid]["level"] = saved_u["level"]
                    if "cost" in saved_u and saved_u["cost"] > 0:
                        economy.upgrades[uid]["cost"] = saved_u["cost"]

        rb_data = save_data.get("rebirth")
        if rb_data and economy and hasattr(economy, "rebirth"):
            rb = economy.rebirth
            rb.rebirth_count = rb_data.get("rebirth_count", rb.rebirth_count)
            rb.rb_points = rb_data.get("rb_points", rb.rb_points)
            rb_upgrades_data = rb_data.get("upgrades", {})
            for uid, saved_u in rb_upgrades_data.items():
                if uid in rb.upgrades:
                    if "level" in saved_u:
                        rb.upgrades[uid]["level"] = saved_u["level"]
                    if "cost" in saved_u and saved_u["cost"] > 0:
                        rb.upgrades[uid]["cost"] = saved_u["cost"]
            rb.ensure_bots()

        map_data = save_data.get("map", {})
        unlocked = map_data.get("unlocked_countries")
        if unlocked and world_map:
            for c in unlocked:
                world_map.unlock_country(c)
        if economy:
            economy.sync_unlocked_country_upgrades()

        # Old saves may also contain an SVG "position"; it is ignored, the ICAO is authoritative.
        plane_data = save_data.get("plane") or {}
        target_icao = plane_data.get("current_airport_icao")
        if target_icao and world_map and plane:
            matched_airport = world_map.find_airport(target_icao)
            if matched_airport:
                plane.current_airport = matched_airport
                plane.is_flying = False
                plane.origin = None
                plane.destination = None

        console_data = save_data.get("dev_console", {})
        if dev_console and console_data.get("cheater_tagged"):
            dev_console.cheater_tagged = True

        return True
    except Exception as e:
        print(f"Tallennuksen asettaminen epäonnistui: {e}")
        return False

