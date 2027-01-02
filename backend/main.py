"""The API of the React app: teams, simulated games and live games from the game engines.

    python -m uvicorn backend.main:app          # http://127.0.0.1:8000, the API's own docs at /docs

Set FRONTEND_ORIGINS when the app is hosted somewhere else (Vercel): the addresses of the sites that may use this API, separated by
commas, such as https://my-app.vercel.app. Set SUPABASE_URL to make everybody log in (auth.py). Online it has to be set.

It also serves the built app (frontend/dist) when there is one. Careers are in
career_routes.py. Run one worker: single live games, open careers and jobs
are kept in its memory.
"""
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

import psycopg
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from backend import auth, career_routes, device, games, league, limits
from backend.auth import Owner
from backend.common import NotFound
from backend.schemas import Advance, Lineup, NewLiveGame, SimGame, SimSeries, Substitutions, Tactics
from basketball_sim import storage

log = logging.getLogger("uvicorn.error")
DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"


@asynccontextmanager
async def running(app):
    auth.check()
    storage.prepare()  # a server that can't reach its database doesn't start, so a bad deploy never replaces a good one
    yield
    career_routes.careers.close()
    storage.close()


app = FastAPI(title="Basketball Simulation", lifespan=running)
ORIGINS = frozenset(o.strip().rstrip("/") for o in os.environ.get("FRONTEND_ORIGINS", "").split(",") if o.strip())
live_games = games.LiveGames()
HEADERS = {
    "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Content-Security-Policy": "frame-ancestors 'none'",
    "Referrer-Policy": "strict-origin-when-cross-origin", "Strict-Transport-Security": "max-age=63072000",  # browsers ignore it without https
}


@app.middleware("http")
async def only_from_here(request: Request, call_next):
    """Other websites may not change anything through the user's browser, except our own (ORIGINS)."""
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("sec-fetch-site") == "cross-site" \
            and request.headers.get("origin") not in ORIGINS:
        response = JSONResponse({"detail": "Requests from other sites aren't allowed."}, 403)
    else:
        response = await call_next(request)
    for name, value in HEADERS.items():
        response.headers.setdefault(name, value)
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")  # somebody's own careers: not for a shared computer's cache
    return response


# Added last, so it comes first: a refusal needs these headers too, or the app can't read why
app.add_middleware(CORSMiddleware, allow_origins=sorted(ORIGINS), allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["Content-Type", "Authorization"],
                   expose_headers=["Content-Disposition"], max_age=600)


# The engine and the careers say no with these errors, and why
def _refuse(status):
    return lambda request, error: JSONResponse({"detail": str(error)}, status)


app.add_exception_handler(NotFound, _refuse(404))
app.add_exception_handler(ValueError, _refuse(422))
app.add_exception_handler(RuntimeError, _refuse(409))
app.add_exception_handler(FileExistsError, _refuse(409))
app.add_exception_handler(storage.Stale, _refuse(409))
app.include_router(career_routes.router)


@app.exception_handler(psycopg.OperationalError)
def no_database(request, error):
    log.error("The database: %s", error)
    return JSONResponse({"detail": "The database can't be reached. Try again in a moment."}, 503)


# ---------------------------
# League
# ---------------------------

@app.get("/api/health")
def health():
    return {"status": "ok"}


api = APIRouter(prefix="/api", dependencies=[Depends(auth.owner)])  # needs a login, if there is one


@api.get("/options")
def options():
    return games.options()


@api.get("/teams")
def teams():
    return league.overview()


@api.get("/teams/{team_id}")
def team(team_id: str):
    return league.roster(team_id)


# ---------------------------
# Simulated games
# ---------------------------

@api.post("/games", dependencies=[Depends(limits.game)])
def simulate_game(matchup: SimGame):
    return games.simulate(matchup)


@api.post("/series", dependencies=[Depends(limits.series)])
def simulate_series(matchup: SimSeries):
    return games.series(matchup)


@api.get("/device")
def on_device():
    """The code and data for playing single games in the browser."""
    return Response(device.bundle(), media_type="application/zip")


# ---------------------------
# Live games
# ---------------------------

@api.post("/live", status_code=201, dependencies=[Depends(limits.game)])
def start_live_game(owner: Owner, matchup: NewLiveGame):
    return live_games.create(owner, matchup)


@api.get("/live/{game_id}")
def live_game(owner: Owner, game_id: str):
    return live_games.view(owner, game_id)


@api.delete("/live/{game_id}", status_code=204)
def drop_live_game(owner: Owner, game_id: str):
    live_games.remove(owner, game_id)


@api.post("/live/{game_id}/advance")
def advance(owner: Owner, game_id: str, body: Advance):
    return live_games.change(owner, game_id, lambda live: live.advance(body.until))


@api.post("/live/{game_id}/timeout")
def timeout(owner: Owner, game_id: str):
    return live_games.change(owner, game_id, lambda live: live.call_timeout())


@api.patch("/live/{game_id}/tactics")
def tactics(owner: Owner, game_id: str, body: Tactics):
    return live_games.change(owner, game_id, lambda live: live.set_tactics(**body.model_dump(exclude_unset=True)))


@api.put("/live/{game_id}/lineup")
def lineup(owner: Owner, game_id: str, body: Lineup):
    return live_games.change(owner, game_id, lambda live: live.set_lineup(body.players))


@api.put("/live/{game_id}/substitutions")
def substitutions(owner: Owner, game_id: str, body: Substitutions):
    return live_games.change(owner, game_id, lambda live: live.auto_subs(body.automatic))


app.include_router(api)


# ---------------------------
# The built React app
# ---------------------------

@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
def unknown_endpoint(path: str):
    raise HTTPException(404, f"There is no /api/{path}.")


app.mount("/assets", StaticFiles(directory=DIST / "assets", check_dir=False), name="assets")


@app.get("/robots.txt", include_in_schema=False)
def robots():
    """The app's own, or for only an API: nothing here for search engines."""
    own = DIST / "robots.txt"
    return FileResponse(own) if own.exists() else PlainTextResponse("User-agent: *\nDisallow: /\n")


@app.get("/{path:path}", include_in_schema=False)
def page(path: str):
    """Every other address is a page of the app, which finds its own way from there."""
    index = DIST / "index.html"
    if not index.exists():
        raise HTTPException(404, "This is the API, its docs are at /docs. The app has its own repository, Basketball_Simulation_Front_End.")
    return FileResponse(index, headers={"Cache-Control": "no-cache"})
