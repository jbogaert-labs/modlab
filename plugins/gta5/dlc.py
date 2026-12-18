"""Eén GTA V-add-on (dlc.rpf) als geheel: welke auto's zitten erin en welke bestanden horen bij welke auto.

Een add-on-auto bestaat uit:
  vehicles.meta        de auto's: modelnaam, texturenmap (txd), handling-naam, naam in de game, geluid (audioNameHash)
  handling.meta        rijgedrag per handling-naam
  carvariations.meta   kleuren en tuning-sets
  <model>.yft          het model; <model>_hi.yft is de versie voor dichtbij
  <txd>.ytd            de texturen; <txd>+hi.ytd de grote versies
  global.gxt2          de naam die de game toont (in een taal-archief, bv. americandlc.rpf)
  <geluid>.awc         eigen motorgeluid, als de mod dat heeft; anders verwijst audioNameHash naar een auto van de game
Waar die bestanden precies staan verschilt per mod (data/, common/data/, x64/levels/gta5/vehicles.rpf, ...): daarom
wordt op bestandsnaam gezocht, niet op een vast pad.
"""
from __future__ import annotations

from . import awc, meta, rpf

AUDIO_ROLES = ("accel", "decel", "idle")


class Package:
    """Geopende dlc.rpf. f = open bestandsobject (rb); blijft van de aanroeper."""

    def __init__(self, f, name: str = "dlc.rpf"):
        self.name = name
        self.archive = rpf.Archive(f, 0, name)
        self.files = self.archive.files()
        self.by_base = {}
        for e in self.files:
            self.by_base.setdefault(e.name.lower(), []).append(e)
        self.warnings: list = []
        self._labels = None
        self._audio = None

    # ---------------------------------------------------------------- hulpjes
    def named(self, base: str) -> list:
        return self.by_base.get(base.lower(), [])

    def first(self, base: str):
        """Bestand met deze naam; bij meerdere wint de kortste map (dichtst bij de wortel)."""
        hits = sorted(self.named(base), key=lambda e: (e.path.count("/"), e.path.lower()))
        return hits[0] if hits else None

    def read(self, e) -> bytes:
        return self.archive.read(e)

    def _each(self, suffix: str):
        """(entry, inhoud) voor elk bestand waarvan de naam op suffix eindigt; leesfouten worden waarschuwingen."""
        for e in self.files:
            if e.name.lower().endswith(suffix):
                try:
                    yield e, self.read(e)
                except rpf.RpfError as ex:
                    self.warnings.append(str(ex))

    def labels(self) -> dict:
        """{hash: tekst} uit de gxt2-bestanden; Engels (american) gaat voor."""
        if self._labels is None:
            out = {}
            ents = [e for e in self.files if e.ext == "gxt2"]
            ents.sort(key=lambda e: "american" in e.path.lower())       # american als laatste: die wint
            for e in ents:
                try:
                    out.update(meta.parse_gxt2(self.read(e)))
                except (meta.MetaError, rpf.RpfError) as ex:
                    self.warnings.append(f"{e.path}: {ex}")
            self._labels = out
        return self._labels

    def label(self, key: str) -> str:
        """Tekst die de game voor dit label toont, of het label zelf als er geen tekst bij is."""
        if not key:
            return ""
        return self.labels().get(meta.joaat(key), key)

    # ---------------------------------------------------------------- inhoud
    def tree(self) -> list:
        """Alle entries voor de bestandslijst: [{path, kind, size, stored, ext}]"""
        out = []
        for e in self.archive.walk():
            out.append({"path": e.path, "kind": e.kind, "size": e.length, "stored": e.stored, "ext": e.ext,
                        **({"error": e.error} if e.error else {}), **({"encrypted": True} if e.encrypted else {})})
        return out

    def setup(self) -> dict:
        e = self.first("setup2.xml")
        if not e:
            return {}
        try:
            return meta.parse_setup(self.read(e))
        except (meta.MetaError, rpf.RpfError) as ex:
            self.warnings.append(f"setup2.xml: {ex}")
            return {}

    def audio_files(self) -> list:
        """[{path, name, npc, streams: [...], roles: {...}}] voor elke .awc."""
        if self._audio is not None:
            return self._audio
        out = self._audio = []
        for e, raw in self._each(".awc"):
            base = e.name[:-4].lower()
            item = {"path": e.path, "name": base[:-4] if base.endswith("_npc") else base, "npc": base.endswith("_npc"),
                    "size": e.length, "streams": [], "roles": {}}
            try:
                streams = awc.parse(raw)
            except awc.AwcError as ex:
                item["error"] = str(ex)
                out.append(item)
                continue
            item["streams"] = [s.info() for s in streams]
            for s in streams:
                for role in AUDIO_ROLES:
                    if s.name in (f"engine_{role}", f"exhaust_{role}") and s.granular and s.playable:
                        item["roles"].setdefault(role, []).append(s.name)
            item["engine"] = bool(item["roles"].get("accel"))
            out.append(item)
        return out

    def cars(self) -> list:
        """Alle auto's uit de vehicles.meta-bestanden, met hun bestanden, handling en geluid."""
        handling, variations = {}, {}
        for e, raw in self._each("handling.meta"):
            try:
                handling.update(meta.parse_handling(raw))
            except meta.MetaError as ex:
                self.warnings.append(f"{e.path}: {ex}")
        for e, raw in self._each("carvariations.meta"):
            try:
                variations.update(meta.parse_variations(raw))
            except meta.MetaError as ex:
                self.warnings.append(f"{e.path}: {ex}")
        audio = self.audio_files()
        out, seen = [], set()
        for e, raw in self._each("vehicles.meta"):
            try:
                vehicles = meta.parse_vehicles(raw)
                parents = meta.txd_parents(raw)
            except meta.MetaError as ex:
                self.warnings.append(f"{e.path}: {ex}")
                continue
            for v in vehicles:
                m = v["modelName"]
                if m in seen:
                    continue
                seen.add(m)
                txd = (v.get("txdName") or m).lower()
                files = {}
                for key, base in (("yft", f"{m}.yft"), ("yft_hi", f"{m}_hi.yft"), ("ytd", f"{txd}.ytd"),
                                  ("ytd_hi", f"{txd}+hi.ytd")):
                    hit = self.first(base)
                    if hit:
                        files[key] = hit.path
                ptxd = parents.get(txd)
                if ptxd and self.first(f"{ptxd}.ytd"):
                    files["ytd_parent"] = self.first(f"{ptxd}.ytd").path
                h = handling.get((v.get("handlingId") or m).lower(), {})
                ah = (v.get("audioNameHash") or "").lower()
                own = [a for a in audio if a["name"] == ah and not a.get("error")]
                car = {
                    "model": m, "txd": txd, "meta": e.path,
                    "label": self.label(v.get("gameName", "")) or m,
                    "make": self.label(v.get("vehicleMakeName", "")),
                    "game_name": v.get("gameName", ""), "type": v.get("type", ""), "class": v.get("vehicleClass", ""),
                    "layout": v.get("layout", ""), "handling_id": v.get("handlingId", ""),
                    "files": files, "has_model": "yft" in files or "yft_hi" in files,
                    "variations": variations.get(m, {}),
                    "audio": {"hash": ah, "own": bool(own),
                              "files": [a["path"] for a in own],
                              "engine": next((a["path"] for a in own if a.get("engine") and not a["npc"]), None)},
                    "handling": None,
                }
                if h:
                    keep = ("fMass", "fInitialDriveForce", "fInitialDriveMaxFlatVel", "fBrakeForce", "fSteeringLock",
                            "nInitialDriveGears", "fDriveBiasFront", "fTractionCurveMax", "fTractionCurveMin",
                            "fInitialDragCoeff", "fDriveInertia")
                    car["handling"] = {
                        "values": {k: h[k] for k in keep if isinstance(h.get(k), float)},
                        "drive": meta.drivetrain(h), "gears": int(h["nInitialDriveGears"])
                        if isinstance(h.get("nInitialDriveGears"), float) else None,
                        "real_kmh": meta.real_top_speed(h), "trilogy": meta.trilogy_handling(h)}
                out.append(car)
        # één auto en één motorgeluid in het pakket, maar onder een andere naam: dat geluid hoort bij die auto
        engines = [a for a in audio if a.get("engine") and not a["npc"]]
        if len(out) == 1 and len(engines) == 1 and not out[0]["audio"]["engine"]:
            out[0]["audio"].update(own=True, engine=engines[0]["path"], guess=True,
                                   files=[a["path"] for a in audio if a["name"] == engines[0]["name"]])
        return out

    def summary(self) -> dict:
        cars = self.cars()
        enc = self.archive.encryption
        return {"name": self.name, "files": len(self.files), "cars": cars, "setup": self.setup(),
                "audio": [{k: v for k, v in a.items() if k != "streams"} | {"streams": len(a["streams"])}
                          for a in self.audio_files()],
                "open": enc == rpf.ENC_OPEN, "warnings": self.warnings[:30],
                "types": _count(self.files)}

    # ---------------------------------------------------------------- per auto
    def car(self, model: str) -> dict:
        for c in self.cars():
            if c["model"] == model.lower():
                return c
        raise KeyError(model)

    def car_model(self, car: dict, lod: str = "high"):
        """(Model, {naam: Texture}) van een auto: het model van dichtbij als dat er is, met de texturen van de mod."""
        from . import drawable, export, texture
        path = car["files"].get("yft_hi") or car["files"].get("yft")
        if not path:
            raise rpf.RpfError(f"geen model (.yft) voor {car['model']} in dit archief")
        e = self.archive.find(path)
        model = drawable.load_yft(self.archive.resource(e), car["model"], lod)
        dicts = [model.textures]
        for key in ("ytd_hi", "ytd", "ytd_parent"):
            p = car["files"].get(key)
            if p:
                try:
                    dicts.append(texture.load_ytd(self.archive.resource(self.archive.find(p))))
                except Exception as ex:  # noqa: BLE001  een kapotte ytd mag het model niet blokkeren
                    model.warnings.append(f"{p}: {ex}")
        return model, export.texture_index(*dicts)

    def engine_layers(self, path: str) -> dict:
        """{'accel': [...], 'decel': [...], 'idle': [...]} met gta_bankfit.Layer per opname uit deze .awc."""
        from plugins import gta_bankfit as B
        e = self.archive.find(path)
        if e is None:
            raise rpf.RpfError(f"niet in het archief: {path}")
        streams = {s.name: s for s in awc.parse(self.read(e))}
        out = {r: [] for r in AUDIO_ROLES}
        for role in AUDIO_ROLES:
            for part in ("engine", "exhaust"):
                s = streams.get(f"{part}_{role}")
                if s is not None and s.granular and s.playable:
                    out[role].append(B.Layer(s.floats(), s.rate, s.grains()[0], s.name))
        return out


def _count(files) -> dict:
    out = {}
    for e in files:
        out[e.ext or "?"] = out.get(e.ext or "?", 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


# GTA V-botten -> dummy-namen van de klassieke GTA's (III/VC/SA), voor wie het model verder omzet
BONE_MAP = {
    "chassis": "chassis", "bodyshell": "chassis", "chassis_dummy": "chassis_dummy",
    "door_dside_f": "door_lf_dummy", "door_pside_f": "door_rf_dummy", "door_dside_r": "door_lr_dummy",
    "door_pside_r": "door_rr_dummy", "bonnet": "bonnet_dummy", "boot": "boot_dummy",
    "bumper_f": "bump_front_dummy", "bumper_r": "bump_rear_dummy", "wing_lf": "wing_lf_dummy",
    "wing_rf": "wing_rf_dummy", "windscreen": "windscreen_dummy",
    "wheel_lf": "wheel_lf_dummy", "wheel_rf": "wheel_rf_dummy", "wheel_lr": "wheel_lb_dummy",
    "wheel_rr": "wheel_rb_dummy", "wheel_lm1": "wheel_lm_dummy", "wheel_rm1": "wheel_rm_dummy",
    "exhaust": "exhaust", "engine": "engine", "headlight_l": "headlights", "headlight_r": "headlights",
    "taillight_l": "taillights", "taillight_r": "taillights", "seat_dside_f": "ped_frontseat",
    "seat_dside_r": "ped_backseat", "petrolcap": "petrolcap", "petroltank": "petrolcap",
}
