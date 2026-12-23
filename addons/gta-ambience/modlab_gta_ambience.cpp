// ModLab rain, thunder and surroundings for the GTA Trilogy DE: rain and thunder in all three games, and in San Andreas city, sea, desert, countryside, wind and distant sounds that follow the place
// and the hour (ambience_core.h).
//
// Loaded by the CLEO Redux script CLEO/modlab-gta-ambience[mem][dll].js, which reports where the camera is once per frame:
//   modlab_ambience_hello(version)   starts the audio thread; returns 1, 0 when skipped, or < 0
//   modlab_ambience_set(key, value)  one value of the coming frame (enum Key; whole numbers only)
//   modlab_ambience_commit()         the frame is complete; returns 1 while the sound plays
// Files next to the DLL: modlab-ambience\\scene.txt and its Ogg files, modlab-ambience.ini (volume and key) and
// modlab-gta-ambience.log. Sound goes to the default Windows device in shared mode, so it is mixed with the game. When no frame
// arrives for 0.2 s (pause menu, loading, script stopped) or the game is not in front, it fades out. F6 switches the surroundings
// off and on, Shift+F6 the rain and the thunder; modlab-ambience.ini holds how both start (surroundings, rain_thunder: 0 or 1).
// If the game ends within seconds after this DLL starts working (modlab-gta-ambience.busy is left behind), the next start skips
// it once, so the game can always start. The rain and the lightning are read from the game's memory (sky.h, sky_classic.h). While
// ModLab plays rain and thunder, the game's own are silenced in memory; they come back when ModLab stops or is switched off.
// No file of the game is changed.
// Build: ./build.sh   Test: python tests/test_gta_ambience.py
#include <windows.h>
#include <audioclient.h>
#include <mmdeviceapi.h>
#include <atomic>
#include <cstdarg>
#include <cstdio>
#include <mutex>
#include "ogg.h"
#include "sky.h"
#include "sky_classic.h"

namespace {
constexpr int VERSION = 2;
enum Key { X, Y, Z, HOUR, CITY, WATER, WATER_DISTANCE, WATER_PAN, SPEED, INDOORS, IN_CAR, KEYS };   // same as in the script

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
    FILE *f = _wfopen(beside(L"modlab-gta-ambience.log").c_str(), first ? L"w" : L"a");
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

int g_next[KEYS] = {};
std::mutex g_lock;                  // guards g_frame, g_strike and g_rain
int g_frame[KEYS] = {};
float g_strike = -1, g_rain = 0;
std::atomic<uint64_t> g_seen{0};
std::atomic<bool> g_started{false}, g_open{false}, g_broken{false}, g_ready{false}, g_place{true}, g_sky_on{true};
std::atomic<float> g_level[amb::SIGNALS], g_loud{0};      // for the log: signals now, loudest sample since the last line
std::unique_ptr<amb::Mixer> g_mixer;        // made by the audio thread, before g_ready
sky::Sky g_sky;                     // San Andreas; used from the script's thread only
float g_raining = 0;                // the same: rain of the game in this frame
std::mutex g_quiet_lock;            // guards g_quiet: used from both threads
sky::Quiet g_quiet;                 // San Andreas
sky::Classic g_classic;             // GTA III and Vice City: rain, thunder and silence
std::atomic<bool> g_inside{false};  // indoors, according to g_classic
bool g_has_rain = false, g_has_thunder = false;     // the scene has sounds for them; set before g_ready
float g_volume = 1, g_car = 1;
int g_toggle = VK_F6;

void read_ini()
{
    std::wstring f = beside(L"modlab-ambience.ini");
    auto num = [&](const wchar_t *k, int d) { return (int)GetPrivateProfileIntW(L"ambience", k, d, f.c_str()); };
    g_volume = (float)std::max(0, std::min(200, num(L"volume", 100))) / 100.f;
    g_car = (float)std::max(0, std::min(200, num(L"in_car", 100))) / 100.f;
    g_toggle = num(L"key_toggle", VK_F6) & 255;
    g_place = num(L"surroundings", 1) != 0;
    g_sky_on = num(L"rain_thunder", 1) != 0;
}

bool in_front()
{
    DWORD pid = 0;
    GetWindowThreadProcessId(GetForegroundWindow(), &pid);
    return pid == GetCurrentProcessId();
}

void busy(bool on)
{
    std::wstring f = beside(L"modlab-gta-ambience.busy");
    if (!on) { DeleteFileW(f.c_str()); return; }
    HANDLE h = CreateFileW(f.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS, 0, nullptr);
    if (h != INVALID_HANDLE_VALUE) CloseHandle(h);
}

template <class T> struct Com {
    T *p = nullptr;
    ~Com() { if (p) p->Release(); }
    T *operator->() const { return p; }
};

bool read_file(const std::wstring &path, size_t most, std::vector<uint8_t> &b)
{
    HANDLE h = CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING, 0, nullptr);
    if (h == INVALID_HANDLE_VALUE) return false;
    LARGE_INTEGER n;
    bool ok = GetFileSizeEx(h, &n) && n.QuadPart > 0 && (uint64_t)n.QuadPart <= most;
    if (ok) {
        b.resize((size_t)n.QuadPart);
        DWORD got = 0;
        ok = ReadFile(h, b.data(), (DWORD)b.size(), &got, nullptr) && got == b.size();
    }
    CloseHandle(h);
    return ok;
}

// Reads the scene and all its sounds; a sound that cannot be read is left out.
bool load()
{
    std::wstring dir = beside(L"modlab-ambience\\");
    std::vector<uint8_t> b;
    std::vector<amb::Layer> layers;
    std::string err;
    if (!read_file(dir + L"scene.txt", 1 << 16, b)) { note("modlab-ambience\\scene.txt is missing"); return false; }
    if (!amb::parse_scene(std::string(b.begin(), b.end()), layers, err)) { note("%s", err.c_str()); return false; }
    int sounds = 0;
    size_t bytes = 0;
    for (auto &l : layers)
        for (auto &name : l.files) {
            err = "cannot read the file";
            amb::SoundPtr s;
            if (bytes < (400u << 20) && read_file(dir + std::wstring(name.begin(), name.end()), 16 << 20, b)) s = amb::read_ogg(b, err);
            if (!s) { note("%s: %s", name.c_str(), err.c_str()); continue; }
            bytes += s->pcm.size() * 2;
            l.sounds.push_back(s);
            ++sounds;
        }
    note("%d sounds loaded, %zu MB in memory", sounds, bytes >> 20);
    if (!sounds) return false;
    for (auto &l : layers) {
        if (l.sounds.empty()) continue;
        if (l.kind == amb::Layer::HIT) g_has_thunder = true;
        if (l.kind == amb::Layer::LOOP && l.signal == amb::RAIN) g_has_rain = true;
    }
    g_mixer.reset(new amb::Mixer(std::move(layers), (uint32_t)GetTickCount64() | 1));
    g_mixer->volume = g_volume; g_mixer->car = g_car;
    return true;
}

// Replaces at most 8 bytes of code in one step, so the game never runs half of it.
bool poke(uint8_t *at, const uint8_t *bytes, size_t n)
{
    DWORD old;
    if (n > 8 || ((uintptr_t)at & 63) + 8 > 64 || !VirtualProtect(at, 8, PAGE_EXECUTE_READWRITE, &old)) return false;
    uint64_t v;
    std::memcpy(&v, at, 8);
    std::memcpy(&v, bytes, n);
    __atomic_store_n((uint64_t *)at, v, __ATOMIC_SEQ_CST);
    VirtualProtect(at, 8, old, &old);
    FlushInstructionCache(GetCurrentProcess(), at, n);
    return true;
}

// The game's own rain and thunder: silent or back to normal. In GTA III and Vice City the thunder is taken over in commit().
void game_sound(bool rain, bool thunder)
{
    std::lock_guard<std::mutex> g(g_quiet_lock);
    if (g_classic.found()) {
        if (g_classic.silence(rain, poke)) note("the game's own rain is %s", rain ? "silent" : "on");
        return;
    }
    if (g_quiet.set(rain, thunder)) note("the game's own rain is %s, its thunder is %s", rain ? "silent" : "on", thunder ? "silent" : "on");
}

void render(float *out, int n)
{
    int f[KEYS];
    float strike, rain;
    { std::lock_guard<std::mutex> g(g_lock); std::memcpy(f, g_frame, sizeof f); strike = g_strike; g_strike = -1; rain = g_rain; }
    amb::Input in;
    in.x = f[X] / 100.f; in.y = f[Y] / 100.f; in.z = f[Z] / 100.f; in.hour = f[HOUR] / 100.f;
    in.city = f[CITY] / 1000.f; in.water = f[WATER] / 1000.f; in.water_distance = f[WATER_DISTANCE] / 10.f;
    in.water_pan = f[WATER_PAN] / 1000.f; in.rain = rain; in.speed = f[SPEED] / 100.f;
    in.indoors = f[INDOORS] != 0 || g_inside; in.in_car = f[IN_CAR] != 0;
    bool live = GetTickCount64() - g_seen.load() < 200 && in_front();
    g_mixer->place = g_place; g_mixer->sky = g_sky_on;
    if (strike >= 0 && live) g_mixer->strike(strike);
    g_mixer->render(in, live, out, n);
    for (int i = 0; i < amb::SIGNALS; ++i) g_level[i] = g_mixer->signal(i);
    float loud = g_loud;
    for (int i = 0; i < 2 * n; ++i) loud = std::max(loud, std::fabs(out[i]));
    g_loud = loud;
}

// Plays until the device goes away (headphones unplugged, other default device); the caller then opens it again.
HRESULT play()
{
    Com<IMMDeviceEnumerator> en; Com<IMMDevice> dev; Com<IAudioClient> cl; Com<IAudioRenderClient> rc;
    HRESULT hr;
    if (FAILED(hr = CoCreateInstance(CLSID_Enumerator, nullptr, CLSCTX_ALL, IID_Enumerator, (void **)&en.p))) return hr;
    if (FAILED(hr = en->GetDefaultAudioEndpoint(eRender, eConsole, &dev.p))) return hr;
    if (FAILED(hr = dev->Activate(IID_Client, CLSCTX_ALL, nullptr, (void **)&cl.p))) return hr;
    WAVEFORMATEX w = {};
    w.wFormatTag = WAVE_FORMAT_IEEE_FLOAT; w.nChannels = 2; w.nSamplesPerSec = amb::RATE; w.wBitsPerSample = 32;
    w.nBlockAlign = 8; w.nAvgBytesPerSec = amb::RATE * 8;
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
                render((float *)d, (int)n);
            } catch (const std::exception &e) {
                std::memset(d, 0, (size_t)n * 8);
                note("the sound failed (%s): switched off", e.what());
                g_broken = true;
            }
            hr = rc->ReleaseBuffer(n, 0);
            g_open = SUCCEEDED(hr);
            if (g_broken) break;
        }
        if (GetTickCount64() - g_seen.load() > 3000) game_sound(false, false);       // the script stopped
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
    game_sound(false, false);
    CoTaskMemFree(id);
    cl->Stop();
    CloseHandle(ev);
    return hr;
}

// One line every ten seconds, so the log shows what was heard where.
void report()
{
    static ULONGLONG next = 0;
    static int lines = 0;
    ULONGLONG now = GetTickCount64();
    if (!g_open || now < next || lines >= 2000) return;
    next = now + 10000; ++lines;
    std::string s;
    char b[64];
    for (int i = 0; i < amb::SIGNALS; ++i)
        if (g_level[i] >= .05f) { snprintf(b, sizeof b, " %s %.2f", amb::NAMES[i], g_level[i].load()); s += b; }
    note("at %d %d %d, %d:%02d, city %d%%, water %d%% at %d m%s%s:%s, rain of the game %.2f, peak %.3f", g_next[X] / 100, g_next[Y] / 100, g_next[Z] / 100, g_next[HOUR] / 100,
         g_next[HOUR] % 100 * 60 / 100, g_next[CITY] / 10, g_next[WATER] / 10, g_next[WATER_DISTANCE] / 10, g_next[INDOORS] ? ", indoors" : "",
         g_next[IN_CAR] ? ", in a car" : "", s.c_str(), g_raining, g_loud.exchange(0));
}

DWORD WINAPI audio_thread(void *)
{
    CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    try { g_ready = load(); } catch (const std::exception &e) { note("loading failed: %s", e.what()); }
    if (!g_ready) return 0;
    SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_TIME_CRITICAL);
    HRESULT last = S_OK;
    while (!g_broken) {
        HRESULT hr = play();
        if (hr != last) note("sound output closed (0x%08lx), trying again", (unsigned long)hr);
        last = hr;
        if (!g_broken) Sleep(1000);
    }
    return 0;
}
}  // namespace

extern "C" {
__declspec(dllexport) long long modlab_ambience_hello(int version)
{
    if (version != VERSION) { note("script version %d does not fit DLL version %d", version, VERSION); return -1; }
    if (g_started.exchange(true)) return 1;
    if (GetFileAttributesW(beside(L"modlab-gta-ambience.busy").c_str()) != INVALID_FILE_ATTRIBUTES) {
        busy(false);
        note("the game ended right after the surroundings started last time: skipped this once");
        return 0;
    }
    busy(true);
    read_ini();
    note("ModLab surroundings %d, volume %.0f%%", VERSION, g_volume * 100);
    const uint8_t *game = (const uint8_t *)GetModuleHandleW(nullptr);
    bool sa = g_sky.find(game), classic = !sa && g_classic.find(game);
    note("rain and lightning of the game: %s", sa || classic ? "found" : "not found, there is no rain or thunder from ModLab");
    if (classic) note("volume of the rain in the game: %s", g_classic.can_silence_rain() ? "found" : "not found, the game's own rain keeps playing");
    else note("volume table of the game: %s", g_quiet.find(game) ? "found" : "not found, the game's own rain and thunder keep playing");
    HMODULE self;           // the audio thread runs in this DLL: keep it loaded, also when scripts are reloaded
    GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN, (LPCWSTR)&audio_thread, &self);
    HANDLE t = CreateThread(nullptr, 0, audio_thread, nullptr, 0, nullptr);
    if (!t) return -2;
    CloseHandle(t);
    return 1;
}

__declspec(dllexport) long long modlab_ambience_set(int key, int value)
{
    if (key < 0 || key >= KEYS) return -1;
    g_next[key] = value;
    return 0;
}

__declspec(dllexport) long long modlab_ambience_commit()
{
    bool on = g_open && g_sky_on && g_volume > 0, classic = g_classic.found();
    float rain = classic ? g_classic.rain() : g_sky.rain(), strike = classic ? g_classic.thunder(on && g_has_thunder) : g_sky.thunder();
    g_raining = rain;
    g_inside = g_classic.indoors();
    if (strike >= 0) note("thunder, strength %.2f", strike);
    { std::lock_guard<std::mutex> g(g_lock); std::memcpy(g_frame, g_next, sizeof g_frame); g_rain = rain; if (strike >= 0) g_strike = strike; }
    ULONGLONG now = GetTickCount64();
    g_seen = now;
    static ULONGLONG calm = 0;          // when the busy file can go: ten seconds after the sounds are in memory
    static bool counted = false, down = false;
    if (g_ready && !counted) { counted = true; calm = now + 10000; }
    if (calm && now > calm) { calm = 0; busy(false); }
    bool key = g_toggle && in_front() && (GetAsyncKeyState(g_toggle) & 0x8000);
    if (key && !down) {
        bool shift = GetAsyncKeyState(VK_SHIFT) & 0x8000, on = !(shift ? g_sky_on : g_place);
        (shift ? g_sky_on : g_place) = on;
        note("%s switched %s with the key", shift ? "rain and thunder" : "surroundings", on ? "on" : "off");
    }
    down = key;
    // The game goes silent only for what is proven to work: rain that was read, and thunder once a flash was seen coming.
    static bool rained = false, flashed = false, told = false;
    rained = rained || rain > 0;
    flashed = flashed || g_sky.flash();
    on = g_open && g_sky_on && g_volume > 0;            // the key may just have changed it
    game_sound(on && g_has_rain && rained, on && g_has_thunder && flashed);
    if (!told && rained && !classic) { told = true; note("rain %.2f, volume table %s", rain, g_quiet.ready() ? "as expected" : "different: left alone"); }
    report();
    return g_open && (g_place || g_sky_on);
}
}
