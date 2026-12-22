"""Checks for values from a JSON request, so a wrong type gives a readable 400 instead of a 500 (and a crash log entry).

    whole(body.get("limit") or 20, "limit")     -> int
    number(body.get("gain", 0), "gain")         -> float
    listed(body.get("games"), "games")          -> list ([] when absent)
    table(body.get("values"), "values")         -> dict ({} when absent)
"""
from __future__ import annotations

import math

from fastapi import HTTPException


def number(v, name) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError, OverflowError):
        x = math.nan
    if not math.isfinite(x):
        raise HTTPException(400, f"ongeldige waarde voor {name}: getal verwacht")
    return x


def whole(v, name) -> int:
    try:
        return int(v)
    except (TypeError, ValueError, OverflowError):
        raise HTTPException(400, f"ongeldige waarde voor {name}: geheel getal verwacht") from None


def listed(v, name) -> list:
    if v is None or v == "":
        return []
    if not isinstance(v, list):
        raise HTTPException(400, f"ongeldige waarde voor {name}: lijst verwacht")
    return v


def table(v, name) -> dict:
    if v is None or v == "":
        return {}
    if not isinstance(v, dict):
        raise HTTPException(400, f"ongeldige waarde voor {name}: object verwacht")
    return v
