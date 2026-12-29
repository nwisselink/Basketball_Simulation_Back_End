"""Small things the whole API uses."""
import json
import math

from fastapi import Response


class NotFound(LookupError):
    """A wrong id in the address."""


def clean(x):
    """Plain JSON data: numpy numbers, sets and tuples become ordinary ones, and what isn't a number is None."""
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, set, frozenset)):
        return [clean(v) for v in x]
    if hasattr(x, "item"):
        x = x.item()
    return None if isinstance(x, float) and not math.isfinite(x) else x


def reply(data):
    return Response(json.dumps(clean(data), ensure_ascii=False, separators=(",", ":")), media_type="application/json")
