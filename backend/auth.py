"""Who is asking. With SUPABASE_URL set, everything but /api/health needs a login of that Supabase project.

The app logs in at Supabase and sends the token it gets with every request (Authorization: Bearer ...). The token is signed, and
Supabase publishes the keys to check that with, so there is no secret here. Without SUPABASE_URL, for one person on their own
computer, there is no login and everything belongs to storage.EVERYBODY. A server online doesn't start without it: see check().
"""
import json
import logging
import os
import time
import urllib.request
import uuid
from threading import Lock
from typing import Annotated, NamedTuple
from urllib.parse import urlsplit

import jwt
from fastapi import Depends, HTTPException, Request

from basketball_sim import storage
from basketball_sim.storage.postgres import LOCAL

ALGORITHMS = ("ES256", "RS256")  # never a shared secret (HS256): then a public key could be used to sign
KEEP_KEYS, ASK_AGAIN = 600, 30  # seconds: Supabase says to keep keys for 10 minutes at most
HOSTS = ("RAILWAY_ENVIRONMENT_NAME", "RAILWAY_ENVIRONMENT", "RENDER")  # set by Railway and Render themselves
log = logging.getLogger("uvicorn.error")


def _refuse(why):
    return HTTPException(401, why, {"WWW-Authenticate": "Bearer"})


class Login:
    def __init__(self, url):
        url = url.strip().rstrip("/")
        if not url.startswith(("https://", "http://127.0.0.1", "http://localhost")):
            raise ValueError("SUPABASE_URL has to be the project's https address, such as https://abcd.supabase.co.")
        self.issuer = f"{url}/auth/v1"
        self._keys, self._until, self._next, self._lock = {}, 0.0, 0.0, Lock()

    def _fetch(self):
        with urllib.request.urlopen(f"{self.issuer}/.well-known/jwks.json", timeout=5) as r:
            return json.load(r)["keys"]

    def _key(self, kid):
        """The public key with this id, or None. Made-up ids can't make us ask Supabase more than every ASK_AGAIN seconds."""
        with self._lock:
            now = time.monotonic()
            if (now >= self._until or kid not in self._keys) and now >= self._next:
                self._next = now + ASK_AGAIN
                try:
                    self._keys = {k["kid"]: jwt.PyJWK(k) for k in self._fetch() if k.get("alg") in ALGORITHMS}
                    self._until = now + KEEP_KEYS
                    if not self._keys:
                        log.error("The Supabase project has no public signing keys. Switch it to JWT signing keys (ES256), see backend/README.md.")
                except (OSError, ValueError, KeyError, TypeError, AttributeError, jwt.PyJWTError):
                    log.exception("Could not get the signing keys from Supabase")  # the ones we have still work
            if not self._keys:
                raise HTTPException(503, "Logins can't be checked right now. Try again in a minute.")
            return self._keys.get(kid)

    def owner(self, token):
        """The user's id, or a 401."""
        try:
            key = self._key(jwt.get_unverified_header(token).get("kid"))
            if key is None:
                raise _refuse("Your login isn't valid. Log in again.")
            claims = jwt.decode(token, key.key, algorithms=[key.algorithm_name], audience="authenticated", issuer=self.issuer, leeway=10,
                                options={"require": ["exp", "sub", "iss", "aud"]})
            if claims.get("is_anonymous"):  # anybody could make as many of those as he likes
                raise _refuse("Log in with an account.")
            return str(uuid.UUID(claims["sub"]))
        except jwt.ExpiredSignatureError:
            raise _refuse("Your login has expired. Log in again.") from None
        except (jwt.PyJWTError, ValueError, TypeError, AttributeError):
            raise _refuse("Your login isn't valid. Log in again.") from None


login = Login(os.environ["SUPABASE_URL"]) if os.environ.get("SUPABASE_URL", "").strip() else None


def check():
    """Before the server starts: one that others can reach, or that has their careers, must have a login."""
    database = os.environ.get("DATABASE_URL")
    online = any(os.environ.get(name) for name in HOSTS) or (database and urlsplit(database).hostname not in LOCAL)
    if login is None and online:
        raise RuntimeError("SUPABASE_URL is not set, so there would be no login and everybody would share the same careers. Set it to the "
                           "Supabase project's address, such as https://abcd.supabase.co. See backend/README.md.")


def owner(request: Request):
    if login is None:
        return storage.EVERYBODY
    kind, _, token = request.headers.get("authorization", "").partition(" ")
    if kind.lower() != "bearer" or not token.strip():
        raise _refuse("Log in first.")
    return login.owner(token.strip())


Owner = Annotated[str, Depends(owner)]


class Key(NamedTuple):
    """Something of somebody's: a career or a dataset. Two people can both have one called duke."""
    owner: str
    slug: str


def _mine(slug: str, owner: Owner):
    return Key(owner, slug)


Mine = Annotated[Key, Depends(_mine)]  # for a route with {slug} in it
