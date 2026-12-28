// ModLab impact for GTA San Andreas DE: walls crack where a car hits them.
//
// Loaded by CLEO/modlab-gta-impact[mem][dll].js. The script tells where the camera is and when it should be quiet, and makes the dust
// and sparks; the decals are made here, on the thread of the game, from the place where the game handles the damage of a car.
//   modlab_impact_hello(version)                 1 = works, 0 = skipped after a crash, < 0 = this game is different, nothing changes
//   modlab_impact_see(x, y, z, vx, vy, quiet)    camera in cm, view times 1000, 1 = nothing new; each picture. No news for a second: quiet
//   modlab_impact_next()                         1 = there is a blow to show, then modlab_impact_part(0..8): x y z in cm, normal times
//                                                1000, stuff (1 stone 2 metal 3 wood 4 glass), speed lost in cm/s, heaviness 0..2
//   modlab_impact_on(0/1), modlab_impact_count() cracks there now
// modlab-gta-impact.ini, [impact]: on=1, most=30, seconds=120, least=5 (m/s lost). Pak: the materials MI_ModLab_Crack1a to 3b.
#include <windows.h>
#include <atomic>
#include <cstdio>
#include <mutex>
#include <string>
#include "klap_core.h"

namespace {
using namespace klap;
#ifndef GAME
#define GAME (const uint8_t *)GetModuleHandleW(nullptr)
#endif
constexpr int VERSION = 1;
constexpr float LONGEST = 900;                  // seconds: the engine throws a decal away by itself, whatever happens here
Engine g; Klap k;
std::mutex g_lock;                              // the script runs on its own thread
struct Seen { V eye{}, view{}; bool quiet = true; uint64_t at = 0; } g_seen;
Event g_out[16]; int g_from = 0, g_to = 0; Event g_now{};
std::atomic<int> g_on{1}, g_alive{0};
bool g_ready = false, g_dead = false;
void *g_look[3][2] = {};
struct Shown { uint32_t id = 0; void *thing = nullptr; int32_t number = 0; uint32_t serial = 0; } g_shown[Klap::MOST_CRACKS];
uint32_t g_made = 0;

std::wstring beside(const wchar_t *name)
{
    wchar_t path[MAX_PATH * 2] = {0}; HMODULE self = nullptr;
    GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, (LPCWSTR)&beside, &self);
    std::wstring p(path, GetModuleFileNameW(self, path, MAX_PATH * 2));
    return p.substr(0, p.find_last_of(L'\\') + 1) + name;
}
void note(const char *what, const char *more = "")
{
    static int lines = 0;
    if (lines > 400) return;
    FILE *f = _wfopen(beside(L"modlab-gta-impact.log").c_str(), lines++ ? L"a" : L"w");
    if (f) { fprintf(f, "%s%s\n", what, more); fclose(f); }
}
// There while something happens for the first time. Still there at the next start: the game crashed on it, so this DLL stays out once,
// and for good when it happens a second time (until both files are removed).
std::wstring busy_file() { return beside(L"modlab-gta-impact.busy"); }
std::wstring skipped_file() { return beside(L"modlab-gta-impact.skipped"); }
void busy(bool on)
{
    if (!on) { DeleteFileW(busy_file().c_str()); return; }
    if (FILE *b = _wfopen(busy_file().c_str(), L"w")) fclose(b);
}

// The engine makes its window on the thread of the game: only there may things be loaded and made.
bool game_thread()
{
    DWORD owner = 0;
    EnumWindows([](HWND w, LPARAM to) -> BOOL {
        wchar_t name[32] = {}; DWORD process = 0;
        const DWORD thread = GetWindowThreadProcessId(w, &process);
        if (process != GetCurrentProcessId() || !GetClassNameW(w, name, 32) || wcscmp(name, L"UnrealWindow")) return TRUE;
        *(DWORD *)to = thread; return FALSE;
    }, (LPARAM)&owner);
    return owner == GetCurrentThreadId();
}

void setup()
{
    static const std::wstring ini = beside(L"modlab-gta-impact.ini");
    auto num = [&](const wchar_t *n, int d, int a, int b) { return std::clamp((int)GetPrivateProfileIntW(L"impact", n, d, ini.c_str()), a, b); };
    g_on = num(L"on", 1, 0, 1); k.set.most = num(L"most", 30, 1, Klap::MOST_CRACKS); k.set.life = num(L"seconds", 120, 10, 600) * 1000;
    const float f = num(L"least", 5, 2, 50) / 5.f; k.set.least = 5 * f; k.set.middle = 10 * f; k.set.heavy = 17 * f;
}

bool look(V from, V to, Surface &out)
{
    alignas(16) uint8_t point[128] = {}; void *entity = nullptr;
    if (!g.line(&from, &to, point, &entity, true, false, false, true, false, false, false, false, nullptr) || !entity) return false;
    out.place = at<V>(point, 0); out.normal = at<V>(point, 0x10); out.kind = point[0x23];
    return true;
}

// Loads the six materials once and has the engine keep them, so that a blow never waits for the disk.
bool looks_there()
{
    static int state = 0;
    if (state) return state > 0;
    state = -1;
    if (!game_thread()) { note("no cracks: this is not the thread of the game"); return false; }
    busy(true);
    void *kind = g.kind();
    if (!kind) { busy(false); note("no cracks: kind of material"); return false; }
    LARGE_INTEGER f, a, b; QueryPerformanceFrequency(&f); QueryPerformanceCounter(&a);
    for (int i = 0; i < 6; ++i) {
        char16_t name[] = u"/Game/ModLab/Impact/MI_ModLab_Crack1a.MI_ModLab_Crack1a";
        for (size_t j = 0; name[j]; ++j) if (name[j] == u'1') { name[j] = (char16_t)(u'1' + i / 2); name[j + 1] = (char16_t)(u'a' + i % 2); ++j; }
        void *m = g.load(kind, nullptr, name, nullptr, 0x2002, nullptr, true, nullptr);              // no warning, quiet
        if (!m) { busy(false); note("no cracks: the pak with the materials is not there"); return false; }
        const int32_t n = at<int32_t>((uint8_t *)m, 0xC);
        uint8_t *s = Weak::slot(g.base, n);
        if (!s || at<void *>(s, 0) != m) { busy(false); note("no cracks: the list of the engine is different"); return false; }
        InterlockedOr((volatile LONG *)(s + 8), 1 << 30);
        g_look[i / 2][i % 2] = m;
    }
    QueryPerformanceCounter(&b);
    char l[40]; snprintf(l, sizeof l, "%.1f ms", (b.QuadPart - a.QuadPart) * 1000. / f.QuadPart); note("materials loaded in ", l);
    state = 1; busy(false);
    return true;
}

void gone(uint32_t id)
{
    for (Shown &s : g_shown) if (s.thing && s.id == id) {
        if (Weak::there(g.base, s.thing, s.number) && at<uint32_t>(Weak::slot(g.base, s.number), 0x10) == s.serial) g.life(s.thing, .02f);     // the engine takes it away itself
        s = {};
    }
}

void show(const Crack &c, void *world)
{
    Shown *to = nullptr;
    for (Shown &s : g_shown) if (!s.thing) { to = &s; break; }
    if (!to || !world || g_dead) return;
    void *level = nullptr;
    if (const uint8_t *l = at<const uint8_t *>((uint8_t *)world, 0x30)) level = at<void *>(l, 0x270);
    if (!level) return;
    const V size = {14, c.size * 50, c.size * 50}, place = engine(c.place), turn = turn_of(c.normal, c.turn);      // thin, so it stays off the car
    void *d = g.make(g_look[c.level][c.look & 1], &size, world, level, LONGEST);
    if (!d) return;
    g.move(d, &place, &turn, false, nullptr, 0);
    const int32_t n = at<int32_t>((uint8_t *)d, 0xC);
    const uint8_t *s = Weak::slot(g.base, n);
    if (!s || at<void *>(s, 0) != d) { g_dead = true; note("stopped: the list of the engine is different"); return; }
    if (at<uint32_t>(s, 8) & 1 << 26) { g_dead = true; note("stopped: this is not the thread of the game"); }
    *to = {c.id, d, n, at<uint32_t>(s, 0x10)};                  // given out by the engine when it set the life
    if (++g_made <= 60) { char l[160]; snprintf(l, sizeof l, "%u at %.1f %.1f %.1f, %d, %.1f m", c.id, c.place.x, c.place.y, c.place.z, c.level + 1, c.size); note("crack ", l); }
}

// Called by the game for every car, each time it looks whether the car was damaged. Force 0: it takes the record of the last blow.
void hit(uint8_t *car, uint64_t now)
{
    static uint64_t ticked = 0, calm = 0; static int frames = 0; static int64_t spent = 0, most = 0;
    LARGE_INTEGER f, a, b; QueryPerformanceCounter(&a);
    Seen s; { std::lock_guard<std::mutex> l(g_lock); s = g_seen; }
    const bool quiet = s.quiet || now - s.at > 1000 || !g_on;
    if (now != ticked) {
        ticked = now; ++frames;
        k.tick(s.eye, s.view, now);
        for (int i = 0; i < k.count; ++i) if (k.events[i].what == Event::GONE) gone(k.events[i].crack.id);
        k.count = 0;
        if (calm && now > calm) { calm = 0; busy(false); DeleteFileW(skipped_file().c_str()); note("working"); }
    }
    if (!quiet && !g_dead && looks_there()) {
        static bool before = false;
        if (!before && at<float>(car, FORCE) > 0) { before = true; busy(true); calm = now + 10000; }      // the first line test and decal
        k.car(car, now, false, look);
        if (k.count) {
            static bool first = true;
            if (first) { first = false; busy(true); calm = now + 10000; note("first blow"); }
            void *actor = at<void *>(car, ACTOR), *world = nullptr;
            if (actor && Weak::there(g.base, actor, at<int32_t>((uint8_t *)actor, 0xC))) world = g.world(nullptr, actor, 0);
            for (int i = 0; i < k.count; ++i) {
                const Event &e = k.events[i];
                if (e.what == Event::GONE || e.what == Event::HEAVIER) gone(e.crack.id);
                if (e.what == Event::NEW || e.what == Event::HEAVIER) show(e.crack, world);
                if (e.what == Event::DUST) { std::lock_guard<std::mutex> l(g_lock); if ((g_to + 1) % 16 != g_from) { g_out[g_to] = e; g_to = (g_to + 1) % 16; } }
            }
            k.count = 0;
        }
    } else k.car(car, now, true, look);                 // so that a blow in a film is not shown after it
    g_alive = k.alive();
    QueryPerformanceCounter(&b);
    spent += b.QuadPart - a.QuadPart; most = std::max(most, b.QuadPart - a.QuadPart);
    if (frames >= 9000) { QueryPerformanceFrequency(&f); char l[100]; snprintf(l, sizeof l, "%.4f ms per picture, most at once %.2f ms, %d cracks", spent * 1000. / f.QuadPart / frames, most * 1000. / f.QuadPart, k.alive()); note("cost: ", l); frames = 0; spent = most = 0; }
}

void damage(void *car, float force, uint16_t part, void *by, void *place, void *way, int weapon)
{
    if (car && force == 0) hit((uint8_t *)car, GetTickCount64());
    g.damage(car, force, part, by, place, way, weapon);
}
}  // namespace

extern "C" {
__declspec(dllexport) long long modlab_impact_hello(int version)
{
    if (version != VERSION) { note("script and DLL do not belong together"); return -1; }
    if (g_ready) return 1;
    if (GetFileAttributesW(busy_file().c_str()) != INVALID_FILE_ATTRIBUTES) {
        if (MoveFileW(busy_file().c_str(), skipped_file().c_str())) { note("the game ended during the first blow last time: skipped once"); return 0; }
        note("ended during the first blow twice: off until modlab-gta-impact.busy and .skipped are removed"); return 0;
    }
    const uint8_t *base = GAME;
    const size_t size = at<uint32_t>(base, at<uint32_t>(base, 0x3c) + 0x50);
    if (const char *missing = g.find(base, size)) { note("nothing changes, not found: ", missing); return -2; }
    void **slots[5];
    for (int i = 0; i < 5; ++i) { slots[i] = (void **)(base + Engine::TABLES[i]); if (*slots[i] != (void *)g.damage) { note("nothing changes, another mod is there"); return -3; } }
    setup();
    HMODULE self;               // the game calls this DLL from now on: never unload it
    GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN, (LPCWSTR)&damage, &self);
    for (void **s : slots) {
        DWORD old;
        if (!VirtualProtect(s, 8, PAGE_READWRITE, &old)) { note("a class table cannot be written"); continue; }
        InterlockedExchangePointer(s, (void *)&damage); VirtualProtect(s, 8, old, &old);
    }
    g_ready = true; note("ModLab impact: ready");
    return 1;
}
__declspec(dllexport) long long modlab_impact_see(int x, int y, int z, int vx, int vy, int quiet)
{
    std::lock_guard<std::mutex> l(g_lock);
    g_seen = {{x / 100.f, y / 100.f, z / 100.f}, {vx / 1000.f, vy / 1000.f, 0}, quiet != 0, GetTickCount64()};
    return g_from != g_to;
}
__declspec(dllexport) long long modlab_impact_next()
{
    std::lock_guard<std::mutex> l(g_lock);
    if (g_from == g_to) return 0;
    g_now = g_out[g_from]; g_from = (g_from + 1) % 16;
    return 1;
}
__declspec(dllexport) long long modlab_impact_part(int i)
{
    const V p = g_now.crack.place, n = g_now.crack.normal;
    const float v[] = {p.x * 100, p.y * 100, p.z * 100, n.x * 1000, n.y * 1000, n.z * 1000, (float)g_now.stuff, g_now.speed * 100, (float)g_now.crack.level};
    return i >= 0 && i < 9 ? std::lround(v[i]) : 0;
}
__declspec(dllexport) long long modlab_impact_on(int on) { if (on >= 0) g_on = on != 0; return g_on; }
__declspec(dllexport) long long modlab_impact_count() { return g_alive; }
}
