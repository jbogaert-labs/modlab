// ModLab: geluid van de game opnemen samen met telemetrie (gedeeld door het FH6- en het GTA-menu).
//
// Neemt het geluid van de game op (WAV) met ernaast een CSV met telemetrie per ~33 ms, op dezelfde klok. ModLab
// vergelijkt daarmee hoe een audiomod in de game echt klinkt per toerental/snelheid (luidheid, klankkleur, gaten,
// clipping) met de bronopname (plugins/fh6audio/ingame_rec.py). Bestanden: modlab-audio\rec_<datum_tijd>.wav en .csv
// naast de add-on.
// Bron: eerst alleen het eigen proces (WASAPI process loopback, Windows 10 2004+), anders alles wat de pc afspeelt.
// Geeft het proces geen geluid (stilte), dan levert WASAPI niets: de opname vult dat aan met stilte, zodat WAV en
// CSV synchroon blijven.
//
// Gebruik: binnen de namespace van de add-on, na tr() en side_path(). De add-on zet g_rec_csv_header (kolommen, zonder
// 't') en g_rec_row (één CSV-regel zonder 't' en zonder einde-regel, voor tijd t in seconden sinds de start) en roept
// rec_ui() aan in zijn menu. Op Windows: linken met ole32 (mmdevapi wordt pas bij het opnemen geladen).

// Bovenaan de add-on (buiten elke namespace) nodig: <cstdint>, <cstdio>, <ctime>, <string>, <vector> en op Windows
// <mmdeviceapi.h> en <audioclient.h>.

const DWORD REC_MAX_S = 600;
const char *g_rec_csv_header = "";
std::string (*g_rec_row)(double t) = nullptr;

// RIFF/WAVE-header voor 'fmt' (WAVEFORMATEX-bytes zoals Windows ze geeft) en 'data' van n bytes.
std::string wav_header(const void *fmt, size_t fmt_len, uint32_t data_len)
{
    std::string h;
    auto u32 = [&](uint32_t v) { h.append((const char *)&v, 4); };
    h += "RIFF";
    u32((uint32_t)(4 + 8 + fmt_len + 8 + data_len));
    h += "WAVEfmt ";
    u32((uint32_t)fmt_len);
    h.append((const char *)fmt, fmt_len);
    h += "data";
    u32(data_len);
    return h;
}

// Hoeveel frames stilte nodig zijn om de opname bij te houden met de klok (alleen bij een achterstand > 50 ms).
uint64_t rec_gap_frames(double elapsed_s, uint64_t written, uint32_t rate)
{
    double want = elapsed_s * rate;
    return want - (double)written > rate * 0.05 ? (uint64_t)(want - (double)written) : 0;
}

volatile LONG g_rec_on = 0;
SRWLOCK g_rec_lock = SRWLOCK_INIT;
struct RecGuard
{
    RecGuard() { AcquireSRWLockExclusive(&g_rec_lock); }
    ~RecGuard() { ReleaseSRWLockExclusive(&g_rec_lock); }
};
std::string g_rec_msg, g_rec_file;
double g_rec_secs = 0;

void rec_status(const std::string &m)
{
    RecGuard g;
    g_rec_msg = m;
}

#ifdef _WIN32
// audioclientactivationparams.h zit niet in elke MinGW: zelf gedefinieerd (zelfde indeling als de Windows SDK).
struct ML_LOOPBACK_PARAMS
{
    DWORD TargetProcessId;
    DWORD ProcessLoopbackMode; // 0 = INCLUDE_TARGET_PROCESS_TREE
};
struct ML_ACTIVATION_PARAMS
{
    DWORD ActivationType; // 1 = PROCESS_LOOPBACK
    ML_LOOPBACK_PARAMS ProcessLoopbackParams;
};
const IID ML_IID_IAgileObject = {0x94ea2b94, 0xe9cc, 0x49e0, {0xc0, 0xff, 0xee, 0x64, 0xca, 0x8f, 0x5b, 0x90}};

struct ActivateHandler : public IActivateAudioInterfaceCompletionHandler
{
    LONG refs = 1;
    HANDLE done = CreateEventW(nullptr, TRUE, FALSE, nullptr);
    HRESULT hr = E_FAIL;
    IAudioClient *client = nullptr;
    virtual ~ActivateHandler() { CloseHandle(done); }
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID riid, void **out) override
    {
        if (riid == __uuidof(IUnknown) || riid == __uuidof(IActivateAudioInterfaceCompletionHandler) ||
            riid == ML_IID_IAgileObject)
        {
            *out = this;
            AddRef();
            return S_OK;
        }
        *out = nullptr;
        return E_NOINTERFACE;
    }
    ULONG STDMETHODCALLTYPE AddRef() override { return InterlockedIncrement(&refs); }
    ULONG STDMETHODCALLTYPE Release() override
    {
        LONG r = InterlockedDecrement(&refs);
        if (!r)
            delete this;
        return r;
    }
    HRESULT STDMETHODCALLTYPE ActivateCompleted(IActivateAudioInterfaceAsyncOperation *op) override
    {
        IUnknown *u = nullptr;
        HRESULT ahr = E_FAIL;
        if (SUCCEEDED(op->GetActivateResult(&ahr, &u)) && SUCCEEDED(ahr) && u)
        {
            hr = u->QueryInterface(__uuidof(IAudioClient), (void **)&client);
            u->Release();
        }
        else
            hr = FAILED(ahr) ? ahr : E_FAIL;
        SetEvent(done);
        return S_OK;
    }
};

typedef HRESULT(WINAPI *ActivateFn)(LPCWSTR, REFIID, PROPVARIANT *, IActivateAudioInterfaceCompletionHandler *,
                                    IActivateAudioInterfaceAsyncOperation **);

// Alleen het eigen proces (en zijn kindprocessen); 16-bit stereo 48 kHz.
IAudioClient *open_process_loopback(WAVEFORMATEX &fmt)
{
    HMODULE m = LoadLibraryW(L"mmdevapi.dll");
    ActivateFn act = m ? (ActivateFn)(void *)GetProcAddress(m, "ActivateAudioInterfaceAsync") : nullptr;
    if (!act)
        return nullptr;
    ML_ACTIVATION_PARAMS p{1, {GetCurrentProcessId(), 0}};
    PROPVARIANT pv;
    PropVariantInit(&pv);
    pv.vt = VT_BLOB;
    pv.blob.cbSize = sizeof(p);
    pv.blob.pBlobData = (BYTE *)&p;
    ActivateHandler *h = new ActivateHandler();
    IActivateAudioInterfaceAsyncOperation *op = nullptr;
    IAudioClient *c = nullptr;
    if (SUCCEEDED(act(L"VAD\\Process_Loopback", __uuidof(IAudioClient), &pv, h, &op)) &&
        WaitForSingleObject(h->done, 5000) == WAIT_OBJECT_0 && SUCCEEDED(h->hr))
    {
        c = h->client;
        h->client = nullptr;
    }
    if (op)
        op->Release();
    h->Release();
    if (!c)
        return nullptr;
    fmt = {};
    fmt.wFormatTag = WAVE_FORMAT_PCM;
    fmt.nChannels = 2;
    fmt.nSamplesPerSec = 48000;
    fmt.wBitsPerSample = 16;
    fmt.nBlockAlign = 4;
    fmt.nAvgBytesPerSec = 48000 * 4;
    if (FAILED(c->Initialize(AUDCLNT_SHAREMODE_SHARED, AUDCLNT_STREAMFLAGS_LOOPBACK | AUDCLNT_STREAMFLAGS_EVENTCALLBACK,
                             2000000, 0, &fmt, nullptr)))
    {
        c->Release();
        return nullptr;
    }
    return c;
}

// Terugval: alles wat het standaard afspeelapparaat speelt, in zijn eigen mixformaat.
IAudioClient *open_endpoint_loopback(std::string &fmt_bytes)
{
    IMMDeviceEnumerator *en = nullptr;
    IMMDevice *dev = nullptr;
    IAudioClient *c = nullptr;
    WAVEFORMATEX *mix = nullptr;
    if (SUCCEEDED(CoCreateInstance(__uuidof(MMDeviceEnumerator), nullptr, CLSCTX_ALL, __uuidof(IMMDeviceEnumerator),
                                   (void **)&en)) &&
        SUCCEEDED(en->GetDefaultAudioEndpoint(eRender, eConsole, &dev)) &&
        SUCCEEDED(dev->Activate(__uuidof(IAudioClient), CLSCTX_ALL, nullptr, (void **)&c)) &&
        SUCCEEDED(c->GetMixFormat(&mix)) &&
        SUCCEEDED(c->Initialize(AUDCLNT_SHAREMODE_SHARED, AUDCLNT_STREAMFLAGS_LOOPBACK | AUDCLNT_STREAMFLAGS_EVENTCALLBACK,
                                2000000, 0, mix, nullptr)))
        fmt_bytes.assign((const char *)mix, sizeof(WAVEFORMATEX) + mix->cbSize);
    else if (c)
    {
        c->Release();
        c = nullptr;
    }
    if (mix)
        CoTaskMemFree(mix);
    if (dev)
        dev->Release();
    if (en)
        en->Release();
    return c;
}

DWORD WINAPI rec_thread(LPVOID)
{
    CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    std::string fmt;
    WAVEFORMATEX pf;
    bool only_game = true;
    IAudioClient *c = open_process_loopback(pf);
    if (c)
        fmt.assign((const char *)&pf, sizeof(pf));
    else
    {
        only_game = false;
        c = open_endpoint_loopback(fmt);
    }
    IAudioCaptureClient *cap = nullptr;
    HANDLE ev = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    if (!c || FAILED(c->SetEventHandle(ev)) || FAILED(c->GetService(__uuidof(IAudioCaptureClient), (void **)&cap)))
    {
        rec_status(tr("geluid opnemen lukt niet (WASAPI)", "cannot record sound (WASAPI)"));
        if (c)
            c->Release();
        CloseHandle(ev);
        InterlockedExchange(&g_rec_on, 0);
        CoUninitialize();
        return 0;
    }
    const WAVEFORMATEX *wf = (const WAVEFORMATEX *)fmt.data();
    uint32_t rate = wf->nSamplesPerSec, block = wf->nBlockAlign;
    CreateDirectoryW(side_path(L"modlab-audio").c_str(), nullptr);
    char name[64];
    time_t now = time(nullptr);
    struct tm lt;
    localtime_s(&lt, &now);
    strftime(name, sizeof(name), "rec_%Y%m%d_%H%M%S", &lt);
    std::wstring base = side_path(L"modlab-audio\\");
    for (char ch : std::string(name))
        base += (wchar_t)ch;
    FILE *w = _wfopen((base + L".wav").c_str(), L"wb");
    FILE *csv = _wfopen((base + L".csv").c_str(), L"wb");
    if (!w || !csv)
    {
        rec_status(tr("kan niet schrijven in de map modlab-audio", "cannot write to the modlab-audio folder"));
        if (w)
            fclose(w);
        if (csv)
            fclose(csv);
        cap->Release();
        c->Release();
        CloseHandle(ev);
        InterlockedExchange(&g_rec_on, 0);
        CoUninitialize();
        return 0;
    }
    std::string hdr = wav_header(fmt.data(), fmt.size(), 0);
    fwrite(hdr.data(), 1, hdr.size(), w);
    fprintf(csv, "t,%s\n", g_rec_csv_header);
    {
        RecGuard g;
        g_rec_file = std::string(name) + ".wav";
        g_rec_msg = only_game ? tr("neemt op: alleen de game", "recording: game only")
                              : tr("neemt op: al het pc-geluid (alleen-game niet beschikbaar)",
                                   "recording: all PC sound (game-only not available)");
    }
    LARGE_INTEGER freq, q0, q;
    QueryPerformanceFrequency(&freq);
    QueryPerformanceCounter(&q0);
    c->Start();
    uint64_t frames = 0;
    double next_row = 0;
    std::vector<char> zero;
    while (g_rec_on)
    {
        WaitForSingleObject(ev, 20);
        QueryPerformanceCounter(&q);
        double el = (double)(q.QuadPart - q0.QuadPart) / (double)freq.QuadPart;
        UINT32 n = 0;
        while (SUCCEEDED(cap->GetNextPacketSize(&n)) && n)
        {
            BYTE *data;
            UINT32 got;
            DWORD flags;
            if (FAILED(cap->GetBuffer(&data, &got, &flags, nullptr, nullptr)))
                break;
            if (flags & AUDCLNT_BUFFERFLAGS_SILENT)
            {
                zero.assign((size_t)got * block, 0);
                fwrite(zero.data(), 1, zero.size(), w);
            }
            else
                fwrite(data, 1, (size_t)got * block, w);
            frames += got;
            cap->ReleaseBuffer(got);
        }
        if (uint64_t gap = rec_gap_frames(el, frames, rate)) // stilte: WASAPI leverde niets
        {
            zero.assign((size_t)gap * block, 0);
            fwrite(zero.data(), 1, zero.size(), w);
            frames += gap;
        }
        if (el >= next_row)
        {
            next_row = el + 0.033;
            std::string row = g_rec_row ? g_rec_row(el) : std::string();
            fprintf(csv, "%.3f,%s\n", el, row.c_str());
        }
        {
            RecGuard g;
            g_rec_secs = el;
        }
        if (el > REC_MAX_S)
            break;
    }
    c->Stop();
    uint32_t len = (uint32_t)(frames * block);
    hdr = wav_header(fmt.data(), fmt.size(), len);
    fseek(w, 0, SEEK_SET);
    fwrite(hdr.data(), 1, hdr.size(), w);
    fclose(w);
    fclose(csv);
    cap->Release();
    c->Release();
    CloseHandle(ev);
    {
        RecGuard g;
        char b[160];
        snprintf(b, sizeof(b), "%s: modlab-audio\\%s.wav (%.0f s)", tr("opgeslagen", "saved"), name, g_rec_secs);
        g_rec_msg = b;
    }
    InterlockedExchange(&g_rec_on, 0);
    CoUninitialize();
    return 0;
}
#endif

void rec_ui()
{
    ImGui::SeparatorText(tr("Geluid opnemen (audiomods)", "Record sound (audio mods)"));
    bool on = g_rec_on != 0;
    if (!on && ImGui::Button(tr("Opname starten", "Start recording")))
    {
        InterlockedExchange(&g_rec_on, 1);
#ifdef _WIN32
        CreateThread(nullptr, 0, rec_thread, nullptr, 0, nullptr);
#endif
    }
    if (on && ImGui::Button(tr("Opname stoppen", "Stop recording")))
        InterlockedExchange(&g_rec_on, 0);
    std::string m;
    double secs;
    {
        RecGuard g;
        m = g_rec_msg;
        secs = g_rec_secs;
    }
    if (on)
        ImGui::Text("%s  %.0f s", m.c_str(), secs);
    else if (!m.empty())
        ImGui::TextWrapped("%s", m.c_str());
    ImGui::TextDisabled("%s", tr("Trek een paar keer vol op en laat het gas los. ModLab vergelijkt de opname per toerental of "
                                 "snelheid met de bron van de audiomod (max. 10 min).",
                                 "Accelerate hard a few times and lift off. ModLab compares the recording per RPM or speed "
                                 "with the audio mod's source (max. 10 min)."));
}

