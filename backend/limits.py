"""How often one visitor may do something. Counted in memory, which is enough for one worker; a restart starts over."""
import ipaddress
import math
import os
import time
from collections import deque
from contextlib import contextmanager
from threading import Lock

from fastapi import HTTPException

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
