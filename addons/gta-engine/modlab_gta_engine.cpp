// ModLab engine sound for GTA San Andreas DE: plays the engine of the player's car itself (engine_core.h).
//
// Loaded by the CLEO Redux script CLEO/modlab-gta-engine[mem][dll].js, which reports the car once per frame:
//   modlab_engine_hello(version)   starts the audio thread; returns the number of cars that have a sound pack
//   modlab_engine_set(key, value)  one value of the coming frame (enum Key; whole numbers only)
//   modlab_engine_commit()         the frame is complete; returns 1 while the synth plays this car
// Files next to the DLL: modlab-engine\<model>.mle (one pack per car, written by ModLab), modlab-engine.ini (volume and
// keys) and modlab-gta-engine.log. Sound goes to the default Windows device in shared mode, so it is mixed with the
// game. When no frame arrives for 0.2 s (pause menu, loading, script stopped) or the game is not in front, it fades out.
// Nothing in the game or its files is changed. Build: ./build.sh   Test (Linux): ./test.sh
#include <windows.h>
#include <audioclient.h>
#include <mmdeviceapi.h>
#include <ksmedia.h>
#include <atomic>
#include <cstdarg>
#include <cstdio>
#include <memory>
#include <mutex>
#include <string>
#include "engine_core.h"

namespace {
constexpr int VERSION = 1;
enum Key { IN_CAR, MODEL, SPEED, THROTTLE, BRAKE, HEALTH, DISTANCE, PAN, INTERIOR, AIR, KEYS };   // same as in the script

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

std::atomic<int> g_next[KEYS];
std::mutex g_lock;              // guards g_frame
int g_frame[KEYS] = {};
std::atomic<uint64_t> g_seen{0};
std::atomic<int> g_playing{0};
std::atomic<bool> g_started{false};
float g_volume = 1;
int g_gas[2] = {'W', VK_UP}, g_brake[2] = {'S', VK_DOWN};

void read_ini()
{
    std::wstring f = beside(L"modlab-engine.ini");
    auto num = [&](const wchar_t *k, int d) { return (int)GetPrivateProfileIntW(L"engine", k, d, f.c_str()); };
    g_volume = (float)std::max(0, std::min(200, num(L"volume", 100))) / 100.f;
    g_gas[0] = num(L"key_throttle", 'W') & 255; g_gas[1] = num(L"key_throttle2", VK_UP) & 255;
    g_brake[0] = num(L"key_brake", 'S') & 255; g_brake[1] = num(L"key_brake2", VK_DOWN) & 255;
}

bool in_front()
{
    DWORD pid = 0;
    GetWindowThreadProcessId(GetForegroundWindow(), &pid);
    return pid == GetCurrentProcessId();
}

bool held(const int (&k)[2])
{
    return (k[0] && (GetAsyncKeyState(k[0]) & 0x8000)) || (k[1] && (GetAsyncKeyState(k[1]) & 0x8000));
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

template <class T> struct Com {
    T *p = nullptr;
    ~Com() { if (p) p->Release(); }
    T *operator->() const { return p; }
};

struct Player {
    int model = 0;
    mle::Pack pack;
    std::unique_ptr<mle::Synth> synth;
    float fade = 0;

    // One buffer of stereo at 48 kHz.
    void render(float *out, int n)
    {
        std::memset(out, 0, sizeof(float) * 2 * n);
        int f[KEYS];
        { std::lock_guard<std::mutex> g(g_lock); std::memcpy(f, g_frame, sizeof f); }
        bool front = in_front(), live = GetTickCount64() - g_seen.load() < 200 && front;
        int want = f[IN_CAR] ? f[MODEL] : 0;
        if (want && want != model && live) {            // another car: the old engine stops at once, the new one starts
            synth.reset();
            model = want;
            if (GetFileAttributesW(pack_path(model).c_str()) != INVALID_FILE_ATTRIBUTES && load_pack(model, pack))
                synth.reset(new mle::Synth(pack));
        }
        g_playing = synth && f[IN_CAR];
        if (!synth || (fade <= 0 && !live)) return;
        mle::Input in;
        in.in_car = f[IN_CAR] && f[MODEL] == model;
        in.speed = f[SPEED] / 1000.f;
        in.throttle = std::max(f[THROTTLE] / 255.f, front && held(g_gas) ? 1.f : 0.f);
        in.brake = std::max(f[BRAKE] / 255.f, front && held(g_brake) ? 1.f : 0.f);
        in.health = (float)f[HEALTH];
        in.distance = f[DISTANCE] / 100.f;
        in.pan = std::max(-1.f, std::min(1.f, f[PAN] / 1000.f));
        in.interior = f[INTERIOR] != 0;
        in.air = f[AIR] != 0;
        in.volume = g_volume;
        synth->render(in, out, n);
        float step = 1.f / (mle::RATE * .06f);
        for (int i = 0; i < n; ++i) {
            fade = live ? std::min(1.f, fade + step) : std::max(0.f, fade - step);
            out[i * 2] *= fade; out[i * 2 + 1] *= fade;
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
            pl.render((float *)d, (int)n);
            hr = rc->ReleaseBuffer(n, 0);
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
        HRESULT hr = play(pl);
        if (hr != last) note("sound output closed (0x%08lx), trying again", (unsigned long)hr);
        last = hr;
        Sleep(1000);
    }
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
        read_ini();
        note("ModLab engine sound %d, %d car(s), volume %.0f%%", VERSION, cars, g_volume * 100);
        HMODULE self;           // the audio thread runs in this DLL: keep it loaded, also when scripts are reloaded
        GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN, (LPCWSTR)&audio_thread, &self);
        HANDLE t = CreateThread(nullptr, 0, audio_thread, nullptr, 0, nullptr);
        if (!t) { g_started = false; return -2; }
        CloseHandle(t);
    }
    return cars;
}

__declspec(dllexport) long long modlab_engine_set(int key, int value)
{
    if (key < 0 || key >= KEYS) return -1;
    g_next[key] = value;
    return 0;
}

__declspec(dllexport) long long modlab_engine_commit()
{
    {
        std::lock_guard<std::mutex> g(g_lock);
        for (int i = 0; i < KEYS; ++i) g_frame[i] = g_next[i];
    }
    g_seen = GetTickCount64();
    return g_playing;
}
}
