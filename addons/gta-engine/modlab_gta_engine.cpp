// ModLab engine sound for the GTA Trilogy DE: plays the engine of the player's car and of cars nearby
// itself (engine_core.h), and the tyres of every car the player drives (tyres.h).
//
// Loaded by the CLEO Redux script CLEO/modlab-gta-engine[mem][dll].js, which reports the cars once per frame:
//   modlab_engine_hello(version)   starts the audio thread; returns the number of cars that have a sound pack
//   modlab_engine_set(key, value)  one value of the coming frame (enum Key; whole numbers only). Slot 0 is the player's car;
//                                  slots 1 to 6 hold other cars and use key + 32 * slot
//   modlab_engine_commit()         the frame is complete; returns 1 while the synth plays the player's car
//   modlab_engine_has(model)       1 when the synth replaces the sound of this car, so the script can look for it nearby
// Files next to the DLL: modlab-engine\<model>.mle (one pack per car, written by ModLab), modlab-engine.ini (volume and
// keys) and modlab-gta-engine.log. Sound goes to the default Windows device in shared mode, so it is mixed with the
// game. When no frame arrives for 0.2 s (pause menu, loading, script stopped) or the game is not in front, it fades out.
//
// The game's own engine sound: modlab-engine-mute.txt lists per car a silent engine bank ("model bank_p bank_d now_p now_d",
// the format of modlab-gta-audio.txt). Only while the sound output works does this DLL point the car at that bank, in the
// table in memory that also modlab_gta_audio.dll uses. When the output stays closed, the synth fails, or the player presses
// the key (F10), the table gets its old banks back: cars that appear from then on have the sound of the game again. A car
// only gets the synth once its own sound is off, so the two never play together. If the game ends within seconds after this
// DLL starts working (modlab-gta-engine.busy is left behind), the next start skips it once, so the game can always start.
// GTA III and Vice City have another table (old_table.h), which the game reads all the time: there a car model gets the silent
// engine only while the synth plays a car of that model.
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

namespace {
constexpr int VERSION = 3, SLOTS = 7;
enum Key { IN_CAR, MODEL, SPEED, THROTTLE, BRAKE, HEALTH, DISTANCE, PAN, INTERIOR, AIR, ID, SLIDE, KEYS };   // same as in the script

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
int g_frame[SLOTS][KEYS] = {};
std::atomic<uint64_t> g_seen{0};
std::atomic<int> g_playing{0};
std::atomic<bool> g_started{false};
std::atomic<bool> g_open{false};     // the sound output works
std::atomic<bool> g_broken{false};   // the synth failed: off until the next start
std::atomic<bool> g_loaded{false};   // a pack was opened: the moment at which something new can go wrong
constexpr int MODELS = 1024;
std::atomic<int> g_muted[MODELS];    // cars whose own engine sound is off
std::atomic<int> g_listed[MODELS];   // cars that the synth can take over; in San Andreas the same as g_muted
std::atomic<bool> g_on{true};        // not switched off with the key
float g_volume = 1, g_traffic = .7f, g_tyres = 1;
int g_gas[2] = {'W', VK_UP}, g_brake[2] = {'S', VK_DOWN}, g_toggle = VK_F10;

void read_ini()
{
    std::wstring f = beside(L"modlab-engine.ini");
    auto num = [&](const wchar_t *k, int d) { return (int)GetPrivateProfileIntW(L"engine", k, d, f.c_str()); };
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

std::wstring pack_path(int model) { return beside(L"modlab-engine\\") + std::to_wstring(model) + L".mle"; }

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
    note("car %d: %zu recordings loaded", model, p.layers.size());
    return true;
}

std::string read_list()
{
    std::string text;
    if (FILE *f = _wfopen(beside(L"modlab-engine-mute.txt").c_str(), L"rb")) {
        char b[4096];
        size_t n;
        while ((n = fread(b, 1, sizeof b, f)) > 0) text.append(b, n);
        fclose(f);
    }
    return text;
}

// Switches the game's own engine sound of the listed cars off and on. Used from the script's thread only.
struct Mute {
    std::vector<audio_table::Slot> cars;
    std::vector<audio_table::Found> table;
    bool on = false, said = false;
    ULONGLONG tried = 0;

    void start(const std::string &text)
    {
        cars = audio_table::parse(text);
        if (!cars.empty()) table = audio_image::search(audio_table::find);
        if (table.size() != 1) { note("sound table of the game: found %zu times, nothing is changed", table.size()); cars.clear(); }
    }

    void set(bool want)
    {
        if (cars.empty() || want == on || GetTickCount64() - tried < 1000) return;
        tried = GetTickCount64();
        bool all = true;
        for (auto s : cars) {
            if (!want) { std::swap(s.bank_p, s.orig_p); std::swap(s.bank_d, s.orig_d); }
            bool ok = true;
            auto r = audio_table::apply(table[0], s, [&](unsigned char *p, int16_t v) { ok &= audio_image::write16(p, v); });
            ok = ok && r != audio_table::Result::Mismatch;
            all = all && ok;
            g_listed[s.model] = g_muted[s.model] = want && ok;
            if (ok) note("car %d: sound of the game %s", s.model, want ? "off" : "back on for cars that appear from now on");
        }
        // The other script sets the banks of its cars at the start too: wait for it.
        if (!all && !said) { said = true; note("not every car has the expected banks yet, trying again"); }
        if (all || !want) on = want;
    }
} g_mute;

// The same for GTA III and Vice City, per model and only while the script reports a car of that model.
struct OldMute {
    struct Car { old_table::Slot slot; bool silent = false; ULONGLONG seen = 0; };
    std::vector<Car> cars;
    old_table::Found table;
    bool on = false;

    bool start(const std::string &text)
    {
        auto found = audio_image::search(old_table::find);
        if (found.size() != 1) return false;
        table = found[0];
        for (auto &s : old_table::parse(text, *table.game)) cars.push_back({s});
        note("%s: %zu car(s) in the list", table.game->name, cars.size());
        return true;
    }

    void set(bool want, const int (&f)[SLOTS][KEYS])
    {
        ULONGLONG now = GetTickCount64();
        for (size_t i = 0; i < cars.size(); ++i) {
            Car &c = cars[i];
            int m = c.slot.model;
            for (auto &car : f) if (car[IN_CAR] && car[MODEL] == m) c.seen = now;
            bool silent = want && c.seen && now - c.seen < 700, ok = true;      // a little longer: a stop between two frames is no reason
            if (silent != c.silent) {
                ok = old_table::apply(table, c.slot, silent, [&](unsigned char *p, int16_t v) { ok &= audio_image::write16(p, v); }) && ok;
                if (ok) c.silent = silent;
                else {
                    note("car %d: the game has other sounds for it than expected, it keeps those", m);
                    g_listed[m] = g_muted[m] = 0;
                    cars.erase(cars.begin() + i--);
                    continue;
                }
            }
            g_listed[m] = want;
            g_muted[m] = c.silent;
        }
        if (want != on) { on = want; note("the synth is %s", want ? "ready" : "off: the game plays its own engines"); }
    }
} g_old;
bool g_is_old = false;

bool has(const std::atomic<int> (&list)[MODELS], int model) { return model >= 0 && model < MODELS && list[model]; }
bool muted(int model) { return has(g_muted, model); }

void busy(bool on)
{
    std::wstring f = beside(L"modlab-gta-engine.busy");
    if (!on) { DeleteFileW(f.c_str()); return; }
    HANDLE h = CreateFileW(f.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS, 0, nullptr);
    if (h != INVALID_HANDLE_VALUE) CloseHandle(h);
}

template <class T> struct Com {
    T *p = nullptr;
    ~Com() { if (p) p->Release(); }
    T *operator->() const { return p; }
};

// Packs in memory. A thread of its own reads them, so that a car that appears never makes the sound stutter.
struct Packs {
    struct Item { std::shared_ptr<const mle::Pack> pack; ULONGLONG used = 0; bool read = false; };
    std::mutex lock;
    std::map<int, Item> items;

    std::shared_ptr<const mle::Pack> get(int model)         // null while it is being read, or when it cannot be used
    {
        std::lock_guard<std::mutex> g(lock);
        Item &i = items[model];
        i.used = GetTickCount64();
        return i.pack;
    }
    void work()
    {
        for (;; Sleep(20)) {
            int model = 0;
            std::shared_ptr<const mle::Pack> old;           // freed after the lock
            {
                std::lock_guard<std::mutex> g(lock);
                for (auto &i : items) if (!i.second.read) { model = i.first; i.second.read = true; break; }
                if (!model && items.size() > 8)             // keep eight, and all that were heard in the last minute
                    for (auto i = items.begin(); i != items.end(); ++i)
                        if (GetTickCount64() - i->second.used > 60000) { old = i->second.pack; items.erase(i); break; }
            }
            if (!model) continue;
            g_loaded = true;
            auto p = std::make_shared<mle::Pack>();
            bool ok = false;
            try { ok = load_pack(model, *p); } catch (const std::exception &e) { note("car %d: %s", model, e.what()); }
            std::lock_guard<std::mutex> g(lock);
            if (ok) items[model].pack = std::move(p);
        }
    }
} g_packs;

DWORD WINAPI pack_thread(void *) { g_packs.work(); return 0; }

// One car: slot 0 is the player's.
struct Car {
    int slot = 0, model = 0, id = 0;
    std::shared_ptr<const mle::Pack> pack;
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
            if (pack) synth.reset(new mle::Synth(*pack));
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
            if (front) { triggers(rt, lt); gas = held(g_gas, PLACE_W); stop = held(g_brake, PLACE_S); keys = gas || stop ? 1.f : 0.f; }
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
        synth->render(in, part, n);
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
    float limit = 1;
    Player() { for (int i = 0; i < SLOTS; ++i) cars[i].slot = i; }

    void render(float *out, int n)
    {
        std::memset(out, 0, sizeof(float) * 2 * n);
        part.resize((size_t)n * 2);
        int f[SLOTS][KEYS];
        { std::lock_guard<std::mutex> g(g_lock); std::memcpy(f, g_frame, sizeof f); }
        bool front = in_front(), live = GetTickCount64() - g_seen.load() < 200 && front;
        for (auto &c : cars) c.render(f[c.slot], front, live, out, part.data(), n);
        rubber.render(f[0], live, out, part.data(), n);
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
                note("the synth failed (%s): switched off", e.what());
                g_broken = true;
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
    while (!g_broken) {
        HRESULT hr = play(pl);
        if (hr != last) note("sound output closed (0x%08lx), trying again", (unsigned long)hr);
        last = hr;
        if (!g_broken) Sleep(1000);
    }
    return 0;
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
    if (!g_started.exchange(true)) {
        if (GetFileAttributesW(beside(L"modlab-gta-engine.busy").c_str()) != INVALID_FILE_ATTRIBUTES) {
            busy(false);
            note("the game ended right after the engine sound started last time: skipped this once, the game has its own sound");
            return 0;
        }
        busy(true);
        read_ini();
        note("ModLab engine sound %d, %d car(s), volume %.0f%%", VERSION, cars, g_volume * 100);
        std::string list = read_list();
        g_is_old = g_old.start(list);
        if (!g_is_old) g_mute.start(list);
        HMODULE self;           // the audio thread runs in this DLL: keep it loaded, also when scripts are reloaded
        GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN, (LPCWSTR)&audio_thread, &self);
        for (auto job : {pack_thread, audio_thread}) {
            HANDLE t = CreateThread(nullptr, 0, job, nullptr, 0, nullptr);
            if (!t) { g_started = false; return -2; }
            CloseHandle(t);
        }
    }
    return cars;
}

__declspec(dllexport) long long modlab_engine_set(int key, int value)
{
    int slot = key / 32;
    key %= 32;
    if (key < 0 || key >= KEYS || slot < 0 || slot >= SLOTS) return -1;
    g_next[slot][key] = value;
    return 0;
}

__declspec(dllexport) long long modlab_engine_has(int model) { return has(g_listed, model); }

__declspec(dllexport) long long modlab_engine_commit()
{
    {
        std::lock_guard<std::mutex> g(g_lock);
        for (int s = 0; s < SLOTS; ++s) for (int i = 0; i < KEYS; ++i) g_frame[s][i] = g_next[s][i];
    }
    ULONGLONG now = GetTickCount64();
    g_seen = now;
    static ULONGLONG calm = now + 10000, worked = now;      // when the busy file can go; last moment the output worked
    static bool loaded = false, user_off = false, down = false;
    if (g_loaded && !loaded) { loaded = true; busy(true); calm = now + 10000; }
    if (calm && now > calm) { calm = 0; busy(false); }
    bool key = g_toggle && in_front() && (GetAsyncKeyState(g_toggle) & 0x8000);
    if (key && !down) { user_off = !user_off; note("switched %s with the key", user_off ? "off" : "on"); }
    down = key;
    g_on = !user_off;
    if (g_open) worked = now;
    // A short gap (other headphones) is no reason to switch; a longer one gives the car its own sound back.
    bool want = !user_off && !g_broken && (g_open || ((g_is_old ? g_old.on : g_mute.on) && now - worked < 5000));
    if (!g_is_old) g_mute.set(want);
    else {
        int f[SLOTS][KEYS];
        for (int s = 0; s < SLOTS; ++s) for (int i = 0; i < KEYS; ++i) f[s][i] = g_next[s][i];
        g_old.set(want, f);
    }
    return g_playing;
}
}
