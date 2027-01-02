"""How often one visitor may do something. Counted in memory, which is enough for one worker; a restart starts over."""
import ipaddress
import math
import os
import time
from collections import deque
from contextlib import contextmanager
from threading import Lock

from fastapi import HTTPException, Request

from backend import auth
from backend.auth import Owner

MOST_VISITORS = 10_000  # to remember, before those who left are forgotten


def visitor(request):
    """Who is asking: an address, until there is a login. Behind a proxy every request comes from the proxy, so there
    VISITOR_HEADER names the header it puts the real address in. Anybody can send headers, so only set it behind one."""
    header, address = os.environ.get("VISITOR_HEADER"), request.client.host if request.client else ""
    if header:
        address = request.headers.get(header) or request.headers.get("x-forwarded-for", "").split(",")[0].strip() or address
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return address
    # One home has a whole /64 of IPv6 addresses
    return str(ipaddress.ip_network((ip, 64), strict=False)) if ip.version == 6 else str(ip)


class Limit:
    """At most `times` in `seconds` for each visitor. times 0: no limit."""

    def __init__(self, times, seconds, what):
        self.times, self.seconds, self.what = times, seconds, what
        self._seen, self._lock = {}, Lock()

    @contextmanager
    def turn(self, who):
        """Do it inside this. It doesn't count if it fails."""
        if not self.times:
            yield
            return
        now = time.monotonic()
        with self._lock:
            if len(self._seen) > MOST_VISITORS:
                self._seen = {k: v for k, v in self._seen.items() if v and v[-1] > now - self.seconds}
            turns = self._seen.setdefault(who, deque())
            while turns and turns[0] <= now - self.seconds:
                turns.popleft()
            if len(turns) >= self.times:
                wait = max(1, math.ceil(turns[0] + self.seconds - now))
                minutes = math.ceil(wait / 60)
                raise HTTPException(429, f"{self.what} Try again in {minutes} minute{'s' if minutes > 1 else ''}.", {"Retry-After": str(wait)})
            turns.append(now)
        try:
            yield
        except BaseException:
            with self._lock:
                if now in turns:
                    turns.remove(now)
            raise


# ---------------------------
# Simulating games
# ---------------------------

# For each user. 0: no limit, as for somebody on their own computer without a login
GAMES_PER_MINUTE = int(os.environ.get("GAMES_PER_MINUTE", 60 if auth.login else 0))
SERIES = 6  # a series is up to 100 games, so this many times fewer of them
one_game = Limit(GAMES_PER_MINUTE, 60, "You have simulated a lot of games in the last minute.")
one_series = Limit(math.ceil(GAMES_PER_MINUTE / SERIES), 60, "You have simulated a lot of series in the last minute.")


def who(request, owner):
    return owner if auth.login else visitor(request)


# Dependencies of the routes that simulate. One that fails doesn't count
def game(request: Request, owner: Owner):
    with one_game.turn(who(request, owner)):
        yield


def series(request: Request, owner: Owner):
    with one_series.turn(who(request, owner)):
        yield
