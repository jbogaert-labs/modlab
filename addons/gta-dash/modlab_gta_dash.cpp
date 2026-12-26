// ModLab speedometer for GTA San Andreas DE: a ReShade add-on that draws a round dial with speed, engine speed and gear
// (dash_core.h) at the bottom right while the player drives. No file and no memory of the game is changed.
//
// The CLEO Redux script CLEO/modlab-gta-dash[mem][dll].js loads it and reports the player's vehicle every frame:
//   modlab_dash_hello(version)     1 when script and add-on fit
//   modlab_dash_frame(kind, id, speed, flags)   kind: enum Kind in dash_core.h, -1 = not in a vehicle; speed in mm/s;
//                                  flags: 1 = drives backwards, 2 = in the air
// Without a report for 0.3 s (pause menu, loading, script stopped) the dial fades out.
//
// The engine sound of ModLab (modlab_gta_engine.dll), when it is in the game, gives engine speed and gear of the car it plays:
// modlab_engine_dash. The F2 menu (modlab_gta_menu.addon64) switches the dial and changes unit and size: modlab_dash_option.
// Settings: modlab-dash.ini. Build: ./build.sh   Test: ./test.sh
#include <windows.h>
#include <imgui.h>
#include <reshade.hpp>
#include <atomic>
#include <string>
#include "dash_core.h"

extern "C" {
__declspec(dllexport) extern const char *NAME;
__declspec(dllexport) extern const char *DESCRIPTION;
const char *NAME = "ModLab speedometer";
const char *DESCRIPTION = "Speed, engine speed and gear while driving in GTA San Andreas DE. Settings: F2 > Speedometer.";
}

namespace {
constexpr int VERSION = 1;
enum Option { ON, MPH, SIZE, OPTIONS };         // same as in addons/gta-menu/modlab_gta_menu.cpp
const wchar_t *const NAMES[OPTIONS] = {L"on", L"mph", L"size"};
const int LOW[OPTIONS] = {0, 0, 60}, HIGH[OPTIONS] = {1, 1, 160}, START[OPTIONS] = {1, 0, 100};

std::wstring g_dir;
bool g_dutch = false;
std::atomic<int> g_option[OPTIONS];
SRWLOCK g_lock = SRWLOCK_INIT;          // guards g_report
dash::Report g_report;
std::atomic<ULONGLONG> g_seen{0};

std::wstring ini() { return g_dir + L"modlab-dash.ini"; }
const char *tr(const char *nl, const char *en) { return g_dutch ? nl : en; }

void log(const char *line)
{
    if (FILE *f = _wfopen((g_dir + L"modlab-dash.log").c_str(), L"w")) { fprintf(f, "%s\n", line); fclose(f); }
}

int option(int key, int value)          // value -1: only ask
{
    if (key < 0 || key >= OPTIONS) return -1;
    if (value >= 0) {
        g_option[key] = std::max(LOW[key], std::min(HIGH[key], value));
        WritePrivateProfileStringW(L"dash", NAMES[key], std::to_wstring(g_option[key].load()).c_str(), ini().c_str());
    }
    return g_option[key];
}

// The engine sound can be loaded later than this add-on, so look again now and then.
dash::Engine engine()
{
    using Ask = long long (*)(int *, int);
    static Ask ask = nullptr;
    static ULONGLONG again = 0;
    if (!ask && GetTickCount64() >= again) {
        again = GetTickCount64() + 2000;
        HMODULE m = nullptr;
        if (GetModuleHandleExW(0, L"modlab_gta_engine.dll", &m)) {      // counts as a user of the DLL, so it stays
            ask = (Ask)(void *)GetProcAddress(m, "modlab_engine_dash");
            if (!ask) { FreeLibrary(m); again = ~0ull; }                // an older version: work it out here
        }
    }
    int v[3] = {};
    dash::Engine e;
    if (ask && ask(v, 3) == 1 && v[1] > 0) { e.valid = true; e.rpm = (float)v[0]; e.redline = (float)v[1]; e.gear = v[2]; }
    return e;
}

struct Canvas {
    ImDrawList *l;
    void line(const dash::P *p, int n, uint32_t c, float w)
    {
        pts.resize(n);
        for (int i = 0; i < n; ++i) pts[i] = ImVec2(p[i].x, p[i].y);
        l->AddPolyline(pts.data(), n, c, 0, w);
    }
    void disc(dash::P m, float r, uint32_t c) { l->AddCircleFilled(ImVec2(m.x, m.y), r, c, 0); }
    std::vector<ImVec2> pts;
};

void on_overlay(reshade::api::effect_runtime *)
{
    static dash::Dial dial;
    static LARGE_INTEGER last = {}, freq = {};
    LARGE_INTEGER now;
    if (!freq.QuadPart) QueryPerformanceFrequency(&freq);
    QueryPerformanceCounter(&now);
    const float dt = last.QuadPart ? (float)((double)(now.QuadPart - last.QuadPart) / freq.QuadPart) : 0;
    last = now;
    AcquireSRWLockShared(&g_lock);
    dash::Report r = g_report;
    ReleaseSRWLockShared(&g_lock);
    if (!g_option[ON] || GetTickCount64() - g_seen > 300) r.in_car = false;
    dial.step(r, r.in_car ? engine() : dash::Engine(), dt);
    if (dial.shown <= 0) return;
    const ImVec2 screen = ImGui::GetIO().DisplaySize;
    static Canvas c;
    c.l = ImGui::GetBackgroundDrawList();       // under the menus
    dash::paint(c, dial, {g_option[MPH] != 0, g_dutch, g_option[SIZE] / 100.f}, screen.x, screen.y);
}

void draw(reshade::api::effect_runtime *)       // Home > Add-ons
{
    bool on = g_option[ON], mph = g_option[MPH];
    if (ImGui::Checkbox(tr("Snelheidsmeter tonen", "Show the speedometer"), &on)) option(ON, on);
    if (ImGui::Checkbox("mph", &mph)) option(MPH, mph);
    int size = g_option[SIZE];
    if (ImGui::SliderInt(tr("Grootte", "Size"), &size, LOW[SIZE], HIGH[SIZE], "%d%%")) g_option[SIZE] = std::max(LOW[SIZE], std::min(HIGH[SIZE], size));
    if (ImGui::IsItemDeactivatedAfterEdit()) option(SIZE, size);
}
}  // namespace

extern "C" {
__declspec(dllexport) long long modlab_dash_hello(int version)
{
    log(version == VERSION ? "ModLab speedometer: ready" : "ModLab speedometer: the script does not fit the add-on");
    return version == VERSION;
}
__declspec(dllexport) long long modlab_dash_frame(int kind, int id, int speed, int flags)
{
    dash::Report r;
    r.in_car = kind >= 0 && kind < dash::KINDS;
    r.kind = r.in_car ? kind : 0;
    r.id = id;
    r.speed = std::max(-200000, std::min(200000, speed)) / 1000.f;
    r.reverse = flags & 1;
    r.air = flags & 2;
    AcquireSRWLockExclusive(&g_lock);
    g_report = r;
    ReleaseSRWLockExclusive(&g_lock);
    g_seen = GetTickCount64();
    return 1;
}
__declspec(dllexport) int modlab_dash_option(int key, int value) { return option(key, value); }
}

BOOL APIENTRY DllMain(HMODULE module, DWORD reason, LPVOID)
{
    if (reason == DLL_PROCESS_ATTACH) {
        wchar_t p[MAX_PATH];
        GetModuleFileNameW(module, p, MAX_PATH);
        g_dir = p;
        g_dir.resize(g_dir.find_last_of(L"\\/") + 1);
        if (!reshade::register_addon(module)) return FALSE;
        g_dutch = GetPrivateProfileIntW(L"dash", L"dutch", 0, ini().c_str()) != 0;
        for (int i = 0; i < OPTIONS; ++i)
            g_option[i] = std::max(LOW[i], std::min(HIGH[i], (int)GetPrivateProfileIntW(L"dash", NAMES[i], START[i], ini().c_str())));
        reshade::register_event<reshade::addon_event::reshade_overlay>(on_overlay);
        reshade::register_overlay(nullptr, draw);
    } else if (reason == DLL_PROCESS_DETACH)
        reshade::unregister_addon(module);
    return TRUE;
}
