const ISO2_TO_ISO3 = {
    FI: "FIN",
    SE: "SWE",
    NO: "NOR",
    DK: "DNK",
    DE: "DEU",
    GB: "GBR",
    US: "USA",
};

const API_FILES = [
    "economy.py",
    "map.py",
    "plane.py",
    "rebirth.py",
    "save_manager.py",
    "game.py",
];
const SAVE_STORAGE_KEY = "lentopeli-savegame";
const compactNumberFormatter = new Intl.NumberFormat("en-US", {
    notation: "compact",
    maximumFractionDigits: 1,
});
const integerNumberFormatter = new Intl.NumberFormat("en-US", {
    maximumFractionDigits: 0,
});

const SQLITE_DB_SHIM = `
import sqlite3

def fetch_large_airports(**kwargs):
    con = sqlite3.connect("database.db")
    cur = con.cursor()
    cur.execute(
        "SELECT latitude_deg, longitude_deg, ident, name, iso_country "
        "FROM airport "
        "WHERE (type IN ('large_airport', 'large_airports') "
        "OR ident IN ('EFTP', 'TMP') OR name LIKE '%Tampere%') "
        "AND ident != 'EFPT'"
    )
    rows = [r for r in cur.fetchall() if r[2] != "EFPT"]
    con.close()
    if not any(r[2] == "EFTP" or "Tampere" in r[3] for r in rows):
        rows.append((61.4141, 23.6044, "EFTP", "Tampere-Pirkkala Airport", "FI"))
    return rows
`;

let pyodide = null;
let originalCountriesFill = null;
let airportsById = {};
let activePopup = null;

const map = new maplibregl.Map({
    container: "map",
    style: "https://demotiles.maplibre.org/style.json",
    center: [24.9633, 60.3172],
    zoom: 3.5,
});

map.addControl(new maplibregl.NavigationControl(), "top-left");
map.addControl(new maplibregl.GlobeControl(), "top-left");

async function fetchDatabaseBytes() {
    for (const url of ["../database.db", "./database.db"]) {
        try {
            const res = await fetch(url);
            if (res.ok) return new Uint8Array(await res.arrayBuffer());
        } catch (_) {}
    }
    throw new Error("database.db not found");
}

function getState() {
    return JSON.parse(pyodide.runPython("import json; json.dumps(game.state())"));
}

function getMapState() {
    return JSON.parse(pyodide.runPython("import json; json.dumps(game.map_state())"));
}

function formatCompactNumber(value) {
    return Math.abs(value) >= 1000
        ? compactNumberFormatter.format(value)
        : integerNumberFormatter.format(value);
}

function formatMoney(value) {
    return `${formatCompactNumber(value)} €`;
}

function saveGameToBrowser() {
    if (!pyodide.runPython("game.save()")) {
        document.getElementById("game-status").textContent = "Peliä ei voi tallentaa.";
        return false;
    }

    const saveData = pyodide.FS.readFile("savegame.json", { encoding: "utf8" });
    window.localStorage.setItem(SAVE_STORAGE_KEY, saveData);
    return true;
}

function updateCountries(unlocked) {
    if (!originalCountriesFill || !map.getLayer("countries-fill")) return;
    const iso3 = unlocked.map((c) => ISO2_TO_ISO3[c] || c);
    map.setPaintProperty("countries-fill", "fill-color", [
        "case",
        ["in", ["get", "ADM0_A3"], ["literal", iso3]],
        originalCountriesFill,
        "#9ca3af",
    ]);
}

function updateMapLayers(state) {
    const mapState = getMapState();
    const unlocked = new Set(mapState.unlocked_countries);
    const currentId = state.flight.current_airport;

    updateCountries(mapState.unlocked_countries);

    airportsById = {};
    const features = mapState.airports.map((a) => {
        airportsById[a.id] = a;
        return {
            type: "Feature",
            geometry: { type: "Point", coordinates: [a.longitude, a.latitude] },
            properties: {
                id: a.id,
                name: a.name,
                country: a.country,
                unlocked: unlocked.has(a.country),
                is_current: a.id === currentId,
            },
        };
    });

    map.getSource("airports").setData({ type: "FeatureCollection", features });
}

function updateFlightVisuals(state) {
    let routeFeatures = [];
    let planeFeatures = [];
    const botFeatures = [];

    if (state.flight.is_flying && state.flight.origin && state.flight.destination) {
        const orig = airportsById[state.flight.origin];
        const dest = airportsById[state.flight.destination];
        if (orig && dest) {
            const p = state.flight.progress;
            routeFeatures = [{
                type: "Feature",
                geometry: {
                    type: "LineString",
                    coordinates: [[orig.longitude, orig.latitude], [dest.longitude, dest.latitude]],
                },
            }];
            planeFeatures = [{
                type: "Feature",
                geometry: {
                    type: "Point",
                    coordinates: [
                        orig.longitude + (dest.longitude - orig.longitude) * p,
                        orig.latitude + (dest.latitude - orig.latitude) * p,
                    ],
                },
            }];
        }
    }

    for (const bot of state.bots) {
        let coordinates;
        if (bot.is_flying && bot.origin && bot.destination) {
            const origin = airportsById[bot.origin];
            const destination = airportsById[bot.destination];
            if (!origin || !destination) continue;

            coordinates = [
                origin.longitude + (destination.longitude - origin.longitude) * bot.progress,
                origin.latitude + (destination.latitude - origin.latitude) * bot.progress,
            ];
        } else {
            const airport = airportsById[bot.current_airport];
            if (!airport) continue;
            coordinates = [airport.longitude, airport.latitude];
        }

        botFeatures.push({
            type: "Feature",
            geometry: { type: "Point", coordinates },
            properties: { id: bot.id },
        });
    }

    map.getSource("flight-route").setData({ type: "FeatureCollection", features: routeFeatures });
    map.getSource("plane").setData({ type: "FeatureCollection", features: planeFeatures });
    map.getSource("bot-planes").setData({ type: "FeatureCollection", features: botFeatures });
}

function handleGameAction(event) {
    const button = event.target.closest("[data-upgrade], [data-rebirth-upgrade], [data-action='rebirth']");
    if (!button || button.disabled) return;

    let success = false;
    if (button.dataset.upgrade) {
        success = pyodide.runPython(`game.buy_upgrade(${JSON.stringify(button.dataset.upgrade)})`);
    } else if (button.dataset.rebirthUpgrade) {
        success = pyodide.runPython(`game.buy_rebirth_upgrade(${JSON.stringify(button.dataset.rebirthUpgrade)})`);
    } else if (button.dataset.action === "rebirth") {
        success = pyodide.runPython("game.perform_rebirth()");
    }

    const status = document.getElementById("game-status");
    if (!success) {
        status.textContent = "Action could not be completed. Check your money or rebirth points.";
        return;
    }

    status.textContent = "";
    saveGameToBrowser();
    const state = getState();
    updateMoneyDisplay(state);
    updateMapLayers(state);
    updateFlightVisuals(state);
}

function openAirportPopup(feature) {
    const { id, name, country, unlocked, is_current } = feature.properties;
    if (!unlocked) return;

    const state = getState();
    const info = JSON.parse(pyodide.runPython(`import json; json.dumps(game.flight_info(${JSON.stringify(id)}))`));

    let btnHtml = "";
    if (is_current) {
        btnHtml = `<button type="button" disabled>Current</button>`;
    } else if (state.flight.is_flying) {
        btnHtml = `<button type="button" disabled>Flying...</button>`;
    } else if (info) {
        btnHtml = `<button type="button" id="fly-here-btn">Fly here (+${formatMoney(info.earnings)})</button>`;
    }

    if (activePopup) activePopup.remove();
    activePopup = new maplibregl.Popup()
        .setLngLat(feature.geometry.coordinates)
        .setHTML(`<div><strong>${id}</strong> — ${name} (${country})</div>${btnHtml}`)
        .addTo(map);

    const flyBtn = document.getElementById("fly-here-btn");
    if (flyBtn) {
        flyBtn.addEventListener("click", () => {
            if (pyodide.runPython(`game.start_flight(${JSON.stringify(id)})`)) {
                activePopup.remove();
                activePopup = null;
                updateFlightVisuals(getState());
            }
        });
    }
}

map.on("load", async () => {
    if (map.getLayer("countries-fill")) {
        originalCountriesFill = map.getPaintProperty("countries-fill", "fill-color");
    }

    pyodide = await loadPyodide();
    await pyodide.loadPackage("sqlite3");

    pyodide.FS.writeFile("database.db", await fetchDatabaseBytes());
    pyodide.FS.writeFile("database.py", SQLITE_DB_SHIM);

    for (const file of API_FILES) {
        const res = await fetch(`../api/${file}`);
        if (!res.ok) throw new Error(`Failed to load api/${file}`);
        pyodide.FS.writeFile(file, await res.text());
    }

    const savedGame = window.localStorage.getItem(SAVE_STORAGE_KEY);
    if (savedGame) pyodide.FS.writeFile("savegame.json", savedGame);
    pyodide.runPython("from game import Game\ngame = Game()\ngame.load()");
    document.querySelector(".sivupalkki").addEventListener("click", handleGameAction);
    window.addEventListener("pagehide", saveGameToBrowser);

    map.addSource("airports", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addSource("flight-route", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addSource("plane", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addSource("bot-planes", { type: "geojson", data: { type: "FeatureCollection", features: [] } });

    map.addLayer({
        id: "flight-route-layer",
        type: "line",
        source: "flight-route",
        paint: { "line-color": "#2563eb", "line-width": 3, "line-dasharray": [2, 2] },
    });

    map.addLayer({
        id: "airports-layer",
        type: "circle",
        source: "airports",
        filter: ["==", ["get", "unlocked"], true],
        paint: {
            "circle-radius": ["case", ["get", "is_current"], 8, 6],
            "circle-color": ["case", ["get", "is_current"], "#eab308", "#2563eb"],
            "circle-stroke-width": 1.5,
            "circle-stroke-color": "#ffffff",
        },
    });

    map.addLayer({
        id: "plane-layer",
        type: "circle",
        source: "plane",
        paint: {
            "circle-radius": 7,
            "circle-color": "#ef4444",
            "circle-stroke-width": 2,
            "circle-stroke-color": "#ffffff",
        },
    });

    map.addLayer({
        id: "bot-planes-layer",
        type: "circle",
        source: "bot-planes",
        paint: {
            "circle-radius": 6,
            "circle-color": "#22c55e",
            "circle-stroke-width": 1.5,
            "circle-stroke-color": "#ffffff",
        },
    });

    map.on("click", "airports-layer", (e) => openAirportPopup(e.features[0]));
    map.on("mouseenter", "airports-layer", () => { map.getCanvas().style.cursor = "pointer"; });
    map.on("mouseleave", "airports-layer", () => { map.getCanvas().style.cursor = ""; });

    const initial = getState();
    updateMapLayers(initial);
    updateFlightVisuals(initial);
    updateMoneyDisplay(initial);

    let last = performance.now();
    let lastSave = last;
    let wasFlying = false;
    setInterval(() => {
        const now = performance.now();
        const dt = (now - last) / 1000.0;
        last = now;
        pyodide.runPython(`game.update(${dt})`);
        const state = getState();
        updateMoneyDisplay(state);
        if (now - lastSave >= 15000) {
            lastSave = now;
            saveGameToBrowser();
        }
        const landed = wasFlying && !state.flight.is_flying;
        wasFlying = state.flight.is_flying;
        if (landed) updateMapLayers(state);
        updateFlightVisuals(state);
    }, 100);
});

document.querySelector(".headers").addEventListener("click", (event) => {
            const tab = event.target.closest(".header-button");
            if (!tab) return;

            document.querySelectorAll(".header-button").forEach((button) => {
                const selected = button === tab;
                button.setAttribute("aria-selected", selected);
                document.getElementById(button.getAttribute("aria-controls")).hidden = !selected;
            });
        });

        function updateMoneyDisplay(state) {
            document.getElementById("money-amount").textContent =
                formatMoney(state.money);
            const incomePerSecond =
                state.upgrades.marketing.level * 2 * state.rebirth.money_multiplier;
            document.getElementById("income-per-second").textContent =
                `${formatMoney(incomePerSecond)}/s`;

            document.querySelectorAll("[data-upgrade]").forEach((button) => {
                const upgrade = state.upgrades[button.dataset.upgrade];
                const limit = upgrade.max
                    ? `${formatCompactNumber(upgrade.level)}/${formatCompactNumber(upgrade.max)}`
                    : `Lv. ${formatCompactNumber(upgrade.level)}`;
                button.textContent = `${upgrade.title} (${upgrade.description}) — ${formatMoney(upgrade.cost)} · ${limit}`;
                button.disabled = state.money < upgrade.cost
                    || (upgrade.max !== null && upgrade.level >= upgrade.max);
            });

            const rebirth = state.rebirth;
            document.getElementById("rebirth-status").textContent =
                `Rebirths: ${formatCompactNumber(rebirth.count)} · Rebirth points: ${formatCompactNumber(rebirth.points)}`;
            document.getElementById("income-multiplier").textContent =
                `Income multiplier: ${formatCompactNumber(rebirth.money_multiplier)}x`;

            const rebirthButton = document.querySelector('[data-action="rebirth"]');
            rebirthButton.textContent = `Rebirth (${formatCompactNumber(rebirth.rebirths_available)} available; requires ${formatMoney(1000)})`;
            rebirthButton.disabled = !rebirth.can_rebirth;

            document.querySelectorAll("[data-rebirth-upgrade]").forEach((button) => {
                const upgrade = rebirth.upgrades[button.dataset.rebirthUpgrade];
                button.textContent = `${upgrade.title} (${upgrade.description}) — ${formatCompactNumber(upgrade.cost)} RB · Lv. ${formatCompactNumber(upgrade.level)}`;
                button.disabled = rebirth.points < upgrade.cost;
            });
        }
