// ModLab engine sound for GTA San Andreas DE: plays the engine of the player's car and of cars nearby
// itself (engine_core.h), and the tyres of every car the player drives (tyres.h).
//
// Loaded by the CLEO Redux script CLEO/modlab-gta-engine[mem][dll].js, which reports the cars once per frame:
//   modlab_engine_hello(version)   starts the audio thread; returns the number of cars that have a sound pack
//   modlab_engine_set(key, value)  one value of the coming frame (enum Key; whole numbers only). Slot 0 is the player's car;
//                                  slots 1 to 24 hold other cars and use key + 32 * slot
//   modlab_engine_commit()         the frame is complete; returns 1 while the synth plays the player's car
//   modlab_engine_tick()           every frame, also without a player; returns once what the script has to tell the player
//   modlab_engine_has(model)       1 when the synth replaces the sound of this car, so the script can look for it nearby
// and for other parts of ModLab:
//   modlab_engine_dash(out, 3)     speedometer (addons/gta-dash): engine speed, redline and gear (-1: reverse) of the player's
//                                  car; returns 1 while the synth plays it
//   modlab_engine_flames()         modlab-gta-flames.js: counts the hard pops of the player's car
//   modlab_engine_option(0, v)     state: 1 on, 0 off, 2 waits after crashes, 3 failed; v 1 or 0 asks for on or off, -1 only reads
// Files next to the DLL, written by ModLab:
//   modlab-engine-cars.txt         "model voice key=value ...": the shared recording of a car (modlab-engine\\<voice>.mle) and what
//                                  makes it its own: engine speeds, gears, pitch, tone and level (keys: Cars::parse)
//   modlab-engine\\<model>.mle     the recording of a car without such a line
//   modlab-engine.ini              volumes and keys; on=0 all off, pops=0 no real pops, flames=0 no flames
// The game runs at 20 to 60 frames a second, so the values glide between two frames. Cutscenes, fades and the pause menu
// silence or soften the engines. A car is only muted when its recording was read without a fault.
// Sound goes to the default Windows device in shared mode, so it is mixed with the
// game. When no frame arrives for 0.2 s (pause menu, loading, script stopped) or the game is not in front, it fades out.
//
// The game's own engine sound: modlab-engine-mute.txt lists per car a silent engine bank ("model bank_p bank_d now_p now_d",
// the format of modlab-gta-audio.txt). Only while the sound output works does this DLL point the car at that bank, in the
// table in memory that also modlab_gta_audio.dll uses. When the output stays closed, the synth fails, or the player presses
// the key (F10), the table gets its old banks back: cars that appear from then on have the sound of the game again. A car
// only gets the synth once its own sound is off, so the two never play together.
//
// Crash guard: modlab-gta-engine.busy exists while something new can go wrong, and counts the starts that ended there. Closing
// the game removes it (DllMain), a crash does not. After three such starts in a row the sound waits: the script then says so on the
// screen, and F10 starts it without starting the game again. The start after that tries it by itself.
// No file of the game is changed. Build: ./build.sh   Test: python tests/test_gta_engine.py
#include <windows.h>
#include <audioclient.h>
#include <mmdeviceapi.h>
#include <ksmedia.h>
#include <atomic>
#include <cstdarg>
#include <cstdio>
#include <map>
#include <memory>
#include <mutex>
#include <string>
#include "audio_image.h"
#include "engine_core.h"
#include "tyres.h"

// The recording of the tyres is part of the DLL, so there is no file to lose.
__asm__(".section .rdata,\"dr\"\n.balign 4\nmodlab_tyres:\n.incbin \"../../vendor/gta-engine/tyres.pcm\"\nmodlab_tyres_end:\n.byte 0\n.text\n");
extern "C" const int16_t modlab_tyres[], modlab_tyres_end[];
// The pops of the sports cars: 32 real ones, cut from Freesound 457733 by Jonas_Jocys (CC-BY 4.0).
__asm__(".section .rdata,\"dr\"\n.balign 4\nmodlab_pops:\n.incbin \"../../vendor/gta-engine/pops.pcm\"\nmodlab_pops_end:\n.byte 0\n.text\n");
extern "C" const int16_t modlab_pops[], modlab_pops_end[];

namespace {
constexpr int VERSION = 7, SLOTS = 25;
enum Key { IN_CAR, MODEL, SPEED, THROTTLE, BRAKE, HEALTH, DISTANCE, PAN, INTERIOR, AIR, ID, SLIDE, QUIET, KEYS };   // same as in the script

const CLSID CLSID_Enumerator = {0xbcde0395, 0xe52f, 0x467c, {0x8e, 0x3d, 0xc4, 0x57, 0x92, 0x91, 0x69, 0x2e}};
const IID IID_Enumerator = {0xa95664d2, 0x9614, 0x4f35, {0xa7, 0x46, 0xde, 0x8d, 0xb6, 0x36, 0x17, 0xe6}};
const IID IID_Client = {0x1cb9ad4c, 0xdbfa, 0x4c32, {0xb1, 0x78, 0xc2, 0xf5, 0x68, 0xa7, 0x03, 0xb2}};
const IID IID_Render = {0xf294acfc, 0x3146, 0x4483, {0xa7, 0xbf, 0xad, 0xdc, 0xa7, 0xc2, 0x60, 0xe2}};

std::wstring beside(const wchar_t *name)
{
    wchar_t path[MAX_PATH * 2] = {0};
    HMODULE self = nullptr;
    GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, (LPCWSTR)&beside, &self);
    DWORD n = GetModuleFileNameW(self, path, MAX_PATH * 2);
    std::wstring p(path, n);
    return p.substr(0, p.find_last_of(L'\\') + 1) + name;
}

void note(const char *fmt, ...)
{
    static std::mutex m;
    static bool first = true;
    std::lock_guard<std::mutex> g(m);
    FILE *f = _wfopen(beside(L"modlab-gta-engine.log").c_str(), first ? L"w" : L"a");
    first = false;
    if (!f) return;
    SYSTEMTIME t;
    GetLocalTime(&t);
    fprintf(f, "%02d:%02d:%02d ", t.wHour, t.wMinute, t.wSecond);
    va_list a;
    va_start(a, fmt);
    vfprintf(f, fmt, a);
    va_end(a);
    fputc('\n', f);
    fclose(f);
}

std::atomic<int> g_next[SLOTS][KEYS];
std::mutex g_lock;              // guards g_frame
int g_frame[SLOTS][KEYS] = {}, g_before[SLOTS][KEYS] = {};      // the last two frames
double g_at = 0, g_was = 0;     // when they came, in seconds
std::atomic<int> g_hush{100};   // percent: cutscenes and fades
std::atomic<bool> g_checked{false}, g_off{false};      // the packs were tried; on=0 in the ini
std::atomic<bool> g_good[audio_table::ENTRIES];        // this car has a pack that works
// The byte that is set while the pause menu is open, in the two builds of the game that were measured (Rockstar Games Launcher
// and Epic Games Store). In another build it stays null: the sound then fades out because no more frames arrive.
const unsigned char *g_pause = nullptr;
constexpr DWORD IMAGE_SIZE = 0x5ca4400;
constexpr struct { DWORD stamp, paused; } BUILDS[] = {{0x66fc70b2, 0x522bcf3}, {0x66fc8849, 0x521f62a}};
bool paused() { return g_pause && *g_pause != 0; }
double clock_s()
{
    static const double f = [] { LARGE_INTEGER q; QueryPerformanceFrequency(&q); return 1. / (double)q.QuadPart; }();
    LARGE_INTEGER c;
    QueryPerformanceCounter(&c);
    return (double)c.QuadPart * f;
}
std::atomic<uint64_t> g_seen{0};
std::atomic<int> g_playing{0};
std::atomic<int> g_dash[3];          // for the speedometer: engine speed, redline and gear of the player's car
std::atomic<bool> g_started{false};
std::atomic<bool> g_open{false};     // the sound output works
std::atomic<bool> g_broken{false};   // the synth failed three times: waits until the player switches it on again
std::atomic<int> g_failed{0};
std::atomic<bool> g_waiting{false};  // the crash guard: too many starts in a row ended in a crash
std::atomic<bool> g_user_off{false};
bool g_pops = true, g_show_flames = true;   // pops=0 and flames=0 in modlab-engine.ini switch them off, each on its own
std::atomic<int> g_flames{0};         // counts the hard pops of the player's car, for the script that shows a flame
std::atomic<int> g_want{-1};         // asked through modlab_engine_option: 1 on, 0 off
constexpr int STRIKES = 3;
std::atomic<bool> g_loaded{false};   // a pack was opened: the moment at which something new can go wrong
std::atomic<int> g_muted[audio_table::ENTRIES];     // cars whose own engine sound is off
std::atomic<bool> g_on{true};        // not switched off with the key
float g_volume = 1, g_traffic = .7f, g_tyres = 1;
int g_gas[2] = {'W', VK_UP}, g_brake[2] = {'S', VK_DOWN}, g_toggle = VK_F10;

void read_ini()
{
    std::wstring f = beside(L"modlab-engine.ini");
    auto num = [&](const wchar_t *k, int d) { return (int)GetPrivateProfileIntW(L"engine", k, d, f.c_str()); };
    g_off = num(L"on", 1) == 0;
    g_pops = num(L"pops", 1) != 0; g_show_flames = num(L"flames", 1) != 0;
    g_volume = (float)std::max(0, std::min(200, num(L"volume", 100))) / 100.f;
    g_traffic = (float)std::max(0, std::min(200, num(L"traffic", 70))) / 100.f;
    g_tyres = (float)std::max(0, std::min(200, num(L"tyres", 100))) / 100.f;
    g_gas[0] = num(L"key_throttle", 'W') & 255; g_gas[1] = num(L"key_throttle2", VK_UP) & 255;
    g_toggle = num(L"key_toggle", VK_F10) & 255;
    g_brake[0] = num(L"key_brake", 'S') & 255; g_brake[1] = num(L"key_brake2", VK_DOWN) & 255;
}

bool in_front()
{
    DWORD pid = 0;
    GetWindowThreadProcessId(GetForegroundWindow(), &pid);
    return pid == GetCurrentProcessId();
}

// One of the keys, or the key at the given place on the keyboard: on AZERTY the key where QWERTY has W is a Z.
bool held(const int (&k)[2], UINT place)
{
    int third = (int)MapVirtualKeyExW(place, MAPVK_VSC_TO_VK, GetKeyboardLayout(GetWindowThreadProcessId(GetForegroundWindow(), nullptr)));
    for (int key : {k[0], k[1], third})
        if (key && (GetAsyncKeyState(key) & 0x8000)) return true;
    return false;
}
constexpr UINT PLACE_W = 0x11, PLACE_S = 0x1f;      // scan codes

// Triggers of the first controllers, 0..1. The game reports throttle and brake as buttons, which stay 0 with some layouts.
void triggers(float &gas, float &brake)
{
    struct Pad { DWORD n; WORD buttons; BYTE lt, rt; SHORT axes[4]; };      // XINPUT_STATE
    static DWORD (WINAPI *get)(DWORD, Pad *) = [] {
        HMODULE m = LoadLibraryExW(L"xinput1_4.dll", nullptr, LOAD_LIBRARY_SEARCH_SYSTEM32);
        return m ? (DWORD (WINAPI *)(DWORD, Pad *))(void *)GetProcAddress(m, "XInputGetState") : nullptr;
    }();
    static ULONGLONG again[4] = {};         // asking for a controller that is not there is slow: once in 3 s
    for (DWORD i = 0; get && i < 4; ++i) {
        Pad p = {};
        if (GetTickCount64() < again[i]) continue;
        if (get(i, &p) != ERROR_SUCCESS) { again[i] = GetTickCount64() + 3000; continue; }
        gas = std::max(gas, p.rt > 20 ? p.rt / 255.f : 0.f);
        brake = std::max(brake, p.lt > 20 ? p.lt / 255.f : 0.f);
    }
}

// The cars of modlab-engine-cars.txt. Read once at the start, only looked at afterwards.
struct Spec { std::string voice; mle::Voicing how; };
struct Cars {
    std::map<int, Spec> all;            // by model
    void parse(const std::string &text)
    {
        static const float RATIO[4][7] = {{.33f, .55f, .84f, 1.25f}, {.28f, .45f, .64f, .86f, 1.25f}, {.24f, .37f, .51f, .67f, .86f, 1.25f}, {.2f, .31f, .43f, .56f, .7f, .86f, 1.25f}};
        int nr = 0;
        for (size_t at = 0; at < text.size();) {
            size_t e = text.find('\n', at);
            std::string line = text.substr(at, e == std::string::npos ? e : e - at);
            at = e == std::string::npos ? text.size() : e + 1;
            ++nr;
            int model = 0, used = 0;
            char voice[64] = {0};
            if (line.empty() || line[0] == '#' || line[0] == '\r') continue;
            if (sscanf(line.c_str(), "%d %63s%n", &model, voice, &used) != 2 || model < 400 || model > 631) { note("modlab-engine-cars.txt line %d is not understood", nr); continue; }
            bool ok = true;
            for (const char *p = voice; *p; ++p) ok = ok && (isalnum((unsigned char)*p) || *p == '-' || *p == '_');       // a file name, nothing else
            Spec s;
            s.voice = voice;
            mle::Config &k = s.how.cfg;
            float top = 50, launch = 0;
            int gears = 5;
            const char *p = line.c_str() + used;
            char key[16];
            float v;
            int n = 0;
            while (ok && sscanf(p, " %15[a-z]=%f%n", key, &v, &n) == 2) {
                p += n;
                std::string q = key;
                if (q == "idle") k.idle_rpm = v; else if (q == "red") k.redline = v; else if (q == "launch") launch = v;
                else if (q == "shift") k.shift_s = v; else if (q == "top") top = v; else if (q == "gears") gears = (int)v;
                else if (q == "vol") k.volume_db = v; else if (q == "pops") k.pops = v; else if (q == "decel") k.decel_db = v;
                else if (q == "quiet") k.idle_db = v; else if (q == "engine") k.engine_db = v; else if (q == "pitch") s.how.pitch = v;
                else if (q == "dark") s.how.dark = v; else if (q == "deep") s.how.deep = v; else if (q == "low") s.how.low = v; else ok = false;
            }
            while (*p == ' ' || *p == '\r') ++p;
            ok = ok && !*p && (gears == 1 || (gears >= 4 && gears <= 7));
            if (ok) {
                k.gears = gears; k.top_speed = top; k.wheel_top = gears == 1 ? top / .97f : top / .89f;
                k.launch_rpm = launch > 0 ? launch : k.idle_rpm + .25f * (k.redline - k.idle_rpm);
                if (gears == 1) k.ratio[0] = 1; else for (int i = 0; i < gears; ++i) k.ratio[i] = RATIO[gears - 4][i];
                ok = mle::sane(s.how);
            }
            if (!ok) { note("modlab-engine-cars.txt line %d (car %d) is not usable", nr, model); continue; }
            all[model] = s;
        }
    }
} g_cars;

std::string text_of(const wchar_t *name)
{
    std::string text;
    if (FILE *f = _wfopen(beside(name).c_str(), L"rb")) {
        char b[4096];
        size_t n;
        while ((n = fread(b, 1, sizeof b, f)) > 0) text.append(b, n);
        fclose(f);
    }
    return text;
}

std::wstring pack_path(int model)
{
    auto c = g_cars.all.find(model);
    std::wstring name = c != g_cars.all.end() ? std::wstring(c->second.voice.begin(), c->second.voice.end()) : std::to_wstring(model);
    return beside(L"modlab-engine\\") + name + L".mle";
}

bool load_pack(int model, mle::Pack &p)
{
    HANDLE h = CreateFileW(pack_path(model).c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING, 0, nullptr);
    if (h == INVALID_HANDLE_VALUE) return false;
    LARGE_INTEGER n;
    std::vector<uint8_t> b;
    bool ok = GetFileSizeEx(h, &n) && n.QuadPart > 0 && n.QuadPart < (128 << 20);
    if (ok) {
        b.resize((size_t)n.QuadPart);
        DWORD got = 0;
        ok = ReadFile(h, b.data(), (DWORD)b.size(), &got, nullptr) && got == b.size();
    }
    CloseHandle(h);
    std::string err = "cannot read the file";
    if (!ok || !mle::read_pack(b, p, err)) { note("car %d: %s", model, err.c_str()); return false; }
    return true;
}

// Switches the game's own engine sound of the listed cars off and on. Used from the script's thread only.
struct Mute {
    std::vector<audio_table::Slot> cars;
    std::vector<audio_table::Found> table;
    bool on = false, said = false, sorted = false, part = false;
    ULONGLONG tried = 0;

    void start()
    {
        cars = audio_table::parse(text_of(L"modlab-engine-mute.txt"));
        if (!cars.empty()) table = audio_image::find_in_image(nullptr);
        if (table.size() != 1) { note("sound table of the game: found %zu times, nothing is changed", table.size()); cars.clear(); }
    }

    void set(bool want)
    {
        if (cars.empty() || !g_checked) return;
        if (!sorted) {      // a car without a working pack keeps the sound of the game
            sorted = true;
            for (auto i = cars.begin(); i != cars.end();)
                if (g_good[i->model - audio_table::FIRST_MODEL]) ++i; else { note("car %d: no working pack, it keeps the sound of the game", i->model); i = cars.erase(i); }
        }
        if ((want == on && !(part && !want)) || GetTickCount64() - tried < 1000) return;
        tried = GetTickCount64();
        bool all = true;
        int done = 0;
        for (auto s : cars) {
            if (!want) { std::swap(s.bank_p, s.orig_p); std::swap(s.bank_d, s.orig_d); }
            bool ok = true;
            auto r = audio_table::apply(table[0], s, [&](unsigned char *p, int16_t v) { ok &= audio_image::write16(p, v); });
            ok = ok && r != audio_table::Result::Mismatch;
            all = all && ok;
            g_muted[s.model - audio_table::FIRST_MODEL] = want && ok;
            if (ok && r == audio_table::Result::Applied) ++done;
            if (!ok && !said) note("car %d has other banks than expected and keeps the sound of the game for now", s.model);
        }
        if (done) note("%d cars: sound of the game %s", done, want ? "off" : "back on for cars that appear from now on");
        // The other script sets the banks of its cars at the start too: wait for it.
        if (!all && !said) { said = true; note("not every car has the expected banks yet, trying again"); }
        part = want && !all;        // some are off already: switching off has to bring those back too
        if (all || !want) on = want;
    }
} g_mute;

bool muted(int model)
{
    int i = model - audio_table::FIRST_MODEL;
    return i >= 0 && i < audio_table::ENTRIES && g_muted[i];
}

wchar_t g_busy_file[MAX_PATH * 2];      // ready before it is needed: when the game closes there is no memory to ask for
std::atomic<bool> g_busy{false}, g_own_fault{false};
int g_strikes = 0;                      // starts in a row that ended in a crash, before this one

void write_strikes(int n)
{
    HANDLE h = CreateFileW(g_busy_file, GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS, 0, nullptr);
    if (h == INVALID_HANDLE_VALUE) return;
    char c = (char)('0' + std::min(n, 9));
    DWORD done;
    WriteFile(h, &c, 1, &done, nullptr);
    CloseHandle(h);
}
int read_strikes()                      // 0: the last session was fine. A file of an older version is empty and counts as one
{
    HANDLE h = CreateFileW(g_busy_file, GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING, 0, nullptr);
    if (h == INVALID_HANDLE_VALUE) return 0;
    char c = '1';
    DWORD got = 0;
    ReadFile(h, &c, 1, &got, nullptr);
    CloseHandle(h);
    return got && c >= '1' && c <= '9' ? c - '0' : 1;
}
void busy(bool on)
{
    if (on) { write_strikes(g_strikes + 1); g_busy = true; }
    else { g_busy = false; DeleteFileW(g_busy_file); }
}

// A fault in the code of this DLL: then the end of the game is not a normal one, whatever way it closes.
const unsigned char *g_from = nullptr, *g_to = nullptr;
void *g_handler = nullptr;
LONG CALLBACK on_fault(EXCEPTION_POINTERS *e)
{
    auto at = (const unsigned char *)e->ExceptionRecord->ExceptionAddress;
    DWORD c = e->ExceptionRecord->ExceptionCode;
    if (at >= g_from && at < g_to && (c == EXCEPTION_ACCESS_VIOLATION || c == EXCEPTION_ILLEGAL_INSTRUCTION || c == EXCEPTION_INT_DIVIDE_BY_ZERO || c == EXCEPTION_STACK_OVERFLOW)) g_own_fault = true;
    return EXCEPTION_CONTINUE_SEARCH;
}

template <class T> struct Com {
    T *p = nullptr;
    ~Com() { if (p) p->Release(); }
    T *operator->() const { return p; }
};

// Packs in memory. A thread of its own reads them, so that a car that appears never makes the sound stutter.
struct Packs {
    struct Item { std::shared_ptr<const mle::Pack> pack; ULONGLONG used = 0; bool read = false; int model = 0; };
    std::mutex lock;
    std::map<std::wstring, Item> items;     // by file: cars share recordings

    std::shared_ptr<const mle::Pack> get(int model)         // null while it is being read, or when it cannot be used
    {
        std::lock_guard<std::mutex> g(lock);
        Item &i = items[pack_path(model)];
        if (!i.model) i.model = model;
        i.used = GetTickCount64();
        return i.pack;
    }
    void work()
    {
        std::map<std::wstring, bool> tried;
        for (auto &c : g_mute.cars) {       // every pack once, before its car is muted
            auto was = tried.find(pack_path(c.model));
            if (was == tried.end()) {
                mle::Pack p;
                bool good = false;
                try { good = load_pack(c.model, p); } catch (const std::exception &) {}
                was = tried.emplace(pack_path(c.model), good).first;
            }
            g_good[c.model - audio_table::FIRST_MODEL] = was->second;
        }
        note("%zu sounds read for %zu cars", tried.size(), g_mute.cars.size());
        g_checked = true;
        for (;; Sleep(20)) {
            int model = 0;
            std::wstring file;
            std::shared_ptr<const mle::Pack> old;           // freed after the lock
            {
                std::lock_guard<std::mutex> g(lock);
                for (auto &i : items) if (!i.second.read) { file = i.first; model = i.second.model; i.second.read = true; break; }
                if (!model && items.size() > 40)            // keep forty, and all that were heard in the last minute
                    for (auto i = items.begin(); i != items.end(); ++i)
                        if (GetTickCount64() - i->second.used > 60000) { old = i->second.pack; items.erase(i); break; }
            }
            if (!model) continue;
            g_loaded = true;
            auto p = std::make_shared<mle::Pack>();
            bool ok = false;
            try { ok = load_pack(model, *p); } catch (const std::exception &e) { note("car %d: %s", model, e.what()); }
            std::lock_guard<std::mutex> g(lock);
            if (ok) { note("%s: %zu recordings", std::string(file.begin() + (file.find_last_of(L'\\') + 1), file.end()).c_str(), p->layers.size()); items[file].pack = std::move(p); }
        }
    }
} g_packs;

DWORD WINAPI pack_thread(void *) { g_packs.work(); return 0; }

// The sports cars: these pop when lifting off and changing up.
constexpr int SPORTS[] = {402, 411, 415, 429, 434, 451, 475, 477, 480, 494, 502, 503, 504, 506, 541, 558, 559, 560, 561, 562, 565, 587, 589, 602, 603};

// One car: slot 0 is the player's.
struct Car {
    int slot = 0, model = 0, id = 0;
    std::shared_ptr<const mle::Pack> pack;
    mle::Voicing how;
    std::unique_ptr<mle::Synth> synth;
    float fade = 0, doppler = 1, range = 0;
    const char *source = nullptr;   // where throttle and brake were seen first

    // Adds one buffer of stereo at 48 kHz.
    void render(const int *f, bool front, bool live, float *mix, float *part, int n)
    {
        int want = f[IN_CAR] && muted(f[MODEL]) ? f[MODEL] : 0;
        if (want && (want != model || f[ID] != id || !synth) && live) {     // another car: the old engine stops at once
            if (want != model || f[ID] != id) { synth.reset(); fade = 0; }
            model = want; id = f[ID];
            pack = g_packs.get(model);
            auto own = g_cars.all.find(model);
            how = own != g_cars.all.end() ? own->second.how : pack ? mle::Voicing{pack->cfg} : mle::Voicing{};
            how.bangs = false;
            for (int m : SPORTS) how.bangs = how.bangs || (g_pops && how.cfg.pops > 0 && m == want);
            if (pack) synth.reset(new mle::Synth(*pack, how));
            range = f[DISTANCE] / 100.f; doppler = 1;
        }
        if (!slot) g_playing = synth && want == model;
        if (!synth || (fade <= 0 && !live)) return;
        g_packs.get(model);         // still in use
        mle::Input in;
        in.in_car = want == model;
        in.speed = f[SPEED] / 1000.f;
        in.health = (float)f[HEALTH];
        in.distance = f[DISTANCE] / 100.f;
        in.pan = std::max(-1.f, std::min(1.f, f[PAN] / 1000.f));
        in.air = f[AIR] != 0;
        if (slot) {
            // Nobody reports the throttle of another driver: the synth works it out from the speed.
            in.throttle = -1;
            float dt = (float)n / mle::RATE, before = range;
            range += (in.distance - range) * (1 - std::exp(-dt / .12f));
            float closing = std::max(-60.f, std::min(60.f, (before - range) / dt));
            doppler += (343.f / (343.f - closing) - doppler) * (1 - std::exp(-dt / .1f));
            in.doppler = doppler;
            in.volume = g_volume * g_traffic * mle::clamp01((95 - in.distance) / 35);
        } else {
            float pad = std::max(f[THROTTLE], f[BRAKE]) / 255.f, keys = 0, rt = 0, lt = 0;
            bool gas = false, stop = false;
            static ULONGLONG asked = 0;             // the keys and the controller: once in 8 ms is enough
            static bool was_gas = false, was_stop = false;
            static float was_rt = 0, was_lt = 0;
            if (front && GetTickCount64() - asked >= 8) { asked = GetTickCount64(); was_rt = was_lt = 0; triggers(was_rt, was_lt); was_gas = held(g_gas, PLACE_W); was_stop = held(g_brake, PLACE_S); }
            if (front) { rt = was_rt; lt = was_lt; gas = was_gas; stop = was_stop; keys = gas || stop ? 1.f : 0.f; }
            if (!source && in.in_car && std::max({pad, keys, rt, lt}) > 0) {
                source = pad > 0 ? "the game" : keys > 0 ? "the keyboard" : "the controller";
                note("throttle and brake come from %s", source);
            }
            in.throttle = std::max({f[THROTTLE] / 255.f, rt, gas ? 1.f : 0.f});
            in.brake = std::max({f[BRAKE] / 255.f, lt, stop ? 1.f : 0.f});
            if (!source) in.throttle = -1;      // nothing seen yet: the synth works it out from the speed
            in.interior = f[INTERIOR] != 0;
            in.volume = g_volume;
        }
        const int flames = synth->flames();
        synth->render(in, part, n);
        if (!slot) {
            if (live && g_show_flames) g_flames += synth->flames() - flames;
            const mle::Drivetrain &d = synth->drive;
            g_dash[0] = (int)d.rpm; g_dash[1] = (int)how.cfg.redline; g_dash[2] = d.reverse ? -1 : d.gear;
        }
        float step = 1.f / (mle::RATE * (slot ? .25f : .06f));
        for (int i = 0; i < n; ++i) {
            fade = live ? std::min(1.f, fade + step) : std::max(0.f, fade - step);
            mix[i * 2] += part[i * 2] * fade; mix[i * 2 + 1] += part[i * 2 + 1] * fade;
        }
        if (slot && !in.in_car && synth->silent()) { synth.reset(); model = 0; }
    }
};

// The tyres of the player's car, also of a car without a sound pack. The script says which vehicles have car tyres.
struct Rubber {
    mle::Tyres tyres{modlab_tyres, (int)(modlab_tyres_end - modlab_tyres)};
    int id = 0;
    float fade = 0;

    void render(const int *f, bool live, float *mix, float *part, int n)
    {
        mle::Input in;
        in.in_car = f[IN_CAR] && f[SLIDE] >= 0 && g_on;
        if (f[ID] != id) { id = f[ID]; tyres.reset(); }
        in.speed = f[SPEED] / 1000.f;
        in.distance = f[DISTANCE] / 100.f;
        in.pan = std::max(-1.f, std::min(1.f, f[PAN] / 1000.f));
        in.air = f[AIR] != 0;
        in.interior = f[INTERIOR] != 0;
        in.volume = g_volume * g_tyres;
        if (!live) { in.in_car = false; if (fade <= 0) return; }
        std::memset(part, 0, sizeof(float) * 2 * n);
        tyres.render(in, f[SLIDE] / 1000.f, part, n);
        for (int i = 0; i < n; ++i) {
            fade = live ? std::min(1.f, fade + 1.f / (mle::RATE * .06f)) : std::max(0.f, fade - 1.f / (mle::RATE * .06f));
            mix[i * 2] += part[i * 2] * fade; mix[i * 2 + 1] += part[i * 2 + 1] * fade;
        }
    }
};

struct Player {
    Car cars[SLOTS];
    Rubber rubber;
    std::vector<float> part;
    float limit = 1, hush = 1;
    Player() { for (int i = 0; i < SLOTS; ++i) cars[i].slot = i; }

    void render(float *out, int n)
    {
        std::memset(out, 0, sizeof(float) * 2 * n);
        part.resize((size_t)n * 2);
        // No frame for a third of a second: the game loads or hangs. A pause is seen at once.
        const bool front = in_front(), live = GetTickCount64() - g_seen.load() < 350 && front && !paused();
        const double start = clock_s();
        constexpr int STEP = 240;
        for (int at = 0; at < n; at += STEP) {      // every 5 ms a value between the last two frames: no steps at 20 frames a second
            const int m = std::min(STEP, n - at);
            int f[SLOTS][KEYS];
            {
                std::lock_guard<std::mutex> g(g_lock);
                std::memcpy(f, g_frame, sizeof f);
                const double gap = g_at - g_was, u = gap > .001 && gap < .35 ? (start + (double)at / mle::RATE - g_at) / gap : 1;
                if (u < 1)
                    for (int s = 0; s < SLOTS; ++s) {
                        const int *a = g_before[s];
                        if (!a[IN_CAR] || !f[s][IN_CAR] || a[ID] != f[s][ID]) continue;
                        for (int k : {SPEED, DISTANCE, PAN, SLIDE})
                            if (k != SLIDE || (a[k] >= 0 && f[s][k] >= 0)) f[s][k] = (int)std::lround(a[k] + (f[s][k] - a[k]) * std::max(0., u));
                    }
            }
            for (auto &c : cars) c.render(f[c.slot], front, live, out + at * 2, part.data(), m);
            rubber.render(f[0], live, out + at * 2, part.data(), m);
        }
        const float to = (float)g_hush / 100, k = 1 - std::exp(-1.f / (mle::RATE * .08f));
        for (int i = 0; i < n; ++i) { hush += (to - hush) * k; out[i * 2] *= hush; out[i * 2 + 1] *= hush; }
        for (int i = 0; i < n; ++i) {           // one car never gets here; several together can
            float m = std::max(std::fabs(out[i * 2]), std::fabs(out[i * 2 + 1])), need = m > .95f ? .95f / m : 1.f;
            limit = need < limit ? need : limit + (1 - limit) * (1.f / (mle::RATE * .15f));
            out[i * 2] *= limit; out[i * 2 + 1] *= limit;
        }
    }
};

// Plays until the device goes away (headphones unplugged, other default device); the caller then opens it again.
HRESULT play(Player &pl)
{
    Com<IMMDeviceEnumerator> en; Com<IMMDevice> dev; Com<IAudioClient> cl; Com<IAudioRenderClient> rc;
    HRESULT hr;
    if (FAILED(hr = CoCreateInstance(CLSID_Enumerator, nullptr, CLSCTX_ALL, IID_Enumerator, (void **)&en.p))) return hr;
    if (FAILED(hr = en->GetDefaultAudioEndpoint(eRender, eConsole, &dev.p))) return hr;
    if (FAILED(hr = dev->Activate(IID_Client, CLSCTX_ALL, nullptr, (void **)&cl.p))) return hr;
    WAVEFORMATEX w = {};
    w.wFormatTag = WAVE_FORMAT_IEEE_FLOAT; w.nChannels = 2; w.nSamplesPerSec = mle::RATE; w.wBitsPerSample = 32;
    w.nBlockAlign = 8; w.nAvgBytesPerSec = mle::RATE * 8;
    const DWORD CONVERT = 0x80000000 | 0x08000000;      // AUTOCONVERTPCM | SRC_DEFAULT_QUALITY: Windows adapts to the device
    if (FAILED(hr = cl->Initialize(AUDCLNT_SHAREMODE_SHARED, AUDCLNT_STREAMFLAGS_EVENTCALLBACK | CONVERT, 200000, 0, &w, nullptr))) return hr;
    UINT32 size = 0;
    if (FAILED(hr = cl->GetBufferSize(&size)) || FAILED(hr = cl->GetService(IID_Render, (void **)&rc.p))) return hr;
    HANDLE ev = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    if (!ev) return HRESULT_FROM_WIN32(GetLastError());
    hr = cl->SetEventHandle(ev);
    if (SUCCEEDED(hr)) hr = cl->Start();
    if (SUCCEEDED(hr)) note("sound output opened, buffer %u frames", size);
    ULONGLONG checked = GetTickCount64();
    LPWSTR id = nullptr;
    dev->GetId(&id);
    while (SUCCEEDED(hr)) {
        WaitForSingleObject(ev, 100);
        UINT32 pad = 0;
        BYTE *d = nullptr;
        if (FAILED(hr = cl->GetCurrentPadding(&pad))) break;
        UINT32 n = size - pad;
        if (n) {
            if (FAILED(hr = rc->GetBuffer(n, &d))) break;
            try {
                pl.render((float *)d, (int)n);
            } catch (const std::exception &e) {
                std::memset(d, 0, (size_t)n * 8);
                for (int i = 0; i < SLOTS; ++i) { pl.cars[i] = Car(); pl.cars[i].slot = i; }      // every engine starts afresh
                g_broken = ++g_failed >= 3;
                note("the synth failed (%s): %s", e.what(), g_broken ? "waits until it is switched on again" : "started again");
            }
            hr = rc->ReleaseBuffer(n, 0);
            g_open = SUCCEEDED(hr);
            if (g_broken) break;
        }
        if (GetTickCount64() - checked > 2000) {        // follow the default device
            checked = GetTickCount64();
            Com<IMMDevice> now;
            LPWSTR nid = nullptr;
            if (SUCCEEDED(en->GetDefaultAudioEndpoint(eRender, eConsole, &now.p)) && SUCCEEDED(now->GetId(&nid))) {
                bool same = id && nid && !wcscmp(id, nid);
                CoTaskMemFree(nid);
                if (!same) hr = AUDCLNT_E_DEVICE_INVALIDATED;
            }
        }
    }
    g_open = false;
    CoTaskMemFree(id);
    cl->Stop();
    CloseHandle(ev);
    return hr;
}

DWORD WINAPI audio_thread(void *)
{
    CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_TIME_CRITICAL);
    static Player pl;           // lives as long as the game
    HRESULT last = S_OK;
    for (;;) {
        if (g_broken) { Sleep(200); continue; }
        HRESULT hr = play(pl);
        if (hr != last) note("sound output closed (0x%08lx), trying again", (unsigned long)hr);
        last = hr;
        if (!g_broken) Sleep(1000);
    }
    return 0;
}

// Starts the sound. force: asked for by the player, so also with on=0 in the ini.
int begin(bool force)
{
    if (g_started.exchange(true)) return 1;
    busy(true);
    read_ini();
    if (g_off && !force) { note("switched off in modlab-engine.ini"); busy(false); g_started = false; g_user_off = true; return 0; }
    {
        auto base = (const unsigned char *)GetModuleHandleA(nullptr);
        auto nt = (const IMAGE_NT_HEADERS *)(base + ((const IMAGE_DOS_HEADER *)base)->e_lfanew);
        for (auto &b : BUILDS)
            if (nt->FileHeader.TimeDateStamp == b.stamp && nt->OptionalHeader.SizeOfImage == IMAGE_SIZE) g_pause = base + b.paused;
    }
    g_cars.parse(text_of(L"modlab-engine-cars.txt"));
    note("ModLab engine sound %d, %zu cars in the list, volume %.0f%%", VERSION, g_cars.all.size(), g_volume * 100);
    if (modlab_pops_end - modlab_pops == mle::PopBank::COUNT * mle::PopBank::LEN) mle::pop_bank.x = modlab_pops;
    g_mute.start();
    for (auto job : {pack_thread, audio_thread}) {
        HANDLE t = CreateThread(nullptr, 0, job, nullptr, 0, nullptr);
        if (!t) { note("no thread for the sound"); return -2; }
        CloseHandle(t);
    }
    return 1;
}
}  // namespace

extern "C" {
__declspec(dllexport) long long modlab_engine_hello(int version)
{
    if (version != VERSION) { note("script version %d does not fit DLL version %d", version, VERSION); return -1; }
    int cars = 0;
    WIN32_FIND_DATAW f;
    HANDLE h = FindFirstFileW(beside(L"modlab-engine\\*.mle").c_str(), &f);
    if (h != INVALID_HANDLE_VALUE) { do ++cars; while (FindNextFileW(h, &f)); FindClose(h); }
    static bool asked = false;
    if (asked) return cars;             // scripts were loaded again: everything goes on as it was
    asked = true;
    HMODULE self;                       // stays loaded: the threads and the fault handler are in this DLL
    GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN, (LPCWSTR)&audio_thread, &self);
    read_ini();                         // the key works too while the sound waits
    g_strikes = read_strikes();
    if (g_strikes >= STRIKES) {
        write_strikes(STRIKES - 1);     // the next start tries it again; one more crash and it waits again
        g_strikes = STRIKES - 1;
        g_waiting = true;
        note("the game crashed %d times in a row right after the engine sound started: it waits, the key switches it on", STRIKES);
        return cars;
    }
    if (g_strikes) note("the last %d start(s) ended in a crash or were cut off; trying again", g_strikes);
    return begin(false) < 0 ? -2 : cars;
}

__declspec(dllexport) int modlab_engine_flames() { return g_flames; }

// The state: 1 on, 0 switched off, 2 waits after a crash, 3 the synth failed. value 1 or 0 asks for on or off.
__declspec(dllexport) int modlab_engine_option(int key, int value)
{
    if (key != 0) return -1;
    if (value >= 0) g_want = value ? 1 : 0;
    int want = g_want;
    if (want >= 0) return want;
    return g_waiting ? 2 : g_user_off ? 0 : g_broken ? 3 : 1;
}

// Every frame, also when there is no player yet. Gives once what the script has to say: 1 on, 2 off, 3 waits after crashes,
// 4 the synth failed, 5 no sound output.
__declspec(dllexport) long long modlab_engine_tick()
{
    static ULONGLONG calm = 0, silent = 0;                  // when the busy file can go; since when there is no output
    static bool loaded = false, down = false, told_wait = false, told_broken = false, told_silent = false;
    ULONGLONG now = GetTickCount64();
    if (g_busy && !calm) calm = now + 10000;
    if (g_loaded && !loaded) { loaded = true; busy(true); calm = now + 10000; }
    if (calm && now > calm) { calm = 0; if (g_busy) { busy(false); g_strikes = 0; } }
    int want = g_want.exchange(-1);
    bool key = g_toggle && in_front() && (GetAsyncKeyState(g_toggle) & 0x8000);
    if (key && !down) want = g_waiting || g_broken || g_user_off;
    down = key;
    if (want == 1) {
        g_user_off = false; g_waiting = false; g_failed = 0; g_broken = false; g_on = true;
        told_broken = told_silent = false; silent = 0;
        note("switched on");
        if (begin(true) < 0) return 4;
        return 1;
    }
    if (want == 0) { g_user_off = true; g_waiting = false; g_on = false; note("switched off"); return 2; }
    if (g_waiting && !told_wait) { told_wait = true; return 3; }
    if (g_broken && !told_broken) { told_broken = true; return 4; }
    if (!g_started || g_open || g_user_off || g_broken) { silent = 0; if (g_open) told_silent = false; }
    else if (!silent) silent = now;
    else if (now - silent > 15000 && !told_silent) { told_silent = true; note("no sound output for 15 seconds"); return 5; }
    return 0;
}

__declspec(dllexport) long long modlab_engine_set(int key, int value)
{
    int slot = key / 32;
    key %= 32;
    if (key < 0 || key >= KEYS || slot < 0 || slot >= SLOTS) return -1;
    g_next[slot][key] = value;
    return 0;
}

__declspec(dllexport) long long modlab_engine_has(int model) { return muted(model); }

__declspec(dllexport) long long modlab_engine_dash(int *out, int n)
{
    if (!out || n != 3 || !g_playing || !g_dash[1]) return 0;
    for (int i = 0; i < 3; ++i) out[i] = g_dash[i];
    return 1;
}

__declspec(dllexport) long long modlab_engine_commit()
{
    {
        std::lock_guard<std::mutex> g(g_lock);
        std::memcpy(g_before, g_frame, sizeof g_frame);
        g_was = g_at; g_at = clock_s();
        for (int s = 0; s < SLOTS; ++s) for (int i = 0; i < KEYS; ++i) g_frame[s][i] = g_next[s][i];
    }
    g_hush = std::max(0, std::min(100, g_next[0][QUIET].load()));
    ULONGLONG now = GetTickCount64();
    g_seen = now;
    static ULONGLONG worked = now;      // last moment the output worked
    const bool user_off = g_user_off || g_waiting;
    if (g_open) worked = now;
    // A short gap (other headphones) is no reason to switch; a longer one gives the car its own sound back.
    g_mute.set(!user_off && !g_broken && (g_open || (g_mute.on && now - worked < 5000)));
    return g_playing;
}
}

// The normal end of the game comes here, a crash does not: then nothing went wrong, however short the session was.
BOOL WINAPI DllMain(HINSTANCE self, DWORD reason, LPVOID process_ends)
{
    if (reason == DLL_PROCESS_ATTACH) {
        std::wstring f = beside(L"modlab-gta-engine.busy");
        wcsncpy(g_busy_file, f.c_str(), MAX_PATH * 2 - 1);
        auto nt = (const IMAGE_NT_HEADERS *)((const unsigned char *)self + ((const IMAGE_DOS_HEADER *)self)->e_lfanew);
        g_from = (const unsigned char *)self; g_to = g_from + nt->OptionalHeader.SizeOfImage;
        g_handler = AddVectoredExceptionHandler(0, on_fault);
    } else if (reason == DLL_PROCESS_DETACH) {
        if (!process_ends) RemoveVectoredExceptionHandler(g_handler);
        else if (g_busy && !g_own_fault) DeleteFileW(g_busy_file);
    }
    return TRUE;
}
