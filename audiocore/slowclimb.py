"""Traag optrekken in een hoge versnelling (Porsche 911 GT3 '21, december 2026).

De game kiest per moment tussen de lussen en de granulaire sweep volgens de snelheid waarmee het toerental stijgt
(LoopRPMRate / GranularRPMRate in rpm/s) en GranularBalanceMinCurve (vanaf welk toerental de sweep verplicht is).
Met de sweep verplicht (balans 1, zoals veel RST-banken) moet de game bij 170-260 rpm/s een sweep spelen die veel
sneller loopt: hij speelt een stukje, springt terug en dat klinkt 'niet rond'. Met balans 0 en blend 934/1150
dragen de lussen traag optrekken; dat vraagt lussen tot dicht bij de echte begrenzer die rustig zijn van cyclus
tot cyclus. Dit is in de game bevestigd (GT3 '21 versie B).
"""
import re

import numpy as np

LOOP_RATE, GRAN_RATE = 934, 1150   # rpm/s: daaronder spelen de lussen, daarboven de sweep (zoals Revolusound)
SLOW_CLIMB_RATE = 250              # rpm/s: traag optrekken in een hoge versnelling (in-game gemeten 170-260)


def patch_xml(text):
    """Alleen de drie delen die bij traag optrekken tellen: blend 934/1150 en GranularBalanceMin overal 0.
    De rest van de xml (volumes, curves, MinRPM) blijft byte voor byte gelijk."""
    nl = '\r\n' if '\r\n' in text else '\n'
    t = re.sub(r'LoopRPMRate="[\d.]+"', f'LoopRPMRate="{LOOP_RATE}"', text, count=1)
    t = re.sub(r'GranularRPMRate="[\d.]+"', f'GranularRPMRate="{GRAN_RATE}"', t, count=1)
    return re.sub(r'(<GranularBalanceMinCurve>).*?(</GranularBalanceMinCurve>)',
                  lambda m: m.group(1) + nl + '    <Point Key="0" Value="0" />' + nl
                  + '    <Point Key="10000" Value="0" />' + nl + '  ' + m.group(2), t, count=1, flags=re.S)


def forced_from(text):
    """Vanaf welk toerental de sweep verplicht is (GranularBalanceMin >= 0.5), of None."""
    m = re.search(r'<GranularBalanceMinCurve>(.*?)</GranularBalanceMinCurve>', text or '', re.S)
    pts = [float(k) for k, v in re.findall(r'Key="([\d.]+)" Value="([\d.]+)"', m.group(1)) if float(v) >= 0.5] if m else []
    return round(min(pts)) if pts else None


UNREST_WARN = (2.2, 3.0)   # 90e percentiel dB, % cycli > 3 dB: waarschuwing
UNREST_BAD = (2.8, 8.0)    # idem: duidelijk onrustig (Porsche 911 GT3 '21 A 3.4/16.7, B 1.8/1.3; Lexus LC 500 B 5.2/28.3)


def cycle_unrest(loops, top, sr=48000, lo=0.7):
    """Rust van cyclus tot cyclus in de Acc-lussen van lo*top tot top (die dragen traag optrekken): RMS in dB per
    motorcyclus (2 omwentelingen), verschil met de volgende (ook over de lusgrens). loops = [(rpm, y)].
    Geeft (p90 dB, % > 3 dB) of None. Gebaseerd op vier builds: alleen om te waarschuwen."""
    d = []
    for rpm, y in loops:
        if not rpm or rpm < lo * top:
            continue
        n = int(round(120.0 * sr / rpm))
        k = len(y) // max(1, n)
        if k < 2:
            continue
        r = 20 * np.log10(np.sqrt(np.mean(np.asarray(y[:k * n], float).reshape(k, n) ** 2, axis=1)) + 1e-9)
        d += list(np.abs(np.diff(np.append(r, r[0]))))
    if not d:
        return None
    d = np.array(d)
    return round(float(np.percentile(d, 90)), 2), round(float(np.mean(d > 3) * 100), 1)


def slow_climb_check(xml_text, loop_rpms, sweep_top=None, rate=SLOW_CLIMB_RATE, limiter=None):
    """Wat speelt de game bij traag optrekken (rate rpm/s, vol gas)? Uit de xml: sweep-aandeel volgens LoopRPMRate /
    GranularRPMRate en GranularBalanceMinCurve, per toerental; en tot waar de Acc-lussen reiken. Geeft
    {'sweep_share', 'forced_from', 'loops_top', 'sweep_top', 'ok'}: ok = de lussen dragen traag optrekken tot
    (bijna) bovenaan en de sweep is nergens verplicht. Bovenaan = de echte begrenzer als die bekend is (limiter),
    anders de top van de eigen sweep: een sweep die zelf te kort is, mag de lussen niet goedkeuren (R8 JB-mods,
    december 2026: sweep en lussen tot 2000 rpm bij een begrenzer van 8700)."""
    import re
    def num(k, d):
        m = re.search(fr'{k}="([\d.]+)"', xml_text or '')
        return float(m.group(1)) if m else d
    lr, gr = num('LoopRPMRate', 600.0), num('GranularRPMRate', 800.0)
    share = float(np.clip((rate - lr) / max(1.0, gr - lr), 0, 1))
    m = re.search(r'<GranularBalanceMinCurve>(.*?)</GranularBalanceMinCurve>', xml_text or '', re.S)
    pts = sorted((float(a), float(b)) for a, b in re.findall(r'Key="([\d.]+)" Value="([\d.]+)"', m.group(1))) if m else []
    forced = next((k for k, v in pts if v >= 0.5), None)
    top = max(loop_rpms) if loop_rpms else None
    ref = limiter or sweep_top
    ok = share < 0.5 and forced is None and (not ref or not top or top >= 0.9 * ref)
    return {'limiter': round(limiter) if limiter else None, 'sweep_share': round(share, 2), 'forced_from': None if forced is None else round(forced),
            'loops_top': top, 'sweep_top': None if sweep_top is None else round(sweep_top), 'ok': ok}
