"""HTTP JSON API for the headless game.

Run:  uv run uvicorn api:app --reload

All endpoints are async so they run on the event loop, the same thread as the
simulation tick; game state is therefore never mutated concurrently.
"""

import asyncio
import os
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from game import Game

TICK_INTERVAL = 0.1  # seconds between simulation updates

# SAVE_FILE env var lets you point the server at another save file (default savegame.json)
game = Game(save_path=os.environ.get("SAVE_FILE", "savegame.json"))


async def _simulation_loop():
    last = time.monotonic()
    while True:
        await asyncio.sleep(TICK_INTERVAL)
        now = time.monotonic()
        game.update(now - last)
        last = now


@asynccontextmanager
async def lifespan(app):
    if game.load():
        print("Save game loaded.")
    task = asyncio.create_task(_simulation_loop())
    try:
        yield
    finally:
        task.cancel()
        game.save()
        print("Game saved on shutdown.")


app = FastAPI(title="Flight Incremental API", version="1.0.0", lifespan=lifespan)

# CORS: lets a frontend served from another origin (e.g. a Vite dev server on
# localhost:5173) call the API. Any localhost / 127.0.0.1 port is allowed by
# default; add other origins as a comma-separated list in CORS_ORIGINS.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()],
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


class FlightStart(BaseModel):
    destination: str


@app.get("/api/state")
async def get_state():
    return game.state()


@app.get("/api/map")
async def get_map():
    return game.map_state()


@app.get("/api/airports/{airport_id}")
async def get_airport(airport_id: str):
    airport = game.airport(airport_id)
    if not airport:
        raise HTTPException(status_code=404, detail="Airport not found")
    return airport


@app.post("/api/upgrades/{upgrade_id}/buy")
async def buy_upgrade(upgrade_id: str):
    if not game.buy_upgrade(upgrade_id):
        raise HTTPException(status_code=400, detail="Upgrade cannot be purchased")
    return game.state()


@app.post("/api/rebirth")
async def rebirth():
    if not game.perform_rebirth():
        raise HTTPException(status_code=400, detail="Rebirth requirements not met")
    return game.state()


@app.post("/api/rebirth/upgrades/{upgrade_id}/buy")
async def buy_rebirth_upgrade(upgrade_id: str):
    if not game.buy_rebirth_upgrade(upgrade_id):
        raise HTTPException(status_code=400, detail="Rebirth upgrade cannot be purchased")
    return game.state()


@app.get("/api/flight")
async def get_flight():
    return game.state()["flight"]


@app.get("/api/flight/info/{airport_id}")
async def get_flight_info(airport_id: str):
    info = game.flight_info(airport_id)
    if not info:
        raise HTTPException(status_code=400, detail="Not a valid destination")
    return info


@app.post("/api/flight/start")
async def start_flight(body: FlightStart):
    if not game.start_flight(body.destination):
        raise HTTPException(status_code=400, detail="Flight cannot be started")
    return game.state()
