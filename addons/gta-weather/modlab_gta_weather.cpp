// ModLab weather for GTA III, Vice City and San Andreas - The Definitive Edition: a ReShade add-on that replaces the colours of the sky,
// sun, ambient light, clouds and fog with physically computed ones (tools/sky_table.py), chooses the weather itself with
// slow changes, and lets the effects of ReShade follow the weather.
//
// How: the game keeps the colours of this moment in one object (AGTATimeOfDay). The add-on lets the game compute them
// and writes its own over them. Nothing on disk changes; off = the next frame has the colours of the game again.
// Functions are found by their bytes, not by address. If one is missing or not as expected, the add-on does nothing.
// Classic Lighting (graphics options) has its own green sky light and orange sun, so it is off while our weather is on. That
// goes through the function the options menu uses; the setting of the player is not changed and comes back when ours is off.
//
// Keys: F9 = on/off, Shift+F9 = a picture with and one without, from the same spot. Settings: Home > Add-ons > ModLab weather, saved in modlab-weather.ini next to this file.
// The byte patterns and field offsets come from SkyGfxDE (MIT, third_party/SkyGfxDE-LICENSE.txt). Hooks: MinHook (BSD-2).
#include <windows.h>
#define ImTextureID ImU64
#include <imgui.h>
#include <reshade.hpp>

#include <atomic>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <string>
#include <vector>

#include "third_party/minhook/include/MinHook.h"
#include "weather_core.h"

extern "C" {
__declspec(dllexport) extern const char *NAME;
__declspec(dllexport) extern const char *DESCRIPTION;
}
const char *NAME = "ModLab weather";
const char *DESCRIPTION = "Realistic sky, light, haze and weather for the GTA Trilogy DE. F9 = on/off, Shift+F9 = compare.";

namespace {
using namespace mlw;

HMODULE g_module;
std::wstring g_dir;
bool g_dutch = false;

struct Config {
    std::atomic<bool> on{true}, plan{true}, effects{true};
    std::atomic<float> strength{1.0f}, night{1.0f}, haze{1.0f}, sun{1.0f}, rain{1.0f}, bright{1.0f};
    std::atomic<float> cloud_size{0.65f}, cloud_height{1.5f}, cloud_detail{1.3f};       // 1 = as the game has them
    std::atomic<bool> bare{true};                 // no clouds in a clear night
    std::atomic<float> stars{1.0f}, milky{1.0f}, mist{1.0f};
    std::atomic<bool> clear_sunny{true};        // sunny in the cities by day: see ClearSunny
    std::atomic<bool> cities{true}, flashes{true};      // a mood per city; lightning lights the street
    std::atomic<int> aurora{1};                   // northern lights: 0 = never, 1 = now and then, 2 = every clear night
    std::atomic<bool> sky{true};                  // the sky of the engine instead of the painted dome of the game
    std::atomic<int> key{VK_F9}, clouds{1};       // clouds: 0 = drawn as the game does, 1 = sharper, 2 = sharpest
} g_cfg;

// what the game thread last saw, for the overlay
std::atomic<int> g_old{-1}, g_new{-1}, g_region_now{-1}, g_want{-1};
std::atomic<float> g_blend_now{0}, g_hours_now{12};
std::atomic<bool> g_classic{false}, g_active{false}, g_script{false};
std::string g_problem;      // why the add-on does nothing, set before the hooks start

const char *tr(const char *nl, const char *en) { return g_dutch ? nl : en; }

void log(const char *fmt, ...) {
    static std::mutex m;
    std::lock_guard<std::mutex> lock(m);
    static FILE *f = _wfopen((g_dir + L"modlab-weather.log").c_str(), L"w");
    if (!f) return;
    va_list a;
    va_start(a, fmt);
    vfprintf(f, fmt, a);
    va_end(a);
    fputc('\n', f);
    fflush(f);
}

std::wstring ini() { return g_dir + L"modlab-weather.ini"; }

// A file that exists from loading until the game has run well for a minute. Found at the start: the last session ended right
// after loading, perhaps because of this add-on, so this session goes without it.
std::wstring busy_file() { return g_dir + L"modlab-weather.busy"; }
bool g_busy = false;
const char *const SKIPPED = "skipped once, because the game ended right after the last start";
bool crashed_last_time() {
    if (DeleteFileW(busy_file().c_str())) return true;
    if (FILE *f = _wfopen(busy_file().c_str(), L"w")) { fclose(f); g_busy = true; }
    return false;
}
void running_well() {
    if (g_busy) DeleteFileW(busy_file().c_str());
    g_busy = false;
}

// The milky way and the northern lights are drawn by a sky of their own, 989-ModLab-Sky_P.pak. Without it the game has its own stars.
bool own_sky() {
    static const bool there = GetFileAttributesW((g_dir + L"..\\..\\Content\\Paks\\~mods\\989-ModLab-Sky_P.pak").c_str()) != INVALID_FILE_ATTRIBUTES;
    return there;
}
float ini_float(const wchar_t *key, float def, float lo, float hi) {
    wchar_t b[32];
    GetPrivateProfileStringW(L"weather", key, L"", b, 32, ini().c_str());
    wchar_t *end;
    const float v = (float)wcstod(b, &end);
    return end == b || !(v >= lo && v <= hi) ? def : v;
}

void load_config() {
    const auto flag = [](const wchar_t *k, int d) { return GetPrivateProfileIntW(L"weather", k, d, ini().c_str()) != 0; };
    g_cfg.on = flag(L"on", 1);
    g_cfg.plan = flag(L"plan", 1);
    g_cfg.effects = flag(L"effects", 1);
    g_cfg.sky = flag(L"sky", 1);
    g_cfg.bare = flag(L"clear_nights", 1);
    g_cfg.key = GetPrivateProfileIntW(L"weather", L"key_toggle", VK_F9, ini().c_str()) & 255;
    g_cfg.stars = ini_float(L"stars", 1, 0, 3);
    g_cfg.milky = ini_float(L"milky_way", 1, 0, 3);
    g_cfg.mist = ini_float(L"morning_mist", 1, 0, 3);
    g_cfg.cities = flag(L"city_mood", 1);
    g_cfg.flashes = flag(L"lightning", 1);
    g_cfg.clear_sunny = flag(L"clear_sunny", 1);
    g_cfg.aurora = std::min((int)GetPrivateProfileIntW(L"weather", L"northern_lights", 1, ini().c_str()), 2);
    g_dutch = flag(L"dutch", 0);
    g_cfg.bright = ini_float(L"bright", 1, 0, 3);
    g_cfg.cloud_size = ini_float(L"cloud_size", 0.65f, 0.2f, 3);
    g_cfg.cloud_height = ini_float(L"cloud_height", 1.5f, 0.2f, 3);
    g_cfg.cloud_detail = ini_float(L"cloud_detail", 1.3f, 0, 3);
    g_cfg.strength = ini_float(L"strength", 1, 0, 1);
    g_cfg.night = ini_float(L"night", 1, 0, 5);
    g_cfg.haze = ini_float(L"haze", 1, 0, 3);
    g_cfg.sun = ini_float(L"sun", 1, 0, 3);
    g_cfg.rain = ini_float(L"rain", 1, 0, 3);
    g_cfg.clouds = std::min((int)GetPrivateProfileIntW(L"weather", L"clouds", 1, ini().c_str()), 2);
}

void save_config() {
    const auto put = [](const wchar_t *k, float v) {
        wchar_t b[32];
        swprintf(b, 32, L"%.3g", v);
        WritePrivateProfileStringW(L"weather", k, b, ini().c_str());
    };
    put(L"on", g_cfg.on); put(L"plan", g_cfg.plan); put(L"effects", g_cfg.effects);
    put(L"clear_nights", g_cfg.bare); put(L"stars", g_cfg.stars); put(L"milky_way", g_cfg.milky);
    put(L"morning_mist", g_cfg.mist); put(L"city_mood", g_cfg.cities); put(L"lightning", g_cfg.flashes); put(L"clear_sunny", g_cfg.clear_sunny); put(L"northern_lights", (float)g_cfg.aurora);
    put(L"sky", g_cfg.sky); put(L"bright", g_cfg.bright);
    put(L"cloud_size", g_cfg.cloud_size); put(L"cloud_height", g_cfg.cloud_height); put(L"cloud_detail", g_cfg.cloud_detail);
    put(L"strength", g_cfg.strength); put(L"night", g_cfg.night); put(L"haze", g_cfg.haze);
    put(L"sun", g_cfg.sun); put(L"rain", g_cfg.rain); put(L"clouds", (float)g_cfg.clouds);
}

// ---- finding the game's functions -------------------------------------------------------------------------------------

struct Game {
    Title title = SAN_ANDREAS;
    uint8_t *base = nullptr, *text = nullptr;
    size_t text_size = 0;
    // functions
    uint8_t *tod_colours = nullptr, *weather_update = nullptr, *fog_update = nullptr, *mark_dirty = nullptr, *set_classic = nullptr,
            *clouds_update = nullptr, *lamps_update = nullptr, *set_hidden = nullptr, *set_scalar = nullptr;
    // data
    uint8_t **engine = nullptr, *classic = nullptr, *minutes = nullptr, *hours = nullptr;
    int16_t *new_type = nullptr, *old_type = nullptr, *forced = nullptr, *region = nullptr;
    float *blend = nullptr;
    // San Andreas only, and only for extras: where the camera is, and the lightning. Null when not found.
    uint8_t **camera = nullptr, *camera_plain = nullptr, *burst = nullptr, *flash = nullptr;
    uint32_t *thunder = nullptr;
    void **console = nullptr;       // the console manager of the engine
} g;

const char16_t CLOUD_STEPS[] = u"r.VolumetricCloud.ViewRaySampleMaxCount", CLOUD_DETAIL[] = u"r.VolumetricRenderTarget.Mode";

int class_now(int type) { return class_of(g.title, type); }

uint8_t *find_unique(const Game &x, const char *pattern) {
    std::vector<int> p;
    for (const char *s = pattern; *s;) {
        if (*s == ' ') { ++s; continue; }
        p.push_back(*s == '?' ? -1 : (int)strtol(std::string(s, 2).c_str(), nullptr, 16));
        s += 2;
    }
    uint8_t *found = nullptr;
    const uint8_t *end = x.text + x.text_size - p.size();
    for (uint8_t *c = x.text; c <= end; ++c) {
        c = (uint8_t *)memchr(c, p[0], end - c + 1);
        if (!c) break;
        size_t k = 1;
        while (k < p.size() && (p[k] < 0 || c[k] == p[k])) ++k;
        if (k < p.size()) continue;
        if (found) return nullptr;
        found = c;
    }
    return found;
}

// The address an instruction points at, if the instruction starts with these bytes.
uint8_t *target(uint8_t *insn, std::initializer_list<uint8_t> op, int length) {
    if (memcmp(insn, op.begin(), op.size())) return nullptr;
    int32_t rel;
    memcpy(&rel, insn + op.size(), 4);
    return insn + length + rel;
}

// CWeather::Update and CTimeCycle::Update differ per game. In all of them the first moves the weather on, the second reads it.
const char *resolve_sa(Game &x) {
    x.weather_update = find_unique(x, "48 8B C4 48 81 EC D8 00 00 00 F6 05 ?? ?? ?? ?? 0F 44 0F 29 64 24 50 48 89 58 10 48 89 70 18 48 89 78 F8 4C 89 78 E8");
    uint8_t *w = x.weather_update;
    if (!w) return "weather update";
    uint8_t *update = find_unique(x, "4C 8B DC 55 56 49 8D 6B A1 48 81 EC C8 00 00 00 45 0F 29 4B A8 48 8B 05 ?? ?? ?? ?? 48 33 C4 48 89 45 D7");
    uint8_t *region = find_unique(x, "0F BF 0D ?? ?? ?? ?? 85 C9 74 34 83 E9 01 74 27 83 E9 01 74 1A 83 E9 01 74 0D 83 F9 01 75 20");
    if (!update || !region) return "time cycle";
    x.engine = (uint8_t **)target(update + 0xE2, {0x48, 0x8B, 0x0D}, 7);
    x.minutes = target(w + 0x5E, {0x0F, 0xB6, 0x05}, 7);
    x.hours = target(w + 0x5D3, {0x0F, 0xB6, 0x35}, 7);
    x.new_type = (int16_t *)target(w + 0xAF, {0x0F, 0xB7, 0x15}, 7);
    x.forced = (int16_t *)target(w + 0xB6, {0x0F, 0xB7, 0x05}, 7);
    x.old_type = (int16_t *)target(w + 0xC1, {0x66, 0x89, 0x15}, 7);
    x.blend = (float *)target(w + 0x169, {0xF3, 0x0F, 0x11, 0x3D}, 8);
    x.region = (int16_t *)target(region, {0x0F, 0xBF, 0x0D}, 7);
    x.camera = (uint8_t **)target(w + 0xCD, {0x48, 0x8B, 0x05}, 7);
    x.camera_plain = target(w + 0xDF, {0x48, 0x8D, 0x05}, 7);
    x.burst = target(w + 0x1CC, {0x80, 0x3D}, 7);
    x.flash = target(w + 0x25A, {0x0F, 0xB6, 0x1D}, 7);
    x.thunder = (uint32_t *)target(w + 0x242, {0x89, 0x0D}, 6);
    static const uint8_t tod[] = {0x48, 0x8B, 0xB9, 0x88, 0x06, 0x00, 0x00};
    return memcmp(update + 0x2F4, tod, sizeof tod) ? "layout" : !x.region ? "addresses" : nullptr;
}

const char *resolve_vc(Game &x) {
    uint8_t *w = find_unique(x, "0F B6 05 ?? ?? ?? ?? 0F B6 0D ?? ?? ?? ?? 44 6B C8 3C 66 0F 6E C8 0F BF 05");
    if (!w || w[-0x3E] != 0xCC) return "weather update";        // the function starts here, after padding
    uint8_t *u = find_unique(x, "0F B6 05 ?? ?? ?? ?? F3 0F 10 3D ?? ?? ?? ?? F3 44 0F 10 3D ?? ?? ?? ?? 0F 28 EF 0F B6 3D ?? ?? ?? ?? F3 41 0F 5C EF");
    if (!u) return "time cycle";
    x.weather_update = w - 0x3D;
    x.minutes = target(w, {0x0F, 0xB6, 0x05}, 7);
    x.forced = (int16_t *)target(w + 0x40, {0x0F, 0xB7, 0x15}, 7);
    x.new_type = (int16_t *)target(w + 0x47, {0x44, 0x0F, 0xB7, 0x05}, 8);
    x.old_type = (int16_t *)target(w + 0x4F, {0x66, 0x44, 0x89, 0x05}, 8);
    x.blend = (float *)target(w + 0xB8, {0xF3, 0x0F, 0x11, 0x0D}, 8);
    x.hours = target(u + 0x1B, {0x0F, 0xB6, 0x3D}, 7);
    x.engine = (uint8_t **)target(u + 0x45, {0x48, 0x8B, 0x05}, 7);
    static const uint8_t tod[] = {0x48, 0x8B, 0x98, 0x88, 0x06, 0x00, 0x00};
    const bool same = (uint8_t *)x.blend == target(u + 0x0F, {0xF3, 0x44, 0x0F, 0x10, 0x3D}, 9) && x.minutes == target(u + 0x2F, {0x0F, 0xB6, 0x05}, 7) &&
                      (uint8_t *)x.new_type == target(u + 0x88, {0x4C, 0x0F, 0xBF, 0x15}, 8) && (uint8_t *)x.old_type == target(u + 0xC5, {0x48, 0x0F, 0xBF, 0x3D}, 8);
    return memcmp(u + 0x4F, tod, sizeof tod) || !same ? "layout" : nullptr;
}

const char *resolve_gta3(Game &x) {
    uint8_t *w = find_unique(x, "0F B6 05 ?? ?? ?? ?? 48 8D 3D ?? ?? ?? ?? 0F 29 74 24 40 6B D8 3C 0F 29 7C 24 30 F3 0F 10 3D");
    static const uint8_t begin[] = {0x57, 0x48, 0x83, 0xEC, 0x50};
    if (!w || memcmp(w - 5, begin, sizeof begin) || w[-0x0B] != 0xCC) return "weather update";
    uint8_t *u = find_unique(x, "0F B6 35 ?? ?? ?? ?? 44 0F 28 CF 48 8B 3D ?? ?? ?? ?? 44 0F 28 C7 44 0F B6 1D ?? ?? ?? ?? F3 44 0F 10 15");
    if (!u) return "time cycle";
    x.weather_update = w - 0x0A;
    x.minutes = target(w, {0x0F, 0xB6, 0x05}, 7);
    x.forced = (int16_t *)target(w + 0x42, {0x0F, 0xB7, 0x0D}, 7);
    x.new_type = (int16_t *)target(w + 0x49, {0x0F, 0xB7, 0x05}, 7);
    x.old_type = (int16_t *)target(w + 0x50, {0x66, 0x89, 0x05}, 7);
    x.blend = (float *)target(w + 0xC4, {0xF3, 0x0F, 0x11, 0x35}, 8);
    x.engine = (uint8_t **)target(u + 0x0B, {0x48, 0x8B, 0x3D}, 7);
    x.hours = target(u + 0x16, {0x44, 0x0F, 0xB6, 0x1D}, 8);
    static const uint8_t tod[] = {0x48, 0x8B, 0x9F, 0x88, 0x06, 0x00, 0x00};
    const bool same = (uint8_t *)x.blend == target(u + 0x1E, {0xF3, 0x44, 0x0F, 0x10, 0x15}, 9) && x.minutes == target(u, {0x0F, 0xB6, 0x35}, 7) &&
                      (uint8_t *)x.old_type == target(u + 0xB0, {0x48, 0x0F, 0xBF, 0x05}, 8) && (uint8_t *)x.new_type == target(u + 0xC4, {0x48, 0x0F, 0xBF, 0x05}, 8);
    return memcmp(u + 0x33, tod, sizeof tod) || !same ? "layout" : nullptr;
}

const char *resolve(Game &x) {
    auto *nt = (IMAGE_NT_HEADERS64 *)(x.base + ((IMAGE_DOS_HEADER *)x.base)->e_lfanew);
    auto *s = IMAGE_FIRST_SECTION(nt);
    for (int i = 0; i < nt->FileHeader.NumberOfSections; ++i, ++s)
        if (!memcmp(s->Name, ".text", 6)) { x.text = x.base + s->VirtualAddress; x.text_size = s->Misc.VirtualSize; }
    if (!x.text) return ".text";
    x.tod_colours = find_unique(x, "40 53 48 81 EC A0 00 00 00 0F 29 74 24 70 48 8B D9 48 8B 0D ?? ?? ?? ?? 44 0F 29 44 24 50 44 0F 29 4C 24 40 44 0F 29 54 24 30 48 8B 01 0F 29 7C 24 60 FF 90 78 03 00 00 0F B6 05");
    x.fog_update = find_unique(x, "48 8B C4 55 57 48 8D 68 A1 48 81 EC D8 00 00 00 48 83 B9 B0 02 00 00 00 48 8B F9");
    x.mark_dirty = find_unique(x, "40 53 48 83 EC 20 48 8B D9 0F B6 89 88 00 00 00 0F B6 C1 24 03 3C 03 0F 85");
    x.set_classic = find_unique(x, "4C 8B DC 55 57 49 8D 6B D8 48 81 EC 18 01 00 00 48 8B 05 ?? ?? ?? ?? 48 33 C4 48 89 45 E0 38 15 ?? ?? ?? ?? 48 8B F9 0F 84");
    x.clouds_update = find_unique(x, "48 89 74 24 18 57 48 83 EC 70 48 8B B9 48 27 00 00 48 8B F1 48 85 FF 0F 84 ?? ?? ?? ?? 48 8B 81 38 27 00 00 48 85 C0 0F 84 ?? ?? ?? ?? 80 3D ?? ?? ?? ?? 00 F3 0F 10 A9 1C 03 00 00");
    x.lamps_update = find_unique(x, "48 8B C4 48 89 58 18 55 57 41 56 48 8D 68 A1 48 81 EC E0 00 00 00 F3 0F 10 91 DC 27 00 00");
    if (uint8_t *hide = find_unique(x, "48 8B 0B 41 B0 01 40 0F B6 D6 E8 ?? ?? ?? ?? 48 83 C3 08 49 3B DE 75 E8")) x.set_hidden = target(hide + 10, {0xE8}, 5);
    // The end of SetScalarParameterValue(name, value) of a dynamic material, as scripts call it
    if (uint8_t *scalar = find_unique(x, "F3 0F 10 54 24 58 48 85 C0 48 8B CE C6 44 24 28 02 40 0F 95 C7 C7 44 24 2C FF FF FF FF 48 03 F8 48 8B 44 24 68 48 89 44 24 20 48 89 7B 20 E8"))
        x.set_scalar = target(scalar + 0x2E, {0xE8}, 5);
    if (!x.tod_colours) return "time of day colours";
    if (!x.clouds_update || !x.lamps_update || !x.set_hidden || !x.set_scalar) return "sky";
    if (!x.fog_update || !x.mark_dirty) return "fog update";
    // How the game applies the setting: world = engine->world(), set_classic(world, setting).
    uint8_t *apply = find_unique(x, "48 89 4A 20 33 D2 33 C9 E8 ?? ?? ?? ?? 48 8B 0D ?? ?? ?? ?? 0F B6 98 AF 01 00 00 48 8B 01 FF 90 58 01 00 00 48 8B C8 0F B6 D3 48 83 C4 20 5B E9");
    if (!x.set_classic || !apply || target(apply + 0x2F, {0xE9}, 5) != x.set_classic) return "Classic Lighting";
    x.classic = target(x.set_classic + 0x1E, {0x38, 0x15}, 6);
    // Where the game sets how many steps a ray through the clouds takes: it asks the console manager for that variable.
    uint8_t *quality = find_unique(x, "48 8B 01 48 8D 15 ?? ?? ?? ?? 41 B0 01 FF 90 B0 00 00 00 48 8B 0D ?? ?? ?? ?? 48 8B F8 48 85 C9 75 0C E8 ?? ?? ?? ?? 48 8B 0D ?? ?? ?? ?? 4C 8B 09 48 8D 15 ?? ?? ?? ?? 41 B0 01 41 FF 91 B0 00 00 00 48 8B D8 48 85 FF 74 3D");
    if (!quality || memcmp(target(quality + 3, {0x48, 0x8D, 0x15}, 7), CLOUD_STEPS, sizeof CLOUD_STEPS)) return "cloud quality";
    x.console = (void **)target(quality + 0x13, {0x48, 0x8B, 0x0D}, 7);
    // The weather code tells which game this is.
    const char *problem = resolve_sa(x);
    if (problem && !x.weather_update) { x.title = VICE_CITY; problem = resolve_vc(x); }
    if (problem && !x.weather_update) { x.title = GTA3; problem = resolve_gta3(x); }
    if (problem) return problem;
    // the colours of this moment are read through the same engine object
    if (target(x.tod_colours + 0x11, {0x48, 0x8B, 0x0D}, 7) != (uint8_t *)x.engine) return "layout";
    if (target(apply + 0x0D, {0x48, 0x8B, 0x0D}, 7) != (uint8_t *)x.engine) return "layout";
    return x.classic && x.minutes && x.hours && x.new_type && x.forced && x.old_type && x.blend && x.engine ? nullptr : "addresses";
}

// ---- colours (game thread) --------------------------------------------------------------------------------------------

// AGTATimeOfDay
constexpr size_t TOD_LIVE = 0x2B8, ENGINE_TOD = 0x688, ENGINE_WORLD = 0x158;       // the last one: in its table of virtual functions
// the colours in it: r, g, b, a
constexpr size_t C_SKYLIGHT = 0x00, C_LOWER = 0x10, C_UPPER = 0x20, C_REFLECTION = 0x30, C_CLOUD = 0x60, C_CLOUD_GLOW = 0x80, C_FOG = 0x118,
                 C_MOON = 0x138, C_STARS = 0x148, C_SUN = 0x158;
// alpha: the game multiplies the colour with it. light: the colour of a lamp, which Unreal cuts off at 1 per channel.
struct Place { size_t offset; int field; bool alpha, light; };
const Place PLACES[] = {{C_UPPER, ZENITH, true, false}, {C_LOWER, HORIZON, true, false}, {C_REFLECTION, HORIZON, true, false},
                        {C_FOG, HORIZON, false, false}, {C_SKYLIGHT, AMBIENT, true, true}, {C_SUN, SUN, false, true},
                        {C_CLOUD, CLOUD, false, false}, {C_CLOUD_GLOW, AMBIENT, false, false}};
constexpr int PLACE_COUNT = sizeof PLACES / sizeof *PLACES;

// Everything shown glides. The tables of the game let the light of a rainy evening fall to a fourteenth in half a minute, so
// besides the delay there is a highest speed. After a jump of the clock (menu, mission, loaded game) or a weather that was asked
// for, nobody wants to wait: then it goes in a few seconds.
struct Smooth {
    float v[PLACE_COUNT][3] = {}, stars = 1, haze = 1, bare = 0, dark = 0, lamp = -1, mist = 0, aurora = 0, pink = 0, dust = 1, grey = 0;
    bool started = false;
    DWORD at = 0, hurry = 0;
    float dt = 0, tau = 6, rate = 0.06f;
    float step() {      // the part of the way to go this frame
        const DWORD now = GetTickCount();
        dt = started ? std::min((now - at) / 1000.0f, 0.25f) : 1e9f;        // a pause or a hitch is not seen as time
        const bool fast = !started || (int32_t)(hurry - now) > 0;
        tau = fast ? 1.5f : 6; rate = fast ? 1e9f : 0.06f;
        at = now;
        started = true;
        return 1 - std::exp(-dt / tau);
    }
    void quick(DWORD ms) { hurry = GetTickCount() + ms; }
} g_smooth;

float blended(float (*of)(int)) {
    const float t = clampf(g_blend_now, 0, 1);
    return of(class_now(g_old)) * (1 - t) + of(class_now(g_new)) * t;
}

// Snow lies over the rain of the game: only then the game runs the shader that can show it, and roads, people and cars do what they
// do in bad weather. It stays until another weather is asked for.
std::atomic<bool> g_snow{false};
Title g_city = SAN_ANDREAS;                 // where the camera is; the title itself for the older games
uint32_t g_day = 0;                         // counts midnights, so that no two mornings are the same

bool g_leapt = false;                       // the camera was somewhere else a moment ago: a loaded game, a mission or a teleport
void find_city() {
    g_leapt = false;
    if (g.title != SAN_ANDREAS) { g_city = g.title; return; }
    if (!g.camera || !g.camera_plain) return;
    const float *at = *g.camera ? (const float *)(*g.camera + 0x30) : (const float *)g.camera_plain;
    static float before[2] = {};
    if (std::isfinite(at[0]) && std::isfinite(at[1])) {
        g_leapt = std::fabs(at[0] - before[0]) + std::fabs(at[1] - before[1]) > 150;
        before[0] = at[0]; before[1] = at[1];
    }
    const Title city = std::isfinite(at[0]) && std::isfinite(at[1]) ? city_at(at[0], at[1]) : SAN_ANDREAS;
    if (city != g_city) log("mood of %s", city == VICE_CITY ? "Vice City" : city == GTA3 ? "Liberty City" : "San Andreas");
    g_city = city;
}
Title mood() { return g.title == SAN_ANDREAS && !g_cfg.cities ? SAN_ANDREAS : g_city; }

std::atomic<bool> g_real_sky{false};        // the sky of the engine is on the screen
float g_sky_share = 0;                      // the part of the lamp colour that is that of a sun outside the air
const float SUN_OUTSIDE[3] = {1.03f, 0.995f, 0.96f};     // the engine lets it turn gold and red in the air by itself

// At night the clouds only have their own glow, and on its long way low through the air it loses its blue: a grey deck looks
// rust red. So it starts out bluer. By day the sun and the sky light them, and nothing has to be done.
const float THROUGH_AIR[3] = {0.80f, 1.05f, 1.50f};

void apply_colours(uint8_t *tod) {
    const float step = g_smooth.step();
    const Title look = mood();
    g_smooth.haze += (blended(haze_of) * (g_snow ? 2.0f : 1.0f) * (look == GTA3 && g.title == SAN_ANDREAS ? 1.5f : 1.0f) - g_smooth.haze) * step;
    const int types[2] = {g_old, g_new};
    const float t = clampf(g_blend_now, 0, 1), hours = g_hours_now, strength = g_cfg.strength;
    const float share[2] = {1 - t, t};
    float *live = (float *)(tod + TOD_LIVE);
    Tuning tune;
    tune.night = g_cfg.night;
    float ours = 0;      // the part of the blend that has a class of ours
    for (int k = 0; k < 2; ++k) {
        const int c = class_now(types[k]);
        if (c < 0) continue;
        ours += share[k];
    }
    if (ours <= 0.001f) return;
    const float night = night_of(hours, tune);
    for (int i = 0; i < PLACE_COUNT; ++i) {
        const Place &p = PLACES[i];
        float *c = live + p.offset / 4;
        const float w = strength * ours, a = p.alpha ? c[3] : 1.0f, now = luma(c) * a;
        if (!(now >= 0 && now < 1e4f)) continue;
        float sum[3] = {};
        const float calm = p.offset == C_UPPER || p.offset == C_LOWER ? std::min(1.0f, dusk_limit(p.field, hours) / std::max(now, 1e-6f)) : 1;
        for (int k = 0; k < 2; ++k) {
            const int c = class_now(types[k]);
            if (c < 0 || share[k] <= 0) continue;
            float col[3];
            place_colour(look, c, p.field, hours, tune, col);
            const bool snow = g_snow && c == RAIN;
            if (snow) snow_colour(p.field, col);
            else if (p.offset == C_CLOUD_GLOW) {       // see THROUGH_AIR
                const float bluer[3] = {col[0] * THROUGH_AIR[0], col[1] * THROUGH_AIR[1], col[2] * THROUGH_AIR[2]};
                mix(col, bluer, g_smooth.dark);
            }
            const float level = (snow ? snow_light(p.field) : 1.0f) * now * calm * day_of(c, p.field) * night * (p.field == SUN ? g_cfg.sun.load() : 1.0f);
            if (p.field == SUN && !overcast(c)) mix(col, SUN_OUTSIDE, g_sky_share);
            for (int n = 0; n < 3; ++n) sum[n] += col[n] * level * share[k] / ours;
        }
        for (int n = 0; n < 3; ++n) {
            float &v = g_smooth.v[i][n];
            v = g_smooth.dt > 1e8f ? sum[n] : glide(v, sum[n], g_smooth.dt, g_smooth.tau, g_smooth.rate);
            c[n] = clampf(c[n] * a * (1 - w) + v * w, 0, 64);
        }
        const float top = std::max({c[0], c[1], c[2], 1e-6f});
        float scale = 1, alpha = 1;         // rgb x alpha is now in rgb
        if (p.light && p.alpha) { scale = 1 / top; alpha = top; }
        else if (p.light && top > 1) scale = 1 / top;
        for (int n = 0; n < 3; ++n) c[n] *= scale;
        if (p.alpha) c[3] = alpha;
    }
    // no stars or moon through clouds
    g_smooth.stars += (blended(g_cfg.bare ? bare_stars_of : stars_of) - g_smooth.stars) * step;
    g_smooth.dark += (dark_of(hours) - g_smooth.dark) * step;
    g_smooth.bare += ((g_cfg.bare ? dark_of(hours) * blended(bare_of) * strength : 0.0f) - g_smooth.bare) * step;
    const float clear = 1 - strength * (1 - g_smooth.stars);
    // The game has its stars dim until eleven, when its clouds leave. Without clouds they come out with the dark.
    static const float full[3] = {1.6f, 1.6f, 2.0f};
    float *stars = live + C_STARS / 4;
    for (int n = 0; n < 3; ++n) stars[n] += (std::max(stars[n], full[n] * g_smooth.dark) - stars[n]) * g_smooth.bare;
    for (size_t o : {C_MOON, C_STARS}) for (int n = 0; n < 4; ++n) live[o / 4 + n] *= clear;
    for (int n = 0; n < 3; ++n) stars[n] *= 1 + (g_cfg.stars - 1) * strength;
    // Northern lights: in a clear night of Liberty City one in three, elsewhere one in ten.
    const bool lights = own_sky() && (g_cfg.aurora == 2 || (g_cfg.aurora == 1 && day_chance(g_day, 7) < (look == GTA3 ? 0.34f : 0.1f)));
    const float aurora = lights ? strength * g_smooth.bare * g_smooth.dark : 0;
    g_smooth.aurora += clampf(aurora - g_smooth.aurora, -0.1f * std::min(g_smooth.dt, 0.25f), 0.1f * std::min(g_smooth.dt, 0.25f));
    // Only the sky of 989-ModLab-Sky_P.pak looks at this number: the milky way, and in steps of 16 the northern lights.
    stars[3] = 2.983f * std::max(g_cfg.milky.load(), 0.001f) + 16 * std::floor(g_smooth.aurora * 63 + 0.5f);
    // Mist over the water in the morning.
    const float some = 0.35f + 0.65f * day_chance(g_day, 3);
    g_smooth.mist += (mist_of(hours) * some * blended([](int c) { return misty(g_snow && c == RAIN ? SNOW : c); }) * g_cfg.mist * strength - g_smooth.mist) * step;
    // A cloudy or rainy night: how much of it there is. Snow and starry nights keep their colours.
    const float covered = g_snow ? 0 : blended([](int c) { return overcast(c) ? 1 - (g_cfg.bare ? bare_of(c) : 0.0f) : 0.0f; });
    // After a jump of the clock at once: a story film jumps from noon to a rainy night and has a face on the screen a second later.
    g_smooth.grey += (covered * dark_of(hours) * strength - g_smooth.grey) * (g_smooth.rate > 1 ? 1 - std::exp(-g_smooth.dt / 0.2f) : step);
    g_smooth.pink += ((look == VICE_CITY ? strength : 0.0f) * dusk_of(hours) - g_smooth.pink) * step;
    g_smooth.dust += ((look == GTA3 && g.title == SAN_ANDREAS ? 1.8f : 1.0f) - g_smooth.dust) * step;
}

// The lightning of the game is only in its clouds. Here it falls on everything for a moment, as strong by day as by night, so it is
// night that it lights. The game itself decides when, and flickers; the light dies out in a tenth of a second.
void lightning(uint8_t *tod) {
    static float light = 0;
    static DWORD at = 0;
    const DWORD now = GetTickCount();
    light *= std::exp(-(float)std::min<DWORD>(now - at, 1000) / 100);
    at = now;
    if (g.flash && *g.flash && !g_snow && g_active && g_cfg.flashes) light = 1;
    if (light < 0.01f || !g_active) return;
    static const float blue[3] = {0.82f, 0.92f, 1.0f};
    float *live = (float *)(tod + TOD_LIVE);
    // By night the dome of the sky only shows through the holes in the clouds. As bright as by day it made white rags of them, on
    // a deck that stayed dark. So there the clouds light up themselves, and the holes about as much.
    const float f = light * g_cfg.strength, dark = g_smooth.dark, dome = 0.3f + (0.03f - 0.3f) * dark, ground = 0.55f + (0.30f - 0.55f) * dark;
    for (const Place &p : PLACES) {
        const float more = f * (p.offset == C_SKYLIGHT ? ground : p.offset == C_SUN ? 0.6f : p.offset == C_CLOUD ? 1.2f : p.offset == C_REFLECTION ? 0.35f : p.offset == C_FOG ? 0.05f : p.offset == C_CLOUD_GLOW ? 0.075f * dark : dome);
        float *c = live + p.offset / 4;
        const float a = p.alpha ? c[3] : 1.0f;
        for (int n = 0; n < 3; ++n) c[n] = c[n] * a + blue[n] * (p.offset == C_CLOUD_GLOW ? THROUGH_AIR[n] : 1) * more;
        const float top = std::max({c[0], c[1], c[2], 1e-6f});
        const float scale = p.light && (p.alpha || top > 1) ? 1 / top : 1;
        for (int n = 0; n < 3; ++n) c[n] *= scale;
        if (p.alpha) c[3] = p.light ? top : 1;
    }
}

uint8_t *current_tod() {
    uint8_t *e = *g.engine;
    return e ? *(uint8_t **)(e + ENGINE_TOD) : nullptr;
}

// ---- Classic Lighting (game thread) --------------------------------------------------------------------------------------

std::atomic<bool> g_player_classic{false};      // what the player chose in the options of the game

void (*o_set_classic)(void *, bool);
void hook_set_classic(void *world, bool on) {   // the game applies its settings: at the start and from the options menu
    g_player_classic = on;
    o_set_classic(world, on && !g_cfg.on);
}

void follow_classic() {
    const bool want = g_player_classic && !g_cfg.on;
    if ((*g.classic != 0) == want || !current_tod()) return;
    void *engine = *g.engine;
    void *world = (*(void *(***)(void *))engine)[ENGINE_WORLD / sizeof(void *)](engine);
    if (!world) return;
    o_set_classic(world, want);
    log("Classic Lighting %s", want ? "on again, as the player has it" : "off while the ModLab weather is on");
}

void (*o_tod_colours)(uint8_t *);
void hook_tod_colours(uint8_t *tod) {
    o_tod_colours(tod);
    g_classic = *g.classic != 0;
    g_active = g_cfg.on && !g_classic && tod == current_tod() && g_new >= 0;
    static float seen[2][3] = {};           // for the log: does anything still go fast, and is that the game or this add-on?
    static DWORD looked = 0;
    static int lines = 0;
    float raw[3];
    const auto look = [&](float *to) { const float *l = (const float *)(tod + TOD_LIVE); to[0] = luma(l + C_SKYLIGHT / 4) * l[C_SKYLIGHT / 4 + 3]; to[1] = luma(l + C_LOWER / 4) * l[C_LOWER / 4 + 3]; to[2] = luma(l + C_SUN / 4); };
    look(raw);
    static int logged = -1;     // once per hour of the game: what the game wanted and what became of it
    const int hour = (int)g_hours_now;
    const bool tell = g_active && hour != logged;
    float before[PLACE_COUNT][4];
    const float *live = (const float *)(tod + TOD_LIVE);
    if (tell) for (int i = 0; i < PLACE_COUNT; ++i) memcpy(before[i], live + PLACES[i].offset / 4, sizeof before[i]);
    if (g_active) apply_colours(tod);
    else g_smooth.started = false;
    if (const DWORD now = GetTickCount(); g_active && now - looked >= 1000) {
        float ours[3];
        look(ours);
        const char *const what[3] = {"ambient", "sky", "sun"};
        for (int n = 0; n < 3; ++n) {
            const float a = std::fabs(std::log((raw[n] + 0.02f) / (seen[0][n] + 0.02f))), b = std::fabs(std::log((ours[n] + 0.02f) / (seen[1][n] + 0.02f)));
            if (looked && now - looked < 1500 && lines < 200 && (a > 0.12f || b > 0.12f)) {
                ++lines;
                log("fast: %02d:%02d %s in a second: game %.3f -> %.3f, shown %.3f -> %.3f", (int)g_hours_now, (int)(g_hours_now * 60) % 60, what[n], seen[0][n], raw[n], seen[1][n], ours[n]);
            }
            seen[0][n] = raw[n]; seen[1][n] = ours[n];
        }
        looked = now;
    }
    lightning(tod);
    if (!tell) return;
    logged = hour;
    static const char *const names[PLACE_COUNT] = {"upper", "lower", "reflection", "fog", "ambient", "sun", "cloud", "cloud glow"};
    log("%02d:00 type %d > %d (%.2f)", hour, (int)g_old, (int)g_new, (float)g_blend_now);
    for (int i = 0; i < PLACE_COUNT; ++i) {
        const float *a = before[i], *b = live + PLACES[i].offset / 4;
        log("  %-10s game %.3f %.3f %.3f (%.2f)  ours %.3f %.3f %.3f (%.2f)", names[i], a[0], a[1], a[2], a[3], b[0], b[1], b[2], b[3]);
    }
}

// ---- haze -------------------------------------------------------------------------------------------------------------

constexpr size_t FOG_COMPONENT = 0x2A8, FOG_DENSITY = 0x1F8, FOG_SECOND = 0x200, FOG_FALL = 0x204, FOG_HEIGHT = 0x208, COMPONENT_PLACE = 0x11C;    // FOG_SECOND: a fixed layer near the ground
// The mist lies in that second layer: per 10 m, half gone every 6 m, counted from the water.
constexpr float MIST = 0.045f, MIST_FALL = 1.65f;

uintptr_t (*o_fog_update)(uint8_t *, float);
uintptr_t hook_fog_update(uint8_t *actor, float dt) {
    // The game compares its new value with the current one, so it must find its own value there first.
    static uint8_t *last = nullptr;
    static float theirs[2], ours[2], their_shape[2], our_shape[2];
    static bool shaped = false;
    uint8_t *c = *(uint8_t **)(actor + FOG_COMPONENT);
    if (shaped && c && c == last)            // fall and height of the layer: back to those of the game, unless it wrote others
        for (int n = 0; n < 2; ++n) if (float &v = *(float *)(c + FOG_FALL + 4 * n); v == our_shape[n]) v = their_shape[n];
    if (c && c == last && *(float *)(c + FOG_DENSITY) == ours[0] && *(float *)(c + FOG_SECOND) == ours[1]) {
        *(float *)(c + FOG_DENSITY) = theirs[0];
        *(float *)(c + FOG_SECOND) = theirs[1];
    }
    const uintptr_t r = o_fog_update(actor, dt);
    c = *(uint8_t **)(actor + FOG_COMPONENT);
    if (!c) { last = nullptr; shaped = false; return r; }
    float *d = (float *)(c + FOG_DENSITY), *s = (float *)(c + FOG_SECOND);
    theirs[0] = *d; theirs[1] = *s;
    float k = 1;
    if (g_active) k = 1 + (g_smooth.haze * g_cfg.haze - 1) * g_cfg.strength;
    k = std::max(std::round(k * 200) / 200, 0.0f);          // in steps: every change is a message to the engine
    static float shown[2] = {-1, -1};
    ours[0] = *d * k;
    ours[1] = *s * k;
    float *shape = (float *)(c + FOG_FALL);
    const float *place = (const float *)(c + COMPONENT_PLACE);
    const float mist = g_active ? std::round(g_smooth.mist * 100) / 100 : 0;        // in steps: not a new message every frame
    const bool was = shaped;
    shaped = mist > 0 && shape[0] >= 0 && shape[0] < 100 && std::fabs(shape[1]) < 1e6f && std::fabs(place[2]) < 1e6f;
    if (shaped) {
        for (int n = 0; n < 2; ++n) their_shape[n] = shape[n];
        const float part = clampf(mist * 5, 0, 1);           // first the layer takes its new shape, while it is still thin
        ours[1] = ours[1] * (1 - part) + std::max(MIST * mist, ours[1] * 0.2f) * part;
        our_shape[0] = shape[0] = their_shape[0] + (MIST_FALL - their_shape[0]) * part;
        our_shape[1] = shape[1] = their_shape[1] + (-place[2] - their_shape[1]) * part;
        static bool told = false;
        if (!told) { told = true; log("mist: layer of the game %.4f, fall %.3f, height %.0f at %.0f", *s, their_shape[0], their_shape[1], place[2]); }
    }
    if (was && !shaped) shown[1] = -1;
    if (ours[0] != *d || ours[1] != *s) {
        *d = ours[0]; *s = ours[1];
        if (c != last || ours[0] != shown[0] || ours[1] != shown[1]) ((void (*)(uint8_t *))g.mark_dirty)(c);
    } else if (c == last && (shown[0] != *d || shown[1] != *s)) {
        ((void (*)(uint8_t *))g.mark_dirty)(c);      // just switched off
    }
    shown[0] = *d; shown[1] = *s;
    last = c;
    return r;
}

// ---- the sky itself (game thread) ----------------------------------------------------------------------------------------

// The level of the game has the physical sky of Unreal Engine 4.26 in it, lit by its own sun and moon. The clouds use it, but
// on the screen a dome with two painted colours hangs in front of it. By day the add-on hides that dome and gives the
// sky the air of the earth. The engine then colours sun, sky, clouds and distance together, from the height of the sun.
constexpr size_t TOD_SKY = 0x2738, TOD_DOME = 0x650, TOD_SUN = 0x27A8, TOD_GROUND = 0x2800, TOD_SUN_HEIGHT = 0x27DC, ACTOR_COMPONENT = 0x220,
                 COMPONENT_ROTATION = 0x128, COMPONENT_HIDDEN = 0x14D, LIGHT_INTENSITY = 0x20C, LIGHT_COLOUR = 0x210;
constexpr size_t AIR_FIRST = 0x1FC, AIR_FLOATS = (0x294 - AIR_FIRST) / 4;     // BottomRadius up to TransmittanceMinLightElevationAngle
// The engine can light the sky from another direction than the lamp: a switch and a direction towards the light, per light.
constexpr size_t AIR_OTHER_SUN = 0x2A0, AIR_SUN_DIRECTION = 0x2A4;
constexpr int at(size_t offset) { return (int)((offset - AIR_FIRST) / 4); }

struct Sky {
    uint8_t *air = nullptr, *dome = nullptr;
    float theirs[AIR_FLOATS], ours[AIR_FLOATS], their_sun[3], our_sun[3], height = 0;
    uint8_t their_switch = 0;
    DWORD at = 0;
    bool held = false;
} g_sky;

void hide_dome(uint8_t *dome, bool hide) {
    if (dome && ((dome[COMPONENT_HIDDEN] >> 2) & 1) != hide) ((void (*)(uint8_t *, bool, bool))g.set_hidden)(dome, hide, false);
}

// ---- the shape of the clouds (game thread) -------------------------------------------------------------------------------

// The clouds are one layer in the sky, cut out by a noise texture. The material that does it has 24 numbers; the names of
// numbers cannot be read here, but their order and values are known, so another material is recognised and left alone.
constexpr size_t TOD_CLOUDS = 0x2748, LAYER_HEIGHT = 0x1FC, LAYER_REACH = 0x200, LAYER_MATERIAL = 0x210, MATERIAL_PARENT = 0xD0, MATERIAL_NUMBERS = 0xE0;
struct Number { uint8_t info[16]; float value; uint8_t id[16]; };       // info: name, kind, index
struct Numbers { Number *at; int32_t count, room; };
static_assert(sizeof(Number) == 36 && sizeof(Numbers) == 16, "as the engine has them");
enum { MASK_SIZE = 1, DETAIL = 7, NOISE_SIZE = 19 };
const struct { int index; float value; } KNOWN[] = {{0, 0.75f}, {MASK_SIZE, 200}, {5, 5}, {DETAIL, 1}, {8, 3}, {NOISE_SIZE, 12}, {20, 32}};

struct Shape {
    uint8_t *layer = nullptr, *material = nullptr;
    float theirs[2] = {}, ours[2] = {}, sent[3] = {1, 1, 1};
    bool known = false, gone = false;
} g_shape;

bool known_material(uint8_t *m) {
    if (!m) return false;
    const Numbers &n = *(const Numbers *)(m + MATERIAL_NUMBERS);
    if (n.count != 24 || n.room < 24 || n.room > 64 || !n.at || ((uintptr_t)n.at & 3)) return false;
    for (const auto &k : KNOWN) if (std::fabs(n.at[k.index].value - k.value) > 0.001f) return false;
    return true;
}

void shape_clouds(uint8_t *actor) {
    uint8_t *layer = actor ? *(uint8_t **)(actor + ACTOR_COMPONENT) : nullptr;
    if (!layer) { g_shape = Shape(); return; }
    const bool on = g_active && g_cfg.strength > 0.5f;
    // The layer: how high the clouds tower, and up to where they are drawn. On a ground as large as the earth the horizon is
    // farther away than on that of the game, and without more reach the sky above it stays empty.
    float *d = (float *)(layer + LAYER_HEIGHT);
    if (layer != g_shape.layer) { g_shape = Shape(); g_shape.layer = layer; for (int n = 0; n < 2; ++n) g_shape.ours[n] = g_shape.theirs[n] = d[n]; }
    for (int n = 0; n < 2; ++n) if (d[n] != g_shape.ours[n]) g_shape.theirs[n] = d[n];       // the script of the clouds has a new one
    const float want[2] = {on ? clampf(g_shape.theirs[0] * g_cfg.cloud_height, 0.1f, 12) : g_shape.theirs[0],
                           on && g_real_sky ? std::max(g_shape.theirs[1], 200.0f) : g_shape.theirs[1]};
    const bool send = d[0] != want[0] || d[1] != want[1];
    for (int n = 0; n < 2; ++n) d[n] = g_shape.ours[n] = want[n];
    if (send) ((void (*)(uint8_t *))g.mark_dirty)(layer);
    // The material: its parent has the numbers of the game, and changes only count for the copy that is in use.
    uint8_t *m = *(uint8_t **)(layer + LAYER_MATERIAL);
    if (m != g_shape.material) {
        g_shape.material = m;
        g_shape.known = m && !known_material(m) && known_material(*(uint8_t **)(m + MATERIAL_PARENT));
        std::fill_n(g_shape.sent, 3, 1.0f);
        log("clouds: layer %.1f high, reach %.0f, material %s", g_shape.theirs[0], g_shape.theirs[1], g_shape.known ? "known" : "not known, shape stays");
    }
    if (!g_shape.known) return;
    const Number *theirs = ((const Numbers *)(*(uint8_t **)(m + MATERIAL_PARENT) + MATERIAL_NUMBERS))->at;
    const float size = on ? g_cfg.cloud_size.load() : 1, detail = on ? g_cfg.cloud_detail.load() : 1;
    const struct { int index; float times; } change[3] = {{MASK_SIZE, size}, {NOISE_SIZE, std::sqrt(size)}, {DETAIL, detail}};
    for (int n = 0; n < 3; ++n) {
        if (g_shape.sent[n] == change[n].times) continue;
        g_shape.sent[n] = change[n].times;
        const Number &t = theirs[change[n].index];
        ((void (*)(uint8_t *, const uint8_t *, float))g.set_scalar)(m, t.info, t.value * change[n].times);
    }
}

// Clear nights: the clouds get thinner until nothing is left, and then the engine does not draw them any more.
constexpr size_t C_CLOUD_DENSITY = 0x70;
void thin_clouds(uint8_t *tod) {
    float *live = (float *)(tod + TOD_LIVE);
    const float left = g_active ? (1 - g_smooth.bare) * (1 - g_smooth.bare) : 1;
    if (left < 1) for (int n = 0; n < 3; ++n) { live[C_CLOUD_DENSITY / 4 + n] *= std::max(left, 0.0005f); live[C_CLOUD_GLOW / 4 + n] *= left; }
}
void drop_clouds(uint8_t *actor) {
    uint8_t *layer = actor ? *(uint8_t **)(actor + ACTOR_COMPONENT) : nullptr;
    if (!layer) return;
    const bool want = g_active && g_smooth.bare > (g_shape.gone ? 0.96f : 0.98f), hidden = (layer[COMPONENT_HIDDEN] >> 2) & 1;
    if (want == hidden || (!want && !g_shape.gone)) { g_shape.gone = want; return; }
    ((void (*)(uint8_t *, bool, bool))g.set_hidden)(layer, want, false);
    ((void (*)(uint8_t *))g.mark_dirty)(layer);
    g_shape.gone = want;
    log("clouds: %s at %02d:%02d", want ? "gone, clear night" : "back", (int)g_hours_now, (int)(g_hours_now * 60) % 60);
}

void calm_picture(uint8_t *tod);
void (*o_clouds_update)(uint8_t *);
void hook_clouds_update(uint8_t *tod) {
    if (tod != current_tod()) { o_clouds_update(tod); return; }
    thin_clouds(tod);
    uint8_t *actor = *(uint8_t **)(tod + TOD_SKY), *lamp = *(uint8_t **)(tod + TOD_SUN), *dome = *(uint8_t **)(tod + TOD_DOME);
    uint8_t *air = actor ? *(uint8_t **)(actor + ACTOR_COMPONENT) : nullptr, *sun = lamp ? *(uint8_t **)(lamp + ACTOR_COMPONENT) : nullptr;
    // The game compares with its own values and changes some of them, so it must find those first.
    if (g_sky.held && air == g_sky.air) {
        memcpy(air + AIR_FIRST, g_sky.theirs, sizeof g_sky.theirs);
        memcpy(air + AIR_SUN_DIRECTION, g_sky.their_sun, sizeof g_sky.their_sun);
        air[AIR_OTHER_SUN] = g_sky.their_switch;
    } else g_sky.held = false;
    o_clouds_update(tod);
    if (!air || !sun || !dome) { g_real_sky = false; g_sky_share = 0; }
    shape_clouds(*(uint8_t **)(tod + TOD_CLOUDS));
    drop_clouds(*(uint8_t **)(tod + TOD_CLOUDS));
    calm_picture(tod);
    if (!air || !sun || !dome) return;
    const int cls = class_now(g_blend_now > 0.5f ? g_new : g_old);
    const bool want = g_active && g_cfg.sky && g_cfg.strength > 0.5f && real_sky(g_real_sky, cls, g_hours_now);
    if (want != g_real_sky || (want && dome != g_sky.dome)) {
        log("sky: %s", want ? "of the engine" : "dome of the game");
        g_real_sky = want;
    }
    g_sky.dome = dome;
    g_sky_share = want ? clampf(sky_colour(EXTRASUNNY, ZENITH, g_hours_now, Tuning()).level / 0.2f, 0, 1) : 0;
    hide_dome(dome, want);
    if (!want) {
        if (g_sky.held) ((void (*)(uint8_t *))g.mark_dirty)(air);        // its own values are back in it
        g_sky.held = false;
        return;
    }
    float *f = g_sky.theirs, now[AIR_FLOATS];
    memcpy(f, air + AIR_FIRST, sizeof g_sky.theirs);
    memcpy(now, f, sizeof now);
    Air a = air_of(blended(dust_of) * g_smooth.dust);
    a.ozone *= 1 + 1.6f * g_smooth.pink;          // more of the green taken out of a low sun: a pink evening
    // The game lowers the ground as the player climbs, so that the horizon stays put: the same number of kilometres here.
    const float lowered = clampf(*(float *)(tod + TOD_GROUND) - f[at(0x1FC)], 0, 5);
    now[at(0x1FC)] = a.ground - lowered;
    now[at(0x204)] = a.height; now[at(0x208)] = a.multi;
    now[at(0x210)] = a.rayleigh; std::copy_n(a.rayleigh_colour, 3, now + at(0x214)); now[at(0x224)] = a.rayleigh_fall;
    now[at(0x228)] = a.mie; now[at(0x23C)] = a.mie_absorb; now[at(0x250)] = a.mie_g; now[at(0x254)] = a.mie_fall;
    for (int n = 0; n < 3; ++n) now[at(0x22C) + n] = now[at(0x240) + n] = 1;
    now[at(0x258)] = a.ozone; std::copy_n(a.ozone_colour, 3, now + at(0x25C));
    now[at(0x288)] = 1;
    now[at(0x290)] = 3;         // the lamp on the ground: gold at sunset, not dark red
    // Brightness: that of the game at this hour, low in the sky, whatever the strength of its sun.
    const float *turned = (const float *)(sun + COMPONENT_ROTATION), rad = 3.14159265f / 180;      // pitch, yaw: the lamp looks down
    const float lamp_height = -turned[0], real = sun_height(g_hours_now, lamp_height);
    const DWORD tick = GetTickCount();
    if (!g_sky.held || std::fabs(real - g_sky.height) > 3) g_sky.height = real;     // the clock goes per minute, the sun glides
    else g_sky.height += (real - g_sky.height) * (1 - std::exp(-(float)(tick - g_sky.at) / 1000));
    g_sky.at = tick;
    const float elevation = g_sky.height, flat = std::cos(elevation * rad);
    const float direction[3] = {-flat * std::cos(turned[1] * rad), -flat * std::sin(turned[1] * rad), std::sin(elevation * rad)};
    const uint8_t *bgra = sun + LIGHT_COLOUR;
    const float colour[3] = {std::pow(bgra[2] / 255.0f, 2.2f), std::pow(bgra[1] / 255.0f, 2.2f), std::pow(bgra[0] / 255.0f, 2.2f)};
    const float power = *(float *)(sun + LIGHT_INTENSITY) * luma(colour);
    const float *low = (const float *)(tod + TOD_LIVE + C_LOWER);
    const float bright = clampf(luma(low) * low[3] * g_cfg.bright / std::max(sky_light(elevation) * power, 1e-5f), 0.05f, 60);
    for (int n = 0; n < 3; ++n) now[at(0x278) + n] = bright;
    // Sending it again costs a little, so only when something changed that can be seen.
    bool send = !g_sky.held || air != g_sky.air;
    for (size_t n = 0; n < AIR_FLOATS && !send; ++n) send = std::fabs(now[n] - g_sky.ours[n]) > (n == 0 ? 0.002f : 0.005f * std::fabs(now[n]));
    for (int n = 0; n < 3 && !send; ++n) send = std::fabs(direction[n] - g_sky.our_sun[n]) > 0.0005f;       // 0.03 degrees
    if (send) { memcpy(g_sky.ours, now, sizeof now); memcpy(g_sky.our_sun, direction, sizeof direction); }
    memcpy(g_sky.their_sun, air + AIR_SUN_DIRECTION, sizeof g_sky.their_sun);
    g_sky.their_switch = air[AIR_OTHER_SUN];
    memcpy(air + AIR_FIRST, g_sky.ours, sizeof now);
    memcpy(air + AIR_SUN_DIRECTION, g_sky.our_sun, sizeof g_sky.our_sun);
    air[AIR_OTHER_SUN] = 1;
    if (send) ((void (*)(uint8_t *))g.mark_dirty)(air);
    g_sky.air = air;
    g_sky.held = true;
    static int logged = -1;
    if (const int hour = (int)g_hours_now; hour != logged) {
        logged = hour;
        log("  sky        sun %.1f degrees (lamp %.1f, turned %.1f), strength %.3f  ground %.2f (game %.2f)  dust %.2f  brightness %.2f (game %.2f)  dome %s",
            elevation, lamp_height, turned[1], power, now[at(0x1FC)], f[at(0x1FC)], a.mie / 0.003996f, bright, f[at(0x278)],
            dome[COMPONENT_HIDDEN] & 4 ? "hidden" : "visible");
    }
}

// The last step of the picture of the game: at eleven at night its brightness falls a fifth and its glow grows sixteen times,
// both in half a minute. Spread out here. San Andreas only: the other games were not looked at.
constexpr size_t TOD_PICTURE = 0x2730, PICTURE_HELD = 0x814, TOD_OPEN_SKY = 0x26C4;
void calm_picture(uint8_t *tod) {
    struct Knob { size_t at; float tau, rate, dark, theirs, shown; bool known; float less, wrote; };        // less: how much of it goes in a cloudy night
    static DWORD hurry = 0, step = 0;
    static float sky_seen = 1;
    static Knob knobs[] = {{0x2CC, 6, 0.0055f, 0, 0, 0, false}, {0x47C, 6, 0.025f, 0.2f, 0, 0, false},       // brightness, glow
                           {0x31C, 6, 0.01f, 0, 0, 0, false}, {0x2AC, 6, 0.01f, 0, 0, 0, false, 0.09f}, {0x29C, 6, 0.01f, 0, 0, 0, false, 0.38f}};       // and the other three of the same table
    // The last two are contrast and saturation. At night the game has more contrast than by day, and in the dark that pushes skin and
    // orange to pure red. Eyes see less colour in the dark, not more.
    static uint8_t *last = nullptr;
    static DWORD at = 0;
    uint8_t *v = *(uint8_t **)(tod + TOD_PICTURE);
    const DWORD now = GetTickCount();
    const float dt = std::min((now - at) / 1000.0f, 0.25f);
    at = now;
    const bool use = g.title == SAN_ANDREAS && v;
    // Under a bridge or in a tunnel the game takes its picture of the dark there, in some five seconds: that must not wait for the clock.
    const float open = *(float *)(tod + TOD_OPEN_SKY);
    if (std::fabs(open - sky_seen) > 1e-4f) hurry = now + 3000;
    sky_seen = open;
    if (!use || v != last || !g_smooth.started) for (Knob &k : knobs) {
        if (k.known && v && v == last && *(float *)(v + k.at) == k.wrote) *(float *)(v + k.at) = k.theirs;      // nothing of ours stays behind
        k.known = false;
    }
    last = use ? v : nullptr;
    if (!use) return;
    for (Knob &k : knobs) {
        float &x = *(float *)(v + k.at);
        if (!(x >= 0 && x < 100)) { k.known = false; continue; }
        if (!k.known) { k.theirs = k.shown = k.wrote = x; k.known = true; }
        if (v[PICTURE_HELD]) { if (x != k.wrote) k.theirs = x; x = k.shown = k.wrote = k.theirs; continue; }      // from here it glides on when the game lets go
        if (x != k.wrote) {                      // the game wrote a new one; the clock never makes such a step in one picture, a setting or a mission does
            if (std::fabs(std::log((x + 0.05f) / (k.theirs + 0.05f))) > 0.04f) step = now + 12000;
            k.theirs = x;
        }
        if (!g_active) { x = k.shown = k.wrote = k.theirs; continue; }
        const bool fast = g_smooth.rate > 1, dark = (int32_t)(hurry - now) > 0, set = k.dark == 0 && (int32_t)(step - now) > 0;
        k.shown = glide(k.shown, k.theirs, dt, fast ? 1.5f : dark ? 1 : set ? 2 : k.tau, fast ? 1e9f : dark ? 0.6f : set ? 0.06f : k.rate, k.dark + 0.001f);
        if (std::fabs(k.shown - k.theirs) < 0.0005f) k.shown = k.theirs;
        x = k.wrote = k.shown * (1 - k.less * g_smooth.grey);
    }
}

// For the log: whatever in the light or the picture changes within half a second, with the time and the place. Only reads.
void watch_jumps(uint8_t *tod) {
    struct Range { const char *name; int where; size_t from, to; };       // where: 0 the sky actor, 1 its picture
    static const Range ranges[] = {{"light", 0, 0x2B8, 0x450}, {"sky", 0, 0x600, 0x630}, {"sky", 0, 0x65C, 0x670}, {"sky", 0, 0x67C, 0x6BC},
                                   {"state", 0, 0x2690, 0x2730}, {"state", 0, 0x2810, 0x2830}, {"picture", 1, 0x268, 0x7A0}};
    constexpr int SLOTS = 720, EFFECTS = 16;
    static float seen[SLOTS];
    static DWORD told[SLOTS], looked = 0;
    static int lines = 0;
    static uint8_t *last[2] = {};
    const DWORD now = GetTickCount();
    if (now - looked < 250) return;
    uint8_t *const base[2] = {tod, *(uint8_t **)(tod + TOD_PICTURE)};
    const bool compare = now - looked < 700 && base[0] == last[0] && base[1] == last[1];
    looked = now; last[0] = base[0]; last[1] = base[1];
    char line[400];
    int used = 0, slot = 0, found = 0;
    const auto look = [&](const char *name, size_t offset, float v) {
        if (slot >= SLOTS) return;
        const int i = slot++;
        const float was = seen[i];
        seen[i] = v;
        if (!compare || !(std::fabs(v) < 1e5f) || !(std::fabs(was) < 1e5f)) return;
        if (std::fabs(v - was) < 0.03f + 0.15f * std::max(std::fabs(v), std::fabs(was)) || (told[i] && now - told[i] < 5000)) return;
        told[i] = now;
        if (++found <= 8) used += std::max(0, std::snprintf(line + used, sizeof line - used, "%s%s+%zX %.3f > %.3f", used ? ", " : "", name, offset, was, v));
    };
    for (const Range &r : ranges) for (size_t o = r.from; o < r.to; o += 4) look(r.name, o, base[r.where] ? *(const float *)(base[r.where] + o) : 0);
    const struct { const char *name; size_t at; } lamps[2] = {{"sun", TOD_SUN}, {"moon", 0x27B0}};
    for (const auto &l : lamps) {
        uint8_t *a = *(uint8_t **)(tod + l.at), *c = a ? *(uint8_t **)(a + ACTOR_COMPONENT) : nullptr;
        look(l.name, 1, c ? *(const float *)(c + LIGHT_INTENSITY) : 0);
        for (int n = 0; n < 3; ++n) look(l.name, 2 + n, c ? c[LIGHT_COLOUR + n] / 255.0f : 0);
    }
    const uint8_t *p = base[1];
    const int count = p ? std::min(std::max(*(const int32_t *)(p + 0x7A8), 0), EFFECTS) : 0;
    const uint8_t *weights = count ? *(uint8_t *const *)(p + 0x7A0) : nullptr;       // weight, material
    for (int n = 0; n < EFFECTS; ++n) look("effect", n, weights && n < count ? *(const float *)(weights + 16 * n) : 0);
    look("held", 0, p ? p[PICTURE_HELD] : 0);
    if (!found || lines >= 300) return;
    ++lines;
    const float *at = !g.camera || !g.camera_plain ? nullptr : *g.camera ? (const float *)(*g.camera + 0x30) : (const float *)g.camera_plain;
    const time_t clock = time(nullptr); const tm *t = localtime(&clock);
    log("jump: %02d:%02d (%02d:%02d:%02d) at %.0f %.0f, %d: %s", (int)g_hours_now, (int)(g_hours_now * 60) % 60, t->tm_hour, t->tm_min, t->tm_sec, at ? at[0] : 0, at ? at[1] : 0, found, line);
}

// The colours of the lamps. The game fades its sun out with a height of its own (black at -0.1, full at 0.3) that sets hours
// before ours, and a black lamp leaves the sky and the clouds dark. So the lamp stays on until our sun is down.
void (*o_lamps_update)(uint8_t *, float);
void hook_lamps_update(uint8_t *tod, float dt) {
    if (tod != current_tod() || !g_active) { g_smooth.lamp = -1; o_lamps_update(tod, dt); return; }
    float *height = (float *)(tod + TOD_SUN_HEIGHT);
    const float theirs = *height;
    // Black at -0.1, full at 0.3. The change from one sky to the other must not switch the lamp: it fades in some ten seconds.
    const float want = clampf(g_real_sky && g_sky.held ? std::max(theirs, lamp_fade_height(g_sky.height)) : theirs, -0.1f, 0.3f);
    const float most = g_smooth.lamp < -0.5f ? 9 : (g_smooth.rate > 1 ? 0.2f : 0.008f) * std::min(g_smooth.dt, 0.25f);
    g_smooth.lamp = g_smooth.lamp < -0.5f ? want : g_smooth.lamp + clampf(want - g_smooth.lamp, -most, most);
    if (std::fabs(g_smooth.lamp - clampf(theirs, -0.1f, 0.3f)) > 0.0005f) *height = g_smooth.lamp;
    o_lamps_update(tod, dt);
    *height = theirs;
    watch_jumps(tod);
}

// ---- sharper clouds (game thread) --------------------------------------------------------------------------------------

// The game computes its clouds at a quarter of the resolution, which gives them blocky edges. Two variables of the engine
// change that. What the game or the player sets itself is remembered and comes back when ours is off.
struct Variable { const char16_t *name; bool real; float theirs, ours; bool held; };
Variable g_cloud_vars[] = {{CLOUD_DETAIL, false, 0, 0, false}, {CLOUD_STEPS, true, 0, 0, false}};

template <class R, class... A> R virtual_call(void *object, size_t offset, A... a) {
    return (*(R (***)(void *, A...))object)[offset / sizeof(void *)](object, a...);
}

void follow_cloud_quality() {
    void *console = *g.console;
    if (!console) return;
    const int want = g_cfg.on ? g_cfg.clouds.load() : 0;
    for (Variable &v : g_cloud_vars) {
        void *var = virtual_call<void *>(console, 0xB0, v.name, true);          // FindConsoleVariable
        void *data = var ? virtual_call<void *>(var, v.real ? 0x60 : 0x58) : nullptr;       // AsVariableFloat, AsVariableInt
        if (!data) continue;
        const float now = v.real ? *(float *)data : (float)*(int32_t *)data;
        if (!v.held || now != v.ours) v.theirs = now;
        float to = v.theirs;
        if (want) to = v.real ? std::max(to, want == 1 ? 192.0f : 256.0f) : std::max(to, 1.0f);
        if (to != now) {
            char16_t text[12];
            int n = 0;
            const std::string digits = std::to_string((int)to);
            for (char c : digits) text[n++] = (char16_t)c;
            text[n] = 0;
            virtual_call<void>(var, 0x80, (const char16_t *)text, 0x08000000u);         // Set, with the priority the game uses
            log("clouds: %s %g -> %s", v.real ? "steps" : "detail", now, digits.c_str());
        }
        v.held = want != 0;
        v.ours = to;
    }
}

// ---- the weather plan -------------------------------------------------------------------------------------------------

float random01() {
    static uint32_t s = GetTickCount() | 1;
    s ^= s << 13; s ^= s >> 17; s ^= s << 5;
    return (s >> 8) / 16777216.0f;
}

// Sunny weather in the cities by day. Of San Andreas' types the sunny ones have a haze that suits its own hills, but that hangs
// over Vice City and Liberty City like a veil. There the clear type of the countryside takes their place, and with it come its
// fog, dust and sun. Only the two types that the plan writes anyway are written, and never the one that a mission or the menu
// holds: at night the game goes back to that by itself. Changes come at the full hour, so they take an hour, or when the weather
// or the place jumps already.
struct ClearSunny {
    enum { TYPE = 13 };
    int shown[2] = {-1, -1}, real[2] = {-1, -1};        // real: the sunny type that ours took the place of, or -1
    bool ran = false;
    static bool known(int t) { return t >= 0 && t < 20; }
    static bool by_day(int hour) { return hour >= 7 && hour <= 19; }
    // At a full hour, before the plan: the weather that the hour began with is the one that was coming.
    int real_old(int old) const { return real[1] >= 0 && old == shown[1] ? real[1] : old; }
    void update(int16_t &old, int16_t &next, int held, int hour, bool full_hour, bool picked, bool leapt) {
        int16_t *const at[2] = {&old, &next};
        if (g.title != SAN_ANDREAS || !known(old) || !known(next) || held >= 20 || hour < 0 || hour > 23) { *this = ClearSunny(); return; }
        const bool run = g_cfg.on && g_cfg.clear_sunny, all = leapt || run != ran || shown[0] < 0;
        const bool changed[2] = {old != shown[0], next != shown[1]};
        if (full_hour || changed[0]) real[0] = old == shown[1] ? real[1] : -1;
        if (full_hour || changed[1] || picked || held == TYPE) real[1] = -1;
        const bool here = run && !g_snow && (g_city == VICE_CITY || g_city == GTA3);
        for (int i = 0; i < 2; ++i) {
            const bool now = all || (i ? full_hour || changed[1] || picked : changed[0] && !full_hour);
            if (!now) continue;
            const bool clear = here && by_day(hour + i);
            if (clear && class_now(*at[i]) == SUNNY) { real[i] = *at[i]; *at[i] = TYPE; }
            else if (!clear && real[i] >= 0) { *at[i] = (int16_t)real[i]; real[i] = -1; }
        }
        static DWORD told = 0;          // not every frame when a script keeps asking for its weather
        if (const DWORD now = GetTickCount(); here && real[1] >= 0 && (changed[1] || all) && (!told || now - told > 60000)) told = now, log("sunny shown as clear in the city: type %d -> %d", real[1], TYPE);
        shown[0] = old; shown[1] = next; ran = run;
    }
} g_clear;

uintptr_t (*o_weather_update)(uintptr_t, uintptr_t, uintptr_t, uintptr_t);
uintptr_t hook_weather_update(uintptr_t a, uintptr_t b, uintptr_t c, uintptr_t d) {
    // The game goes from the old to the new weather during one hour of its clock. At the full hour the new weather becomes
    // the old one and it picks the next from a fixed list: that choice is replaced. A weather that a mission, the F2 menu
    // or a cheat asks for (forced) always wins.
    static float last = -1;
    const uintptr_t r = o_weather_update(a, b, c, d);
    follow_classic();
    find_city();
    static DWORD looked = 0;
    if (const DWORD now = GetTickCount(); now - looked > 500) { looked = now; follow_cloud_quality(); }
    const float t = *g.blend;
    const bool full_hour = last >= 0 && t < last - 0.02f;
    last = t;
    g_script = *g.forced >= 0;
    const int region = g.title == SAN_ANDREAS ? *g.region : g.title == VICE_CITY ? VICE : LIBERTY;
    const int want = g_want.exchange(-1);
    if (want >= 0 && g_script) { *g.forced = -1; g_script = false; }        // picking a weather yourself lets go of a held one
    static int was[2] = {-1, -1};
    if (g_script) g_snow = false;                   // a mission or the game's own list asks for something else
    const bool snow = want == SNOW && g.title == SAN_ANDREAS && type_of(RAIN, region) >= 0;
    if (snow || type_of(want, region) >= 0) {
        if (g_snow != snow) log("snow %s", snow ? "asked for" : "over");
        g_snow = snow;
        g_smooth.quick(12000);
        // picked in the overlay: from what is on screen now to the wanted weather in the rest of this hour
        if (t > 0.5f) *g.old_type = *g.new_type;
        *g.new_type = (int16_t)type_of(snow ? RAIN : want, region);
    } else if (g_snow && was[0] >= 0 && class_now(*g.new_type) != RAIN && *g.new_type != was[1] && !full_hour) {
        g_snow = false;                             // changed by something else
    } else if (g_snow && full_hour) {
        *g.new_type = (int16_t)type_of(RAIN, region >= 0 && region < SA_REGIONS ? region : COUNTRY);        // it snows until asked otherwise
    } else if (full_hour && g_cfg.on && g_cfg.plan && !g_script && region >= 0 && region < REGIONS && class_now(*g.old_type) >= 0) {
        // The cities have the climate of their own game, with the types of the region of San Andreas that they lie in.
        const Title there = mood();
        const int climate = g.title != SAN_ANDREAS || there == SAN_ANDREAS ? region : there == VICE_CITY ? VICE : LIBERTY;
        const int next = next_class(class_now(g_clear.real_old(*g.old_type)), climate, *g.hours, g_cfg.rain, random01(), random01());
        *g.new_type = (int16_t)type_of(next, region);
        log("%02d:00 region %d: type %d -> %d", *g.hours, region, *g.old_type, *g.new_type);
    }
    const float moved = std::fabs(*g.hours + *g.minutes / 60.0f - g_hours_now);
    g_clear.update(*g.old_type, *g.new_type, *g.forced, *g.hours, full_hour, want >= 0, g_leapt || std::min(moved, 24 - moved) > 0.5f);
    // A mission or the menu put another weather there in the middle of an hour.
    if (was[0] >= 0 && !full_hour && (*g.old_type != was[0] || *g.new_type != was[1])) g_smooth.quick(12000);
    was[0] = *g.old_type; was[1] = *g.new_type;
    if (g_snow) {           // no lightning and no thunder in snow
        if (g.burst) *g.burst = 0;
        if (g.flash) *g.flash = 0;
        if (g.thunder) *g.thunder = 0;
    }
    g_old = *g.old_type; g_new = *g.new_type; g_blend_now = t; g_region_now = region;
    const float hours = *g.hours + *g.minutes / 60.0f, jump = std::fabs(hours - g_hours_now);
    if (hours < g_hours_now - 0.01f) ++g_day;
    if (std::min(jump, 24 - jump) > 0.5f) g_smooth.quick(6000);       // a loaded game, a mission or the menu: no slow dusk or dawn
    g_hours_now = hours;
    return r;
}

const char *install() {
    g.base = (uint8_t *)GetModuleHandleW(nullptr);
    if (const char *missing = resolve(g)) return missing;
    g_player_classic = *g.classic != 0;
    if (MH_Initialize() != MH_OK) return "MinHook";
    const struct { void *at, *hook, **old; } hooks[] = {
        {g.weather_update, (void *)hook_weather_update, (void **)&o_weather_update},
        {g.set_classic, (void *)hook_set_classic, (void **)&o_set_classic},
        {g.tod_colours, (void *)hook_tod_colours, (void **)&o_tod_colours},
        {g.clouds_update, (void *)hook_clouds_update, (void **)&o_clouds_update},
        {g.lamps_update, (void *)hook_lamps_update, (void **)&o_lamps_update},
        {g.fog_update, (void *)hook_fog_update, (void **)&o_fog_update}};
    for (const auto &h : hooks)
        if (MH_CreateHook(h.at, h.hook, h.old) != MH_OK) { MH_Uninitialize(); return "hook"; }
    if (MH_EnableHook(MH_ALL_HOOKS) != MH_OK) { MH_Uninitialize(); return "hook"; }
    return nullptr;
}

// ---- ReShade effects that follow the weather ---------------------------------------------------------------------------

struct Follow { const char *effect, *name; int count; reshade::api::effect_uniform_variable var; float base[4], set[4]; bool known; };
Follow g_follow[] = {
    {"AdaptiveFog.fx", "MaxFogFactor", 1, {}, {}, {}, false},
    {"AdaptiveFog.fx", "FogColor", 3, {}, {}, {}, false},
    // This effect removes colour casts by itself, also the real ones of a sunset, and tints the rest of the picture.
    {"PD80_01B_RT_Correct_Color.fx", "midCC_scale", 1, {}, {}, {}, false},
    {"PD80_01B_RT_Correct_Color.fx", "rt_wp_str", 1, {}, {}, {}, false},
    {"PD80_01B_RT_Correct_Color.fx", "rt_bp_str", 1, {}, {}, {}, false},
};
bool g_following = false, g_overlay_open = false;

void follow_restore(reshade::api::effect_runtime *rt) {
    if (!g_following) return;
    for (Follow &f : g_follow) if (f.known) rt->set_uniform_value_float(f.var, f.base, f.count);
    g_following = false;
}

// ReShade is built with MSVC and this add-on with MinGW. Those two return a small struct from a member function in different
// ways, so find_uniform_variable (and anything else that returns a handle) must not be called from here: it would write
// through the effect name. enumerate_uniform_variables hands the same variables to a callback, which is the same in both.
void follow_find(reshade::api::effect_runtime *rt) {
    for (Follow &f : g_follow) {
        f.known = false;
        rt->enumerate_uniform_variables(f.effect, [](reshade::api::effect_runtime *r, reshade::api::effect_uniform_variable v, void *user) {
            Follow &w = *(Follow *)user;
            char name[128] = "";
            size_t size = sizeof name;
            r->get_uniform_variable_name(v, name, &size);
            if (!w.known && !strcmp(name, w.name)) { w.var = v; w.known = true; }
        }, &f);
        if (f.known) rt->get_uniform_value_float(f.var, f.base, f.count);
    }
}

void follow_update(reshade::api::effect_runtime *rt) {
    // While the ReShade window is open the values of the preset itself are shown, so that ours are never saved in it.
    if (!g_active || !g_cfg.effects || g_overlay_open) { follow_restore(rt); return; }
    if (!g_following) { follow_find(rt); g_following = true; }
    const float s = g_cfg.strength, fog = blended(reshade_fog_of) * g_cfg.haze;
    Colour h = {{1, 1, 1}, 1};
    const int from = class_now(g_old), to = class_now(g_new);
    if (from >= 0 || to >= 0) {
        h = sky_colour(from >= 0 ? from : to, HORIZON, g_hours_now, Tuning());
        const Colour b = sky_colour(to >= 0 ? to : from, HORIZON, g_hours_now, Tuning());
        const float t = clampf(g_blend_now, 0, 1);
        mix(h.rgb, b.rgb, t);
        h.level += (b.level - h.level) * t;
    }
    const float top = std::max({h.rgb[0], h.rgb[1], h.rgb[2]}), shade = clampf(std::sqrt(h.level), 0.05f, 1) * 0.85f;
    for (int i = 0; i < (int)(sizeof g_follow / sizeof *g_follow); ++i) {
        Follow &f = g_follow[i];
        if (!f.known) continue;
        for (int n = 0; n < f.count; ++n) {
            float v = i == 0 ? f.base[0] * fog : i == 1 ? std::pow(h.rgb[n] / top, 1 / 2.2f) * shade : 0.0f;
            f.set[n] = f.base[n] + (v - f.base[n]) * s;
        }
        rt->set_uniform_value_float(f.var, f.set, f.count);
    }
}

void on_reloaded(reshade::api::effect_runtime *) { g_following = false; }        // new handles; the values are those of the preset
bool on_open_overlay(reshade::api::effect_runtime *rt, bool open, reshade::api::input_source) {
    g_overlay_open = open;
    if (open) follow_restore(rt);
    return false;
}
void on_preset(reshade::api::effect_runtime *, const char *) { g_following = false; }

// Shift+F9, or the F3 menu > comparison: with ours and with the weather of the game, each after some time to settle, saved by ReShade.
int g_shot = -1;
bool g_shot_was_on = true;
DWORD g_shot_at = 0;

void take_shots(reshade::api::effect_runtime *rt) {
    if (g_shot < 0 || GetTickCount() - g_shot_at < 3000) return;
    rt->save_screenshot(g_shot ? "weather-game" : "weather-modlab");
    log("picture %s at %02d:%02d", g_shot ? "game" : "modlab", (int)g_hours_now, (int)(g_hours_now * 60) % 60);
    if (g_shot++) { g_cfg.on = g_shot_was_on; g_shot = -1; }
    else g_cfg.on = false;
    g_shot_at = GetTickCount();
}

DWORD g_notice = 0;         // when a message was asked for: at the first picture of a session only

// A few seconds of text at the top of the screen: whose weather is this?
bool snow_ready() {             // the version that can show it has this function
    static DWORD looked = 0;
    static bool ready = false;
    if (const DWORD now = GetTickCount(); !ready && now - looked > 1000) {
        looked = now;
        const HMODULE m = GetModuleHandleW(L"modlab_gta_shelter.dll");
        ready = m && GetProcAddress(m, "modlab_shelter_snow");
    }
    return ready;
}

void on_overlay(reshade::api::effect_runtime *) {
    if (!g_notice || GetTickCount() - g_notice > 4000) return;
    ImGui::SetNextWindowPos(ImVec2(40, 40), ImGuiCond_Always);
    ImGui::SetNextWindowBgAlpha(0.7f);
    if (ImGui::Begin("##modlab-weather-notice", nullptr, ImGuiWindowFlags_NoDecoration | ImGuiWindowFlags_AlwaysAutoResize | ImGuiWindowFlags_NoInputs |
                                                             ImGuiWindowFlags_NoSavedSettings | ImGuiWindowFlags_NoFocusOnAppearing | ImGuiWindowFlags_NoNav)) {
        ImGui::TextUnformatted(!g_cfg.on ? tr("Weer: van de GAME (F9 = ModLab)", "Weather: from the GAME (F9 = ModLab)")
                                         : tr("Weer: van MODLAB (F9 = game)", "Weather: from MODLAB (F9 = game)"));
    }
    ImGui::End();
}

void on_present(reshade::api::effect_runtime *rt) {
    if (!g_problem.empty()) return;
    take_shots(rt);
    if (g_shot >= 0) {
        // no other change until both pictures are there
    } else if (rt->is_key_pressed(g_cfg.key) && rt->is_key_down(VK_SHIFT)) {
        g_shot = 0;
        g_shot_was_on = g_cfg.on;
        g_shot_at = GetTickCount();
        g_cfg.on = true;
    } else if (rt->is_key_pressed(g_cfg.key)) {
        g_cfg.on = !g_cfg.on;
        g_notice = GetTickCount();
        save_config();
    }
    static DWORD last = 0;
    const DWORD now = GetTickCount();
    if (now - last < 100) return;
    last = now;
    static int told = -1;       // for the log, and for the page in ModLab that shows the last of these lines
    if (const int state = !g_cfg.on ? 0 : g_active ? 1 : told; state != told) {
        if (told < 0) g_notice = now;
        told = state;
        log("ModLab weather: %s", state ? "working" : "switched off");
    }
    static const DWORD first = now;
    if (now - first > 60000) running_well();
    follow_update(rt);
}

const char *class_name(int c) {
    switch (c) {
    case EXTRASUNNY: return tr("helder", "clear");
    case SUNNY: return tr("zonnig", "sunny");
    case SMOG: return "smog";
    case CLOUDY: return tr("bewolkt", "cloudy");
    case RAIN: return tr("regen en onweer", "rain and thunder");
    case FOG: return tr("mist", "fog");
    case SAND: return tr("zandstorm", "sandstorm");
    }
    return tr("van de game", "from the game");
}

void check(const char *label, std::atomic<bool> &v) {
    bool b = v;
    if (ImGui::Checkbox(label, &b)) { v = b; save_config(); }
}
void slider(const char *label, std::atomic<float> &v, float hi, float lo = 0) {
    float x = v;
    if (ImGui::SliderFloat(label, &x, lo, hi, "%.2f")) v = clampf(x, lo, hi);
    if (ImGui::IsItemDeactivatedAfterEdit()) save_config();
}

void draw(reshade::api::effect_runtime *) {
    if (g_problem == SKIPPED) {
        ImGui::TextWrapped("%s", tr("Deze keer overgeslagen, omdat de game de vorige keer vlak na het starten stopte. Bij de volgende start doet het weer mee.",
                                    "Skipped this time, because the game ended right after the last start. It takes part again at the next start."));
        return;
    }
    if (!g_problem.empty()) {
        ImGui::TextWrapped("%s: %s", tr("Werkt niet met deze versie van de game", "Does not work with this version of the game"), g_problem.c_str());
        return;
    }
    ImGui::Text("%02d:%02d  %s > %s (%d%%)", (int)g_hours_now, (int)(g_hours_now * 60) % 60, class_name(class_now(g_old)), class_name(class_now(g_new)),
                (int)(g_blend_now * 100));
    if (g_script) ImGui::TextUnformatted(tr("Vastgezet door een missie, cheat of het F2-menu", "Held by a mission, a cheat or the F2 menu"));
    check(tr("Eigen weer aan", "ModLab weather on"), g_cfg.on);
    check(tr("Weer zelf laten kiezen", "Choose the weather too"), g_cfg.plan);
    check(tr("Echte lucht (uit = koepel van de game)", "Real sky (off = the dome of the game)"), g_cfg.sky);
    check(tr("Heldere nachten zonder wolken", "Clear nights without clouds"), g_cfg.bare);
    check(tr("ReShade-effecten volgen het weer", "ReShade effects follow the weather"), g_cfg.effects);
    slider(tr("Sterkte", "Strength"), g_cfg.strength, 1);
    slider(tr("Helderheid van de lucht", "Brightness of the sky"), g_cfg.bright, 3);
    slider(tr("Nevel", "Haze"), g_cfg.haze, 3);
    slider(tr("Zon", "Sun"), g_cfg.sun, 3);
    slider(tr("Licht 's nachts", "Light at night"), g_cfg.night, 5);
    slider(tr("Sterren", "Stars"), g_cfg.stars, 3);
    slider(tr("Melkweg", "Milky way"), g_cfg.milky, 3);
    slider(tr("Ochtendmist", "Morning mist"), g_cfg.mist, 3);
    check(tr("Eigen sfeer per stad", "A mood for each city"), g_cfg.cities);
    check(tr("Bliksem verlicht de straat", "Lightning lights the street"), g_cfg.flashes);
    int aurora = g_cfg.aurora;
    const char *const often[] = {tr("nooit", "never"), tr("soms", "sometimes"), tr("elke heldere nacht", "every clear night")};
    if (ImGui::SliderInt(tr("Noorderlicht", "Northern lights"), &aurora, 0, 2, often[aurora])) g_cfg.aurora = std::min(std::max(aurora, 0), 2);
    if (ImGui::IsItemDeactivatedAfterEdit()) save_config();
    slider(tr("Kans op regen", "Chance of rain"), g_cfg.rain, 3);
    slider(tr("Grootte van de wolken", "Size of the clouds"), g_cfg.cloud_size, 3, 0.2f);
    slider(tr("Hoogte van de wolken", "Height of the clouds"), g_cfg.cloud_height, 3, 0.2f);
    slider(tr("Rafels van de wolken", "Ragged edges of the clouds"), g_cfg.cloud_detail, 3);
    int clouds = g_cfg.clouds;
    const char *const sharp[] = {tr("zoals de game", "as the game"), tr("scherper", "sharper"), tr("scherpst (kost fps)", "sharpest (costs fps)")};
    if (ImGui::SliderInt(tr("Scherpte van de wolken", "Sharpness of the clouds"), &clouds, 0, 2, sharp[clouds])) g_cfg.clouds = std::min(std::max(clouds, 0), 2);
    if (ImGui::IsItemDeactivatedAfterEdit()) save_config();
    ImGui::TextUnformatted(tr("Nu naar:", "Change to:"));
    for (int c = 0; c < CLASSES; ++c) {
        if (type_of(c, g_region_now) < 0) continue;
        if (c == SAND && g_region_now != DESERT) continue;
        if (c == SMOG && g_region_now != LA) continue;
        ImGui::SameLine();
        if (ImGui::SmallButton(class_name(c))) g_want = c;
    }
    if (g.title == SAN_ANDREAS && snow_ready()) { ImGui::SameLine(); if (ImGui::SmallButton(tr("Sneeuw", "Snow"))) g_want = SNOW; }
}

// For the F3 menu (modlab_gta_menu.addon64): value -1 reads, 0 and up writes. The answer is what holds now, or -1 when this
// add-on does nothing or does not know the key. The menu draws in the same thread as this add-on.
int option(int key, int value) {
    if (!g_problem.empty()) return -1;
    std::atomic<bool> *const flags[] = {&g_cfg.on, &g_cfg.plan, &g_cfg.sky, &g_cfg.effects};
    if (key >= 0 && key < 4) { if (value >= 0 && g_shot < 0) { *flags[key] = value > 0; save_config(); } return *flags[key]; }
    std::atomic<float> *const numbers[] = {&g_cfg.strength, &g_cfg.bright, &g_cfg.haze, &g_cfg.sun, &g_cfg.night, &g_cfg.rain, &g_cfg.cloud_size, &g_cfg.cloud_height, &g_cfg.cloud_detail};
    static const int low[] = {0, 0, 0, 0, 0, 0, 20, 20, 0}, high[] = {100, 300, 300, 300, 500, 300, 300, 300, 300};
    if (key >= 4 && key < 13) {
        std::atomic<float> &v = *numbers[key - 4];
        if (value >= 0) { v = std::min(high[key - 4], std::max(low[key - 4], value)) / 100.0f; save_config(); }
        return (int)(v * 100 + 0.5f);
    }
    if (key == 13) { if (value >= 0) { g_cfg.clouds = std::min(value, 2); save_config(); } return g_cfg.clouds; }
    if (key == 14) {            // change to this weather now; the answer has a bit for every kind that exists in this region
        int kinds = 0;
        for (int c = 0; c < CLASSES; ++c)
            if (type_of(c, g_region_now) >= 0 && (c != SAND || g_region_now == DESERT) && (c != SMOG || g_region_now == LA)) kinds |= 1 << c;
        if (g.title == SAN_ANDREAS && type_of(RAIN, g_region_now) >= 0 && snow_ready()) kinds |= 1 << SNOW;        // needs the shaders of 985 and modlab_gta_shelter
        if (value >= 0 && value <= SNOW && (kinds >> value & 1)) g_want = value;
        return kinds;
    }
    if (key == 15) { if (value > 0 && g_shot < 0) { g_shot = 0; g_shot_was_on = g_cfg.on; g_shot_at = GetTickCount(); g_cfg.on = true; } return g_shot >= 0; }
    if (key == 16) { if (value >= 0) { g_cfg.bare = value > 0; save_config(); } return g_cfg.bare; }
    if ((key == 18 || key == 19) && !own_sky()) return -1;
    if (key == 17 || key == 18) {
        std::atomic<float> &v = key == 17 ? g_cfg.stars : g_cfg.milky;
        if (value >= 0) { v = std::min(300, value) / 100.0f; save_config(); }
        return (int)(v * 100 + 0.5f);
    }
    if (key == 19) { if (value >= 0) { g_cfg.aurora = std::min(value, 2); save_config(); } return g_cfg.aurora; }
    if (key == 20) { if (value >= 0) { g_cfg.mist = std::min(300, value) / 100.0f; save_config(); } return (int)(g_cfg.mist * 100 + 0.5f); }
    if (key == 21 || key == 22) {
        std::atomic<bool> &v = key == 21 ? g_cfg.cities : g_cfg.flashes;
        if (value >= 0) { v = value > 0; save_config(); }
        return v;
    }
    if (key == 23) { if (value == 0 && g_snow) g_want = CLOUDY; return g_snow; }        // it snows; 0 lets it stop, for "Normal" in the menu
    return -1;
}

}  // namespace

// For modlab_gta_shelter.dll, which shows it: 1 while it should snow.
extern "C" __declspec(dllexport) int modlab_weather_snow() { return g_problem.empty() && g_snow; }

extern "C" __declspec(dllexport) int modlab_weather_option(int key, int value) { return option(key, value); }

// For test/host.cpp: are all functions and addresses present in the game mapped at base?
extern "C" __declspec(dllexport) const char *modlab_weather_check(void *base) {
    static Game x;
    x = Game();
    x.base = (uint8_t *)base;
    return resolve(x);
}

BOOL APIENTRY DllMain(HMODULE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        g_module = module;
        wchar_t p[MAX_PATH];
        GetModuleFileNameW(module, p, MAX_PATH);
        g_dir = p;
        g_dir.resize(g_dir.find_last_of(L"\\/") + 1);
        if (!reshade::register_addon(module)) return FALSE;
        load_config();
        if (crashed_last_time()) g_problem = SKIPPED;
        else if (const char *problem = install()) g_problem = problem;
        if (g_problem.empty()) log("%s", g.title == SAN_ANDREAS ? "San Andreas" : g.title == VICE_CITY ? "Vice City" : "GTA III");
        log("ModLab weather: %s", g_problem == SKIPPED ? SKIPPED : g_problem.empty() ? "ready" : ("not active, missing: " + g_problem).c_str());
        reshade::register_event<reshade::addon_event::reshade_present>(on_present);
        reshade::register_event<reshade::addon_event::reshade_overlay>(on_overlay);
        reshade::register_event<reshade::addon_event::reshade_reloaded_effects>(on_reloaded);
        reshade::register_event<reshade::addon_event::reshade_open_overlay>(on_open_overlay);
        reshade::register_event<reshade::addon_event::reshade_set_current_preset_path>(on_preset);
        reshade::register_overlay(nullptr, draw);
    } else if (reason == DLL_PROCESS_DETACH) {
        running_well();         // a crash does not come here
        if (g_problem.empty()) { MH_DisableHook(MH_ALL_HOOKS); MH_Uninitialize(); }
        reshade::unregister_addon(module);
    }
    return TRUE;
}
