// ModLab DLSS for GTA San Andreas - The Definitive Edition: a ReShade add-on that lets DLSS Quality render more of the picture,
// up to all of it (DLAA). How it works is in dlss_core.h. It changes one number in memory while DLSS is on and set to Quality in
// the menu of the game, and puts the number of the game back for every other setting and when it stops. No file of the game
// changes and there are no hooks. It does nothing in any other version of the game.
//
// Key: F3 = Quality > 80% > DLAA. modlab-dlss.log has the frame rate and the load of the graphics card per mode.
#include <windows.h>
#define ImTextureID ImU64
#include <imgui.h>
#include <reshade.hpp>

#include <atomic>
#include <cstdarg>
#include <cstdio>
#include <string>

#include "dlss_core.h"

extern "C" {
__declspec(dllexport) extern const char *NAME;
__declspec(dllexport) extern const char *DESCRIPTION;
}
const char *NAME = "ModLab DLSS";
const char *DESCRIPTION = "DLSS Quality at a higher render size, up to DLAA, for GTA San Andreas DE. F3 = change.";

namespace {
using namespace mld;

std::wstring g_dir;
bool g_dutch = false, g_ready = false;
int g_mode = QUALITY;
std::string g_problem;
Size g_size;
uint32_t g_width = 0, g_height = 0;

const char *tr(const char *nl, const char *en) { return g_dutch ? nl : en; }
const char *mode_name(int m) { return m == QUALITY ? "Quality" : m == HIGH ? "80%" : "DLAA 100%"; }

void log(const char *fmt, ...) {
    static FILE *f = nullptr;
    if (!f) {
        const std::wstring p = g_dir + L"modlab-dlss.log";
        MoveFileExW(p.c_str(), (p + L".1").c_str(), MOVEFILE_REPLACE_EXISTING);
        if (!(f = _wfopen(p.c_str(), L"w"))) return;
    }
    SYSTEMTIME t;
    GetLocalTime(&t);
    fprintf(f, "%02d:%02d:%02d ", t.wHour, t.wMinute, t.wSecond);
    va_list a;
    va_start(a, fmt);
    vfprintf(f, fmt, a);
    va_end(a);
    fputc('\n', f);
    fflush(f);
}

std::wstring ini() { return g_dir + L"modlab-dlss.ini"; }

// Exists from loading until the game has run well for a minute. Found at the start: the last session ended right after loading,
// perhaps because of this add-on, so this session goes without it.
std::wstring busy_file() { return g_dir + L"modlab-dlss.busy"; }
bool g_busy = false;
bool crashed_last_time() {
    if (DeleteFileW(busy_file().c_str())) return true;
    if (FILE *f = _wfopen(busy_file().c_str(), L"w")) { fclose(f); g_busy = true; }
    return false;
}
void running_well() {
    if (g_busy) DeleteFileW(busy_file().c_str());
    g_busy = false;
}

// ---- the game -----------------------------------------------------------------------------------------------------------

// Goes through the system, which refuses an address that is gone instead of crashing.
struct Process {
    bool read(uint64_t at, void *to, size_t n) { SIZE_T d = 0; return ReadProcessMemory(GetCurrentProcess(), (const void *)at, to, n, &d) && d == n; }
    bool write(uint64_t at, const void *from, size_t n) { SIZE_T d = 0; return WriteProcessMemory(GetCurrentProcess(), (void *)at, from, n, &d) && d == n; }
} g_memory;

// The number in the version block is cut off at 16 bits (1.0.112.6680), so this compares the text.
bool right_version(HMODULE game) {
    static const wchar_t KEY[] = L"FileVersion", VERSION[] = L"1.0.112.48699928";
    const HRSRC r = FindResourceW(game, MAKEINTRESOURCEW(1), MAKEINTRESOURCEW(16));     // 16 = RT_VERSION
    const HGLOBAL h = r ? LoadResource(game, r) : nullptr;
    const auto *b = h ? (const uint8_t *)LockResource(h) : nullptr;
    const size_t size = r ? SizeofResource(game, r) : 0;
    for (size_t i = 0; b && i + sizeof KEY + 2 + sizeof VERSION <= size; i += 2) {
        if (memcmp(b + i, KEY, sizeof KEY)) continue;
        i = (i + sizeof KEY + 3) & ~(size_t)3;              // the value starts at a multiple of 4
        return i + sizeof VERSION <= size && !memcmp(b + i, VERSION, sizeof VERSION);
    }
    return false;
}

const char *install() {
    HMODULE game = GetModuleHandleW(nullptr);
    if (!right_version(game)) return "version";
    const int64_t shift = shift_of(g_memory, (uint64_t)game);
    g_size.base = (uint64_t)game + (shift > 0 ? shift : 0);
    return shift < 0 ? "code of the DLSS plugin" : nullptr;
}

// ---- cost per mode ----------------------------------------------------------------------------------------------------

// Load (%) and clock (MHz) of the graphics card, from the NVIDIA driver. The frame rate alone says nothing when it is capped.
std::atomic<unsigned> g_load{0}, g_clock{0};
DWORD WINAPI watch_gpu(LPVOID) {
    HMODULE m = LoadLibraryW(L"nvml.dll");
    if (!m) return 0;
    struct Use { unsigned gpu, memory; };
    const auto init = (int (*)())GetProcAddress(m, "nvmlInit_v2");
    const auto card = (int (*)(unsigned, void **))GetProcAddress(m, "nvmlDeviceGetHandleByIndex_v2");
    const auto use = (int (*)(void *, Use *))GetProcAddress(m, "nvmlDeviceGetUtilizationRates");
    const auto clock = (int (*)(void *, int, unsigned *))GetProcAddress(m, "nvmlDeviceGetClockInfo");
    void *d = nullptr;
    if (!init || !card || !use || !clock || init() || card(0, &d)) return 0;
    for (;; Sleep(500)) {
        Use u{};
        unsigned c = 0;
        if (!use(d, &u)) g_load = u.gpu;
        if (!clock(d, 0, &c)) g_clock = c;
    }
}

struct Cost { double ms = 0, load = 0, clock = 0; unsigned frames = 0, slow = 0; } g_cost;
int g_counted = -1;     // what the frames of g_cost ran with: mode and state

const char *state_name(int mode, State s) {
    return s == ACTIVE ? mode_name(mode) : s == OFF ? "DLSS off" : s == OTHER_MODE ? "not on Quality in the menu" : s == WAITING ? "waiting" : "refused";
}

void tell_cost() {
    const Cost &c = g_cost;
    if (c.frames > 120)
        log("%s: %.1f fps, %u of %u frames over 25 ms, card %.0f%% at %.0f MHz", state_name(g_counted % 8, (State)(g_counted / 8)), 1000 * c.frames / c.ms,
            c.slow, c.frames, c.load / c.frames, c.clock / c.frames);
    g_cost = Cost();
}

void count_frame() {
    static LARGE_INTEGER last{}, freq{};
    static int skip = 0;
    LARGE_INTEGER now;
    if (!freq.QuadPart) QueryPerformanceFrequency(&freq);
    QueryPerformanceCounter(&now);
    const double ms = 1000.0 * (now.QuadPart - last.QuadPart) / freq.QuadPart;
    last = now;
    if (const int run = g_mode + 8 * g_size.state; run != g_counted) { tell_cost(); g_counted = run; skip = 60; }   // the first second says nothing yet
    if (skip > 0) { --skip; return; }
    if (ms > 500) return;                                   // loading or paused
    g_cost.ms += ms;
    g_cost.load += g_load;
    g_cost.clock += g_clock;
    g_cost.slow += ms > 25;
    if (++g_cost.frames >= 1800) tell_cost();
}

// ---- key and message ----------------------------------------------------------------------------------------------------

DWORD g_notice = 0;
void set_mode(int m) {
    g_mode = m;
    g_notice = GetTickCount();
    WritePrivateProfileStringW(L"dlss", L"mode", std::to_wstring(g_mode).c_str(), ini().c_str());
}

void tell_change() {
    static int state = -1;
    static float fraction = -1;
    static uint32_t width = 0;
    const float f = g_size.now();
    if (state == g_size.state && fraction == f && width == g_width) return;
    state = g_size.state;
    fraction = f;
    width = g_width;
    if (g_size.state == ACTIVE)
        log("%s: %.4f of %u x %u, so the game renders %d x %d (calculated)", mode_name(g_mode), f, g_width, g_height, rendered(g_width, f), rendered(g_height, f));
    else if (g_size.state == REFUSED)
        log("stopped: %s", g_size.why);
    else
        log("nothing changed: %s", state_name(g_mode, g_size.state));
}

// The menu of ModLab (modlab_gta_menu.addon64) opens with F3 and F4: a key that it uses is not ours.
bool menu_has(int key) {
    HMODULE m = GetModuleHandleW(L"modlab_gta_menu.addon64");
    auto f = m ? (int (*)(int))(void *)GetProcAddress(m, "modlab_menu_key") : nullptr;
    return f && f(key);
}

void on_present(reshade::api::effect_runtime *rt) {
    static bool started = false;
    static DWORD first = 0;
    if (!started) {
        started = true;
        first = g_notice = GetTickCount();
        if (g_problem.empty()) {
            const char *missing = install();
            if (missing) g_problem = std::string(tr("past niet bij deze versie van de game: ", "does not fit this version of the game: ")) + missing;
            log("ModLab DLSS: %s%s", missing ? "not active, does not fit: " : "ready", missing ? missing : "");
            g_ready = !missing;
        }
        if (g_ready)
            if (HANDLE t = CreateThread(nullptr, 0, watch_gpu, nullptr, 0, nullptr)) CloseHandle(t);
    }
    if (GetTickCount() - first > 60000) running_well();
    if (!g_ready) return;
    rt->get_screenshot_width_and_height(&g_width, &g_height);
    if (rt->is_key_pressed(VK_F3) && !menu_has(VK_F3)) set_mode((g_mode + 1) % MODES);
    g_size.step(g_memory, g_mode);
    tell_change();
    count_frame();
}

void tell_state() {
    if (g_size.state == ACTIVE)
        ImGui::Text(tr("De game rendert %d x %d voor %u x %u", "The game renders %d x %d for %u x %u"), rendered(g_width, g_size.now()),
                    rendered(g_height, g_size.now()), g_width, g_height);
    else
        ImGui::TextUnformatted(g_size.state == OFF          ? tr("DLSS staat uit: er verandert niets", "DLSS is off: nothing changes")
                               : g_size.state == OTHER_MODE ? tr("Zet DLSS in het menu op Quality: nu verandert er niets", "Set DLSS to Quality in the menu: nothing changes now")
                               : g_size.state == WAITING    ? tr("Wacht op DLSS", "Waiting for DLSS")
                                                            : tr("Gestopt: er verandert niets, zie modlab-dlss.log", "Stopped: nothing changes, see modlab-dlss.log"));
}

void on_overlay(reshade::api::effect_runtime *) {
    if (!g_ready || GetTickCount() - g_notice > 4000) return;
    ImGui::SetNextWindowPos(ImVec2(40, 290), ImGuiCond_Always);     // under the messages of the other ModLab add-ons
    ImGui::SetNextWindowBgAlpha(0.7f);
    if (ImGui::Begin("##modlab-dlss-notice", nullptr, ImGuiWindowFlags_NoDecoration | ImGuiWindowFlags_AlwaysAutoResize | ImGuiWindowFlags_NoInputs |
                                                          ImGuiWindowFlags_NoSavedSettings | ImGuiWindowFlags_NoFocusOnAppearing | ImGuiWindowFlags_NoNav)) {
        ImGui::Text(tr("DLSS: %s (F3 = wisselen)", "DLSS: %s (F3 = change)"), mode_name(g_mode));
        tell_state();
    }
    ImGui::End();
}

void draw(reshade::api::effect_runtime *) {
    if (!g_problem.empty()) { ImGui::TextWrapped("%s: %s", tr("Doet niets", "Does nothing"), g_problem.c_str()); return; }
    for (int m = 0; m < MODES; ++m) {
        if (m) ImGui::SameLine();
        if (ImGui::RadioButton(mode_name(m), g_mode == m)) set_mode(m);
    }
    tell_state();
    ImGui::Text("%u%%, %u MHz", g_load.load(), g_clock.load());
}

// For the F3 menu (modlab_gta_menu.addon64): value -1 reads, 0 and up writes. The answer is what holds now, or -1 when this
// add-on does nothing or does not know the key. The menu draws in the same thread as this add-on.
int option(int key, int value) {
    if (!g_problem.empty()) return -1;
    if (key == 0) { if (value >= 0 && value < MODES && value != g_mode) { set_mode(value); g_notice = GetTickCount() - 5000; } return g_mode; }
    if (key == 1) return g_size.state == ACTIVE ? 0 : g_size.state == OFF ? 1 : g_size.state == OTHER_MODE ? 2 : g_size.state == WAITING ? 3 : 4;
    return -1;
}

}  // namespace

extern "C" __declspec(dllexport) int modlab_dlss_option(int key, int value) { return option(key, value); }

BOOL APIENTRY DllMain(HMODULE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        wchar_t p[MAX_PATH];
        GetModuleFileNameW(module, p, MAX_PATH);
        g_dir = p;
        g_dir.resize(g_dir.find_last_of(L"\\/") + 1);
        if (!reshade::register_addon(module)) return FALSE;
        g_dutch = GetPrivateProfileIntW(L"dlss", L"dutch", 0, ini().c_str()) != 0;
        const int m = (int)GetPrivateProfileIntW(L"dlss", L"mode", QUALITY, ini().c_str());
        g_mode = m > QUALITY && m < MODES ? m : QUALITY;
        if (crashed_last_time()) {
            g_problem = tr("overgeslagen, omdat de game de vorige keer vlak na het starten stopte. Volgende start doet het weer mee",
                           "skipped once, because the game ended right after the last start");
            log("ModLab DLSS: skipped once, because the game ended right after the last start");
        } else {
            log("ModLab DLSS: loaded, starts with %s", mode_name(g_mode));
        }
        reshade::register_event<reshade::addon_event::reshade_present>(on_present);
        reshade::register_event<reshade::addon_event::reshade_overlay>(on_overlay);
        reshade::register_overlay(nullptr, draw);
    } else if (reason == DLL_PROCESS_DETACH) {
        running_well();         // a crash does not come here
        if (g_ready) {
            const bool held = g_size.held, back = g_size.restore(g_memory);
            log("ModLab DLSS: ended%s", !held ? "" : back ? ", the number of the game is back" : ", the number of the game could not be put back");
        }
        reshade::unregister_addon(module);
    }
    return TRUE;
}
