"""Checks for values from a JSON request, so a wrong type gives a readable 400 instead of a 500 (and a crash log entry).

    whole(body.get("limit") or 20, "limit")     -> int
    number(body.get("gain", 0), "gain")         -> float
    listed(body.get("games"), "games")          -> list ([] when absent)
    table(body.get("values"), "values")         -> dict ({} when absent)
    text(body.get("name"), "name")              -> str ("" when absent)
    texts(body.get("keys"), "keys")             -> list of str
    objects(body.get("items"), "items")         -> list of dict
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


def text(v, name) -> str:
    if v is None:
        return ""
    if not isinstance(v, str):
        raise HTTPException(400, f"ongeldige waarde voor {name}: tekst verwacht")
    return v


def texts(v, name) -> list:
    return [text(x, name) for x in listed(v, name)]


def objects(v, name) -> list:
    v = listed(v, name)
    if not all(isinstance(x, dict) for x in v):
        raise HTTPException(400, f"ongeldige waarde voor {name}: lijst van objecten verwacht")
    return v
