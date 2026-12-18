"""Gegevensbestanden van een GTA V-add-on lezen: vehicles.meta, handling.meta, carvariations.meta, content.xml,
setup2.xml en global.gxt2 (namen in de game). Plus de joaat-hash waarmee GTA V namen opzoekt.

De .meta-bestanden in een mod zijn gewone XML. Mods zijn met de hand gemaakt: verkeerde codering in de kop, een BOM
of een verdwaald teken komen voor. De lezer is daarom vergevingsgezind en geeft per auto alleen wat hij zeker weet.
"""
from __future__ import annotations

import re
import struct
import xml.etree.ElementTree as ET

MAX_XML = 32 << 20


class MetaError(Exception):
    pass


def joaat(text: str) -> int:
    """Jenkins one-at-a-time over de kleine letters: de hash die GTA V voor namen gebruikt."""
    h = 0
    for c in text.lower().replace("\\", "/").encode("utf-8"):
        h = (h + c) & 0xFFFFFFFF
        h = (h + (h << 10)) & 0xFFFFFFFF
        h ^= h >> 6
    h = (h + (h << 3)) & 0xFFFFFFFF
    h ^= h >> 11
    return (h + (h << 15)) & 0xFFFFFFFF


def _text(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeError:
            continue
    return raw.decode("latin-1")


def xml_root(raw: bytes):
    """Wortel van een XML-bestand uit een mod. Geen DTD's of entiteiten (die horen niet in deze bestanden)."""
    if len(raw) > MAX_XML:
        raise MetaError("XML-bestand is te groot")
    s = _text(raw)
    if "<!DOCTYPE" in s or "<!ENTITY" in s:
        raise MetaError("XML met DOCTYPE of ENTITY wordt niet gelezen")
    s = re.sub(r"^\s*<\?xml[^>]*\?>", "", s.lstrip("\ufeff"))        # de codering in de kop klopt vaak niet
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s)
    try:
        return ET.fromstring(s)
    except ET.ParseError:
        # veel voorkomend in mods: een losse & in een naam
        try:
            return ET.fromstring(re.sub(r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)", "&amp;", s))
        except ET.ParseError as e:
            raise MetaError(f"XML niet te lezen: {e}")


def _val(el):
    """Waarde van één element: getal uit value=, (x, y, z), of de tekst."""
    if el is None:
        return None
    a = el.attrib
    if "value" in a:
        try:
            return float(a["value"])
        except ValueError:
            return a["value"]
    if "x" in a:
        try:
            return tuple(float(a.get(k, 0)) for k in ("x", "y", "z") if k in a)
        except ValueError:
            return None
    t = (el.text or "").strip()
    return t or None


def _clean(s, n=80):
    return re.sub(r"\s+", " ", str(s or "")).strip()[:n]


# -------------------------------------------------------------------- vehicles.meta
VEHICLE_TEXT = ("modelName", "txdName", "handlingId", "gameName", "vehicleMakeName", "audioNameHash", "layout",
                "type", "vehicleClass", "plateType", "dashboardType", "wheelType")
VEHICLE_NUM = ("wheelScale", "wheelScaleRear", "dirtLevelMin", "dirtLevelMax", "envEffScaleMin", "envEffScaleMax",
               "defaultBodyHealth", "maxNum", "frequency")


def parse_vehicles(raw: bytes) -> list:
    """[{modelName, txdName, handlingId, gameName, vehicleMakeName, audioNameHash, type, vehicleClass, ...}]"""
    root = xml_root(raw)
    out = []
    for item in root.iter("Item"):
        mn = item.find("modelName")
        if mn is None or not (mn.text or "").strip():
            continue
        v = {}
        for k in VEHICLE_TEXT:
            t = _val(item.find(k))
            if isinstance(t, str) and t.lower() != "null":
                v[k] = _clean(t)
        for k in VEHICLE_NUM:
            t = _val(item.find(k))
            if isinstance(t, float):
                v[k] = t
        fl = item.find("flags")
        if fl is not None and fl.text:
            v["flags"] = fl.text.split()[:80]
        v["modelName"] = v["modelName"].lower()
        out.append(v)
    return out


def txd_parents(raw: bytes) -> dict:
    """{txd: ouder-txd} uit <txdRelationships> (bv. een gedeelde texturenmap voor een reeks auto's)."""
    out = {}
    try:
        root = xml_root(raw)
    except MetaError:
        return out
    for item in root.iter("Item"):
        p, c = item.find("parent"), item.find("child")
        if p is not None and c is not None and p.text and c.text:
            out[c.text.strip().lower()] = p.text.strip().lower()
    return out


# -------------------------------------------------------------------- handling.meta
def parse_handling(raw: bytes) -> dict:
    """{handlingName (kleine letters): {veld: getal, tuple of tekst}}"""
    root = xml_root(raw)
    out = {}
    for item in root.iter("Item"):
        hn = item.find("handlingName")
        if hn is None or not (hn.text or "").strip():
            continue
        h = {}
        for el in item:
            if el.tag in ("handlingName", "SubHandlingData"):
                continue
            v = _val(el)
            if v is not None:
                h[el.tag] = v
        out[hn.text.strip().lower()] = h
    return out


def drivetrain(h: dict) -> str:
    """'F', 'R' of '4' uit fDriveBiasFront (0 = achter, 1 = voor)."""
    b = h.get("fDriveBiasFront")
    if not isinstance(b, float):
        return ""
    return "R" if b <= 0.02 else ("F" if b >= 0.98 else "4")


def real_top_speed(h: dict):
    """Echte topsnelheid in km/u, geschat uit fInitialDriveMaxFlatVel (snelheid op de begrenzer in de hoogste
    versnelling; in de game ligt de topsnelheid daar ongeveer 1,32 keer boven)."""
    v = h.get("fInitialDriveMaxFlatVel")
    return round(v * 1.32) if isinstance(v, float) and v > 0 else None


def trilogy_handling(h: dict) -> dict:
    """Voorstel voor de handling-velden van de Trilogy-plugin (gta_handling), uit de GTA V-handling.
    real_kmh en mass zijn één op één over te nemen; accel, brake en steer zijn schattingen op de schaal van
    handling.cfg (GTA V rekent anders), bedoeld als startpunt."""
    out = {}
    kmh = real_top_speed(h)
    if kmh:
        out["real_kmh"] = float(min(max(kmh, 10), 600))
    m = h.get("fMass")
    if isinstance(m, float) and m > 0:
        out["mass"] = float(min(max(round(m), 50), 100000))
    f = h.get("fInitialDriveForce")
    if isinstance(f, float) and f > 0:
        out["accel"] = round(min(max(60 * f + 8, 10), 45), 1)
    b = h.get("fBrakeForce")
    if isinstance(b, float) and b > 0:
        out["brake"] = round(min(max(8 * b + 4, 4), 15), 1)
    s = h.get("fSteeringLock")
    if isinstance(s, float) and s > 0:
        out["steer"] = round(min(max(s, 25.0), 45.0), 1)
    return out


# -------------------------------------------------------------------- carvariations.meta
def parse_variations(raw: bytes) -> dict:
    """{modelName: {'colors': aantal kleurcombinaties, 'kits': [...]}}"""
    root = xml_root(raw)
    out = {}
    for item in root.iter("Item"):
        mn = item.find("modelName")
        if mn is None or not (mn.text or "").strip():
            continue
        cols = item.find("colors")
        kits = item.find("kits")
        out[mn.text.strip().lower()] = {
            "colors": len(list(cols)) if cols is not None else 0,
            "kits": [_clean(k.text, 60) for k in (kits if kits is not None else []) if k.text],
        }
    return out


# -------------------------------------------------------------------- content.xml / setup2.xml
def parse_content(raw: bytes) -> list:
    """[{'filename', 'type'}] voor de dataFiles van een DLC."""
    root = xml_root(raw)
    out = []
    for item in root.iter("Item"):
        fn, ft = item.find("filename"), item.find("fileType")
        if fn is not None and fn.text and ft is not None and ft.text:
            out.append({"filename": fn.text.strip(), "type": ft.text.strip()})
    return out


def parse_setup(raw: bytes) -> dict:
    """{'device': 'dlc_naam', 'name': ..., 'order': ...} uit setup2.xml."""
    root = xml_root(raw)
    get = lambda k: _clean((root.findtext(k) or ""), 120)  # noqa: E731
    out = {"device": get("deviceName"), "name": get("nameHash"), "type": get("type")}
    o = root.find("order")
    if o is not None and o.attrib.get("value", "").lstrip("-").isdigit():
        out["order"] = int(o.attrib["value"])
    return out


# -------------------------------------------------------------------- global.gxt2
def parse_gxt2(raw: bytes) -> dict:
    """{hash: tekst} uit een .gxt2 (de namen die de game toont; de sleutel is joaat van het label)."""
    if len(raw) < 16 or raw[:4] != b"2TXG":
        raise MetaError("geen GXT2-bestand")
    n = struct.unpack_from("<I", raw, 4)[0]
    if n > 500000 or 8 + n * 8 + 8 > len(raw):
        raise MetaError("ongeldig GXT2-bestand")
    out = {}
    for i in range(n):
        h, off = struct.unpack_from("<II", raw, 8 + i * 8)
        if off >= len(raw):
            continue
        end = raw.find(b"\0", off)
        out[h] = raw[off:end if end >= 0 else len(raw)].decode("utf-8", "replace")
    return out


def build_gxt2(texts: dict) -> bytes:
    """.gxt2 uit {label of hash: tekst} (voor tests)."""
    items = sorted(((k if isinstance(k, int) else joaat(k)), v) for k, v in texts.items())
    off = 16 + len(items) * 8
    head, body = b"", b""
    for h, v in items:
        head += struct.pack("<II", h, off + len(body))
        body += v.encode("utf-8") + b"\0"
    return b"2TXG" + struct.pack("<I", len(items)) + head + b"2TXG" + struct.pack("<I", off + len(body)) + body
