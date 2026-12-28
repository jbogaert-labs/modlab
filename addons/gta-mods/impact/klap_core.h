// Damage to what a car hits, for San Andreas DE: decides from the game's own collision record of each car where a crack comes, how
// heavy, and when it goes away. Reads only; the DLL around it draws. No Windows in here, so it can be tested (test/).
//
// The record (written by the game at 0x115d690): force +0x134, thing hit +0x138, normal * size +0x140, place +0x14c. It holds the
// hardest contact of the last step of that car, and is read where the game reads it: just before it bends the bodywork.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>

namespace klap {
struct V { float x, y, z; };
inline V operator+(V a, V b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
inline V operator-(V a, V b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline V operator*(V a, float k) { return {a.x * k, a.y * k, a.z * k}; }
inline float dot(V a, V b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline bool sane(V a) { return std::isfinite(a.x) && std::isfinite(a.y) && std::isfinite(a.z) && std::fabs(a.x) < 20000 && std::fabs(a.y) < 20000 && std::fabs(a.z) < 5000; }

constexpr size_t MATRIX = 0x18, ACTOR = 0x20, KIND = 0x6A, MASS = 0xC4, FORCE = 0x134, OTHER = 0x138, NORMAL = 0x140, WHERE = 0x14C;
constexpr int BUILDING = 1, OBJECT = 4;
template <class T> T at(const uint8_t *e, size_t o) { T v; std::memcpy(&v, e + o, sizeof v); return v; }

enum Stuff : uint8_t { NONE, STONE, METAL, WOOD, GLASS };
// The surface numbers of San Andreas, from the list of names in the exe.
inline Stuff stuff(int s)
{
    if (s == 45 || s == 46 || s == 47 || s == 175) return GLASS;
    if ((s >= 50 && s <= 60) || s == 162 || s == 164 || s == 167 || s == 168 || s == 171) return METAL;
    if ((s >= 42 && s <= 44) || s == 70 || s == 72 || s == 73 || s == 158 || (s >= 172 && s <= 174)) return WOOD;
    if (s <= 8 || (s >= 34 && s <= 37) || s == 18 || s == 69 || s == 89 || s == 109 || (s >= 134 && s <= 138) || s == 161 || s == 165) return STONE;
    return NONE;                                                             // grass, sand, water, hedges, cars, people, cloth, plastic
}

struct Surface { V place, normal; int kind; };
using Look = bool (*)(V from, V to, Surface &out);                          // the line test of the game: buildings and fixed things

struct Setup { float least = 5, middle = 10, heavy = 17; int most = 30; uint32_t life = 120000, longest = 600000; float reach = 90, unseen = 50; };

struct Crack { uint32_t id = 0; V place{}, normal{}; float size = 0, turn = 0; uint8_t level = 0, look = 0, hits = 0; uint64_t born = 0; bool used = false; };
struct Event { enum { NEW, HEAVIER, GONE, DUST } what; Crack crack; Stuff stuff; float speed; };       // speed: lost in the blow, m/s

class Klap {
public:
    Setup set;
    static constexpr int MOST_CARS = 256, MOST_CRACKS = 64, MOST_EVENTS = 16, PER_FRAME = 2;
    Event events[MOST_EVENTS];
    int count = 0;

    // Once per picture. After its time a crack goes away as soon as nobody looks: far off or behind the camera.
    void tick(V eye, V view, uint64_t now)
    {
        count = 0; looks_ = 0; eye_ = eye;
        for (Crack &c : cracks_) {
            if (!c.used || now - c.born < set.life) continue;
            const V d = c.place - eye;
            if (dot(d, d) > set.unseen * set.unseen || dot(d, view) < -3 || now - c.born >= set.longest) drop(c);
        }
    }
    // One car, each time the game looks at its record. quiet: a film, a fade or an interior: nothing new, what is there stays.
    void car(const uint8_t *e, uint64_t now, bool quiet, Look look)
    {
        const float force = at<float>(e, FORCE);
        if (!(force > 0)) return;
        // A car that came to rest is no longer stepped and keeps its last record: the same numbers again are no new blow.
        Last &l = last(e, now);
        uint8_t record[16]; std::memcpy(record, e + FORCE, 4); std::memcpy(record + 4, e + WHERE, 12);
        const bool same = !std::memcmp(record, l.record, 16);
        std::memcpy(l.record, record, 16); l.seen = now;
        if (quiet || same) return;
        const float mass = at<float>(e, MASS);
        if (!(mass > 50 && mass < 100000)) return;
        const float speed = force / mass * 50;                              // the game counts metres per 1/50 s
        if (!(speed >= set.least && speed < 200)) return;
        if (l.when && now - l.when < 400 && speed < l.speed * 1.5f) return;                  // the same blow, still going on
        const uint8_t *other = at<const uint8_t *>(e, OTHER), *m = at<const uint8_t *>(e, MATRIX);
        if (!other || !m) return;
        const int kind = other[KIND] & 7;
        if (kind != BUILDING && kind != OBJECT) return;
        const V body = at<V>(m, 0x30), p = at<V>(e, WHERE), d = p - eye_;
        V n = at<V>(e, NORMAL);
        const float len = std::sqrt(dot(n, n));
        if (!sane(p) || !sane(body) || !sane(n) || !(len > 1e-6f) || dot(d, d) > set.reach * set.reach) return;
        n = n * (1 / len);
        if (dot(body - p, n) < 0) n = n * -1;                               // towards the car
        if (std::fabs(n.z) > .6f || looks_++ >= PER_FRAME) return;          // a landing or a kerb is no wall
        l.speed = speed; l.when = now;
        Surface s;
        if (!look(p + n * .8f, p - n * .6f, s) || !sane(s.place) || !sane(s.normal)) return;
        const float sl = std::sqrt(dot(s.normal, s.normal));
        if (!(sl > .5f && sl < 2) || std::fabs(s.normal.z / sl) > .6f) return;
        s.normal = s.normal * (1 / sl);
        if (dot(s.normal, n) < 0) s.normal = s.normal * -1;
        const Stuff what = stuff(s.kind);
        if (what != NONE) blow(s, what, speed, kind == BUILDING, now);
    }
    int alive() const { int n = 0; for (const Crack &c : cracks_) n += c.used; return n; }
    void clear() { for (Crack &c : cracks_) c.used = false; }

private:
    struct Last { const uint8_t *car = nullptr; float speed = 0; uint64_t when = 0, seen = 0; uint8_t record[16] = {}; };
    Last last_[MOST_CARS];
    V eye_{};
    int looks_ = 0;
    // Cars come and go; the one that was quiet longest makes room.
    Last &last(const uint8_t *e, uint64_t now)
    {
        Last *old = last_;
        for (Last &l : last_) { if (l.car == e && now - l.seen < 600000) return l; if (l.seen < old->seen) old = &l; }
        *old = {}; old->car = e; return *old;
    }
    Crack cracks_[MOST_CRACKS];
    uint32_t next_ = 1;

    void tell(int what, const Crack &c, Stuff s, float speed) { if (count < MOST_EVENTS) events[count++] = {(decltype(Event::what))what, c, s, speed}; }
    void drop(Crack &c) { if (count >= MOST_EVENTS) return; tell(Event::GONE, c, NONE, 0); c.used = false; }
    int level(float v) const { return v >= set.heavy ? 2 : v >= set.middle ? 1 : 0; }
    float size(int lv, float v) const { return std::clamp(.55f + v * .075f, .9f, 2.6f) + .15f * lv; }          // metres across

    void blow(const Surface &s, Stuff what, float speed, bool fixed, uint64_t now)
    {
        Crack c; c.place = s.place; c.normal = s.normal;
        if (what != STONE || !fixed) { tell(Event::DUST, c, what, speed); return; }         // sparks or splinters, no crack in stone; loose things move away
        for (Crack &o : cracks_) {
            const V d = o.place - s.place;
            if (!o.used || dot(d, d) > .36f * o.size * o.size * .25f + .09f || dot(o.normal, s.normal) < .8f) continue;
            if (count + 2 > MOST_EVENTS) return;
            o.hits = (uint8_t)std::min(o.hits + 1, 255);                    // the same place again: heavier, never two on top of each other
            o.level = (uint8_t)std::min(std::max<int>(o.level + 1, level(speed)), 2);
            o.size = std::min(std::max(o.size * 1.15f, size(o.level, speed)), 3.f);
            o.born = now;
            tell(Event::HEAVIER, o, what, speed); tell(Event::DUST, o, what, speed);
            return;
        }
        if (count + 3 > MOST_EVENTS) return;
        Crack *to = nullptr, *old = nullptr; int n = 0;
        for (Crack &o : cracks_) { if (!o.used) { if (!to) to = &o; } else { ++n; if (!old || o.born < old->born) old = &o; } }
        if (n >= std::clamp(set.most, 1, MOST_CRACKS) && old) { drop(*old); to = old; }
        if (!to) return;
        c.id = next_++; c.level = (uint8_t)level(speed); c.size = size(c.level, speed); c.look = c.id * 2654435761u >> 31;
        c.turn = (float)(c.id * 2654435761u >> 8 & 0xffff) / 65536 * 360; c.hits = 1; c.born = now; c.used = true;
        *to = c;
        tell(Event::NEW, c, what, speed); tell(Event::DUST, c, what, speed);
    }
};

// What the DLL needs from the exe: places with their first bytes. Null when all of it is there, else what is missing; then nothing happens.
struct Engine {
    using Line = bool (*)(const V *from, const V *to, void *point, void **entity, bool buildings, bool cars, bool people, bool objects, bool dummies, bool see, bool camera, bool shoot, void *poly);
    using Make = void *(*)(void *material, const V *size, void *world, void *level, float life);
    using Move = void (*)(void *component, const V *place, const V *turn, bool sweep, void *hit, int teleport);
    using Life = void (*)(void *component, float seconds);
    using World = void *(*)(void *, void *thing, int how);
    using Load = void *(*)(void *kind, void *outer, const char16_t *name, const char16_t *file, uint32_t flags, void *box, bool again, void *context);
    using Kind = void *(*)();
    using Damage = void (*)(void *car, float force, uint16_t part, void *by, void *place, void *way, int weapon);
    Line line; Make make; Move move; Life life; World world; Load load; Kind kind; Damage damage; const uint8_t *base;
    // Two builds of the same version: the second one is from the Epic Games Store.
    static constexpr uint32_t LISTS[2] = {0x5087380, 0x5087390};
    static constexpr uint32_t TABLES[2][5] = {{0x4322d70, 0x4324a70, 0x4324cf0, 0x4324f70, 0x43251f0}, {0x4322d68, 0x4324810, 0x4324a90, 0x4324f68, 0x4325468}};
    int build = 0;

    const char *find(const uint8_t *b, size_t size)
    {
        struct Need { uint32_t at[2]; const char *what; uint8_t is[24]; uint32_t rel[2] = {}; };      // rel: a distance in it, at byte 13, that differs per build
        static const Need NEED[] = {
            {{0x118adf0, 0x118a6d0}, "line test", {0x48, 0x8B, 0xC4, 0x4C, 0x89, 0x48, 0x20, 0x4C, 0x89, 0x40, 0x18, 0x55, 0x53, 0x56, 0x57, 0x41, 0x54, 0x41, 0x55, 0x41, 0x57, 0x48, 0x8D, 0x68}},
            {{0x329d300, 0x329cf40}, "making a decal", {0x48, 0x89, 0x5C, 0x24, 8, 0x48, 0x89, 0x6C, 0x24, 0x10, 0x48, 0x89, 0x74, 0x24, 0x18, 0x57, 0x48, 0x83, 0xEC, 0x60, 0x4D, 0x85, 0xC9, 0x49}},
            {{0x31a84f0, 0x31a8130}, "placing a decal", {0x48, 0x83, 0xEC, 0x78, 0x48, 0x83, 0xB9, 0xC0, 0, 0, 0, 0, 0x75, 0x51, 0x41, 0x8B, 0x40, 8, 0xF2, 0x41, 0x0F, 0x10, 0, 0x4C}},
            {{0x316dc20, 0x316d860}, "life of a decal", {0x4C, 0x8B, 0xDC, 0x55, 0x53, 0x57, 0x49, 0x8D, 0x6B, 0xA1, 0x48, 0x81, 0xEC, 0xC0, 0, 0, 0, 0x41, 0x0F, 0x29, 0x73, 0xD8, 0x48, 0x8B}},
            {{0x36b73b0, 0x36b7040}, "the world", {0x40, 0x53, 0x56, 0x48, 0x81, 0xEC, 0x68, 2, 0, 0, 0x48, 0x8B, 5, 0, 0, 0, 0, 0x48, 0x33, 0xC4, 0x48, 0x89, 0x84, 0x24}, {0x0196dd27, 0x0196e097}},
            {{0x1c970c0, 0x1c96c10}, "loading", {0x40, 0x55, 0x53, 0x56, 0x57, 0x41, 0x54, 0x41, 0x55, 0x41, 0x56, 0x41, 0x57, 0x48, 0x8D, 0xAC, 0x24, 0xA8, 0xF9, 0xFF, 0xFF, 0x48, 0x81, 0xEC}},
            {{0xb11900, 0xb11ef0}, "kind of material", {0x4C, 0x8B, 0xDC, 0x48, 0x81, 0xEC, 0x88, 0, 0, 0, 0x48, 0x8B, 5, 0, 0, 0, 0, 0x48, 0x85, 0xC0, 0x0F, 0x85, 0x8A, 0}, {0x04cd1237, 0x04cd0d17}},
            {{0x137dc50, 0x137d580}, "damage of a car", {0x4C, 0x8B, 0xDC, 0x55, 0x53, 0x56, 0x57, 0x41, 0x54, 0x41, 0x56, 0x49, 0x8D, 0x6B, 0x98, 0x48, 0x81, 0xEC, 0x38, 1, 0, 0, 0x41, 0x0F}},
            {{0x115d690, 0x115cf70}, "record of a blow", {0x48, 0x89, 0x5C, 0x24, 8, 0x48, 0x89, 0x74, 0x24, 0x10, 0x57, 0x48, 0x83, 0xEC, 0x30, 0x0F, 0x2F, 0x89, 0x34, 1, 0, 0, 0x49, 0x8B}}};
        if (size < LISTS[1] + 64) return "size of the game";
        const char *missing = nullptr;
        for (build = 0; build < 2; ++build) {
            const char *other = nullptr;
            for (const Need &n : NEED) {
                uint8_t is[24];
                std::memcpy(is, n.is, 24);
                if (n.rel[0]) std::memcpy(is + 13, &n.rel[build], 4);
                if (std::memcmp(b + n.at[build], is, 24)) { other = n.what; break; }
            }
            if (!other) break;
            if (!missing) missing = other;
        }
        if (build == 2) { build = 0; return missing; }
        const auto place = [&](int i) { return (void *)(b + NEED[i].at[build]); };
        base = b;
        line = (Line)place(0); make = (Make)place(1); move = (Move)place(2); life = (Life)place(3); world = (World)place(4);
        load = (Load)place(5); kind = (Kind)place(6); damage = (Damage)place(7);
        return nullptr;
    }
};

// A thing of the engine that may be thrown away at any time: remembered by its number in the engine's list, never trusted by address alone.
struct Weak {
    static uint8_t *slot(const Engine &g, int32_t number)
    {
        uint8_t *const *chunks; std::memcpy(&chunks, g.base + Engine::LISTS[g.build], 8);
        if (!chunks || number < 0 || number >= 64 << 16) return nullptr;
        uint8_t *c = chunks[number >> 16];
        return c ? c + (size_t)(number & 0xffff) * 24 : nullptr;
    }
    static bool there(const Engine &g, const void *t, int32_t number)
    {
        const uint8_t *s = slot(g, number);
        return s && at<const void *>(s, 0) == t && !(at<uint32_t>(s, 8) & 0x30000000);             // being thrown away
    }
};
// The turn of a decal that looks into the wall: pitch, yaw, roll in degrees, for the axes of the engine (y the other way round).
inline V turn_of(V n, float roll)
{
    const float k = 57.29578f;
    return {std::asin(std::clamp(-n.z, -1.f, 1.f)) * k, std::atan2(n.y, -n.x) * k, roll};
}
inline V engine(V p) { return {p.x * 100, p.y * -100, p.z * 100}; }
}  // namespace klap
