"""Places for the speed and red-light cameras of San Andreas DE, worked out from the road network of the user's own game.

The game keeps its roads in 64 files (data/paths/NODES*.DAT): points, the lanes between them and which lane has a traffic light.
From those come the stop lines with a light, seven crossings per city that get a camera, and straight pieces of road for the
speed cameras. The same game always gives the same places. ModLab itself contains no roads and no places.
"""
from __future__ import annotations

import math
import struct

NODES = "Gameface/Content/OriginalData/GTASA/data/paths/NODES{}.DAT"
AREAS = 64
WATER, HIGHWAY = 1 << 7, 1 << 13                            # flags of a point
CITIES = ((44, -2892, 2997, -768), (-2997, -1115, -1213, 1659), (869, 596, 2997, 2993))      # x, y, x, y
CROSSINGS, SPEED_CITY, SPEED_LAND = 7, 6, 8                 # how many crossings and speed cameras per city, and outside them
FLIP = math.sin(math.radians(25))


class RoadError(ValueError):
    pass


def far(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


class Roads:
    """points {(area, number): (x, y, z, flags)}, links {point: [(other point, lane)]}, lanes {(area, number): (x, y, dx, dy, bits)}"""

    def __init__(self, files: dict):
        self.points, self.links, self.lanes = {}, {}, {}
        for area, data in files.items():
            try:
                self._area(area, data)
            except (struct.error, IndexError):
                raise RoadError(f"NODES{area}.DAT: onbekende indeling") from None

    def _area(self, area: int, data: bytes) -> None:
        total, cars, _, lanes, links = struct.unpack_from("<5I", data, 0)
        at = 20
        points = [struct.unpack_from("<8xhhhxxHHHBBI", data, at + 28 * i) for i in range(cars)]
        at += 28 * total
        for i in range(lanes):
            x, y, _, _, dx, dy, bits = struct.unpack_from("<hhHHbbI", data, at + 14 * i)
            self.lanes[area, i] = (x / 8, y / 8, dx / 100, dy / 100, bits)
        at += 14 * lanes
        ends = [struct.unpack_from("<HH", data, at + 4 * i) for i in range(links)]
        at += 4 * links + 768
        ways = [struct.unpack_from("<H", data, at + 2 * i)[0] for i in range(links)]
        for i, (x, y, z, first, _, _, _, _, flags) in enumerate(points):
            self.points[area, i] = (x / 8, y / 8, z / 8, flags)
            self.links[area, i] = [(ends[k], (ways[k] >> 10, ways[k] & 1023)) for k in range(first, first + (flags & 15))]

    def next_to(self, p) -> list:
        return [q for q, _ in self.links[p] if q in self.points]


def spread(found: list, count: int, place, score, least: float) -> list:
    """`count` of them as far apart as possible, the best first and never closer together than `least`."""
    found = sorted(found, key=score, reverse=True)
    out = found[:1]
    while found and len(out) < count:
        best = max(found, key=lambda f: min(far(place(f), place(o)) for o in out) * (1 + score(f)))
        if min(far(place(best), place(o)) for o in out) < least:
            break
        out.append(best)
    return out


def stop_lines(roads: Roads) -> list:
    """[x, y, z, dx, dy, half the width, phase] of every lane with a light, driving towards the crossing."""
    out = []
    for p, (px, py, pz, flags) in roads.points.items():
        if flags & 15 < 3:
            continue                                        # not a crossing
        for q, lane in roads.links[p]:
            if q not in roads.points or lane not in roads.lanes:
                continue
            x, y, lx, ly, bits = roads.lanes[lane]
            phase = bits >> 16 & 3
            qx, qy, qz, _ = roads.points[q]
            size = math.hypot(px - qx, py - qy)
            if not phase or size < 1 or not bits >> 14 & 1:
                continue
            dx, dy = (px - qx) / size, (py - qy) / size
            angle = math.degrees(math.atan2(dy, dx)) % 360
            if lx * dx + ly * dy <= 0.95 or phase != (1 if 60 < angle < 150 or 240 < angle < 330 else 2):
                continue
            count = (bits >> 8 & 7) + (bits >> 11 & 7)
            line = [x, y, round((pz + qz) / 2, 1), round(dx, 3), round(dy, 3), round(5.5 * max(1, count) / 2 + 3, 1), phase]
            if not any(far(line, o) < 4 and dx * o[3] + dy * o[4] > 0.9 for o in out) and not cramped(roads, p, q):
                out.append(line)
    return [a for a in out if not any(behind(a, b) for b in out)]


def cramped(roads: Roads, p, q, least: float = 32) -> bool:
    """Is there another crossing just before this line? Who turned there on green would be caught at once."""
    last, now, way = p, q, 0.0
    while way < least:
        others = [n for n in roads.next_to(now) if n != last]
        if len(roads.next_to(now)) != 2:
            return len(roads.next_to(now)) > 2
        if len(others) != 1:
            return False
        way += far(roads.points[now], roads.points[others[0]])
        last, now = now, others[0]
    return False


def behind(a, b) -> bool:
    """Does line a lie right behind the crossing of line b, for who comes from the other side?"""
    if abs(a[2] - b[2]) >= 5 or a[3] * b[3] + a[4] * b[4] > -0.9:
        return False
    along = (b[0] - a[0]) * a[3] + (b[1] - a[1]) * a[4]
    return -45 < along < 8 and abs((b[0] - a[0]) * a[4] - (b[1] - a[1]) * a[3]) < 15


def crossings(lines: list) -> list:
    out, left = [], list(lines)
    while left:
        group = [left.pop()]
        for g in group:                                     # grows while we go through it
            for o in [o for o in left if far(o, g) < 45 and abs(o[2] - g[2]) < 5]:
                left.remove(o)
                group.append(o)
        out.append(group)
    return out


def straight(roads: Roads, p, way: float = 70):
    """The direction of the road when it runs straight and level for `way` metres to both sides, else None."""
    first = roads.next_to(p)
    if len(first) != 2:
        return None
    ends = []
    for q in first:
        last, now, gone = p, q, far(roads.points[p], roads.points[q])
        while gone < way:
            others = [n for n in roads.next_to(now) if n != last]
            if len(others) != 1:
                return None
            last, now = now, others[0]
            gone += far(roads.points[last], roads.points[now])
        ends.append(roads.points[now])
    a, b = ends
    size = far(a, b)
    if size < 1.9 * way or abs(a[2] - b[2]) > 4:
        return None
    dx, dy = (b[0] - a[0]) / size, (b[1] - a[1]) / size
    x, y = roads.points[p][:2]
    return (dx, dy) if abs((x - a[0]) * dy - (y - a[1]) * dx) <= 1.5 else None


def pole(x, y, z, dx, dy, width) -> list:
    """Where the camera hangs: beside the road, on the right."""
    return [round(x + dy * width + dx, 1), round(y - dx * width + dy, 1), round(z + 3.6, 1)]


def places(files: dict) -> dict:
    """{red, speed, lines} as modlab-gta-cameras.js reads them. red and speed end with the place of the camera."""
    roads = Roads(files)
    lines = stop_lines(roads)

    def inside(p, box):
        return box[0] < p[0] < box[2] and box[1] < p[1] < box[3]

    def middle(group):
        return [sum(line[i] for line in group) / len(group) for i in (0, 1)]

    red, groups = [], crossings(lines)
    for box in CITIES:
        found = [g for g in groups if inside(middle(g), box) and 3 <= len(g) <= 6]
        for group in spread(found, CROSSINGS, middle, lambda g: 0.1 * len(g), 250):
            red += [[*line, *pole(*line[:6])] for line in group]

    roadside = []
    for p, (x, y, z, flags) in roads.points.items():
        if flags & WATER or not (way := straight(roads, p)):
            continue
        lane = roads.lanes.get(roads.links[p][0][1])
        if not lane or any(far((x, y), line) < 90 for line in lines):
            continue
        one, two, middle_strip = lane[4] >> 8 & 7, lane[4] >> 11 & 7, (lane[4] & 255) / 16
        if one + two >= 2:
            roadside.append(([x, y, z, round(way[0], 3), round(way[1], 3), round(max(one, two) * 5.2 + middle_strip / 2 + 2, 1)],
                             bool(flags & HIGHWAY), one + two))
    speed = []
    parts = [([r for r in roadside if inside(r[0], box)], SPEED_CITY, 70, 250) for box in CITIES]
    parts.append(([r for r in roadside if not any(inside(r[0], box) for box in CITIES)], SPEED_LAND, 90, 500))
    for found, count, limit, least in parts:
        for road, highway, lanes in spread(found, count, lambda r: r[0], lambda r: 0.05 * r[2], least):
            speed.append([*road, 110 if highway else limit, *pole(*road)])
    if not red or not speed:
        raise RoadError("geen kruispunten met lichten gevonden in het wegennet")
    return {"red": red, "speed": speed, "lines": lines}


def read(pak) -> dict:
    """The 64 files out of the base pak of the game."""
    names = {e.path.lower(): e.path for e in pak.entries.values() if "/paths/nodes" in e.path.lower()}
    wanted = [NODES.format(i).lower() for i in range(AREAS)]
    if any(n not in names for n in wanted):
        raise RoadError("het wegennet (NODES) staat niet in deze game")
    return {i: pak.read(names[n]) for i, n in enumerate(wanted)}
