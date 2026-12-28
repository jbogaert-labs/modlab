"""Places for the cameras of San Andreas (plugins/gta_roads.py), with a generated road network. No game files, no internet.

    python tests/test_gta_roads.py"""
import math
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plugins import gta_roads as R  # noqa: E402

CENTRES = ((1500, -1500), (-2000, 0), (2000, 1700), (-300, -1500))          # one crossing in each city and one outside them
LIGHT, STEP, LONG = 1 << 14, 20, 14                                         # metres between points, points on an arm


def area(centre) -> bytes:
    """One area with a crossing of four straight roads with traffic lights."""
    arms = [(0, 1), (1, 0), (0, -1), (-1, 0)]
    places = [centre] + [(centre[0] + dx * STEP * i, centre[1] + dy * STEP * i) for dx, dy in arms for i in range(1, LONG + 1)]
    ways, lanes = {i: [] for i in range(len(places))}, []
    for a, (dx, dy) in enumerate(arms):
        for i in range(LONG):
            near, away = (0 if i == 0 else 1 + a * LONG + i - 1), 1 + a * LONG + i
            x, y = (places[near][0] + places[away][0]) / 2, (places[near][1] + places[away][1]) / 2
            phase = (1 if dy else 2) if i == 0 else 0
            lanes.append((x, y, -dx, -dy, 1 << 8 | 1 << 11 | (LIGHT | phase << 16 if phase else 0)))
            ways[near].append((away, len(lanes) - 1))
            ways[away].append((near, len(lanes) - 1))
    links = [w for i in ways for w in ways[i]]
    out, first = struct.pack("<5I", len(places), len(places), 0, len(lanes), len(links)), 0
    for i, (x, y) in enumerate(places):
        out += struct.pack("<8xhhhxxHHHBBI", x * 8, y * 8, 10 * 8, first, 0, i, 0, 0, len(ways[i]))
        first += len(ways[i])
    for x, y, dx, dy, bits in lanes:
        out += struct.pack("<hhHHbbI", int(x * 8), int(y * 8), 0, 0, dx * 100, dy * 100, bits)
    number = AREAS[centre]
    out += b"".join(struct.pack("<HH", number, to) for to, _ in links) + bytes(768)
    return out + b"".join(struct.pack("<H", number << 10 | lane) for _, lane in links)


AREAS = {c: 5 * i + 3 for i, c in enumerate(CENTRES)}


def nodes() -> dict:
    """{path in the pak: bytes} of the 64 files."""
    files = {i: struct.pack("<5I", 0, 0, 0, 0, 0) + bytes(768) for i in range(R.AREAS)}
    files |= {n: area(c) for c, n in AREAS.items()}
    return {R.NODES.format(i): data for i, data in files.items()}


def test_places():
    files = dict(enumerate(nodes().values()))
    got = R.places(files)
    assert got == R.places(files), "not the same places the second time"
    assert len(got["lines"]) == 16 and len(got["red"]) == 12, (len(got["lines"]), len(got["red"]))     # outside the cities no camera
    for x, y, z, dx, dy, half, phase, *cam in got["red"]:
        centre = min(CENTRES, key=lambda c: math.dist(c, (x, y)))
        assert (centre[0] - x) * dx + (centre[1] - y) * dy > 5 and phase == (1 if dy else 2), "a line drives towards the crossing"
        assert half > 3 and len(cam) == 3 and 3 < math.dist(cam[:2], (x, y)) < 60 and cam[2] > z
    assert got["speed"] and all(limit in (70, 90) for *_, limit, _, _, _ in got["speed"])
    for x, y, *_ in got["speed"]:
        assert min(math.dist((x, y), line[:2]) for line in got["lines"]) >= 90, "a speed camera right at a crossing"
    print("OK   red-light cameras in the cities, speed cameras on straight roads")


def test_refused():
    files = dict(enumerate(nodes().values()))
    for wrong in ({**files, 3: files[3][:400]}, {i: files[0] for i in files}):
        try:
            R.places(wrong)
        except R.RoadError:
            continue
        raise AssertionError("a broken road network was accepted")
    print("OK   a broken or empty road network is refused")


if __name__ == "__main__":
    test_places()
    test_refused()
    print("all passed")
