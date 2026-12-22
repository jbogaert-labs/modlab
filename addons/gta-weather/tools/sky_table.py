"""Realistic sky and light colours per hour and weather for the ModLab weather system (GTA SA DE).

Physical atmosphere (Rayleigh, Mie, ozone; single scattering plus the multiple scattering estimate of Hillaire 2020),
sun position for Los Angeles (34 N) on 21 June, clock shifted so noon is 13:00 as with daylight saving time.
No game data in or out: all numbers follow from the constants below. Writes sky_table.h:
  python3 -I sky_table.py ../sky_table.h
"""
import sys
import numpy as np

RG, RT = 6360.0, 6460.0
RAY = np.array([5.802, 13.558, 33.1]) * 1e-3
OZO = np.array([0.650, 1.881, 0.085]) * 1e-3
MIE_S, MIE_E, G = 3.996e-3, 4.44e-3, 0.80
ALBEDO = 0.2

# haze: multiplier on the aerosols, cover: share of the sky under cloud, tau: optical depth of those clouds,
# dust: aerosols that absorb blue (sand)
WEATHER = {
    "extrasunny": dict(haze=0.8, cover=0.05, tau=4, dust=0), "sunny": dict(haze=1.2, cover=0.2, tau=6, dust=0),
    "smog": dict(haze=7.0, cover=0.05, tau=4, dust=0.45), "cloudy": dict(haze=1.6, cover=0.88, tau=14, dust=0),
    "rain": dict(haze=3.0, cover=1.0, tau=35, dust=0), "fog": dict(haze=6.0, cover=1.0, tau=10, dust=0),
    "sandstorm": dict(haze=60.0, cover=0.0, tau=5, dust=1.0),
}


def sun_mu(hour, lat=34.0, decl=23.44):
    h = np.radians((hour - 13.0) * 15)
    a, d = np.radians(lat), np.radians(decl)
    return float(np.sin(a) * np.sin(d) + np.cos(a) * np.cos(d) * np.cos(h))


class Air:
    def __init__(self, haze, dust):
        k = np.array([1.0, 1.0 + 0.25 * dust, 1.0 + 0.9 * dust])
        self.ms = MIE_S * haze * np.array([1.0, 1 - 0.10 * dust, 1 - 0.45 * dust])
        self.me = MIE_E * haze * k
        self.hs = np.concatenate([np.linspace(0, 4, 12), np.linspace(5, 100, 20)])
        self.mus = np.concatenate([np.linspace(-1, -0.2, 9)[:-1], np.linspace(-0.2, 0.3, 40), np.linspace(0.3, 1, 16)[1:]])
        self.T = self._trans(self.hs[:, None], self.mus[None, :])
        self.M = self._multi()

    def coef(self, h):
        h = np.maximum(h, 0)[..., None]
        r, m = RAY * np.exp(-h / 8), np.exp(-h / 1.2)
        o = OZO * np.maximum(0, 1 - np.abs(h - 25) / 15)
        return r, self.ms * m, r + self.me * m + o

    @staticmethod
    def exit_dist(r, mu):
        disc = r * r * (mu * mu - 1) + RG * RG
        top = -r * mu + np.sqrt(np.maximum(r * r * (mu * mu - 1) + RT * RT, 0))
        ground = (disc >= 0) & (mu < 0)
        return np.where(ground, -r * mu - np.sqrt(np.maximum(disc, 0)), top), ground

    def _trans(self, h, mu):
        h, mu = np.broadcast_arrays(h, mu)
        r = RG + h + 1e-3
        d, ground = self.exit_dist(r, mu)
        n = 80
        u = ((np.arange(n) + .5) / n)
        t = d[..., None] * u ** 2
        dt = d[..., None] * 2 * u / n
        hh = np.sqrt(r[..., None] ** 2 + t * t + 2 * r[..., None] * mu[..., None] * t) - RG
        out = np.exp(-(self.coef(hh)[2] * dt[..., None]).sum(-2))
        return out * ~ground[..., None]

    def lut(self, L, h, mu):
        i = np.clip(np.interp(h, self.hs, np.arange(len(self.hs))), 0, len(self.hs) - 1.001)
        j = np.clip(np.interp(mu, self.mus, np.arange(len(self.mus))), 0, len(self.mus) - 1.001)
        a, b = i.astype(int), j.astype(int)
        fi, fj = (i - a)[..., None], (j - b)[..., None]
        return (L[a, b] * (1 - fi) * (1 - fj) + L[a + 1, b] * fi * (1 - fj) + L[a, b + 1] * (1 - fi) * fj + L[a + 1, b + 1] * fi * fj)

    def march(self, h, mu, mus, cosg, n=40, multi=True):
        """Radiance along rays (h, mu, mus, cosg broadcast); returns L and the isotropic transfer factor."""
        h, mu, mus, cosg = np.broadcast_arrays(*map(np.asarray, (h, mu, mus, cosg)))
        r = RG + h + 1e-3
        d, ground = self.exit_dist(r, mu)
        d = np.minimum(d, 400)
        u = (np.arange(n) + .5) / n
        t, dt = d[..., None] * u ** 2, d[..., None] * 2 * u / n
        rr = np.sqrt(r[..., None] ** 2 + t * t + 2 * r[..., None] * mu[..., None] * t)
        ms = (r[..., None] * mus[..., None] + t * cosg[..., None]) / rr
        sr, sm, ext = self.coef(rr - RG)
        tau = np.cumsum(ext * dt[..., None], -2) - ext * dt[..., None] / 2
        tr = np.exp(-tau)
        sun = self.lut(self.T, rr - RG, ms)
        pr = 3 / (16 * np.pi) * (1 + cosg ** 2)
        pm = 3 / (8 * np.pi) * (1 - G * G) * (1 + cosg ** 2) / ((2 + G * G) * np.maximum(1 + G * G - 2 * G * cosg, 1e-4) ** 1.5)
        if multi:
            src = sun * (sr * pr[..., None, None] + sm * pm[..., None, None]) + self.lut(self.M, rr - RG, ms) * (sr + sm)
        else:
            src = sun * (sr + sm) / (4 * np.pi)
        L = (src * tr * dt[..., None]).sum(-2)
        f = ((sr + sm) * tr * dt[..., None]).sum(-2)
        g = np.where(ground[..., None], np.exp(-(ext * dt[..., None]).sum(-2)) * sun[..., -1, :] * np.maximum(ms[..., -1], 0)[..., None] * ALBEDO / np.pi, 0)
        return L + g, f

    def _multi(self):
        c = (np.arange(8) + .5) / 8 * 2 - 1
        ph = (np.arange(8) + .5) / 8 * 2 * np.pi
        cc, pp = np.meshgrid(c, ph)
        cc, pp = cc.ravel(), pp.ravel()
        out = np.zeros((len(self.hs), len(self.mus), 3))
        for i, h in enumerate(self.hs):
            s = self.mus[:, None]
            cg = cc[None] * s + np.sqrt(1 - cc[None] ** 2) * np.sqrt(1 - s * s) * np.cos(pp[None])
            L, f = self.march(h, cc[None], s, cg, n=20, multi=False)
            out[i] = L.mean(1) / (1 - np.minimum(f.mean(1), .97))
        return out

    def sky(self, mus, elev, az):
        mu = np.sin(elev)
        cg = mu * mus + np.cos(elev) * np.sqrt(max(1 - mus * mus, 0)) * np.cos(az)
        return self.march(0.05, mu, mus, cg)[0]


NIGHT = np.array([0.55, 0.75, 1.25]) * 2.2e-6     # moonlit sky, relative to sunlight at the top of the atmosphere
WHITE = np.array([0.94, 1.0, 1.10])               # white balance of a camera set to daylight
FIELDS = ["zenith", "horizon", "ambient", "sun", "cloud"]


def colours(air, w, hour):
    mus = sun_mu(hour)
    az = (np.arange(12) + .5) / 12 * np.pi
    clear = lambda deg: air.sky(mus, np.full(12, np.radians(deg)), az)
    zen, hor = clear(88).mean(0), clear(4).mean(0)
    els = np.radians((np.arange(9) + .5) * 10)
    wt = np.sin(els) * np.cos(els)
    dome = sum(clear(np.degrees(e)).mean(0) * k for e, k in zip(els, wt)) / wt.sum()   # mean radiance, E = pi x this
    direct = air.lut(air.T, np.array(0.05), np.array(mus))
    above = air.lut(air.T, np.array(2.0), np.array(mus)) * max(mus, 0) + np.pi * dome
    c, tau = w["cover"], w["tau"]
    trans = 1 / (1 + 0.11 * tau)                                       # diffuse transmission of a cloud layer
    under = above * trans / np.pi
    return {"zenith": zen * (1 - c) + under * 1.15 * c + NIGHT, "horizon": hor * (1 - c) + under * 0.75 * c + NIGHT * 1.6,
            "ambient": dome * (1 - c) + under * c + NIGHT, "sun": direct * (1 - c * (1 - np.exp(-tau / 3))),
            "cloud": above * (0.35 + 0.65 * trans * (1 if c > .8 else 2.2)) / np.pi + NIGHT * .6}


def main(path):
    out = ["// Generated by tools/sky_table.py: linear RGB per weather, half hour and field. Do not edit.", "#pragma once",
           "// fields: " + ", ".join(FIELDS),
           f"static const float kSky[{len(WEATHER)}][48][{len(FIELDS)}][3] = {{"]
    for name, w in WEATHER.items():
        air = Air(w["haze"], w["dust"])
        out.append(f"{{ // {name}")
        for i in range(48):
            c = colours(air, w, i / 2)
            out.append("{" + ",".join("{" + ",".join(f"{v:.4g}f" if "." in f"{v:.4g}" or "e" in f"{v:.4g}" else f"{v:.4g}.f"
                                                       for v in np.asarray(c[f], float) * WHITE) + "}" for f in FIELDS) + "},")
        out.append("},")
    out.append("};")
    open(path, "w", encoding="utf-8").write("\n".join(out) + "\n")


if __name__ == "__main__":
    main(sys.argv[1])
