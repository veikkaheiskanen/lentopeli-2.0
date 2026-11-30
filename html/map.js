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

    map.getSource("flight-route").setData({ type: "FeatureCollection", features: routeFeatures });
    map.getSource("plane").setData({ type: "FeatureCollection", features: planeFeatures });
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
        btnHtml = `<button type="button" id="fly-here-btn">Fly here (+${Math.round(info.earnings)} €)</button>`;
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

    pyodide.runPython("from game import Game\ngame = Game()");

    map.addSource("airports", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addSource("flight-route", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addSource("plane", { type: "geojson", data: { type: "FeatureCollection", features: [] } });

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

    map.on("click", "airports-layer", (e) => openAirportPopup(e.features[0]));
    map.on("mouseenter", "airports-layer", () => { map.getCanvas().style.cursor = "pointer"; });
    map.on("mouseleave", "airports-layer", () => { map.getCanvas().style.cursor = ""; });

    const initial = getState();
    updateMapLayers(initial);
    updateFlightVisuals(initial);

    let last = performance.now();
    let wasFlying = false;
    setInterval(() => {
        const now = performance.now();
        const dt = (now - last) / 1000.0;
        last = now;
        pyodide.runPython(`game.update(${dt})`);
        const state = getState();
        const landed = wasFlying && !state.flight.is_flying;
        wasFlying = state.flight.is_flying;
        if (landed) updateMapLayers(state);
        if (state.flight.is_flying || landed) updateFlightVisuals(state);
    }, 100);
});
