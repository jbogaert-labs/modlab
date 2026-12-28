// ModLab GTA bumps: no crash sound when somebody walks into a car (San Andreas DE).
//
// A soft hit should play only the quiet tail of a crash sound: the collision code picks a start position in percent.
// The Definitive Edition hands that number to Unreal as milliseconds, so every touch plays nearly the whole crash.
// Hits between cars need that sound; a person walking into something does not. This script lowers how strongly the
// surface "person" counts in the collision table (20 -> 2): walking stays silent and sprinting gives a soft tap.
// It writes one number in memory, only in the known game version and only when the table is as expected. The game's
// files stay untouched: removing this script brings the original behaviour back on the next start.
const TIME_STAMP = 0x66fc70b2, IMAGE_SIZE = 0x5ca4400;      // SanAndreas.exe this was measured in
const EPIC_STAMP = 0x66fc8849;                               // the same version from the Epic Games Store, another build
const PERSON = 62, CAR = 63, ORIGINAL = 20, NEW = 2;

const read = (at) => Memory.ReadI32(at, false, true);
const pe = read(0x3c), stamp = read(pe + 8);
const TABLE = stamp === EPIC_STAMP ? 0x42fda70 : 0x42fdaa0;    // rows of 4 int32: first sound, last sound, latest start, weight
const row = (n) => [0, 4, 8, 12].map((o) => read(TABLE + n * 16 + o)).join();
const at = TABLE + PERSON * 16 + 12;

if (![TIME_STAMP, EPIC_STAMP].includes(stamp) || read(pe + 0x50) !== IMAGE_SIZE) {
  log("ModLab bumps: unknown game version, nothing changed");
} else if (row(CAR) !== "20,28,90,100" || row(PERSON) !== "-1,-1,0," + ORIGINAL) {
  log("ModLab bumps: collision table is " + row(PERSON) + " / " + row(CAR) + ", nothing changed");
} else {
  Memory.WriteI32(at, NEW, true, true);
  log("ModLab bumps: weight of a person " + ORIGINAL + " -> " + read(at));
}
