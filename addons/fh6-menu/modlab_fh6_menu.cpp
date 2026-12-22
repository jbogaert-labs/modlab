// ModLab FH6-menu: ReShade-add-on voor Forza Horizon 6, alleen bedoeld voor OFFLINE spelen.
//
// F2 (instelbaar in ModLab) opent het menu. Tabbladen:
//   Live       - telemetrie van ModLab (Data Out): auto, RPM, snelheid, positie, versnelling. Stuurt de game zelf
//                geen Data Out, dan bouwt het menu die pakketten zelf uit de gevonden adressen (ModLab-telemetrie).
//   Teleport   - opgeslagen locaties, 'omhoog' om los te komen; werkt zodra de positie gevonden is.
//   Zoeker     - automatische adreszoeker: zoekt positie, RPM en snelheid in het geheugen door ze te vergelijken met
//                de telemetrie van ModLab, test de positie zelf (auto even omhoog) en zoekt daarna een pointerketen
//                vanaf forzahorizon6.exe, zodat het adres ook na een herstart (en vaak na een update) werkt.
//                Daarnaast een eigen zoekopdracht (float/int) voor waarden die niet in de telemetrie zitten.
//   Waarden    - gevonden en eigen adressen: lezen, schrijven, bevriezen.
//   Info       - versie, gameversie, waarschuwing.
//
// Wat het menu NIET doet: credits, wheelspins, skillpunten, auto's of garage aanpassen (die synchroniseren naar je
// account en de online economie), en het omzeilt of schakelt geen anti-cheat of anti-debug uit. Geheugen lezen en
// schrijven gebeurt in het eigen proces via ReadProcessMemory/WriteProcessMemory (een fout adres geeft een fout terug
// in plaats van een crash).
//
// Opstarten: bij het laden registreert de add-on alleen de ReShade-events. Threads, geheugen lezen en telemetrie
// (netwerk) starten pas bij de eerste keer openen met de toets, als de game al draait.
//
// Bestanden naast de add-on:
//   modlab-fh6-menu.txt         - geschreven door ModLab (taal, toets, ModLab-adres, bevestigde waarschuwing)
//   modlab-fh6-menu-found.txt   - geschreven door het menu (gevonden pointerketens per gameversie, locaties);
//                                 ModLab leest het terug en bewaart een kopie.
//
//   modlab-fh6-menu.txt ook:    dataout 0|1 en dataout_port <poort> (ModLab-telemetrie, standaard aan op 5685)
//
// Bouwen (Linux, MinGW-w64): ./build.sh  ->  modlab_fh6_menu.addon64 ; in CI: .github/workflows/addons.yml
// Licenties: ReShade-API (BSD-3), Dear ImGui (MIT), zie ../gta-menu/third_party/.
//
// Compiler-opmerking (zelfde als het GTA-menu): ReShade is met MSVC gebouwd, deze add-on met MinGW. We gebruiken van
// effect_runtime alleen is_key_pressed en open_overlay, en geen ImGui-functies die een struct teruggeven.

#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#endif
#include <windows.h>
#include <objbase.h>
#include <winhttp.h>
#ifdef _WIN32
#include <setupapi.h>
#include <winioctl.h>
#endif
#define ImTextureID ImU64
#include <imgui.h>
#include <reshade.hpp>

#include <algorithm>
#include <cstdarg>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <string>
#include <unordered_map>
#include <vector>

extern "C" {
__declspec(dllexport) extern const char *NAME;
__declspec(dllexport) extern const char *DESCRIPTION;
}
const char *NAME = "ModLab FH6 menu";
const char *DESCRIPTION = "F2: offline modmenu voor Forza Horizon 6 (telemetrie, adreszoeker, teleport, waarden).";

namespace
{
// ------------------------------------------------------------------------------------------------ algemeen
HMODULE g_module = nullptr;
std::string g_lang = "nl", g_version = "1.0.0", g_url, g_error;
UINT g_key = VK_F2;
bool g_ack = false;        // waarschuwing bevestigd in ModLab
bool g_ack_ingame = false; // en in de game (per sessie)
bool g_open = false;

const char *tr(const char *nl, const char *en) { return g_lang == "en" ? en : nl; }

struct Lock
{
    SRWLOCK l = SRWLOCK_INIT;
};
struct Guard
{
    SRWLOCK *l;
    explicit Guard(Lock &k) : l(&k.l) { AcquireSRWLockExclusive(l); }
    ~Guard() { ReleaseSRWLockExclusive(l); }
};

std::vector<std::string> split_tabs(const std::string &line)
{
    std::vector<std::string> out;
    size_t start = 0;
    for (;;)
    {
        size_t p = line.find('\t', start);
        out.push_back(line.substr(start, p == std::string::npos ? std::string::npos : p - start));
        if (p == std::string::npos)
            break;
        start = p + 1;
    }
    return out;
}

std::wstring side_path(const wchar_t *name)
{
    wchar_t buf[MAX_PATH] = {};
    GetModuleFileNameW(g_module, buf, MAX_PATH);
    std::wstring p(buf);
    size_t s = p.find_last_of(L"\\/");
    return (s == std::wstring::npos ? L"" : p.substr(0, s + 1)) + name;
}

std::string clean(const std::string &s)
{
    std::string o;
    for (char c : s)
        o += (c == '\t' || c == '\r' || c == '\n') ? ' ' : c;
    return o;
}

// ------------------------------------------------------------------------------------------------ geheugen
// Alles via Read/WriteProcessMemory op het eigen proces: een vrijgegeven of beschermd adres geeft FALSE terug.
bool rd(uintptr_t a, void *out, size_t n)
{
    SIZE_T got = 0;
    return a && ReadProcessMemory(GetCurrentProcess(), (LPCVOID)a, out, n, &got) && got == n;
}
bool wr(uintptr_t a, const void *in, size_t n)
{
    SIZE_T put = 0;
    return a && WriteProcessMemory(GetCurrentProcess(), (LPVOID)a, in, n, &put) && put == n;
}

uintptr_t g_base = 0, g_image = 0; // forzahorizon6.exe in het geheugen
uint32_t g_stamp = 0;              // TimeDateStamp uit de PE-header = gameversie
std::string g_exe_id;              // "<stamp>-<imagesize>" in hex

void init_module()
{
    g_base = (uintptr_t)GetModuleHandleW(nullptr);
    IMAGE_DOS_HEADER dos{};
    IMAGE_NT_HEADERS64 nt{};
    if (rd(g_base, &dos, sizeof(dos)) && dos.e_magic == IMAGE_DOS_SIGNATURE &&
        rd(g_base + (uintptr_t)dos.e_lfanew, &nt, sizeof(nt)) && nt.Signature == IMAGE_NT_SIGNATURE)
    {
        g_image = nt.OptionalHeader.SizeOfImage;
        g_stamp = nt.FileHeader.TimeDateStamp;
    }
    char b[40];
    snprintf(b, sizeof(b), "%08x-%08x", (unsigned)g_stamp, (unsigned)g_image);
    g_exe_id = b;
}

bool in_image(uintptr_t a) { return a >= g_base && a < g_base + g_image; }

struct Region
{
    uintptr_t base;
    size_t size;
};

// Beschrijfbaar en vastgelegd geheugen: heap/private en de data-secties van de exe.
std::vector<Region> regions(bool with_image = true)
{
    std::vector<Region> out;
    uintptr_t a = 0x10000;
    MEMORY_BASIC_INFORMATION mbi;
    while (a < 0x7FFFFFFF0000ull && VirtualQuery((LPCVOID)a, &mbi, sizeof(mbi)) == sizeof(mbi))
    {
        uintptr_t b = (uintptr_t)mbi.BaseAddress;
        size_t s = mbi.RegionSize;
        DWORD pr = mbi.Protect;
        // PAGE_WRITECOMBINE/PAGE_NOCACHE: geheugen dat met de GPU gedeeld wordt; lezen is daar extreem traag (een
        // volledige zoekopdracht bleef dan minutenlang hangen) en er staan geen spelwaarden in.
        bool ok = mbi.State == MEM_COMMIT && !(pr & (PAGE_GUARD | PAGE_NOACCESS | PAGE_WRITECOMBINE | PAGE_NOCACHE)) &&
                  (pr & (PAGE_READWRITE | PAGE_WRITECOPY | PAGE_EXECUTE_READWRITE | PAGE_EXECUTE_WRITECOPY)) &&
                  (mbi.Type == MEM_PRIVATE || (with_image && mbi.Type == MEM_IMAGE && in_image(b)));
        if (ok)
            out.push_back({b, s});
        if (b + s <= a)
            break;
        a = b + s;
    }
    return out;
}

// ------------------------------------------------------------------------------------------------ telemetrie
// ModLab ontvangt Data Out van de game en geeft het door op /api/tele/live?raw=1; het menu vraagt dat elke 100 ms.
struct Tele
{
    bool ok = false;
    double rpm = 0, speed = 0, x = 0, y = 0, z = 0; // speed in m/s
    double age = 99;
    int gear = 0, ordinal = 0;
    bool menu = false; // de pakketten komen van dit menu (ModLab-telemetrie), niet van de game
    std::string car, status;
    DWORD at = 0; // GetTickCount bij ontvangst
};
Lock g_tele_lock;
Tele g_tele;
std::string g_tele_err;

bool json_num(const std::string &j, const char *key, double &out)
{
    std::string k = std::string("\"") + key + "\":";
    size_t p = j.find(k);
    if (p == std::string::npos)
        return false;
    p += k.size();
    while (p < j.size() && j[p] == ' ')
        ++p;
    if (p >= j.size() || j[p] == 'n') // null
        return false;
    char *end = nullptr;
    out = strtod(j.c_str() + p, &end);
    return end != j.c_str() + p;
}

std::string json_str(const std::string &j, const char *key)
{
    std::string k = std::string("\"") + key + "\":\"";
    size_t p = j.find(k);
    if (p == std::string::npos)
        return "";
    p += k.size();
    std::string o;
    for (; p < j.size() && j[p] != '"'; ++p)
    {
        if (j[p] == '\\' && p + 1 < j.size())
            ++p;
        o += j[p];
    }
    return o;
}

bool http_get(const std::string &url, std::string &body, std::string &err)
{
    std::wstring w(url.begin(), url.end());
    URL_COMPONENTS uc{};
    uc.dwStructSize = sizeof(uc);
    wchar_t host[256] = {}, path[1024] = {};
    uc.lpszHostName = host;
    uc.dwHostNameLength = 255;
    uc.lpszUrlPath = path;
    uc.dwUrlPathLength = 1023;
    if (!WinHttpCrackUrl(w.c_str(), 0, 0, &uc))
    {
        err = "ongeldig ModLab-adres";
        return false;
    }
    static HINTERNET session = WinHttpOpen(L"ModLab-FH6-menu/1.0", WINHTTP_ACCESS_TYPE_NO_PROXY, WINHTTP_NO_PROXY_NAME,
                                           WINHTTP_NO_PROXY_BYPASS, 0);
    if (!session)
    {
        err = "WinHTTP niet beschikbaar";
        return false;
    }
    WinHttpSetTimeouts(session, 800, 800, 800, 800);
    HINTERNET c = WinHttpConnect(session, host, uc.nPort, 0);
    HINTERNET r = c ? WinHttpOpenRequest(c, L"GET", path, nullptr, WINHTTP_NO_REFERER, WINHTTP_DEFAULT_ACCEPT_TYPES,
                                         uc.nScheme == INTERNET_SCHEME_HTTPS ? WINHTTP_FLAG_SECURE : 0)
                    : nullptr;
    bool ok = r && WinHttpSendRequest(r, WINHTTP_NO_ADDITIONAL_HEADERS, 0, WINHTTP_NO_REQUEST_DATA, 0, 0, 0) &&
              WinHttpReceiveResponse(r, nullptr);
    body.clear();
    if (ok)
    {
        DWORD n = 0;
        char buf[4096];
        while (WinHttpReadData(r, buf, sizeof(buf), &n) && n)
            body.append(buf, n);
    }
    else
        err = "ModLab niet bereikbaar (" + url + ")";
    if (r)
        WinHttpCloseHandle(r);
    if (c)
        WinHttpCloseHandle(c);
    return ok;
}

DWORD WINAPI tele_thread(LPVOID)
{
    for (;;)
    {
        if (g_url.empty())
        {
            Sleep(1000);
            continue;
        }
        std::string body, err;
        Tele t;
        if (http_get(g_url + "/api/tele/live?raw=1", body, err))
        {
            t.status = json_str(body, "status");
            double v;
            t.ok = json_num(body, "raw_rpm", t.rpm) && json_num(body, "raw_x", t.x) && json_num(body, "raw_y", t.y) &&
                   json_num(body, "raw_z", t.z) && json_num(body, "raw_speed", t.speed);
            if (json_num(body, "age_s", v))
                t.age = v;
            if (json_num(body, "gear", v))
                t.gear = (int)v;
            if (json_num(body, "ordinal", v))
                t.ordinal = (int)v;
            if (json_num(body, "raw_menu", v))
                t.menu = v > 0;
            // Pakketten van dit menu zelf (ModLab-telemetrie) zijn geen echte telemetrie: de zoeker zou anders tegen
            // zijn eigen echo zoeken. tele() valt dan terug op de positiekopie (g_ref_addr), als die er is.
            if (t.menu && t.ok)
            {
                t.ok = false;
                err = tr("de telemetrie komt van dit menu zelf (ModLab-telemetrie), niet van de game",
                         "telemetry comes from this menu itself (ModLab telemetry), not from the game");
            }
            t.car = json_str(body, "name");
            t.ok = t.ok && t.age < 1.5;
            if (!t.ok && err.empty())
                err = tr("geen verse telemetrie: staat Data Out in FH6 aan en wijst het naar ModLab?",
                         "no fresh telemetry: is Data Out on in FH6 and pointed at ModLab?");
        }
        t.at = GetTickCount();
        {
            Guard g(g_tele_lock);
            g_tele = t;
            g_tele_err = err;
        }
        Sleep(100);
    }
}

// Referentie zonder Data Out: een adres dat de positie van de auto volgt (bv. een kopie gevonden met 'Positie zonder
// telemetrie'). Zonder verse telemetrie leest tele() x/y/z daaruit en berekent de snelheid uit de verplaatsing, zodat
// 'Positie automatisch zoeken' (exacte vergelijking, test met de auto 15 m omhoog) ook zonder Data Out werkt.
volatile uintptr_t g_ref_addr = 0;
bool rd(uintptr_t a, void *out, size_t n);

Tele tele()
{
    Guard g(g_tele_lock);
    if (g_tele.ok || !g_ref_addr)
        return g_tele;
    static float lx, ly, lz, lspeed;
    static DWORD lt = 0;
    float v[3];
    Tele t;
    if (!rd(g_ref_addr, v, 12) || !std::isfinite(v[0]) || !std::isfinite(v[1]) || !std::isfinite(v[2]))
        return g_tele;
    DWORD now = GetTickCount();
    if (lt && now - lt >= 100)
    {
        lspeed = std::hypot(std::hypot(v[0] - lx, v[1] - ly), v[2] - lz) / ((now - lt) / 1000.0f);
        lx = v[0], ly = v[1], lz = v[2], lt = now;
    }
    else if (!lt)
        lx = v[0], ly = v[1], lz = v[2], lt = now, lspeed = 0;
    t.ok = true;
    t.x = v[0], t.y = v[1], t.z = v[2];
    t.speed = lspeed;
    t.status = "ref";
    t.at = now;
    return t;
}

// ------------------------------------------------------------------------------------------------ gevonden adressen
enum Kind
{
    K_POS = 0, // 3 floats x, y, z
    K_RPM,
    K_SPEED,
    K_FLOAT,
    K_INT,
    K_CAM, // 3 floats x, y, z van de camera (tabblad Camera)
    K_COUNT
};
const char *kind_id[K_COUNT] = {"pos", "rpm", "speed", "float", "int", "cam"};

struct Chain
{
    uintptr_t rva = 0;          // forzahorizon6.exe + rva bevat de eerste pointer
    std::vector<uint32_t> offs; // per niveau
};

struct Entry
{
    std::string name;
    int kind = K_FLOAT;
    std::vector<Chain> chains; // alternatieven; de eerste die werkt wint
    uintptr_t addr = 0;        // huidig adres (opgelost of rechtstreeks gevonden)
    bool freeze = false;
    float fval = 0;
    int ival = 0;
};
struct Loc
{
    std::string name;
    float x, y, z;
};

Lock g_data_lock;
std::vector<Entry> g_entries; // alleen voor deze gameversie
std::vector<Loc> g_locs;
std::vector<std::string> g_other_lines; // regels voor andere gameversies (blijven bewaard)
std::string g_found_msg;

bool resolve(const Chain &c, uintptr_t &out)
{
    uintptr_t p = 0;
    if (!rd(g_base + c.rva, &p, 8) || !p)
        return false;
    uintptr_t a = p + (c.offs.empty() ? 0 : c.offs[0]);
    for (size_t i = 1; i < c.offs.size(); ++i)
    {
        if (!rd(a, &p, 8) || !p)
            return false;
        a = p + c.offs[i];
    }
    out = a;
    return true;
}

bool plausible(int kind, uintptr_t a, const Tele &t)
{
    float v[3];
    if (!rd(a, v, kind == K_POS || kind == K_CAM ? 12 : 4))
        return false;
    if (!t.ok)
        return std::isfinite(v[0]);
    if (kind == K_POS)
        return fabs(v[0] - t.x) < 2 && fabs(v[1] - t.y) < 2 && fabs(v[2] - t.z) < 2;
    if (kind == K_RPM)
        return fabs(v[0] - t.rpm) < 300;
    if (kind == K_SPEED)
        return fabs(v[0] - t.speed) < 3;
    return true;
}

void resolve_all()
{
    Tele t = tele();
    Guard g(g_data_lock);
    for (auto &e : g_entries)
    {
        if (e.chains.empty())
            continue;
        e.addr = 0;
        for (auto &c : e.chains)
        {
            uintptr_t a;
            if (resolve(c, a) && plausible(e.kind, a, t))
            {
                e.addr = a;
                break;
            }
        }
    }
}

Entry *find_entry(int kind)
{
    for (auto &e : g_entries)
        if (e.kind == kind && e.addr && kind <= K_SPEED)
            return &e;
    return nullptr;
}

std::string chain_text(const Chain &c)
{
    char b[64];
    snprintf(b, sizeof(b), "forzahorizon6.exe+%llX", (unsigned long long)c.rva);
    std::string s = b;
    for (auto o : c.offs)
    {
        snprintf(b, sizeof(b), " > +%X", o);
        s += b;
    }
    return s;
}

// Formaat (tab-gescheiden):  exe <id> | addr <exe-id> <naam> <soort> <rva hex> <offsets hex, komma's> |
//                            loc <naam> <x> <y> <z>
void load_found()
{
    Guard g(g_data_lock);
    g_entries.clear();
    g_locs.clear();
    g_other_lines.clear();
    FILE *f = _wfopen(side_path(L"modlab-fh6-menu-found.txt").c_str(), L"rb");
    if (!f)
        return;
    char buf[2048];
    while (fgets(buf, sizeof(buf), f))
    {
        std::string line(buf);
        while (!line.empty() && (line.back() == '\n' || line.back() == '\r'))
            line.pop_back();
        auto t = split_tabs(line);
        auto at = [&](size_t i) { return i < t.size() ? t[i] : std::string(); };
        if (t[0] == "addr" && t.size() >= 6)
        {
            if (at(1) != g_exe_id)
            {
                g_other_lines.push_back(line);
                continue;
            }
            int kind = K_FLOAT;
            for (int k = 0; k < K_COUNT; ++k)
                if (at(3) == kind_id[k])
                    kind = k;
            Chain c;
            c.rva = (uintptr_t)strtoull(at(4).c_str(), nullptr, 16);
            std::string o = at(5);
            size_t s = 0;
            while (s < o.size())
            {
                size_t e = o.find(',', s);
                c.offs.push_back((uint32_t)strtoul(o.substr(s, e == std::string::npos ? std::string::npos : e - s).c_str(),
                                                   nullptr, 16));
                if (e == std::string::npos)
                    break;
                s = e + 1;
            }
            Entry *en = nullptr;
            for (auto &x : g_entries)
                if (x.name == at(2))
                    en = &x;
            if (!en)
            {
                g_entries.push_back({});
                en = &g_entries.back();
                en->name = at(2);
                en->kind = kind;
            }
            en->chains.push_back(c);
        }
        else if (t[0] == "loc" && t.size() >= 5)
            g_locs.push_back({at(1), (float)atof(at(2).c_str()), (float)atof(at(3).c_str()), (float)atof(at(4).c_str())});
    }
    fclose(f);
}

void save_found()
{
    Guard g(g_data_lock);
    std::wstring p = side_path(L"modlab-fh6-menu-found.txt"), tmp = p + L".part";
    FILE *f = _wfopen(tmp.c_str(), L"wb");
    if (!f)
    {
        g_found_msg = tr("opslaan mislukt (schrijfrechten in de gamemap?)", "saving failed (write access to game folder?)");
        return;
    }
    fprintf(f, "# ModLab FH6-menu: gevonden adressen per gameversie en locaties (geschreven door het menu)\n");
    fprintf(f, "exe\t%s\n", g_exe_id.c_str());
    for (auto &l : g_other_lines)
        fprintf(f, "%s\n", l.c_str());
    for (auto &e : g_entries)
        for (auto &c : e.chains)
        {
            std::string offs;
            for (size_t i = 0; i < c.offs.size(); ++i)
            {
                char b[16];
                snprintf(b, sizeof(b), "%s%X", i ? "," : "", c.offs[i]);
                offs += b;
            }
            fprintf(f, "addr\t%s\t%s\t%s\t%llX\t%s\n", g_exe_id.c_str(), clean(e.name).c_str(), kind_id[e.kind],
                    (unsigned long long)c.rva, offs.c_str());
        }
    for (auto &l : g_locs)
        fprintf(f, "loc\t%s\t%.3f\t%.3f\t%.3f\n", clean(l.name).c_str(), l.x, l.y, l.z);
    fclose(f);
    MoveFileExW(tmp.c_str(), p.c_str(), MOVEFILE_REPLACE_EXISTING);
    g_found_msg = tr("opgeslagen", "saved");
}

// ------------------------------------------------------------------------------------------------ zoeker
// Eén zoekopdracht tegelijk, in een eigen thread. Kandidaten staan gesorteerd op adres; verfijnen leest per pagina.
const size_t MAX_CAND = 4000000;

struct Search
{
    int kind = -1;
    bool running = false, auto_refine = false, auto_test = false;
    float progress = 0;
    std::string msg;
    std::vector<uintptr_t> cand;
    double last_x = 0, last_y = 0, last_z = 0, last_v = 0;
    int rounds = 0;
    // eigen zoekopdracht
    int ctype = K_FLOAT;
    float cval = 0, ctol = 0.01f;
    // pointerscan
    std::vector<Chain> chains;
    uintptr_t target = 0;
    bool pscan = false;
};
Lock g_s_lock;
Search g_s;

enum Cmd
{
    C_NONE,
    C_FIRST,
    C_NEXT,
    C_TEST,
    C_PSCAN
};
volatile LONG g_cmd = C_NONE;

void smsg(const std::string &m)
{
    Guard g(g_s_lock);
    g_s.msg = m;
}

bool match1(int kind, const uint8_t *p, const Tele &t, float cval, float ctol, int ctype)
{
    float f;
    memcpy(&f, p, 4);
    switch (kind)
    {
    case K_POS:
    {
        float y, z;
        memcpy(&y, p + 4, 4);
        memcpy(&z, p + 8, 4);
        return fabs(f - t.x) < 0.6 && fabs(y - t.y) < 0.6 && fabs(z - t.z) < 0.6;
    }
    case K_RPM:
        return fabs(f - t.rpm) < 25;
    case K_SPEED:
        return fabs(f - t.speed) < 0.35;
    default:
        if (ctype == K_INT)
        {
            int32_t i;
            memcpy(&i, p, 4);
            return i == (int32_t)cval;
        }
        return fabs(f - cval) <= ctol;
    }
}

void first_scan(int kind)
{
    Tele t = tele();
    float cval, ctol;
    int ctype;
    {
        Guard g(g_s_lock);
        cval = g_s.cval;
        ctol = g_s.ctol;
        ctype = g_s.ctype;
    }
    if (kind == K_RPM && t.menu)
        return smsg(tr("de telemetrie komt nu van het menu zelf en bevat geen echte RPM: zoek RPM met een eigen zoekopdracht "
                       "(gas geven = hoger, loslaten = lager)",
                       "telemetry now comes from the menu itself and has no real RPM: find RPM with a custom search "
                       "(throttle = higher, release = lower)"));
    if (kind <= K_SPEED && !t.ok)
        return smsg(tr("geen telemetrie van ModLab: stel Data Out in of gebruik 'Positie zonder telemetrie'", "no telemetry from ModLab: set up Data Out or use 'Position without telemetry'"));
    if (kind == K_POS && t.speed > 0.3)
        return smsg(tr("sta stil voor de eerste zoekopdracht naar de positie", "stand still for the first position search"));
    auto rs = regions();
    size_t total = 0, done = 0;
    for (auto &r : rs)
        total += r.size;
    std::vector<uintptr_t> out;
    std::vector<uint8_t> buf(4 << 20);
    const size_t need = kind == K_POS ? 12 : 4;
    bool full = false;
    for (auto &r : rs)
    {
        for (size_t off = 0; off < r.size && !full; off += buf.size())
        {
            size_t n = std::min(buf.size(), r.size - off);
            if (rd(r.base + off, buf.data(), n))
                for (size_t i = 0; i + need <= n; i += 4)
                    if (match1(kind, buf.data() + i, t, cval, ctol, ctype) &&
                        !(kind == K_POS && r.base + off + i == g_ref_addr))
                    {
                        out.push_back(r.base + off + i);
                        if (out.size() >= MAX_CAND)
                        {
                            full = true;
                            break;
                        }
                    }
            done += n;
            Guard g(g_s_lock);
            g_s.progress = total ? (float)done / total : 1.0f;
        }
        if (full)
            break;
    }
    Guard g(g_s_lock);
    g_s.cand.swap(out);
    g_s.kind = kind;
    g_s.rounds = 1;
    g_s.last_x = t.x;
    g_s.last_y = t.y;
    g_s.last_z = t.z;
    g_s.last_v = kind == K_RPM ? t.rpm : t.speed;
    g_s.progress = 1;
    char b[200];
    snprintf(b, sizeof(b), "%s: %zu%s", tr("kandidaten", "candidates"), g_s.cand.size(),
             full ? tr(" (maximum bereikt: verfijn of begin in een andere toestand)", " (limit reached: refine or start in another state)") : "");
    g_s.msg = b;
}

void next_scan()
{
    Tele t = tele();
    std::vector<uintptr_t> cand;
    int kind, ctype;
    float cval, ctol;
    {
        Guard g(g_s_lock);
        cand = g_s.cand;
        kind = g_s.kind;
        cval = g_s.cval;
        ctol = g_s.ctol;
        ctype = g_s.ctype;
    }
    if (kind < 0)
        return;
    if (kind <= K_SPEED && !t.ok)
        return smsg(tr("geen telemetrie", "no telemetry"));
    std::vector<uintptr_t> keep;
    uint8_t page[4096 + 16];
    const size_t need = kind == K_POS ? 12 : 4;
    for (size_t i = 0; i < cand.size();)
    {
        uintptr_t pg = cand[i] & ~(uintptr_t)4095;
        bool ok = rd(pg, page, 4096);
        size_t j = i;
        for (; j < cand.size() && (cand[j] & ~(uintptr_t)4095) == pg; ++j)
        {
            size_t o = cand[j] - pg;
            uint8_t tmp[12];
            const uint8_t *p = nullptr;
            if (ok && o + need <= 4096)
                p = page + o;
            else if (rd(cand[j], tmp, need)) // over de paginagrens
                p = tmp;
            if (p && match1(kind, p, t, cval, ctol, ctype))
                keep.push_back(cand[j]);
        }
        i = j;
    }
    Guard g(g_s_lock);
    g_s.cand.swap(keep);
    g_s.rounds++;
    g_s.last_x = t.x;
    g_s.last_y = t.y;
    g_s.last_z = t.z;
    g_s.last_v = kind == K_RPM ? t.rpm : t.speed;
    char b[120];
    snprintf(b, sizeof(b), "%s %d: %zu %s", tr("ronde", "round"), g_s.rounds, g_s.cand.size(), tr("kandidaten", "candidates"));
    g_s.msg = b;
}

// Positie automatisch testen: elke kandidaat 15 m omhoog zetten en kijken of de telemetrie meegaat. Werkt het niet,
// dan de oude waarde terugzetten. Stopt bij de eerste die werkt.
void test_positions()
{
    std::vector<uintptr_t> cand;
    {
        Guard g(g_s_lock);
        if (g_s.kind != K_POS)
            return;
        cand = g_s.cand;
    }
    if (cand.size() > 64)
        return smsg(tr("eerst verfijnen tot hoogstens 64 kandidaten", "refine to at most 64 candidates first"));
    for (size_t i = 0; i < cand.size(); ++i)
    {
        Tele t = tele();
        if (!t.ok || t.speed > 0.5)
            return smsg(tr("test gestopt: sta stil en zorg voor telemetrie", "test stopped: stand still and keep telemetry"));
        float old[3];
        if (!rd(cand[i], old, 12))
            continue;
        float up[3] = {old[0], old[1] + 15.0f, old[2]};
        char b[120];
        snprintf(b, sizeof(b), "%s %zu/%zu", tr("test", "testing"), i + 1, cand.size());
        smsg(b);
        wr(cand[i], up, 12);
        Sleep(700);
        Tele u = tele();
        if (u.ok && u.y - t.y > 8)
        {
            {
                Guard g(g_data_lock);
                Entry e;
                e.name = tr("Positie", "Position");
                e.kind = K_POS;
                e.addr = cand[i];
                g_entries.erase(std::remove_if(g_entries.begin(), g_entries.end(), [](const Entry &x) { return x.kind == K_POS; }),
                                g_entries.end());
                g_entries.push_back(e);
            }
            Guard h(g_s_lock);
            g_s.target = cand[i];
            g_s.msg = tr("positie gevonden: de auto ging omhoog. Nu de pointerscan (gebeurt vanzelf).",
                         "position found: the car went up. Now the pointer scan (starts by itself).");
            InterlockedExchange(&g_cmd, C_PSCAN);
            return;
        }
        wr(cand[i], old, 12);
    }
    smsg(tr("geen kandidaat verplaatste de auto: rij een stukje, stop en zoek opnieuw",
            "no candidate moved the car: drive a bit, stop and search again"));
}

// Pointerscan: zoekt ketens forzahorizon6.exe+rva > +o1 > +o2 ... naar het doeladres. Per niveau één keer door al het
// geheugen (qwords, 8-uitgelijnd), met een snelle bereikcontrole; diepte 3, offsets tot 0x1000.
struct PNode
{
    uintptr_t addr;
    int parent;
    uint32_t off;
};

void pointer_scan()
{
    uintptr_t target;
    {
        Guard g(g_s_lock);
        target = g_s.target;
        g_s.pscan = true;
        g_s.chains.clear();
    }
    const uint32_t MAXOFF = 0x1000;
    const int DEPTH = 3;
    const size_t MAXNODES = 20000, MAXCHAINS = 40;
    std::vector<PNode> nodes{{target, -1, 0}};
    std::vector<int> level{0};
    std::vector<Chain> chains;
    std::vector<uint8_t> buf(4 << 20);
    for (int d = 0; d < DEPTH && !level.empty() && chains.size() < MAXCHAINS; ++d)
    {
        // doelen van dit niveau gesorteerd op adres
        std::vector<std::pair<uintptr_t, int>> tg;
        for (int n : level)
            tg.push_back({nodes[n].addr, n});
        std::sort(tg.begin(), tg.end());
        uintptr_t lo = tg.front().first - MAXOFF, hi = tg.back().first;
        std::vector<int> next;
        auto rs = regions();
        size_t total = 0, done = 0;
        for (auto &r : rs)
            total += r.size;
        for (auto &r : rs)
        {
            for (size_t off = 0; off < r.size; off += buf.size())
            {
                size_t n = std::min(buf.size(), r.size - off);
                if (rd(r.base + off, buf.data(), n))
                {
                    const uint64_t *q = (const uint64_t *)buf.data();
                    for (size_t i = 0; i < n / 8; ++i)
                    {
                        uint64_t v = q[i];
                        if (v < lo || v > hi)
                            continue;
                        auto it = std::lower_bound(tg.begin(), tg.end(), std::make_pair((uintptr_t)v, INT32_MIN));
                        for (; it != tg.end() && it->first - v <= MAXOFF; ++it)
                        {
                            uintptr_t at = r.base + off + i * 8;
                            uint32_t o = (uint32_t)(it->first - v);
                            if (in_image(at))
                            {
                                if (chains.size() < MAXCHAINS)
                                {
                                    Chain c;
                                    c.rva = at - g_base;
                                    c.offs.push_back(o);
                                    for (int k = it->second; nodes[k].parent >= 0; k = nodes[k].parent)
                                        c.offs.push_back(nodes[k].off);
                                    chains.push_back(c);
                                }
                            }
                            else if (nodes.size() < MAXNODES)
                            {
                                nodes.push_back({at, it->second, o});
                                next.push_back((int)nodes.size() - 1);
                            }
                        }
                    }
                }
                done += n;
                Guard g(g_s_lock);
                g_s.progress = ((float)d + (total ? (float)done / total : 1.0f)) / DEPTH;
            }
        }
        level.swap(next);
    }
    // kortste ketens eerst; alleen ketens die nu echt naar het doel wijzen
    std::sort(chains.begin(), chains.end(), [](const Chain &a, const Chain &b) { return a.offs.size() < b.offs.size(); });
    std::vector<Chain> good;
    for (auto &c : chains)
    {
        uintptr_t a;
        if (resolve(c, a) && a == target)
            good.push_back(c);
    }
    {
        Guard g(g_data_lock);
        for (auto &e : g_entries)
            if (e.addr == target)
                e.chains = good;
    }
    {
        Guard g(g_s_lock);
        g_s.chains = good;
        g_s.pscan = false;
        g_s.progress = 1;
        char b[200];
        snprintf(b, sizeof(b), "%s: %zu", tr("pointerketens gevonden en opgeslagen", "pointer chains found and saved"), good.size());
        g_s.msg = good.empty() ? tr("geen pointerketen gevonden: het adres werkt tot je de game sluit",
                                    "no pointer chain found: the address works until you close the game")
                               : b;
    }
    save_found();
}

DWORD WINAPI scan_thread(LPVOID)
{
    DWORD last_auto = 0;
    for (;;)
    {
        LONG c = InterlockedExchange(&g_cmd, C_NONE);
        int kind;
        bool autor;
        {
            Guard g(g_s_lock);
            kind = g_s.kind;
            autor = g_s.auto_refine;
        }
        if (c != C_NONE)
        {
            {
                Guard g(g_s_lock);
                g_s.running = true;
                g_s.progress = 0;
            }
            if (c == C_FIRST)
                first_scan(kind);
            else if (c == C_NEXT)
                next_scan();
            else if (c == C_TEST)
                test_positions();
            else if (c == C_PSCAN)
                pointer_scan();
            Guard g(g_s_lock);
            g_s.running = false;
            continue;
        }
        // automatisch verfijnen: positie als je ergens anders stilstaat, RPM/snelheid zodra de waarde verandert
        if (autor && kind >= 0 && kind <= K_SPEED && GetTickCount() - last_auto > 300)
        {
            last_auto = GetTickCount();
            Tele t = tele();
            bool go = false;
            size_t n;
            {
                Guard g(g_s_lock);
                n = g_s.cand.size();
                if (t.ok && n > 1)
                {
                    if (kind == K_POS)
                        go = t.speed < 0.2 && std::hypot(t.x - g_s.last_x, t.z - g_s.last_z) > 5;
                    else
                        go = fabs((kind == K_RPM ? t.rpm : t.speed) - g_s.last_v) > (kind == K_RPM ? 150 : 2);
                }
            }
            if (go)
                next_scan();
            if (kind == K_POS)
            {
                Guard g(g_s_lock);
                if (g_s.auto_test && g_s.cand.size() >= 1 && g_s.cand.size() <= 16 && t.ok && t.speed < 0.2)
                {
                    g_s.auto_test = false;
                    InterlockedExchange(&g_cmd, C_TEST);
                }
            }
            else
            {
                // RPM/snelheid: bij 1 tot 4 kandidaten die al 8 rondes kloppen -> opslaan en pointerscan
                uintptr_t found = 0;
                {
                    Guard g(g_s_lock);
                    if (g_s.cand.size() >= 1 && g_s.cand.size() <= 4 && g_s.rounds >= 8 && g_s.auto_test)
                    {
                        g_s.auto_test = false;
                        g_s.target = found = g_s.cand[0];
                    }
                }
                if (found)
                {
                    Guard h(g_data_lock);
                    Entry e;
                    e.name = kind == K_RPM ? "RPM" : tr("Snelheid", "Speed");
                    e.kind = kind;
                    e.addr = found;
                    int k = kind;
                    g_entries.erase(std::remove_if(g_entries.begin(), g_entries.end(), [k](const Entry &x) { return x.kind == k; }),
                                    g_entries.end());
                    g_entries.push_back(e);
                    InterlockedExchange(&g_cmd, C_PSCAN);
                }
            }
        }
        Sleep(50);
    }
}

// Bevriezen: elke 50 ms de vastgezette waarden terugschrijven; ketens elke 2 s opnieuw oplossen.
DWORD WINAPI freeze_thread(LPVOID)
{
    DWORD last = 0;
    for (;;)
    {
        if (GetTickCount() - last > 2000)
        {
            last = GetTickCount();
            resolve_all();
        }
        if (g_ack)
        {
            Guard g(g_data_lock);
            for (auto &e : g_entries)
                if (e.freeze && e.addr)
                {
                    if (e.kind == K_INT)
                        wr(e.addr, &e.ival, 4);
                    else if (e.kind != K_POS && e.kind != K_CAM)
                        wr(e.addr, &e.fval, 4);
                }
        }
        Sleep(50);
    }
}

// ------------------------------------------------------------------------------------------------ ModLab-telemetrie
// FH6 stuurt (in deze versie) geen Data Out. Het menu bouwt daarom zelf pakketten in hetzelfde formaat (324 bytes,
// volgorde volgens de officiële FH6 Data Out-documentatie) uit de gevonden adressen en stuurt ze via UDP naar ModLab,
// zodat alles wat in ModLab op Data Out draait (Telemetrie, Handling, Kaart) ook zonder de game-functie werkt.
//   - positie: uit het adres 'pos' (verplicht; zonder positie wordt niets gestuurd);
//   - snelheid: uit het adres 'speed', anders berekend uit de verplaatsing (venster van ~0,2 s);
//   - RPM: uit het adres 'rpm', anders 0;
//   - richting (yaw), draaisnelheid, lengte-/dwarsversnelling en afgelegde afstand: berekend uit de positie.
// Snelheid staat als VelocityZ in het pakket (rijrichting), zonder slip: de echte zijwaartse snelheid is onbekend.
// Byte 323 (opvulling) = 'M': zo weet ModLab dat het pakket van het menu komt en niet van de game.
const size_t DO_SIZE = 324;
const uint8_t DO_MARK = 'M';
volatile bool g_dataout_on = true;
int g_dataout_port = 5685;

struct DoSample
{
    double t = 0;   // seconden
    bool pos_ok = false;
    float x = 0, y = 0, z = 0;
    bool rpm_ok = false, speed_ok = false;
    float rpm = 0, speed = 0; // speed in m/s
};

struct DoFrame
{
    uint32_t ms = 0;
    float rpm = 0, x = 0, y = 0, z = 0, speed = 0, vel_y = 0, yaw = 0, yaw_rate = 0, acc_long = 0, acc_lat = 0, dist = 0;
};

struct DoState
{
    std::vector<DoSample> hist; // laatste ~0,5 s posities
    bool have_dir = false;
    float yaw = 0, yaw_rate = 0, speed = 0, acc_long = 0, dist = 0;
    double last_t = 0;
};

float wrap_pi(float a)
{
    while (a > 3.14159265f)
        a -= 6.2831853f;
    while (a < -3.14159265f)
        a += 6.2831853f;
    return a;
}

// Eén stap: nieuwe meting -> afgeleide waarden. false zolang er geen positie is.
bool dataout_step(DoState &st, const DoSample &s, DoFrame &f)
{
    if (!s.pos_ok || !std::isfinite(s.x) || !std::isfinite(s.y) || !std::isfinite(s.z))
        return false;
    if (!st.hist.empty())
    {
        const DoSample &p = st.hist.back();
        double dt = s.t - p.t;
        float dx = s.x - p.x, dy = s.y - p.y, dz = s.z - p.z;
        float step = sqrtf(dx * dx + dy * dy + dz * dz);
        if (dt <= 0 || step > 100.0f + 150.0f * (float)dt) // teleport of laadscherm: opnieuw beginnen, geen afstand
        {
            st.hist.clear();
            st.speed = st.acc_long = st.yaw_rate = 0;
        }
        else
            st.dist += step;
    }
    st.hist.push_back(s);
    while (st.hist.size() > 2 && s.t - st.hist[1].t >= 0.2)
        st.hist.erase(st.hist.begin());
    const DoSample &o = st.hist.front();
    double dt = s.t - o.t;
    float vx = 0, vy = 0, vz = 0;
    if (dt >= 0.05)
    {
        vx = (float)((s.x - o.x) / dt);
        vy = (float)((s.y - o.y) / dt);
        vz = (float)((s.z - o.z) / dt);
    }
    float hspeed = sqrtf(vx * vx + vz * vz);
    float speed = s.speed_ok && std::isfinite(s.speed) ? fabsf(s.speed) : sqrtf(hspeed * hspeed + vy * vy);
    double sdt = st.last_t > 0 ? s.t - st.last_t : 0;
    if (sdt > 0 && sdt < 1)
    {
        float a = (float)((speed - st.speed) / sdt);
        st.acc_long += 0.3f * (a - st.acc_long);
    }
    if (hspeed > 1.0f)
    {
        float yaw = atan2f(vx, vz);
        if (st.have_dir && sdt > 0 && sdt < 1)
        {
            float r = wrap_pi(yaw - st.yaw) / (float)sdt;
            st.yaw_rate += 0.3f * (r - st.yaw_rate);
        }
        st.yaw = yaw;
        st.have_dir = true;
    }
    else
        st.yaw_rate = 0;
    st.speed = speed;
    st.last_t = s.t;
    f.ms = (uint32_t)(s.t * 1000.0);
    f.rpm = s.rpm_ok && std::isfinite(s.rpm) ? s.rpm : 0;
    f.x = s.x;
    f.y = s.y;
    f.z = s.z;
    f.speed = speed;
    f.vel_y = vy;
    f.yaw = st.yaw;
    f.yaw_rate = st.yaw_rate;
    f.acc_long = st.acc_long;
    f.acc_lat = speed * st.yaw_rate;
    f.dist = st.dist;
    return true;
}

// Data Out-pakket (little-endian, zoals de game het stuurt); alles wat het menu niet kent blijft 0.
void dataout_pack(const DoFrame &f, uint8_t out[DO_SIZE])
{
    memset(out, 0, DO_SIZE);
    auto put_i = [&](size_t o, int32_t v) { memcpy(out + o, &v, 4); };
    auto put_u = [&](size_t o, uint32_t v) { memcpy(out + o, &v, 4); };
    auto put_f = [&](size_t o, float v) { memcpy(out + o, &v, 4); };
    put_i(0, 1);            // IsRaceOn
    put_u(4, f.ms);         // TimestampMS
    put_f(16, f.rpm);       // CurrentEngineRpm
    put_f(20, f.acc_lat);   // AccelerationX (dwars)
    put_f(28, f.acc_long);  // AccelerationZ (lengte)
    put_f(36, f.vel_y);     // VelocityY
    put_f(40, f.speed);     // VelocityZ (rijrichting)
    put_f(48, f.yaw_rate);  // AngularVelocityY
    put_f(56, f.yaw);       // Yaw
    put_f(244, f.x);        // PositionX
    put_f(248, f.y);        // PositionY
    put_f(252, f.z);        // PositionZ
    put_f(256, f.speed);    // Speed
    put_f(292, f.dist);     // DistanceTraveled
    out[DO_SIZE - 1] = DO_MARK;
}

// "http://host:poort/pad" -> "host" (IPv6 tussen [] niet ondersteund: ModLab heeft een IPv4-adres of naam).
std::string url_host(const std::string &url)
{
    size_t s = url.find("://");
    s = s == std::string::npos ? 0 : s + 3;
    size_t e = url.find_first_of(":/?#", s);
    return url.substr(s, e == std::string::npos ? std::string::npos : e - s);
}

Lock g_do_lock;
std::string g_do_msg;
unsigned long g_do_sent = 0;
bool g_do_rpm = false, g_do_speed = false;

void do_status(const std::string &m)
{
    Guard g(g_do_lock);
    g_do_msg = m;
}

// Huidige waarden uit de gevonden adressen (positie, RPM, snelheid).
DoSample sample_now(double t)
{
    DoSample s;
    s.t = t;
    Guard g(g_data_lock);
    float v[3];
    Entry *e = find_entry(K_POS);
    if (e && rd(e->addr, v, 12))
    {
        s.pos_ok = true;
        s.x = v[0];
        s.y = v[1];
        s.z = v[2];
    }
    if ((e = find_entry(K_RPM)) && rd(e->addr, v, 4))
    {
        s.rpm_ok = true;
        s.rpm = v[0];
    }
    if ((e = find_entry(K_SPEED)) && rd(e->addr, v, 4))
    {
        s.speed_ok = true;
        s.speed = v[0];
    }
    return s;
}

#ifdef _WIN32
DWORD WINAPI dataout_thread(LPVOID)
{
    WSADATA wsa;
    if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0)
    {
        do_status(tr("netwerk (Winsock) niet beschikbaar", "network (Winsock) not available"));
        return 0;
    }
    SOCKET sock = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    sockaddr_in to{};
    std::string host;
    DWORD resolved_at = 0;
    bool have_to = false;
    DoState st;
    LARGE_INTEGER freq, now;
    QueryPerformanceFrequency(&freq);
    for (;;)
    {
        if (!g_dataout_on || g_url.empty() || sock == INVALID_SOCKET)
        {
            Sleep(250);
            continue;
        }
        std::string h = url_host(g_url);
        if (h != host || GetTickCount() - resolved_at > 60000) // naam elke minuut opnieuw opzoeken
        {
            host = h;
            resolved_at = GetTickCount();
            have_to = false;
            addrinfo hints{}, *res = nullptr;
            hints.ai_family = AF_INET;
            hints.ai_socktype = SOCK_DGRAM;
            if (getaddrinfo(h.c_str(), nullptr, &hints, &res) == 0 && res)
            {
                to = *(sockaddr_in *)res->ai_addr;
                to.sin_port = htons((u_short)g_dataout_port);
                have_to = true;
                freeaddrinfo(res);
            }
            else
                do_status(tr("ModLab-adres niet gevonden: ", "ModLab address not found: ") + h);
        }
        QueryPerformanceCounter(&now);
        DoSample s = sample_now((double)now.QuadPart / (double)freq.QuadPart);
        DoFrame f;
        if (!dataout_step(st, s, f))
        {
            do_status(tr("wacht op de positie (Zoeker)", "waiting for the position (Finder)"));
            Sleep(250);
            continue;
        }
        if (have_to)
        {
            uint8_t pkt[DO_SIZE];
            dataout_pack(f, pkt);
            bool ok = sendto(sock, (const char *)pkt, (int)DO_SIZE, 0, (const sockaddr *)&to, sizeof(to)) == (int)DO_SIZE;
            Guard g(g_do_lock);
            if (ok)
                ++g_do_sent;
            g_do_rpm = s.rpm_ok;
            g_do_speed = s.speed_ok;
            char b[96];
            snprintf(b, sizeof(b), "%s %s:%d", ok ? tr("stuurt naar", "sending to") : tr("versturen mislukt naar", "sending failed to"),
                     host.c_str(), g_dataout_port);
            g_do_msg = b;
        }
        Sleep(33); // ~30 pakketten per seconde
    }
}
#endif

void dataout_ui()
{
    ImGui::SeparatorText(tr("ModLab-telemetrie", "ModLab telemetry"));
    bool on = g_dataout_on;
    if (ImGui::Checkbox(tr("Eigen telemetrie naar ModLab sturen (Data Out-formaat)", "Send own telemetry to ModLab (Data Out format)"), &on))
        g_dataout_on = on;
    std::string m;
    unsigned long n;
    bool rpm, speed;
    {
        Guard g(g_do_lock);
        m = g_do_msg;
        n = g_do_sent;
        rpm = g_do_rpm;
        speed = g_do_speed;
    }
    if (!on)
        return;
    ImGui::Text("%s   %s: %lu", m.empty() ? "-" : m.c_str(), tr("pakketten", "packets"), n);
    ImGui::Text("%s: %s   RPM: %s   %s: %s", tr("positie", "position"), n ? tr("adres", "address") : "-",
                rpm ? tr("adres", "address") : tr("ontbreekt (0)", "missing (0)"), tr("snelheid", "speed"),
                speed ? tr("adres", "address") : tr("berekend", "calculated"));
    ImGui::TextDisabled("%s", tr("Voor als FH6 zelf geen Data Out stuurt. Stuurt de game wel Data Out, dan gebruikt ModLab die.",
                                 "For when FH6 sends no Data Out itself. If the game does send Data Out, ModLab uses that."));
}

// ------------------------------------------------------------------------------------------------ audio-opname
// Gedeeld met het GTA-menu: ../common/modlab_audio_rec.h. Hier alleen welke telemetrie in de CSV komt.
#include "../common/modlab_audio_rec.h"

std::string fh6_rec_row(double t)
{
    static DoState st;
    static double last = -1;
    if (t < last) // nieuwe opname
        st = DoState();
    last = t;
    DoSample s = sample_now(t);
    DoFrame f;
    bool ok = dataout_step(st, s, f);
    Tele tl = tele();
    bool game = tl.ok && !tl.menu && tl.status != "ref";
    char b[256];
    snprintf(b, sizeof(b), "%d,%.2f,%.2f,%.2f,%.3f,%d,%.1f,%.4f,%.3f,%.3f,%.1f,%d,%.1f,%.3f,%d", ok ? 1 : 0, f.x, f.y, f.z,
             f.speed, s.rpm_ok ? 1 : 0, f.rpm, f.yaw, f.acc_long, f.acc_lat, f.dist, game ? 1 : 0, game ? tl.rpm : 0.0,
             game ? tl.speed : 0.0, game ? tl.gear : 0);
    return b;
}
const bool g_fh6_rec_init = (g_rec_csv_header = "pos_ok,x,y,z,speed,rpm_ok,rpm,yaw,acc_long,acc_lat,dist,game_tele,game_rpm,game_speed,gear",
                             g_rec_row = fh6_rec_row, true);

// ------------------------------------------------------------------------------------------------ ModLab-gegevens
// Formaat: version <v> | lang nl|en | key <vk> | url <http://modlab:poort> | ack 0|1
void load_data()
{
    g_error.clear();
    FILE *f = _wfopen(side_path(L"modlab-fh6-menu.txt").c_str(), L"rb");
    if (!f)
    {
        g_error = "modlab-fh6-menu.txt ontbreekt: installeer het menu via ModLab (FH6 -> FH6 Menu).";
        return;
    }
    char buf[1024];
    while (fgets(buf, sizeof(buf), f))
    {
        std::string line(buf);
        while (!line.empty() && (line.back() == '\n' || line.back() == '\r'))
            line.pop_back();
        if (line.size() >= 3 && (unsigned char)line[0] == 0xEF && (unsigned char)line[1] == 0xBB)
            line = line.substr(3);
        auto t = split_tabs(line);
        auto at = [&](size_t i) { return i < t.size() ? t[i] : std::string(); };
        if (t[0] == "version") g_version = at(1);
        else if (t[0] == "lang") g_lang = at(1) == "en" ? "en" : "nl";
        else if (t[0] == "key") { UINT k = (UINT)strtoul(at(1).c_str(), nullptr, 10); if (k > 0 && k < 256) g_key = k; }
        else if (t[0] == "url") { g_url = at(1); while (!g_url.empty() && g_url.back() == '/') g_url.pop_back(); }
        else if (t[0] == "ack") g_ack = at(1) == "1";
        else if (t[0] == "dataout") g_dataout_on = at(1) != "0";
        else if (t[0] == "dataout_port") { unsigned long p = strtoul(at(1).c_str(), nullptr, 10); if (p > 0 && p < 65536) g_dataout_port = (int)p; }
    }
    fclose(f);
}

// ------------------------------------------------------------------------------------------------ UI
char g_locname[48] = "";
char g_newname[48] = "";

void teleport(float x, float y, float z)
{
    Guard g(g_data_lock);
    Entry *e = find_entry(K_POS);
    if (!e)
        return;
    float v[3] = {x, y, z};
    wr(e->addr, v, 12);
}

void tab_live()
{
    Tele t = tele();
    std::string err;
    {
        Guard g(g_tele_lock);
        err = g_tele_err;
    }
    ImGui::Text("ModLab: %s", g_url.empty() ? "-" : g_url.c_str());
    dataout_ui();
    rec_ui();
    ImGui::Separator();
    if (!t.ok)
    {
        ImGui::TextColored(ImVec4(1, 0.6f, 0.25f, 1), "%s", err.empty() ? tr("wachten op telemetrie...", "waiting for telemetry...") : err.c_str());
        return;
    }
    ImGui::Text("%s: %s (#%d)", tr("Auto", "Car"), t.car.empty() ? "?" : t.car.c_str(), t.ordinal);
    ImGui::Text("RPM: %.0f   %s: %d   %s: %.0f km/h", t.rpm, tr("versnelling", "gear"), t.gear, tr("snelheid", "speed"), t.speed * 3.6);
    ImGui::Text("%s: %.1f  %.1f  %.1f", tr("positie", "position"), t.x, t.y, t.z);
    ImGui::TextDisabled("%s", tr("Bron: Data Out van FH6 via ModLab. De audio-info per auto staat in ModLab (FH6 Audio).",
                                 "Source: FH6 Data Out via ModLab. Audio info per car is in ModLab (FH6 Audio)."));
}

void tab_teleport()
{
    bool have;
    {
        Guard g(g_data_lock);
        have = find_entry(K_POS) != nullptr;
    }
    if (!have)
    {
        ImGui::TextWrapped("%s", tr("Nog geen positie-adres. Ga naar 'Zoeker' en kies 'Positie automatisch zoeken'.",
                                    "No position address yet. Go to 'Finder' and choose 'Find position automatically'."));
        return;
    }
    Tele t = tele();
    if (ImGui::Button(tr("5 m omhoog (los komen)", "Up 5 m (get unstuck)")) && t.ok)
        teleport((float)t.x, (float)t.y + 5, (float)t.z);
    ImGui::SetNextItemWidth(200);
    ImGui::InputText(tr("Naam", "Name"), g_locname, sizeof(g_locname));
    ImGui::SameLine();
    if (ImGui::Button(tr("Huidige plek bewaren", "Save current spot")) && t.ok)
    {
        {
            Guard g(g_data_lock);
            g_locs.push_back({g_locname[0] ? g_locname : "plek", (float)t.x, (float)t.y, (float)t.z});
        }
        g_locname[0] = 0;
        save_found();
    }
    ImGui::Separator();
    std::vector<Loc> locs;
    {
        Guard g(g_data_lock);
        locs = g_locs;
    }
    int del = -1;
    for (size_t i = 0; i < locs.size(); ++i)
    {
        ImGui::PushID((int)i);
        if (ImGui::SmallButton(tr("Ga", "Go")))
            teleport(locs[i].x, locs[i].y + 1.0f, locs[i].z);
        ImGui::SameLine();
        if (ImGui::SmallButton("x"))
            del = (int)i;
        ImGui::SameLine();
        ImGui::Text("%s  (%.0f, %.0f, %.0f)", locs[i].name.c_str(), locs[i].x, locs[i].y, locs[i].z);
        ImGui::PopID();
    }
    if (del >= 0)
    {
        {
            Guard g(g_data_lock);
            if (del < (int)g_locs.size())
                g_locs.erase(g_locs.begin() + del);
        }
        save_found();
    }
}

void start_search(int kind)
{
    {
        Guard g(g_s_lock);
        if (g_s.running)
            return;
        g_s.kind = kind;
        g_s.cand.clear();
        g_s.auto_refine = kind <= K_SPEED;
        g_s.auto_test = kind <= K_SPEED;
        g_s.msg.clear();
    }
    InterlockedExchange(&g_cmd, C_FIRST);
}

void notele_ui(); // positie zonder telemetrie (verderop)

void tab_finder()
{
    Search s;
    size_t ncand = 0;
    {
        Guard g(g_s_lock);
        s.kind = g_s.kind;
        s.running = g_s.running;
        s.progress = g_s.progress;
        s.msg = g_s.msg;
        s.rounds = g_s.rounds;
        s.auto_refine = g_s.auto_refine;
        s.pscan = g_s.pscan;
        ncand = g_s.cand.size();
        s.cand.assign(g_s.cand.begin(), g_s.cand.begin() + std::min<size_t>(g_s.cand.size(), 20));
        s.chains = g_s.chains;
    }
    ImGui::TextWrapped("%s", tr("Automatisch: het menu vergelijkt het geheugen met de telemetrie van ModLab. Positie: sta stil, "
                                "klik, rij daarna een paar keer ergens anders heen en stop; het menu verfijnt en test zelf "
                                "(de auto gaat dan even 15 m omhoog). RPM/snelheid: klik en rij gewoon; na genoeg rondes "
                                "wordt het adres opgeslagen. Daarna zoekt het menu zelf een pointerketen.",
                                "Automatic: the menu compares memory with ModLab's telemetry. Position: stand still, click, then "
                                "drive somewhere else and stop a few times; the menu refines and tests by itself (the car "
                                "briefly goes up 15 m). RPM/speed: click and just drive; after enough rounds the address is "
                                "saved. Then the menu looks for a pointer chain by itself."));
    ImGui::BeginDisabled(s.running);
    if (ImGui::Button(tr("Positie automatisch zoeken", "Find position automatically")))
        start_search(K_POS);
    ImGui::SameLine();
    if (ImGui::Button(tr("RPM zoeken", "Find RPM")))
        start_search(K_RPM);
    ImGui::SameLine();
    if (ImGui::Button(tr("Snelheid zoeken", "Find speed")))
        start_search(K_SPEED);
    ImGui::EndDisabled();
    notele_ui();

    ImGui::SeparatorText(tr("Eigen zoekopdracht", "Custom search"));
    ImGui::TextWrapped("%s", tr("Voor waarden die niet in de telemetrie zitten (bv. tijd van de dag): zoek de waarde, "
                                "verander ze in de game, vul de nieuwe waarde in en klik 'Volgende'.",
                                "For values not in the telemetry (e.g. time of day): search the value, change it in the "
                                "game, enter the new value and click 'Next'."));
    {
        Guard g(g_s_lock);
        ImGui::RadioButton("float", &g_s.ctype, K_FLOAT);
        ImGui::SameLine();
        ImGui::RadioButton("int", &g_s.ctype, K_INT);
        ImGui::SameLine();
        ImGui::SetNextItemWidth(120);
        ImGui::InputFloat(tr("waarde", "value"), &g_s.cval);
        ImGui::SameLine();
        ImGui::SetNextItemWidth(90);
        ImGui::InputFloat(tr("marge", "tolerance"), &g_s.ctol);
    }
    ImGui::BeginDisabled(s.running);
    if (ImGui::Button(tr("Eerste zoekopdracht", "First search")))
    {
        {
            Guard g(g_s_lock);
            g_s.auto_refine = g_s.auto_test = false;
            g_s.kind = g_s.ctype;
        }
        InterlockedExchange(&g_cmd, C_FIRST);
    }
    ImGui::SameLine();
    if (ImGui::Button(tr("Volgende", "Next")) && s.kind >= 0)
        InterlockedExchange(&g_cmd, C_NEXT);
    ImGui::EndDisabled();

    ImGui::Separator();
    if (s.running)
        ImGui::ProgressBar(s.progress, ImVec2(-1, 0), s.pscan ? tr("pointerscan", "pointer scan") : nullptr);
    if (!s.msg.empty())
        ImGui::TextWrapped("%s", s.msg.c_str());
    if (s.kind >= 0)
        ImGui::Text("%s: %s   %s: %zu   %s: %d", tr("zoekt", "searching"), kind_id[s.kind], tr("kandidaten", "candidates"),
                    ncand, tr("rondes", "rounds"), s.rounds);
    if (s.kind == K_POS && ncand > 0 && ncand <= 64 && !s.running)
    {
        if (ImGui::Button(tr("Nu testen (auto gaat 15 m omhoog)", "Test now (car goes up 15 m)")))
            InterlockedExchange(&g_cmd, C_TEST);
    }
    if (ncand > 0 && ncand <= 20 && s.kind >= K_FLOAT)
    {
        ImGui::SetNextItemWidth(200);
        ImGui::InputText(tr("naam", "name"), g_newname, sizeof(g_newname));
        for (size_t i = 0; i < s.cand.size(); ++i)
        {
            ImGui::PushID((int)i);
            float f = 0;
            int32_t v = 0;
            rd(s.cand[i], &f, 4);
            rd(s.cand[i], &v, 4);
            ImGui::Text("%016llX  %s %.3f  int %d", (unsigned long long)s.cand[i], tr("float", "float"), f, v);
            ImGui::SameLine();
            if (ImGui::SmallButton(tr("Bewaren + pointerscan", "Keep + pointer scan")))
            {
                {
                    Guard g(g_data_lock);
                    Entry e;
                    e.name = g_newname[0] ? g_newname : "waarde";
                    e.kind = s.kind;
                    e.addr = s.cand[i];
                    e.fval = f;
                    e.ival = v;
                    g_entries.push_back(e);
                }
                {
                    Guard g(g_s_lock);
                    g_s.target = s.cand[i];
                }
                g_newname[0] = 0;
                InterlockedExchange(&g_cmd, C_PSCAN);
            }
            ImGui::PopID();
        }
    }
    if (!s.chains.empty())
    {
        ImGui::SeparatorText(tr("Pointerketens", "Pointer chains"));
        for (size_t i = 0; i < s.chains.size() && i < 8; ++i)
            ImGui::TextDisabled("%s", chain_text(s.chains[i]).c_str());
    }
}

void tab_values()
{
    bool save = false;
    {
    Guard g(g_data_lock);
    if (g_entries.empty())
    {
        ImGui::TextWrapped("%s", tr("Nog niets gevonden. Gebruik de Zoeker.", "Nothing found yet. Use the Finder."));
        return;
    }
    int del = -1;
    for (size_t i = 0; i < g_entries.size(); ++i)
    {
        auto &e = g_entries[i];
        ImGui::PushID((int)i);
        ImGui::SeparatorText(e.name.c_str());
        if (!e.addr)
            ImGui::TextColored(ImVec4(1, 0.6f, 0.25f, 1), "%s", tr("niet gevonden in deze sessie (keten klopt niet meer?)",
                                                                   "not found this session (chain no longer valid?)"));
        else if (e.kind == K_POS || e.kind == K_CAM)
        {
            float v[3] = {};
            rd(e.addr, v, 12);
            ImGui::Text("%.2f  %.2f  %.2f", v[0], v[1], v[2]);
        }
        else if (e.kind == K_INT)
        {
            int32_t cur = 0;
            rd(e.addr, &cur, 4);
            ImGui::Text("%s: %d", tr("nu", "now"), cur);
            ImGui::SetNextItemWidth(120);
            ImGui::InputInt(tr("zet op", "set to"), &e.ival);
            ImGui::SameLine();
            if (ImGui::SmallButton(tr("Schrijven", "Write")))
                wr(e.addr, &e.ival, 4);
            ImGui::SameLine();
            ImGui::Checkbox(tr("bevriezen", "freeze"), &e.freeze);
        }
        else
        {
            float cur = 0;
            rd(e.addr, &cur, 4);
            ImGui::Text("%s: %.3f", tr("nu", "now"), cur);
            if (e.kind == K_FLOAT)
            {
                ImGui::SetNextItemWidth(120);
                ImGui::InputFloat(tr("zet op", "set to"), &e.fval);
                ImGui::SameLine();
                if (ImGui::SmallButton(tr("Schrijven", "Write")))
                    wr(e.addr, &e.fval, 4);
                ImGui::SameLine();
                ImGui::Checkbox(tr("bevriezen", "freeze"), &e.freeze);
            }
        }
        ImGui::TextDisabled("%s", e.chains.empty() ? tr("geen pointerketen (alleen deze sessie)", "no pointer chain (this session only)")
                                                   : chain_text(e.chains[0]).c_str());
        if (ImGui::SmallButton(tr("Verwijderen", "Remove")))
            del = (int)i;
        ImGui::PopID();
    }
    if (del >= 0)
        g_entries.erase(g_entries.begin() + del);
    ImGui::Separator();
    save = ImGui::Button(tr("Opslaan", "Save"));
    ImGui::SameLine();
    ImGui::TextDisabled("%s", g_found_msg.c_str());
    }
    if (save)
        save_found(); // neemt het slot zelf
}

void tab_info()
{
    ImGui::Text("ModLab FH6 menu %s", g_version.c_str());
    ImGui::Text("%s: %s", tr("Gameversie (exe)", "Game version (exe)"), g_exe_id.c_str());
    ImGui::TextWrapped("%s", tr("Alleen offline gebruiken. Wat je in het geheugen verandert kan de game laten crashen; "
                                "credits, auto's en garage zitten bewust niet in dit menu. Na een game-update kloppen "
                                "adressen vaak niet meer: de Zoeker vindt ze opnieuw.",
                                "Offline use only. Changing memory can crash the game; credits, cars and garage are "
                                "deliberately not in this menu. After a game update addresses are often wrong: the Finder "
                                "finds them again."));
    if (ImGui::Button(tr("Opnieuw laden", "Reload")))
    {
        load_data();
        load_found();
    }
}


// ------------------------------------------------------------------------------------------------ camera zoeken
// De camera (vrije camera van de Drone-modus) staat ergens in het geheugen als 3 floats x, y, z vlak bij de auto.
// Eerste ronde: alle drietallen binnen CAM_RADIUS meter van de auto. Daarna verfijnt de speler: drone omhoog vliegen
// -> 'hoger', omlaag -> 'lager', stilhangen -> 'gelijk'. Elke ronde houdt alleen de kandidaten die zo veranderden.
// Testen: een kandidaat 2 s lang 30 m hoger zetten (elk beeld schrijven); springt het beeld, dan is het de camera.
const float CAM_RADIUS = 250.0f;
const size_t CAM_MAX = 2000000;
struct CamCand
{
    uintptr_t a;
    float v[3];
};
Lock g_cam_lock;
std::vector<CamCand> g_cam;      // kandidaten met de waarde van de vorige ronde
int g_cam_rounds = 0;
std::string g_cam_msg;
volatile LONG g_cam_busy = 0;
uintptr_t g_cam_test = 0;        // kandidaat die nu getest wordt (elk beeld +30 m)
float g_cam_test_v[3] = {};
DWORD g_cam_test_until = 0;

void cmsg(const std::string &m)
{
    Guard g(g_cam_lock);
    g_cam_msg = m;
}

// Referentie: de positie van de auto (gevonden adres, anders de telemetrie).
// Laatste geldige positie: een kopie van de positie (referentie) kan in de Drone-modus of in menu's op 0 springen.
// De auto staat dan stil, dus de laatste geldige waarde klopt nog.
float g_car_last[3] = {};
bool g_car_have = false;

bool car_valid(const float v[3])
{
    return std::isfinite(v[0]) && std::isfinite(v[1]) && std::isfinite(v[2]) && (fabsf(v[0]) > 1 || fabsf(v[2]) > 1) &&
           fabsf(v[0]) < 50000 && fabsf(v[2]) < 50000;
}

// Elk beeld (on_present): de laatste geldige positie bijhouden.
void car_cache_tick()
{
    uintptr_t a;
    {
        Guard g(g_data_lock);
        Entry *e = find_entry(K_POS);
        a = e ? e->addr : 0;
    }
    float v[3];
    if (a && rd(a, v, 12) && car_valid(v))
        memcpy(g_car_last, v, 12), g_car_have = true;
}

bool car_pos(float out[3])
{
    {
        Guard g(g_data_lock);
        Entry *e = find_entry(K_POS);
        if (e && rd(e->addr, out, 12) && car_valid(out))
        {
            memcpy(g_car_last, out, 12), g_car_have = true;
            return true;
        }
    }
    if (g_car_have)
    {
        memcpy(out, g_car_last, 12);
        return true;
    }
    Tele t = tele();
    if (!t.ok)
        return false;
    out[0] = (float)t.x, out[1] = (float)t.y, out[2] = (float)t.z;
    return true;
}

DWORD WINAPI cam_first_thread(LPVOID)
{
    float ref[3];
    if (!car_pos(ref))
    {
        cmsg(tr("eerst de positie van de auto vinden (Zoeker)", "find the car position first (Finder)"));
        InterlockedExchange(&g_cam_busy, 0);
        return 0;
    }
    uintptr_t car = 0;
    {
        Guard g(g_data_lock);
        Entry *e = find_entry(K_POS);
        if (e)
            car = e->addr;
    }
    std::vector<CamCand> out;
    std::vector<uint8_t> buf(4 << 20);
    bool full = false;
    for (auto &r : regions())
    {
        for (size_t off = 0; off < r.size && !full; off += buf.size())
        {
            size_t n = std::min(buf.size(), r.size - off);
            if (!rd(r.base + off, buf.data(), n))
                continue;
            for (size_t i = 0; i + 12 <= n; i += 4)
            {
                float v[3];
                memcpy(v, buf.data() + i, 12);
                float dx = v[0] - ref[0], dy = v[1] - ref[1], dz = v[2] - ref[2];
                if (!(fabs(dx) < CAM_RADIUS && fabs(dy) < CAM_RADIUS && fabs(dz) < CAM_RADIUS))
                    continue;
                if (fabs(dx) + fabs(dy) + fabs(dz) < 0.05f) // de auto zelf (en kopieën ervan)
                    continue;
                uintptr_t a = r.base + off + i;
                if (car && a >= car - 16 && a <= car + 16)
                    continue;
                out.push_back({a, {v[0], v[1], v[2]}});
                if (out.size() >= CAM_MAX)
                {
                    full = true;
                    break;
                }
            }
        }
        if (full)
            break;
    }
    char b[200];
    snprintf(b, sizeof(b), "%s: %zu%s", tr("camera-kandidaten", "camera candidates"), out.size(),
             full ? tr(" (maximum bereikt)", " (limit reached)") : "");
    {
        Guard g(g_cam_lock);
        g_cam.swap(out);
        g_cam_rounds = 1;
        g_cam_msg = b;
    }
    InterlockedExchange(&g_cam_busy, 0);
    return 0;
}

// mode: 1 = hoger (y), -1 = lager, 0 = gelijk
DWORD WINAPI cam_next_thread(LPVOID arg)
{
    int mode = (int)(intptr_t)arg;
    std::vector<CamCand> cand;
    {
        Guard g(g_cam_lock);
        cand = g_cam;
    }
    std::vector<CamCand> keep;
    for (auto &c : cand)
    {
        float v[3];
        if (!rd(c.a, v, 12) || !std::isfinite(v[0]) || !std::isfinite(v[1]) || !std::isfinite(v[2]))
            continue;
        float dy = v[1] - c.v[1];
        float moved = fabs(v[0] - c.v[0]) + fabs(dy) + fabs(v[2] - c.v[2]);
        bool ok = mode > 0 ? dy > 0.5f : mode < 0 ? dy < -0.5f : moved < 0.05f;
        if (ok)
            keep.push_back({c.a, {v[0], v[1], v[2]}});
    }
    char b[160];
    {
        Guard g(g_cam_lock);
        g_cam.swap(keep);
        g_cam_rounds++;
        snprintf(b, sizeof(b), "%s %d: %zu %s", tr("ronde", "round"), g_cam_rounds, g_cam.size(), tr("kandidaten", "candidates"));
        g_cam_msg = b;
    }
    InterlockedExchange(&g_cam_busy, 0);
    return 0;
}

void cam_run(LPTHREAD_START_ROUTINE fn, int mode)
{
    if (InterlockedExchange(&g_cam_busy, 1) == 0)
    {
        cmsg(tr("bezig...", "working..."));
        CreateThread(nullptr, 0, fn, (LPVOID)(intptr_t)mode, 0, nullptr);
    }
}

void use_as_camera(uintptr_t a)
{
    {
        Guard g(g_data_lock);
        Entry *found = nullptr;
        for (auto &e : g_entries)
            if (e.kind == K_CAM)
                found = &e;
        if (!found)
        {
            g_entries.push_back(Entry());
            found = &g_entries.back();
            found->name = tr("Camera", "Camera");
            found->kind = K_CAM;
        }
        found->addr = a;
        found->chains.clear();
    }
    {
        Guard g(g_s_lock);
        g_s.target = a;
    }
    InterlockedExchange(&g_cmd, C_PSCAN); // pointerketen zoeken: dan werkt de camera ook na een herstart
    cmsg(tr("camera ingesteld; de pointerscan in de Zoeker bewaart hem voor deze gameversie",
            "camera set; the pointer scan in the Finder keeps it for this game version"));
}

uintptr_t cam_addr()
{
    Guard g(g_data_lock);
    for (auto &e : g_entries)
        if (e.kind == K_CAM && e.addr)
            return e.addr;
    return 0;
}

uintptr_t pos_addr()
{
    Guard g(g_data_lock);
    Entry *e = find_entry(K_POS);
    return e ? e->addr : 0;
}

// ------------------------------------------------------------------------------------------------ positie zonder telemetrie
// Voor builds die geen Data Out sturen. Zelfde idee als de camera: eerst alle drietallen die op een wereldpositie lijken
// (stilstaan), daarna verfijnt de speler: een stuk rijden en stoppen -> 'Bewogen' (x/z minstens 10 m veranderd),
// blijven staan -> 'Stilgestaan' (niets veranderd). Bij hoogstens NT_TEST kandidaten testen in helften: de helft 1,5 s
// lang elk beeld 15 m hoger zetten; de speler zegt of de auto omhoog ging. Eén kandidaat over en 'ja' -> positie
// opslaan en pointerscan.
const size_t NT_MAX = 12000000; // 16 bytes per kandidaat: hoogstens ~190 MB, alleen tijdens het zoeken
const size_t NT_TEST = 64;
const DWORD NT_TEST_MS = 1500;
struct NtCand
{
    uintptr_t a;
    float x, z;
};
Lock g_nt_lock;
std::vector<NtCand> g_nt;
int g_nt_rounds = 0;
std::string g_nt_msg;
volatile LONG g_nt_busy = 0;
volatile float g_nt_progress = -1; // voortgang van de eerste zoekopdracht (0..1), -1 = geen
// test: deze adressen worden tot g_nt_test_until elk beeld 15 m hoger gezet, daarna de oude waarden terug
std::vector<uintptr_t> g_nt_test;
std::vector<float> g_nt_test_old; // 3 floats per adres
DWORD g_nt_test_until = 0;
bool g_nt_asking = false; // wacht op 'ja'/'nee' van de speler
std::vector<NtCand> g_nt_last; // kandidaten bij het begin van de test (kopieën van de positie)

void ntmsg(const std::string &m)
{
    Guard g(g_nt_lock);
    g_nt_msg = m;
}

bool nt_plausible(const float v[3])
{
    if (!std::isfinite(v[0]) || !std::isfinite(v[1]) || !std::isfinite(v[2]))
        return false;
    float ax = fabsf(v[0]), az = fabsf(v[2]);
    return ax > 1 && ax < 15000 && az > 1 && az < 15000 && v[1] > -300 && v[1] < 3000 &&
           v[0] != floorf(v[0]) && v[2] != floorf(v[2]); // gehele getallen zijn bijna nooit een positie
}

DWORD WINAPI nt_first_thread(LPVOID)
{
    std::vector<NtCand> out;
    std::vector<uint8_t> buf(4 << 20);
    bool full = false;
    auto rs = regions();
    size_t total = 0, done = 0;
    for (auto &r : rs)
        total += r.size;
    g_nt_progress = 0;
    for (auto &r : rs)
    {
        for (size_t off = 0; off < r.size && !full; off += buf.size())
        {
            size_t n = std::min(buf.size(), r.size - off);
            if (!rd(r.base + off, buf.data(), n))
                continue;
            for (size_t i = 0; i + 12 <= n; i += 4)
            {
                float v[3];
                memcpy(v, buf.data() + i, 12);
                if (!nt_plausible(v))
                    continue;
                out.push_back({r.base + off + i, v[0], v[2]});
                if (out.size() >= NT_MAX)
                {
                    full = true;
                    break;
                }
            }
            done += n;
            g_nt_progress = total ? (float)done / total : 1.0f;
        }
        if (full)
            break;
    }
    char b[220];
    snprintf(b, sizeof(b), "%s: %zu%s", tr("kandidaten", "candidates"), out.size(),
             full ? tr(" (maximum bereikt: begin opnieuw op een andere plek)", " (limit reached: start again somewhere else)") : "");
    {
        Guard g(g_nt_lock);
        g_nt.swap(out);
        g_nt_rounds = 1;
        g_nt_asking = false;
        g_nt_last.clear();
        g_nt_msg = b;
    }
    g_nt_progress = -1;
    InterlockedExchange(&g_nt_busy, 0);
    return 0;
}

// Na 'bewogen': de auto en alles wat aan de auto vastzit (kopieën, wielen, camera, geluid) is over dezelfde afstand
// in dezelfde richting verplaatst; ander verkeer niet. Houd alleen de grootste groep met dezelfde verplaatsing (vakjes
// van 2 m, met de buren erbij), binnen 3 m van het gemiddelde van die groep.
void nt_mode_filter(std::vector<NtCand> &keep, const std::vector<float> &disp)
{
    std::unordered_map<int64_t, uint32_t> bins;
    auto key = [](int bx, int bz) { return ((int64_t)bx << 32) ^ (uint32_t)bz; };
    for (size_t i = 0; i < keep.size(); ++i)
        bins[key((int)floorf(disp[i * 2] / 2), (int)floorf(disp[i * 2 + 1] / 2))]++;
    int64_t best = 0;
    uint32_t best_n = 0;
    int bbx = 0, bbz = 0;
    for (auto &kv : bins)
    {
        int bx = (int)(kv.first >> 32), bz = (int)(uint32_t)kv.first;
        uint32_t n = 0;
        for (int dx = -1; dx <= 1; ++dx)
            for (int dz = -1; dz <= 1; ++dz)
            {
                auto it = bins.find(key(bx + dx, bz + dz));
                if (it != bins.end())
                    n += it->second;
            }
        if (n > best_n)
            best_n = n, best = kv.first, bbx = bx, bbz = bz;
    }
    (void)best;
    if (best_n < 2)
        return;
    double sx = 0, sz = 0;
    size_t cnt = 0;
    for (size_t i = 0; i < keep.size(); ++i)
    {
        int bx = (int)floorf(disp[i * 2] / 2), bz = (int)floorf(disp[i * 2 + 1] / 2);
        if (abs(bx - bbx) <= 1 && abs(bz - bbz) <= 1)
            sx += disp[i * 2], sz += disp[i * 2 + 1], cnt++;
    }
    float mx = (float)(sx / cnt), mz = (float)(sz / cnt);
    std::vector<NtCand> out;
    for (size_t i = 0; i < keep.size(); ++i)
        if (std::hypot(disp[i * 2] - mx, disp[i * 2 + 1] - mz) < 3.0f)
            out.push_back(keep[i]);
    keep.swap(out);
}

// mode 1 = bewogen (x/z 10 m tot 3 km veranderd), 0 = stilgestaan (niets veranderd)
DWORD WINAPI nt_next_thread(LPVOID arg)
{
    int mode = (int)(intptr_t)arg;
    std::vector<NtCand> cand;
    {
        Guard g(g_nt_lock);
        cand.swap(g_nt);
    }
    std::vector<NtCand> keep;
    std::vector<float> disp; // verplaatsing (dx, dz) per bewogen kandidaat
    for (auto &c : cand)
    {
        float v[3];
        if (!rd(c.a, v, 12) || !nt_plausible(v))
            continue;
        float d = std::hypot(v[0] - c.x, v[2] - c.z);
        bool ok = mode ? d > 10 && d < 3000 : fabsf(v[0] - c.x) < 0.02f && fabsf(v[2] - c.z) < 0.02f;
        if (ok)
        {
            keep.push_back({c.a, v[0], v[2]});
            if (mode)
                disp.push_back(v[0] - c.x), disp.push_back(v[2] - c.z);
        }
    }
    std::vector<NtCand>().swap(cand);
    if (mode && keep.size() > NT_TEST)
        nt_mode_filter(keep, disp);
    char b[200];
    {
        Guard g(g_nt_lock);
        g_nt.swap(keep);
        g_nt_rounds++;
        snprintf(b, sizeof(b), "%s %d: %zu %s", tr("ronde", "round"), g_nt_rounds, g_nt.size(), tr("kandidaten", "candidates"));
        g_nt_msg = b;
        if (g_nt.empty())
            g_nt_msg += tr(" - niets over: begin opnieuw (stilstaan, 'Start')", " - none left: start again (stand still, 'Start')");
    }
    InterlockedExchange(&g_nt_busy, 0);
    return 0;
}

void nt_run(LPTHREAD_START_ROUTINE fn, int mode)
{
    if (InterlockedExchange(&g_nt_busy, 1) == 0)
    {
        ntmsg(tr("bezig...", "working..."));
        CreateThread(nullptr, 0, fn, (LPVOID)(intptr_t)mode, 0, nullptr);
    }
}

// Test de eerste helft (afgerond naar boven) van de kandidaten.
void nt_test_start(DWORD now)
{
    Guard g(g_nt_lock);
    if (g_nt.empty() || g_nt.size() > NT_TEST || !g_nt_test.empty())
        return;
    if (g_nt_last.empty() || g_nt.size() > g_nt_last.size())
        g_nt_last = g_nt;
    size_t half = (g_nt.size() + 1) / 2;
    g_nt_test.clear();
    g_nt_test_old.clear();
    for (size_t i = 0; i < half; ++i)
    {
        float v[3];
        if (!rd(g_nt[i].a, v, 12))
            v[0] = v[1] = v[2] = NAN;
        g_nt_test.push_back(g_nt[i].a);
        g_nt_test_old.insert(g_nt_test_old.end(), v, v + 3);
    }
    g_nt_test_until = now + NT_TEST_MS;
    g_nt_asking = true;
    char b[160];
    snprintf(b, sizeof(b), "%s %zu/%zu", tr("test: kandidaten", "testing: candidates"), half, g_nt.size());
    g_nt_msg = b;
}

// Elk beeld (on_present): de testhelft 15 m hoger houden; na afloop de oude waarden één keer terugzetten.
void nt_test_tick(DWORD now)
{
    Guard g(g_nt_lock);
    if (g_nt_test.empty())
        return;
    bool done = now >= g_nt_test_until;
    for (size_t i = 0; i < g_nt_test.size(); ++i)
    {
        const float *o = &g_nt_test_old[i * 3];
        if (!std::isfinite(o[0]))
            continue;
        float up[3] = {o[0], o[1] + 15.0f, o[2]};
        wr(g_nt_test[i], done ? o : up, 12);
    }
    if (done)
    {
        g_nt_test.clear();
        g_nt_test_old.clear();
    }
}

void nt_keep_as_position(uintptr_t a)
{
    {
        Guard g(g_data_lock);
        Entry e;
        e.name = tr("Positie", "Position");
        e.kind = K_POS;
        e.addr = a;
        g_entries.erase(std::remove_if(g_entries.begin(), g_entries.end(), [](const Entry &x) { return x.kind == K_POS; }),
                        g_entries.end());
        g_entries.push_back(e);
    }
    {
        Guard g(g_s_lock);
        g_s.target = a;
    }
    InterlockedExchange(&g_cmd, C_PSCAN);
}

// Kopie van de positie als referentie: positie (lezen) voor camera en kaart, pseudo-telemetrie voor de zoeker.
// Niet elke kopie is bruikbaar: sommige zijn werkbuffers die per beeld andere objecten bevatten (de waarden springen).
// Daarom 2 s lang (stilstaan) elke 50 ms alle kopieën lezen, alleen de kopieën houden die constant en geldig blijven,
// en daarvan degene kiezen die met de meeste andere overeenkomt.
uintptr_t nt_pick_reference(const std::vector<uintptr_t> &cands, int samples, DWORD gap_ms)
{
    std::vector<std::vector<float>> first(cands.size());
    std::vector<bool> stable(cands.size(), true);
    for (int k = 0; k < samples; ++k)
    {
        for (size_t i = 0; i < cands.size(); ++i)
        {
            if (!stable[i])
                continue;
            float v[3];
            if (!rd(cands[i], v, 12) || !nt_plausible(v))
            {
                stable[i] = false;
                continue;
            }
            if (first[i].empty())
                first[i].assign(v, v + 3);
            else if (fabsf(v[0] - first[i][0]) > 0.05f || fabsf(v[1] - first[i][1]) > 0.05f || fabsf(v[2] - first[i][2]) > 0.05f)
                stable[i] = false;
        }
        if (k + 1 < samples)
            Sleep(gap_ms);
    }
    uintptr_t best = 0;
    int best_n = 0;
    for (size_t i = 0; i < cands.size(); ++i)
    {
        if (!stable[i])
            continue;
        int n = 0;
        for (size_t j = 0; j < cands.size(); ++j)
            if (stable[j] && fabsf(first[i][0] - first[j][0]) < 0.5f && fabsf(first[i][2] - first[j][2]) < 0.5f)
                n++;
        if (n > best_n)
            best_n = n, best = cands[i];
    }
    return best;
}

DWORD WINAPI nt_ref_thread(LPVOID)
{
    std::vector<uintptr_t> cands;
    {
        Guard g(g_nt_lock);
        for (auto &c : g_nt_last)
            cands.push_back(c.a);
    }
    uintptr_t a = nt_pick_reference(cands, 40, 50);
    if (!a)
    {
        ntmsg(tr("geen enkele kopie bleef stabiel: sta stil en probeer opnieuw, of begin opnieuw met 'Start'",
                 "no copy stayed stable: stand still and try again, or start again with 'Start'"));
        InterlockedExchange(&g_nt_busy, 0);
        return 0;
    }
    {
        Guard g(g_nt_lock);
        g_nt_last.clear();
    }
    g_ref_addr = a;
    {
        Guard g(g_data_lock);
        Entry e;
        e.name = tr("Positie (referentie)", "Position (reference)");
        e.kind = K_POS;
        e.addr = a;
        g_entries.erase(std::remove_if(g_entries.begin(), g_entries.end(), [](const Entry &x) { return x.kind == K_POS; }),
                        g_entries.end());
        g_entries.push_back(e);
    }
    ntmsg(tr("referentie ingesteld (stabiele kopie). Rij even: 'auto nu' in Kaart moet rustig meetellen. Daarna camera "
             "en kaart. Voor het echte adres: sta stil en klik 'Positie automatisch zoeken' bovenaan.",
             "reference set (stable copy). Drive a bit: 'car now' in Map should count along smoothly. Then camera and map. "
             "For the real address: stand still and click 'Find position automatically' at the top."));
    InterlockedExchange(&g_nt_busy, 0);
    return 0;
}

void nt_use_reference()
{
    if (InterlockedExchange(&g_nt_busy, 1) != 0)
        return;
    ntmsg(tr("kopieën controleren (2 s): blijf stilstaan...", "checking copies (2 s): stay still..."));
    CreateThread(nullptr, 0, nt_ref_thread, nullptr, 0, nullptr);
}

// Antwoord van de speler na een test: ging de auto omhoog?
void nt_answer(bool up)
{
    uintptr_t found = 0;
    {
        Guard g(g_nt_lock);
        if (!g_nt_asking || !g_nt_test.empty())
            return;
        g_nt_asking = false;
        size_t half = (g_nt.size() + 1) / 2;
        if (up)
            g_nt.resize(half);
        else
            g_nt.erase(g_nt.begin(), g_nt.begin() + half);
        if (up && g_nt.size() == 1)
        {
            found = g_nt[0].a;
            g_nt.clear();
            g_nt_last.clear();
            g_nt_msg = tr("positie gevonden en opgeslagen. De pointerscan loopt nu (zie hierboven).",
                          "position found and saved. The pointer scan is running now (see above).");
        }
        else if (g_nt.empty())
            g_nt_msg = tr("geen kandidaat verplaatste de auto: dit zijn kopieën die de positie wel volgen. Klik 'Als "
                          "referentie gebruiken': de positie is dan bekend (camera en kaart werken) en 'Positie automatisch "
                          "zoeken' zoekt het echte adres zonder Data Out.",
                          "no candidate moved the car: these are copies that do follow the position. Click 'Use as "
                          "reference': the position is then known (camera and map work) and 'Find position automatically' "
                          "looks for the real address without Data Out.");
        else
        {
            char b[160];
            snprintf(b, sizeof(b), "%s: %zu", tr("nog over", "left"), g_nt.size());
            g_nt_msg = b;
        }
    }
    if (found)
        nt_keep_as_position(found);
}

void notele_ui()
{
    ImGui::SeparatorText(tr("Positie zonder telemetrie", "Position without telemetry"));
    ImGui::TextWrapped("%s", tr("Stuurt de game geen Data Out? Sta stil en klik 'Start'. Rij daarna een stuk (minstens 20 m), "
                                "stop en klik 'Bewogen'; blijf staan en klik 'Stilgestaan'. Herhaal tot er hoogstens 64 over "
                                "zijn en klik 'Testen': zeg dan telkens of de auto even omhoog ging.",
                                "Game sends no Data Out? Stand still and click 'Start'. Then drive a bit (at least 20 m), "
                                "stop and click 'Moved'; stay put and click 'Stood still'. Repeat until 64 or fewer are left "
                                "and click 'Test': each time, say whether the car briefly went up."));
    bool busy = g_nt_busy != 0;
    size_t n;
    bool asking, testing;
    std::string msg;
    {
        Guard g(g_nt_lock);
        n = g_nt.size();
        asking = g_nt_asking;
        testing = !g_nt_test.empty();
        msg = g_nt_msg;
    }
    ImGui::BeginDisabled(busy || asking);
    if (ImGui::Button(tr("Start", "Start")))
        nt_run(nt_first_thread, 0);
    ImGui::SameLine();
    ImGui::BeginDisabled(n == 0);
    if (ImGui::Button(tr("Bewogen", "Moved")))
        nt_run(nt_next_thread, 1);
    ImGui::SameLine();
    if (ImGui::Button(tr("Stilgestaan", "Stood still")))
        nt_run(nt_next_thread, 0);
    ImGui::EndDisabled();
    if (n > 0 && n <= NT_TEST)
    {
        ImGui::SameLine();
        if (ImGui::Button(tr("Testen (auto 15 m omhoog)", "Test (car up 15 m)")))
            nt_test_start(GetTickCount());
    }
    ImGui::EndDisabled();
    bool can_ref;
    {
        Guard g(g_nt_lock);
        can_ref = !g_nt_last.empty() && g_nt.empty() && !g_nt_asking;
    }
    if (can_ref && !busy && ImGui::Button(tr("Als referentie gebruiken (stilstaan)", "Use as reference (stand still)")))
        nt_use_reference();
    if (asking && !testing)
    {
        ImGui::Text("%s", tr("Ging de auto omhoog?", "Did the car go up?"));
        ImGui::SameLine();
        if (ImGui::Button(tr("Ja", "Yes")))
            nt_answer(true);
        ImGui::SameLine();
        if (ImGui::Button(tr("Nee", "No")))
            nt_answer(false);
    }
    float pr = g_nt_progress;
    if (busy && pr >= 0)
        ImGui::ProgressBar(pr, ImVec2(-1, 0), tr("geheugen doorzoeken: blijf stilstaan", "scanning memory: stay still"));
    if (!msg.empty())
        ImGui::TextDisabled("%s", msg.c_str());
}

void ac_start(bool fresh); // camera automatisch (verderop)
bool ac_running();

// Camera zonder positie van de auto: dezelfde zoeker als 'Positie zonder telemetrie', maar met de drone. Start terwijl
// de drone stilhangt, vlieg 20-50 m opzij, 'Bewogen' (houdt de grootste groep die samen bewoog: de camera en haar
// kopieën), stilhangen, 'Stilgestaan'. Daarna gaan de kandidaten naar de automatische beeldtest.
const size_t AC_MAX_UI = 40000; // zelfde grens als AC_MAX (verderop)

void nt_to_cam()
{
    std::vector<CamCand> c;
    {
        Guard g(g_nt_lock);
        for (auto &n : g_nt)
        {
            float v[3];
            if (rd(n.a, v, 12))
                c.push_back({n.a, {v[0], v[1], v[2]}});
        }
    }
    {
        Guard g(g_cam_lock);
        g_cam.swap(c);
        g_cam_rounds = 1;
    }
    ac_start(false);
}

void tab_camera()
{
    ImGui::TextWrapped("%s", tr("Zo vind je de camera: ga in de Drone-modus (pauzemenu), kijk recht naar beneden en klik "
                                "'Eerste zoekopdracht'. Vlieg dan omhoog en klik 'Hoger', vlieg omlaag en klik 'Lager', "
                                "hang stil en klik 'Gelijk'. Herhaal tot er weinig kandidaten over zijn en test ze.",
                                "How to find the camera: enter Drone mode (pause menu), look straight down and click "
                                "'First search'. Then fly up and click 'Higher', fly down and click 'Lower', hover and "
                                "click 'Same'. Repeat until few candidates are left and test them."));
    bool busy = g_cam_busy != 0 || ac_running();
    ImGui::TextWrapped("%s", tr("Of automatisch: drone stil laten hangen, recht naar beneden kijken, 'Automatisch zoeken'. Het "
                                "menu sluit even en zet groepjes kandidaten kort 30 m hoger tot het beeld meespringt.",
                                "Or automatically: let the drone hover, look straight down, 'Find automatically'. The menu "
                                "closes for a moment and lifts groups of candidates 30 m until the view jumps."));
    if (busy)
        ImGui::BeginDisabled();
    if (ImGui::Button(tr("Automatisch zoeken", "Find automatically")))
        ac_start(true);
    ImGui::SameLine();
    if (ImGui::Button(tr("Verder automatisch", "Continue automatically")))
        ac_start(false);
    if (busy)
        ImGui::EndDisabled();
    {
        ImGui::SeparatorText(tr("Zonder positie van de auto", "Without the car position"));
        ImGui::TextWrapped("%s", tr("Werkt de positie niet? Drone stil, recht naar beneden: 'Start'. Vlieg 20-50 m opzij (niet "
                                    "omhoog), hang stil: 'Bewogen'. Wacht even: 'Stilgestaan'. Dan 'Automatisch testen'.",
                                    "Position not working? Drone still, looking down: 'Start'. Fly 20-50 m sideways (not up), "
                                    "hover: 'Moved'. Wait a moment: 'Stood still'. Then 'Test automatically'."));
        bool nb = g_nt_busy != 0 || busy;
        size_t nn;
        std::string nm;
        {
            Guard g(g_nt_lock);
            nn = g_nt.size();
            nm = g_nt_msg;
        }
        ImGui::BeginDisabled(nb);
        ImGui::PushID("camnt");
        if (ImGui::Button(tr("Start", "Start")))
            nt_run(nt_first_thread, 0);
        ImGui::SameLine();
        ImGui::BeginDisabled(nn == 0);
        if (ImGui::Button(tr("Bewogen", "Moved")))
            nt_run(nt_next_thread, 1);
        ImGui::SameLine();
        if (ImGui::Button(tr("Stilgestaan", "Stood still")))
            nt_run(nt_next_thread, 0);
        ImGui::EndDisabled();
        if (nn > 0 && nn <= AC_MAX_UI)
        {
            ImGui::SameLine();
            if (ImGui::Button(tr("Automatisch testen", "Test automatically")))
                nt_to_cam();
        }
        ImGui::PopID();
        ImGui::EndDisabled();
        float pr = g_nt_progress;
        if (g_nt_busy && pr >= 0)
            ImGui::ProgressBar(pr, ImVec2(-1, 0), tr("geheugen doorzoeken: drone stil houden", "scanning memory: keep the drone still"));
        if (!nm.empty())
            ImGui::TextDisabled("%s", nm.c_str());
        ImGui::SeparatorText(tr("Met de hand", "By hand"));
    }
    if (busy)
        ImGui::BeginDisabled();
    if (ImGui::Button(tr("Eerste zoekopdracht", "First search")))
        cam_run(cam_first_thread, 0);
    ImGui::SameLine();
    if (ImGui::Button(tr("Hoger", "Higher")))
        cam_run(cam_next_thread, 1);
    ImGui::SameLine();
    if (ImGui::Button(tr("Lager", "Lower")))
        cam_run(cam_next_thread, -1);
    ImGui::SameLine();
    if (ImGui::Button(tr("Gelijk", "Same")))
        cam_run(cam_next_thread, 0);
    if (busy)
        ImGui::EndDisabled();
    std::vector<CamCand> show;
    {
        Guard g(g_cam_lock);
        ImGui::TextDisabled("%s", g_cam_msg.c_str());
        if (g_cam.size() <= 40)
            show = g_cam;
    }
    uintptr_t cur = cam_addr();
    if (cur)
    {
        float v[3] = {};
        rd(cur, v, 12);
        ImGui::Text("%s: %.1f  %.1f  %.1f", tr("Camera ingesteld", "Camera set"), v[0], v[1], v[2]);
    }
    for (size_t i = 0; i < show.size(); ++i)
    {
        ImGui::PushID((int)i);
        float v[3] = {};
        rd(show[i].a, v, 12);
        if (ImGui::SmallButton(tr("Test +30 m", "Test +30 m")))
        {
            g_cam_test = show[i].a;
            memcpy(g_cam_test_v, v, 12);
            g_cam_test_v[1] += 30;
            g_cam_test_until = GetTickCount() + 2000;
        }
        ImGui::SameLine();
        if (ImGui::SmallButton(tr("Gebruik als camera", "Use as camera")))
            use_as_camera(show[i].a);
        ImGui::SameLine();
        ImGui::Text("%016llX  %.1f  %.1f  %.1f", (unsigned long long)show[i].a, v[0], v[1], v[2]);
        ImGui::PopID();
    }
}

// ------------------------------------------------------------------------------------------------ kaart opnemen
// Raster over de wereld (x = oost/west, z = noord/zuid volgens de game; y = hoogte). Per vak: auto en camera elk beeld
// naar het vak zetten (auto boven de camera, dus niet in beeld; de wereld laadt rond de auto), wachten tot het detail
// geladen is, screenshot zonder ReShade-effecten, midden uitsnijden en als tile_<rij>_<kolom>.bmp in modlab-satmap\
// naast de add-on bewaren. satmap.txt beschrijft het raster. Volgorde als een slang: vakken liggen altijd naast elkaar.
// F2 tijdens de opname = stoppen; 'Doorgaan' slaat bestaande tegels over.
struct SatCfg
{
    float step = 150, height = 250, settle = 2500;
    int crop = 600, out = 512;
    float xmin = -1000, xmax = 1000, zmin = -1000, zmax = 1000;
};
SatCfg g_satcfg;
enum SatState { SAT_IDLE = 0, SAT_MOVE, SAT_SETTLE, SAT_CAPTURE };
struct SatJob
{
    int state = SAT_IDLE, rows = 0, cols = 0, i = 0, done = 0, skipped = 0, failed = 0;
    float x0 = 0, z0 = 0, cam_y = 0, x = 0, z = 0;
    bool resume = false, fx_was = true, fx_set = false;
    uintptr_t pos = 0, cam = 0;
    unsigned long run = 0;
    DWORD t = 0;
};
SatJob g_sat;
std::string g_sat_msg;

std::wstring sat_dir() { return side_path(L"modlab-satmap"); }

void sat_rc(int i, int &r, int &c)
{
    r = i / g_sat.cols;
    c = i % g_sat.cols;
    if (r % 2)
        c = g_sat.cols - 1 - c;
}
std::wstring sat_tile_path(int r, int c)
{
    wchar_t b[64];
    swprintf(b, 64, L"\\tile_%03d_%03d.bmp", r, c);
    return sat_dir() + b;
}

// 10-bits backbuffer (R10G10B10A2) herkennen. Niet op het alfakanaal (FH6 schrijft daar willekeurige waarden in een
// gewone RGBA8-buffer, wat valse kleuren gaf), maar op gladheid: in de verkeerde lezing liggen de bits van een kanaal
// over twee bytes verspreid en verschillen buurpixels veel meer dan in de juiste.
bool looks_rgb10(const unsigned char *px, size_t pixels)
{
    if (pixels < 2)
        return false;
    size_t step = std::max<size_t>(1, pixels / 4096), n = 0;
    double d8 = 0, d10 = 0;
    for (size_t i = 0; i + 1 < pixels; i += step, ++n)
    {
        const unsigned char *a = px + i * 4, *b = a + 4;
        uint32_t va = a[0] | (a[1] << 8) | (a[2] << 16) | ((uint32_t)a[3] << 24);
        uint32_t vb = b[0] | (b[1] << 8) | (b[2] << 16) | ((uint32_t)b[3] << 24);
        d8 += abs((int)a[0] - (int)b[0]) + abs((int)a[1] - (int)b[1]) + abs((int)a[2] - (int)b[2]);
        for (int k = 0; k < 3; ++k)
            d10 += abs((int)((va >> (10 * k)) & 1023) - (int)((vb >> (10 * k)) & 1023)) / 4.0;
    }
    return n && d8 > 2.0 * d10 + 3.0 * n;
}
void rgb10_to_rgba8(unsigned char *px, size_t pixels)
{
    for (size_t i = 0; i < pixels; ++i)
    {
        unsigned char *p = px + i * 4;
        uint32_t v = (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
        p[0] = (unsigned char)((v & 1023) >> 2);
        p[1] = (unsigned char)(((v >> 10) & 1023) >> 2);
        p[2] = (unsigned char)(((v >> 20) & 1023) >> 2);
        p[3] = 255;
    }
}

// Midden (crop promille van de korte kant) verkleinen naar n x n en als 24-bits BMP teruggeven.
std::vector<unsigned char> encode_tile(const unsigned char *rgba, int w, int h, int crop, int n)
{
    int side = std::min(w, h) * crop / 1000;
    if (side < n)
    {
        side = std::min(std::min(w, h), n);
        n = std::max(4, side & ~3);
    }
    int x0 = (w - side) / 2, y0 = (h - side) / 2;
    int row = n * 3, pad = (4 - row % 4) % 4, img = (row + pad) * n;
    std::vector<unsigned char> out(54 + img, 0);
    auto u32 = [&](int at, unsigned v) { out[at] = v & 255; out[at + 1] = (v >> 8) & 255; out[at + 2] = (v >> 16) & 255; out[at + 3] = v >> 24; };
    out[0] = 'B'; out[1] = 'M';
    u32(2, (unsigned)out.size()); u32(10, 54); u32(14, 40); u32(18, n); u32(22, n);
    out[26] = 1; out[28] = 24; u32(34, img); u32(38, 2835); u32(42, 2835);
    for (int oy = 0; oy < n; ++oy)
    {
        int sy0 = y0 + oy * side / n, sy1 = std::max(sy0 + 1, y0 + (oy + 1) * side / n);
        unsigned char *dst = &out[54 + (size_t)(n - 1 - oy) * (row + pad)];
        for (int ox = 0; ox < n; ++ox)
        {
            int sx0 = x0 + ox * side / n, sx1 = std::max(sx0 + 1, x0 + (ox + 1) * side / n);
            unsigned r = 0, g = 0, b = 0, cnt = 0;
            for (int y = sy0; y < sy1; ++y)
                for (int x = sx0; x < sx1; ++x)
                {
                    const unsigned char *p = rgba + ((size_t)y * w + x) * 4;
                    r += p[0]; g += p[1]; b += p[2]; ++cnt;
                }
            dst[ox * 3] = (unsigned char)(b / cnt);
            dst[ox * 3 + 1] = (unsigned char)(g / cnt);
            dst[ox * 3 + 2] = (unsigned char)(r / cnt);
        }
    }
    return out;
}

bool write_file(const std::wstring &path, const std::vector<unsigned char> &data)
{
    std::wstring tmp = path + L".part";
    FILE *f = _wfopen(tmp.c_str(), L"wb");
    if (!f)
        return false;
    bool ok = fwrite(data.data(), 1, data.size(), f) == data.size();
    fclose(f);
    return ok && MoveFileExW(tmp.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING);
}

bool file_exists(const std::wstring &path)
{
    FILE *f = _wfopen(path.c_str(), L"rb");
    if (f)
        fclose(f);
    return f != nullptr;
}

void sat_write_index(bool finished)
{
    FILE *f = _wfopen((sat_dir() + L"\\satmap.txt").c_str(), L"wb");
    if (!f)
        return;
    const SatCfg &c = g_satcfg;
    fprintf(f, "# ModLab satellietkaart FH6: tegels tile_<rij>_<kolom>.bmp; rij 0 = grootste z, kolom 0 = kleinste x\n");
    fprintf(f, "game\tfh6\nexe\t%s\nrun\t%lu\n", g_exe_id.c_str(), g_sat.run);
    fprintf(f, "x0\t%.1f\nz0\t%.1f\nstep\t%.1f\nrows\t%d\ncols\t%d\ncam_y\t%.1f\ncrop\t%d\nout\t%d\n", g_sat.x0, g_sat.z0,
            c.step, g_sat.rows, g_sat.cols, g_sat.cam_y, c.crop, c.out);
    fprintf(f, "done\t%d\nskipped\t%d\nfailed\t%d\nfinished\t%d\n", g_sat.done, g_sat.skipped, g_sat.failed, finished ? 1 : 0);
    fclose(f);
}

void sat_start(reshade::api::effect_runtime *runtime, bool resume, bool around)
{
    const SatCfg &c = g_satcfg;
    uintptr_t pos = pos_addr(), cam = cam_addr();
    float car[3];
    if (cam && !pos)
    {
        // geen positie van de auto: rond de camera werken (binnen het bereik van de drone), de auto niet verplaatsen
        float cv[3];
        if (rd(cam, cv, 12) && car_valid(cv))
            car[0] = cv[0], car[1] = cv[1] - c.height, car[2] = cv[2], pos = 1;
    }
    if (!pos || !cam || (pos != 1 && !car_pos(car)))
    {
        g_sat_msg = tr("eerst de positie (Zoeker) en de camera (tabblad Camera) vinden", "find the position (Finder) and the camera (Camera tab) first");
        return;
    }
    float xmin = c.xmin, xmax = c.xmax, zmin = c.zmin, zmax = c.zmax;
    if (around)
    {
        xmin = car[0] - c.step, xmax = car[0] + c.step;
        zmin = car[2] - c.step, zmax = car[2] + c.step;
    }
    if (xmax <= xmin || zmax <= zmin || c.step < 10)
    {
        g_sat_msg = tr("gebied of stap klopt niet", "area or step is wrong");
        return;
    }
    g_sat = SatJob();
    g_sat.cols = (int)std::floor((xmax - xmin) / c.step + 0.001f) + 1;
    g_sat.rows = (int)std::floor((zmax - zmin) / c.step + 0.001f) + 1;
    g_sat.x0 = xmin;
    g_sat.z0 = zmax;
    g_sat.cam_y = car[1] + c.height;
    g_sat.pos = pos == 1 ? 0 : pos; // 0 = auto niet verplaatsen
    g_sat.cam = cam;
    g_sat.resume = resume;
    g_sat.run = (unsigned long)time(nullptr);
    CreateDirectoryW(sat_dir().c_str(), nullptr);
    sat_write_index(false);
    g_sat.state = SAT_MOVE;
    g_open = false; // geen menu op de screenshots
    if (runtime)
    {
        runtime->open_overlay(false, reshade::api::input_source::keyboard);
        g_sat.fx_was = runtime->get_effects_state();
        runtime->set_effects_state(false);
        g_sat.fx_set = true;
    }
}

void sat_stop(reshade::api::effect_runtime *runtime, const char *nl, const char *en)
{
    if (g_sat.state == SAT_IDLE)
        return;
    if (runtime && g_sat.fx_set)
        runtime->set_effects_state(g_sat.fx_was);
    g_sat.fx_set = false;
    g_sat.state = SAT_IDLE;
    sat_write_index(g_sat.i >= g_sat.rows * g_sat.cols);
    char b[200];
    snprintf(b, sizeof(b), "%s: %d/%d %s, %d %s, %d %s", tr(nl, en), g_sat.done + g_sat.skipped, g_sat.rows * g_sat.cols,
             tr("vakken", "tiles"), g_sat.skipped, tr("overgeslagen", "skipped"), g_sat.failed, tr("mislukt", "failed"));
    g_sat_msg = b;
}

// Elk beeld: auto en camera op hun plek houden, en de stappen van de opname afwerken.
void sat_tick(reshade::api::effect_runtime *runtime)
{
    if (g_sat.state == SAT_IDLE)
        return;
    const SatCfg &c = g_satcfg;
    int total = g_sat.rows * g_sat.cols;
    DWORD now = GetTickCount();
    if (g_sat.state == SAT_MOVE)
    {
        int r = 0, cc = 0;
        for (;;)
        {
            if (g_sat.i >= total)
                return sat_stop(runtime, "Satellietkaart klaar", "Satellite map done");
            sat_rc(g_sat.i, r, cc);
            if (!(g_sat.resume && file_exists(sat_tile_path(r, cc))))
                break;
            g_sat.skipped++;
            g_sat.i++;
        }
        g_sat.x = g_sat.x0 + cc * c.step;
        g_sat.z = g_sat.z0 - r * c.step;
        g_sat.state = SAT_SETTLE;
        g_sat.t = now;
    }
    float car[3] = {g_sat.x, g_sat.cam_y + 40, g_sat.z}, cam[3] = {g_sat.x, g_sat.cam_y, g_sat.z};
    if ((g_sat.pos && !wr(g_sat.pos, car, 12)) || !wr(g_sat.cam, cam, 12))
        return sat_stop(runtime, "Opname gestopt: adres werkt niet meer", "Recording stopped: address no longer works");
    if (g_sat.state == SAT_SETTLE)
    {
        if (now - g_sat.t >= (DWORD)c.settle)
            g_sat.state = SAT_CAPTURE;
        return;
    }
    // SAT_CAPTURE
    uint32_t w = 0, h = 0;
    bool ok = false;
    if (runtime)
    {
        runtime->get_screenshot_width_and_height(&w, &h);
        if (w && h)
        {
            std::vector<unsigned char> px((size_t)w * h * 4);
            int r = 0, cc = 0;
            sat_rc(g_sat.i, r, cc);
            if (runtime->capture_screenshot(px.data()))
            {
                if (looks_rgb10(px.data(), (size_t)w * h))
                    rgb10_to_rgba8(px.data(), (size_t)w * h);
                ok = write_file(sat_tile_path(r, cc), encode_tile(px.data(), (int)w, (int)h, c.crop, c.out));
            }
        }
    }
    if (ok)
        g_sat.done++;
    else
        g_sat.failed++;
    g_sat.i++;
    if (g_sat.i % 25 == 0)
        sat_write_index(false);
    g_sat.state = SAT_MOVE;
}

// ------------------------------------------------------------------------------------------------ opnemen met de drone
// Zonder geheugen: de speler hangt met de drone recht naar beneden boven een vast startpunt. Het menu drukt zelf de
// vliegtoetsen in (scancodes, dus dezelfde plek op QWERTY en AZERTY) en vliegt rijen heen en terug. Elk paar beelden
// vergelijkt het een verkleind grijsbeeld met het vorige en telt zo de verschuiving op; is het beeld genoeg opgeschoven,
// dan toets los, wachten tot de drone stilhangt, foto. dronemap.txt bewaart per foto de verschuiving in pixels, zodat
// ModLab de foto's exact aan elkaar kan zetten. Schuift het beeld niet meer (rand van het bereik), dan draait het om.
const int DR_GW = 96, DR_GH = 54, DR_R = 14; // volgbeeld en zoekbereik (pixels in het volgbeeld)
struct DroneCfg
{
    int keys = 0;          // 0 = letters (plek van W/A/S/D), 1 = pijltjes
    int rows = 3, cols = 3;
    int advance = 500;     // promille van het beeld tussen twee foto's
    int settle = 25;       // beelden wachten na het loslaten
    int every = 2;         // elke zoveel beelden volgen
    int stuck = 240;       // beelden zonder verschuiving = rand
    int out = 1024;        // breedte van een foto
    bool stabilize = true; // na het loslaten even spatie: drone uit turbo en stabiliseren
    bool hide_hud = true;  // bij start en einde Backspace (interface verbergen/weergeven)
    uint16_t up_sc = 0;    // stijgtoets (gevonden met 'Stijgtoets zoeken')
    bool up_ext = false;
    int climb = 600;       // beelden stijgen voor de opname (~20 s)
};
DroneCfg g_dcfg;
enum DrState { DR_IDLE = 0, DR_SETTLE, DR_MOVE, DR_STEP, DR_CLIMB, DR_FINDUP };
struct DroneTile
{
    int r, c;
    float px, py;
};
struct DroneJob
{
    int st = DR_IDLE, row = 0, col = 0, frame = 0, held_frames = 0, still_frames = 0, done = 0;
    float tx = 0, ty = 0, sx = 0, sy = 0; // totale en deelverschuiving van de inhoud (volgbeeld-pixels)
    std::vector<uint8_t> prev;
    uint16_t held = 0;
    bool held_ext = false, fx_was = true, fx_set = false, finished = false;
    int tap_frames = 0; // tiktoets nog zoveel beelden ingedrukt
    uint16_t tap_sc = 0;
    int cand = 0, phase = 0, wait = 0; // stijgtoets zoeken
    std::vector<uint8_t> base;
    uint32_t w = 0, h = 0;
    unsigned long run = 0;
    std::vector<DroneTile> tiles;
};
DroneJob g_dr;
std::string g_dr_msg;
DWORD g_dr_test_until = 0;

// Muis als "toets": 0xF001 wiel omhoog, 0xF002 wiel omlaag (één klik per aanroep met down), 0xF003 rechts, 0xF004 midden,
// 0xF005/0xF006 zijknoppen.
const uint16_t M_WHEEL_UP = 0xF001, M_WHEEL_DOWN = 0xF002, M_RIGHT = 0xF003, M_MIDDLE = 0xF004, M_X1 = 0xF005, M_X2 = 0xF006;
bool is_wheel(uint16_t sc) { return sc == M_WHEEL_UP || sc == M_WHEEL_DOWN; }

void pad_send(uint16_t sc, bool down);
bool is_pad(uint16_t sc);
void key_send_real(uint16_t sc, bool ext, bool down)
{
    if (is_pad(sc))
        return pad_send(sc, down);
#ifdef _WIN32
    if (sc >= 0xF000)
    {
        INPUT m = {};
        m.type = INPUT_MOUSE;
        if (is_wheel(sc))
        {
            if (!down)
                return;
            m.mi.dwFlags = MOUSEEVENTF_WHEEL;
            m.mi.mouseData = (DWORD)(sc == M_WHEEL_UP ? WHEEL_DELTA : -WHEEL_DELTA);
        }
        else if (sc == M_RIGHT)
            m.mi.dwFlags = down ? MOUSEEVENTF_RIGHTDOWN : MOUSEEVENTF_RIGHTUP;
        else if (sc == M_MIDDLE)
            m.mi.dwFlags = down ? MOUSEEVENTF_MIDDLEDOWN : MOUSEEVENTF_MIDDLEUP;
        else
        {
            m.mi.dwFlags = down ? MOUSEEVENTF_XDOWN : MOUSEEVENTF_XUP;
            m.mi.mouseData = sc == M_X1 ? XBUTTON1 : XBUTTON2;
        }
        SendInput(1, &m, sizeof(m));
        return;
    }
    INPUT in = {};
    in.type = INPUT_KEYBOARD;
    in.ki.wScan = sc;
    in.ki.dwFlags = KEYEVENTF_SCANCODE | (ext ? KEYEVENTF_EXTENDEDKEY : 0) | (down ? 0 : KEYEVENTF_KEYUP);
    SendInput(1, &in, sizeof(in));
#else
    (void)sc, (void)ext, (void)down;
#endif
}
// ------------------------------------------------------------------------------------------------ virtuele controller
// FH6 heeft voor de drone geen stijgtoets op toetsenbord of muis; met een controller stijg je met RT en daal je met LT.
// Met de ViGEmBus-driver (open source, apart te installeren) maakt de add-on een virtuele Xbox 360-controller en drukt
// zelf de triggers in. Rechtstreeks via de IOCTL's van de bus (zelfde protocol als ViGEmClient, MIT), zonder extra DLL.
// setupapi.dll wordt pas bij het eerste gebruik geladen. De controller blijft aangesloten tot de game stopt (loskoppelen
// midden in het spel kan een pauzescherm "controller losgekoppeld" geven); het sluiten van de bus-handle bij het
// afsluiten van het proces koppelt hem vanzelf los.
const uint16_t PAD_RT = 0xF101, PAD_LT = 0xF102;
bool is_pad(uint16_t sc) { return sc == PAD_RT || sc == PAD_LT; }
volatile LONG g_pad_rt = 0, g_pad_lt = 0;   // gewenste stand (0..255)
volatile LONG g_pad_state = 0;              // 0 = niet gestart, 1 = verbinden, 2 = klaar, -1 = geen ViGEmBus, -2 = aansluiten mislukt
DWORD g_pad_ready_at = 0;                   // tijdstip waarop de game de controller zeker gezien heeft
#ifdef _WIN32
#define VG_W_IOCTL(i) CTL_CODE(FILE_DEVICE_BUS_EXTENDER, i, METHOD_BUFFERED, FILE_WRITE_DATA)
const DWORD VG_PLUGIN = VG_W_IOCTL(0x801), VG_CHECK_VERSION = VG_W_IOCTL(0x803), VG_WAIT_READY = VG_W_IOCTL(0x804),
            VG_XUSB_REPORT = VG_W_IOCTL(0xA02);
const GUID VG_GUID = {0x96E42B22, 0xF5E9, 0x42F8, {0xB0, 0x43, 0xED, 0x0F, 0x93, 0x2F, 0x01, 0x4F}};
#pragma pack(push, 1)
struct VgPlugin { ULONG size, serial; int type; USHORT vid, pid; };
struct VgSerial { ULONG size, serial; };
struct VgReport { ULONG size, serial; USHORT buttons; BYTE lt, rt; SHORT lx, ly, rx, ry; };
#pragma pack(pop)
static_assert(sizeof(VgReport) == 20, "XUSB_SUBMIT_REPORT layout");

bool vg_ioctl(HANDLE h, DWORD code, void *in, DWORD n)
{
    OVERLAPPED ol = {};
    ol.hEvent = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    DWORD got = 0;
    DeviceIoControl(h, code, in, n, nullptr, 0, &got, &ol);
    BOOL ok = GetOverlappedResult(h, &ol, &got, TRUE);
    DWORD err = GetLastError();
    CloseHandle(ol.hEvent);
    SetLastError(err);
    return ok != 0;
}

HANDLE vg_open_bus()
{
    typedef HDEVINFO(WINAPI * GetDevs)(const GUID *, PCWSTR, HWND, DWORD);
    typedef BOOL(WINAPI * EnumIf)(HDEVINFO, PSP_DEVINFO_DATA, const GUID *, DWORD, PSP_DEVICE_INTERFACE_DATA);
    typedef BOOL(WINAPI * IfDetail)(HDEVINFO, PSP_DEVICE_INTERFACE_DATA, PSP_DEVICE_INTERFACE_DETAIL_DATA_W, DWORD, PDWORD,
                                    PSP_DEVINFO_DATA);
    typedef BOOL(WINAPI * Destroy)(HDEVINFO);
    HMODULE sa = LoadLibraryW(L"setupapi.dll");
    if (!sa)
        return INVALID_HANDLE_VALUE;
    auto get_devs = (GetDevs)(void *)GetProcAddress(sa, "SetupDiGetClassDevsW");
    auto enum_if = (EnumIf)(void *)GetProcAddress(sa, "SetupDiEnumDeviceInterfaces");
    auto detail = (IfDetail)(void *)GetProcAddress(sa, "SetupDiGetDeviceInterfaceDetailW");
    auto destroy = (Destroy)(void *)GetProcAddress(sa, "SetupDiDestroyDeviceInfoList");
    if (!get_devs || !enum_if || !detail || !destroy)
        return INVALID_HANDLE_VALUE;
    HDEVINFO set = get_devs(&VG_GUID, nullptr, nullptr, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE);
    if (set == INVALID_HANDLE_VALUE)
        return INVALID_HANDLE_VALUE;
    HANDLE bus = INVALID_HANDLE_VALUE;
    SP_DEVICE_INTERFACE_DATA di = {};
    di.cbSize = sizeof(di);
    for (DWORD i = 0; bus == INVALID_HANDLE_VALUE && enum_if(set, nullptr, &VG_GUID, i, &di); ++i)
    {
        DWORD need = 0;
        detail(set, &di, nullptr, 0, &need, nullptr);
        if (need < sizeof(SP_DEVICE_INTERFACE_DETAIL_DATA_W))
            continue;
        std::vector<unsigned char> buf(need);
        auto *d = (PSP_DEVICE_INTERFACE_DETAIL_DATA_W)buf.data();
        d->cbSize = sizeof(SP_DEVICE_INTERFACE_DETAIL_DATA_W);
        if (!detail(set, &di, d, need, &need, nullptr))
            continue;
        HANDLE h = CreateFileW(d->DevicePath, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr,
                               OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL | FILE_FLAG_NO_BUFFERING | FILE_FLAG_WRITE_THROUGH |
                                                  FILE_FLAG_OVERLAPPED,
                               nullptr);
        if (h == INVALID_HANDLE_VALUE)
            continue;
        VgSerial ver = {sizeof(VgSerial), 1}; // VIGEM_CHECK_VERSION: grootte + versie 1
        if (vg_ioctl(h, VG_CHECK_VERSION, &ver, sizeof(ver)))
            bus = h;
        else
            CloseHandle(h);
    }
    destroy(set);
    return bus;
}

DWORD WINAPI pad_thread(LPVOID)
{
    HANDLE bus = vg_open_bus();
    if (bus == INVALID_HANDLE_VALUE)
    {
        InterlockedExchange(&g_pad_state, -1);
        return 0;
    }
    ULONG serial = 0;
    for (ULONG s = 1; s <= 16 && !serial; ++s)
    {
        VgPlugin pl = {sizeof(VgPlugin), s, 0 /* Xbox360Wired */, 0x045E, 0x028E};
        if (!vg_ioctl(bus, VG_PLUGIN, &pl, sizeof(pl)))
            continue;
        VgSerial w = {sizeof(VgSerial), s};
        if (vg_ioctl(bus, VG_WAIT_READY, &w, sizeof(w)) || GetLastError() == ERROR_INVALID_PARAMETER)
            serial = s; // ERROR_INVALID_PARAMETER = bus ouder dan 1.17 zonder 'wacht tot klaar'
    }
    if (!serial)
    {
        CloseHandle(bus);
        InterlockedExchange(&g_pad_state, -2);
        return 0;
    }
    g_pad_ready_at = GetTickCount() + 1500; // Windows/XInput en de game moeten de nieuwe controller nog oppikken
    InterlockedExchange(&g_pad_state, 2);
    LONG last_rt = -1, last_lt = -1;
    DWORD last_send = 0;
    bool wiggle = false;
    for (;;) // blijft lopen tot het proces stopt; de bus-handle sluit dan vanzelf en de controller verdwijnt
    {
        LONG rt = g_pad_rt, lt = g_pad_lt;
        DWORD now = GetTickCount();
        // Een ingedrukte trigger wisselt elke ~16 ms tussen 255 en 250. FH6 kiest het apparaat waarvan de laatste
        // invoer kwam: met een stilstaande stand "verliest" de controller het van elke toetsaanslag van het menu en
        // stopt de drone met stijgen. Zo blijft de controller actief zolang hij iets indrukt.
        bool active = rt > 0 || lt > 0;
        if (rt != last_rt || lt != last_lt || now - last_send > (active ? 16u : 500u))
        {
            wiggle = active && !wiggle;
            VgReport r = {};
            r.size = sizeof(r), r.serial = serial;
            r.rt = (BYTE)(rt > 0 && wiggle ? rt - 5 : rt), r.lt = (BYTE)(lt > 0 && wiggle ? lt - 5 : lt);
            vg_ioctl(bus, VG_XUSB_REPORT, &r, sizeof(r));
            last_rt = rt, last_lt = lt, last_send = now;
        }
        Sleep(4);
    }
}
#endif

// Start het aansluiten (één keer, op een eigen thread: het wachten op de driver mag het beeld niet ophouden).
void pad_connect()
{
    static bool started = false;
    if (started)
        return;
    started = true;
    InterlockedExchange(&g_pad_state, 1);
#ifdef _WIN32
    HANDLE t = CreateThread(nullptr, 0, pad_thread, nullptr, 0, nullptr);
    if (t)
        CloseHandle(t);
    else
        InterlockedExchange(&g_pad_state, -2);
#endif
}
// 0 = nog niet klaar, 1 = klaar, -1 = gaat niet (geen driver / aansluiten mislukt)
int pad_status_real()
{
    LONG s = g_pad_state;
    if (s < 0)
        return -1;
    if (s == 2 && (LONG)(GetTickCount() - g_pad_ready_at) >= 0)
        return 1;
    return 0;
}
int (*g_pad_status)() = pad_status_real;
void pad_send(uint16_t sc, bool down)
{
    pad_connect();
    InterlockedExchange(sc == PAD_RT ? &g_pad_rt : &g_pad_lt, down ? 255 : 0);
}
const char *pad_error()
{
    return g_pad_state == -1 ? tr("ViGEmBus niet gevonden: installeer de driver (zie Kaart-pagina in ModLab)",
                                  "ViGEmBus not found: install the driver (see the Map page in ModLab)")
                             : tr("virtuele controller aansluiten mislukt", "could not plug in the virtual controller");
}

void (*g_key_send)(uint16_t, bool, bool) = key_send_real;

// richting: 0 = vooruit, 1 = achteruit, 2 = links, 3 = rechts
void dr_key(int dir, uint16_t &sc, bool &ext)
{
    static const uint16_t letters[4] = {0x11, 0x1F, 0x1E, 0x20}; // W S A D (plek), AZERTY: Z S Q D
    static const uint16_t arrows[4] = {0x48, 0x50, 0x4B, 0x4D};
    ext = g_dcfg.keys == 1;
    sc = ext ? arrows[dir] : letters[dir];
}

void dr_press(int dir)
{
    uint16_t sc;
    bool ext;
    dr_key(dir, sc, ext);
    if (g_dr.held && (g_dr.held != sc))
        g_key_send(g_dr.held, g_dr.held_ext, false);
    g_dr.held = sc, g_dr.held_ext = ext, g_dr.held_frames = 0, g_dr.still_frames = 0;
    g_key_send(sc, ext, true);
}

void dr_release()
{
    if (g_dr.held)
        g_key_send(g_dr.held, g_dr.held_ext, false);
    g_dr.held = 0;
}

// Toets kort indrukken (spatie = stabiliseren, Backspace = interface); in dr_tick na 3 beelden weer los.
void dr_tap(uint16_t sc)
{
    if (g_dr.tap_frames > 0)
        g_key_send(g_dr.tap_sc, false, false);
    g_key_send(sc, false, true);
    g_dr.tap_sc = sc;
    g_dr.tap_frames = 3;
}

void dr_stabilize()
{
    if (g_dcfg.stabilize)
        dr_tap(0x39);
}

void dr_tap_tick()
{
    if (g_dr.tap_frames > 0 && --g_dr.tap_frames == 0)
        g_key_send(g_dr.tap_sc, false, false);
}

// Kandidaten voor de stijgtoets (scancodes = plek op het toetsenbord; naam volgens QWERTY, AZERTY tussen haakjes).
struct KeyCand
{
    const char *name;
    uint16_t sc;
    bool ext;
};
const KeyCand UP_CANDS[] = {{"controller RT (ViGEmBus)", 0xF101, false}, {"E", 0x12, false},     {"Q (AZERTY: A)", 0x10, false}, {"R", 0x13, false},
                            {"F", 0x21, false},     {"C", 0x2E, false},             {"Z (AZERTY: W)", 0x2C, false},
                            {"X", 0x2D, false},     {"Shift", 0x2A, false},         {"Ctrl", 0x1D, false},
                            {"PageUp", 0x49, true}, {"PageDown", 0x51, true},       {"T", 0x14, false},
                            {"G", 0x22, false},     {"Home", 0x47, true},           {"End", 0x4F, true},
                            {"muiswiel omhoog / mouse wheel up", 0xF001, false},
                            {"muiswiel omlaag / mouse wheel down", 0xF002, false},
                            {"rechtermuisknop / right mouse", 0xF003, false},
                            {"middelste muisknop / middle mouse", 0xF004, false},
                            {"muis zijknop 1 / mouse X1", 0xF005, false},
                            {"muis zijknop 2 / mouse X2", 0xF006, false}};
const int UP_N = (int)(sizeof(UP_CANDS) / sizeof(UP_CANDS[0]));
const char *up_key_name()
{
    for (auto &k : UP_CANDS)
        if (k.sc == g_dcfg.up_sc && k.ext == g_dcfg.up_ext)
            return k.name;
    return "?";
}

bool grab_rgba_real(reshade::api::effect_runtime *runtime, std::vector<unsigned char> &px, uint32_t &w, uint32_t &h)
{
    if (!runtime)
        return false;
    runtime->get_screenshot_width_and_height(&w, &h);
    if (!w || !h)
        return false;
    px.resize((size_t)w * h * 4);
    if (!runtime->capture_screenshot(px.data()))
        return false;
    if (looks_rgb10(px.data(), (size_t)w * h))
        rgb10_to_rgba8(px.data(), (size_t)w * h);
    return true;
}
bool (*g_dr_grab)(reshade::api::effect_runtime *, std::vector<unsigned char> &, uint32_t &, uint32_t &) = grab_rgba_real;

void grey_small(const unsigned char *px, uint32_t w, uint32_t h, std::vector<uint8_t> &g)
{
    g.assign(DR_GW * DR_GH, 0);
    for (int y = 0; y < DR_GH; ++y)
        for (int x = 0; x < DR_GW; ++x)
        {
            // gemiddelde van een vakje 2x2 rond het midden van de cel
            size_t cx = (size_t)x * w / DR_GW + w / DR_GW / 2, cy = (size_t)y * h / DR_GH + h / DR_GH / 2;
            int s = 0;
            for (int k = 0; k < 4; ++k)
            {
                size_t xx = std::min<size_t>(cx + (k & 1), w - 1), yy = std::min<size_t>(cy + (k >> 1), h - 1);
                const unsigned char *p = &px[(yy * w + xx) * 4];
                s += (p[0] * 3 + p[1] * 6 + p[2]) / 10;
            }
            g[y * DR_GW + x] = (uint8_t)(s / 4);
        }
}

// Verschuiving (dx, dy) van de inhoud van a naar b binnen een rechthoek: b(x, y) ~ a(x - dx, y - dy). Zoekt in
// +-r rond (cx, cy), met stap 'st' tussen de vergeleken pixels. Beelden zijn gw x gh.
bool track_rect(const std::vector<uint8_t> &a, const std::vector<uint8_t> &b, int gw, int gh, int rx0, int rx1, int ry0,
                int ry1, int cx, int cy, int r, int st, int &dx, int &dy, float *score)
{
    double best = 1e18;
    int bx = cx, by = cy;
    for (int sy = cy - r; sy <= cy + r; ++sy)
        for (int sx = cx - r; sx <= cx + r; ++sx)
        {
            int x0 = std::max(rx0, rx0 + sx), x1 = std::min(rx1, rx1 + sx), y0 = std::max(ry0, ry0 + sy), y1 = std::min(ry1, ry1 + sy);
            x0 = std::max(x0, sx), y0 = std::max(y0, sy), x1 = std::min(x1, gw + sx), y1 = std::min(y1, gh + sy);
            long sum = 0, n = 0;
            for (int y = y0; y < y1; y += st)
                for (int x = x0; x < x1; x += st)
                    sum += abs((int)b[y * gw + x] - (int)a[(y - sy) * gw + (x - sx)]), n++;
            if (n < 60)
                continue;
            double m = (double)sum / n + 0.002 * (sx * sx + sy * sy); // kleine voorkeur voor geen verschuiving
            if (m < best)
                best = m, bx = sx, by = sy;
        }
    dx = bx, dy = by;
    if (score)
        *score = (float)best;
    return best < 1e17;
}

void half_size(const std::vector<uint8_t> &a, std::vector<uint8_t> &o)
{
    o.assign((DR_GW / 2) * (DR_GH / 2), 0);
    for (int y = 0; y < DR_GH / 2; ++y)
        for (int x = 0; x < DR_GW / 2; ++x)
            o[y * (DR_GW / 2) + x] = (uint8_t)((a[(2 * y) * DR_GW + 2 * x] + a[(2 * y) * DR_GW + 2 * x + 1] +
                                                a[(2 * y + 1) * DR_GW + 2 * x] + a[(2 * y + 1) * DR_GW + 2 * x + 1]) / 4);
}

// Hele beeld, grof-naar-fijn: eerst op halve grootte +-DR_R (= +-2*DR_R volle pixels), dan +-2 op volle grootte.
bool track_shift(const std::vector<uint8_t> &a, const std::vector<uint8_t> &b, int &dx, int &dy, float *score = nullptr)
{
    if (a.size() != (size_t)DR_GW * DR_GH || b.size() != a.size())
        return false;
    std::vector<uint8_t> ha, hb;
    half_size(a, ha);
    half_size(b, hb);
    int cx = 0, cy = 0;
    if (!track_rect(ha, hb, DR_GW / 2, DR_GH / 2, 0, DR_GW / 2, 0, DR_GH / 2, 0, 0, DR_R, 1, cx, cy, nullptr))
        return false;
    return track_rect(a, b, DR_GW, DR_GH, 0, DR_GW, 0, DR_GH, cx * 2, cy * 2, 2, 2, dx, dy, score);
}

// Zoom tussen a en b: verschuiving links min verschuiving rechts. Positief = inhoud trekt samen = camera stijgt.
int zoom_sign(const std::vector<uint8_t> &a, const std::vector<uint8_t> &b)
{
    int lx, ly, rx, ry;
    if (!track_rect(a, b, DR_GW, DR_GH, 4, DR_GW / 3, 4, DR_GH - 4, 0, 0, 14, 1, lx, ly, nullptr) ||
        !track_rect(a, b, DR_GW, DR_GH, DR_GW * 2 / 3, DR_GW - 4, 4, DR_GH - 4, 0, 0, 14, 1, rx, ry, nullptr))
        return 0;
    return lx - rx;
}

std::wstring dr_tile_path(int r, int c)
{
    wchar_t b[64];
    swprintf(b, 64, L"\\drone_%03d_%03d.bmp", r, c);
    return sat_dir() + b;
}

// Logboek van de drone-opname: modlab-satmap\drone.log (wordt bij elke start aangevuld, max ~2 MB dan opnieuw).
void dr_log(const char *fmt, ...)
{
    std::wstring p = sat_dir() + L"\\drone.log";
    FILE *f = _wfopen(p.c_str(), L"ab");
    if (!f)
        return;
    fseek(f, 0, SEEK_END);
    if (ftell(f) > 2000000)
    {
        fclose(f);
        f = _wfopen(p.c_str(), L"wb");
        if (!f)
            return;
    }
    fprintf(f, "%lu\t%d\t%d\t", (unsigned long)GetTickCount(), g_dr.st, g_dr.frame);
    va_list a;
    va_start(a, fmt);
    vfprintf(f, fmt, a);
    va_end(a);
    fputc('\n', f);
    fclose(f);
}

void dr_write_index()
{
    FILE *f = _wfopen((sat_dir() + L"\\dronemap.txt").c_str(), L"wb");
    if (!f)
        return;
    fprintf(f, "# ModLab FH6 drone-opname: per foto de positie van de linkerbovenhoek in pixels van het volle beeld\n");
    fprintf(f, "# (x naar rechts, y naar beneden), gemeten door beelden te vergelijken; foto's zijn verkleind tot 'out'.\n");
    fprintf(f, "game\tfh6\nexe\t%s\nrun\t%lu\nframe_w\t%u\nframe_h\t%u\nout\t%d\nrows\t%d\ncols\t%d\nfinished\t%d\n",
            g_exe_id.c_str(), g_dr.run, g_dr.w, g_dr.h, g_dcfg.out, g_dcfg.rows, g_dcfg.cols, g_dr.finished ? 1 : 0);
    for (auto &t : g_dr.tiles)
        fprintf(f, "tile\tdrone_%03d_%03d.bmp\t%.1f\t%.1f\n", t.r, t.c, t.px, t.py);
    fclose(f);
}

void dr_stop(reshade::api::effect_runtime *runtime, const char *nl, const char *en)
{
    if (g_dr.st == DR_IDLE)
        return;
    dr_log("stop\t%s (photos=%d)", en, g_dr.done);
    dr_release();
    if (g_dr.tap_frames > 0)
        g_key_send(g_dr.tap_sc, false, false), g_dr.tap_frames = 0;
    if (g_dcfg.hide_hud && g_dr.st != DR_FINDUP)
    {
        g_key_send(0x0E, false, true); // interface weer tonen (op de volgende toets-los volgt meteen)
        g_key_send(0x0E, false, false);
    }
    if (runtime && g_dr.fx_set)
        runtime->set_effects_state(g_dr.fx_was);
    g_dr.fx_set = false;
    if (g_dr.st == DR_FINDUP)
    {
        g_dr.st = DR_IDLE;
        g_dr_msg = tr(nl, en);
        return;
    }
    g_dr.st = DR_IDLE;
    dr_write_index();
    char b[200];
    snprintf(b, sizeof(b), "%s: %d %s", tr(nl, en), g_dr.done, tr("foto's (map modlab-satmap, dronemap.txt)", "photos (folder modlab-satmap, dronemap.txt)"));
    g_dr_msg = b;
}

void dr_start(reshade::api::effect_runtime *runtime)
{
    if (g_dr.st != DR_IDLE || g_sat.state != SAT_IDLE)
        return;
    g_dr = DroneJob();
    g_dr.run = (unsigned long)time(nullptr);
    g_dr.st = DR_SETTLE;
    if (g_dcfg.up_sc && g_dcfg.climb > 0)
    {
        g_dr.st = DR_CLIMB;
        g_key_send(g_dcfg.up_sc, g_dcfg.up_ext, true);
        g_dr.held = g_dcfg.up_sc, g_dr.held_ext = g_dcfg.up_ext;
    }
    if (g_dcfg.hide_hud)
        dr_tap(0x0E);
    CreateDirectoryW(sat_dir().c_str(), nullptr);
    dr_log("start\trun=%lu exe=%s rows=%d cols=%d advance=%d settle=%d every=%d keys=%d stabilize=%d hide_hud=%d up=0x%X "
           "climb=%d pad=%d",
           g_dr.run, g_exe_id.c_str(), g_dcfg.rows, g_dcfg.cols, g_dcfg.advance, g_dcfg.settle, g_dcfg.every,
           g_dcfg.keys, g_dcfg.stabilize ? 1 : 0, g_dcfg.hide_hud ? 1 : 0, g_dcfg.up_sc, g_dcfg.climb, (int)g_pad_state);
    g_dr_msg = tr("opname loopt: F2 stopt", "recording: F2 stops");
    g_open = false;
    if (runtime)
    {
        runtime->open_overlay(false, reshade::api::input_source::keyboard);
        g_dr.fx_was = runtime->get_effects_state();
        runtime->set_effects_state(false);
        g_dr.fx_set = true;
    }
}

// Volgen: nieuw grijsbeeld vergelijken met het vorige en de verschuiving optellen.
void dr_track(const std::vector<unsigned char> &px, uint32_t w, uint32_t h)
{
    std::vector<uint8_t> g;
    grey_small(px.data(), w, h, g);
    int dx = 0, dy = 0;
    bool ok = false;
    if (!g_dr.prev.empty() && (ok = track_shift(g_dr.prev, g, dx, dy)))
    {
        g_dr.tx += dx, g_dr.ty += dy, g_dr.sx += dx, g_dr.sy += dy;
        g_dr.still_frames = (dx == 0 && dy == 0) ? g_dr.still_frames + g_dcfg.every : 0;
    }
    // zoom > 0 = beeld trekt samen (drone hoger), < 0 = beeld groeit (drone zakt naar de grond)
    if (!g_dr.prev.empty() && (g_dr.frame % 10 == 0 || !ok))
        dr_log("track\tok=%d dx=%d dy=%d tx=%.0f ty=%.0f sx=%.0f sy=%.0f still=%d held=0x%X zoom=%d", ok ? 1 : 0, dx, dy,
               g_dr.tx, g_dr.ty, g_dr.sx, g_dr.sy, g_dr.still_frames, g_dr.held, zoom_sign(g_dr.prev, g));
    g_dr.prev.swap(g);
    g_dr.w = w, g_dr.h = h;
}

void dr_next_after_capture(reshade::api::effect_runtime *runtime)
{
    if (g_dr.col + 1 < g_dcfg.cols)
    {
        g_dr.col++;
        g_dr.st = DR_MOVE;
        g_dr.sx = g_dr.sy = 0;
        dr_press(g_dr.row % 2 ? 1 : 0);
    }
    else if (g_dr.row + 1 < g_dcfg.rows)
    {
        g_dr.st = DR_STEP;
        g_dr.sx = g_dr.sy = 0;
        dr_press(3);
    }
    else
    {
        g_dr.finished = true;
        dr_stop(runtime, "Drone-opname klaar", "Drone recording done");
    }
}

// Stijgtoets zoeken: per kandidaat 15 beelden wachten, beeld A, 12 beelden de toets indrukken, beeld B, los, spatie.
// Trekt de inhoud samen (zoom uit), dan is het de stijgtoets.
void dr_findup_tick(reshade::api::effect_runtime *runtime)
{
    std::vector<unsigned char> px;
    uint32_t w = 0, h = 0;
    std::vector<uint8_t> g;
    g_dr.wait++;
    if (g_dr.phase == 0 && g_dr.wait >= 15)
    {
        if (g_dr.cand >= UP_N)
            return dr_stop(runtime, "Geen stijgtoets gevonden: wijs in FH6 een toets toe aan drone omhoog",
                           "No ascend key found: bind a key to drone up in FH6");
        if (is_pad(UP_CANDS[g_dr.cand].sc)) // virtuele controller: eerst aansluiten; geen driver = overslaan
        {
            pad_connect();
            int ps = g_pad_status();
            if (ps < 0)
            {
                g_dr.cand++, g_dr.wait = 0;
                return;
            }
            if (ps == 0)
                return;
        }
        if (!g_dr_grab(runtime, px, w, h))
            return dr_stop(runtime, "Gestopt: geen screenshot", "Stopped: no screenshot");
        grey_small(px.data(), w, h, g_dr.base);
        const KeyCand &k = UP_CANDS[g_dr.cand];
        g_key_send(k.sc, k.ext, true);
        g_dr.held = k.sc, g_dr.held_ext = k.ext;
        g_dr.phase = 1, g_dr.wait = 0;
    }
    else if (g_dr.phase == 1 && g_dr.wait >= 12)
    {
        bool ok = g_dr_grab(runtime, px, w, h);
        dr_release();
        dr_stabilize();
        if (!ok)
            return dr_stop(runtime, "Gestopt: geen screenshot", "Stopped: no screenshot");
        grey_small(px.data(), w, h, g);
        int z = zoom_sign(g_dr.base, g);
        dr_log("findup\tcand=%s zoom=%d", UP_CANDS[g_dr.cand].name, z);
        if (z >= 2)
        {
            const KeyCand &k = UP_CANDS[g_dr.cand];
            g_dcfg.up_sc = k.sc, g_dcfg.up_ext = k.ext;
            char b[160];
            snprintf(b, sizeof(b), "%s: %s", tr("Stijgtoets gevonden", "Ascend key found"), k.name);
            dr_stop(runtime, b, b); // tijdens het zoeken: geen index, alleen de melding
            return;
        }
        g_dr.cand++, g_dr.phase = 0, g_dr.wait = 0;
    }
}

void dr_findup_start(reshade::api::effect_runtime *runtime)
{
    if (g_dr.st != DR_IDLE || g_sat.state != SAT_IDLE)
        return;
    g_dr = DroneJob();
    g_dr.st = DR_FINDUP;
    CreateDirectoryW(sat_dir().c_str(), nullptr);
    dr_log("findup_start\tpad=%d", (int)g_pad_state);
    g_dr_msg = tr("stijgtoets zoeken: niets aanraken (F2 stopt)", "looking for the ascend key: hands off (F2 stops)");
    g_open = false;
    if (runtime)
        runtime->open_overlay(false, reshade::api::input_source::keyboard);
}

void dr_tick(reshade::api::effect_runtime *runtime)
{
    if (g_dr.st == DR_IDLE)
        return;
    dr_tap_tick();
    g_dr.frame++;
    if ((g_dr.st == DR_CLIMB || g_dr.st == DR_FINDUP) && is_wheel(g_dr.held))
        g_key_send(g_dr.held, false, true); // wiel: elke beeld een klik zolang "ingedrukt"
    if (g_dr.st == DR_CLIMB)
    {
        if (is_pad(g_dr.held)) // stijgtijd pas tellen als de game de virtuele controller ziet
        {
            int ps = g_pad_status();
            if (ps < 0)
            {
                const char *e = pad_error();
                return dr_stop(runtime, e, e);
            }
            if (ps == 0 || g_dr.tap_frames > 0) // ook wachten tot Backspace (interface verbergen) weer los is
            {
                g_dr.frame = 0;
                return;
            }
            g_key_send(g_dr.held, false, true); // (opnieuw) indrukken: na een toetsaanslag weer de controller
        }
        if (g_dr.frame % 15 == 0)
        {
            std::vector<unsigned char> px;
            uint32_t w = 0, h = 0;
            std::vector<uint8_t> g;
            if (g_dr_grab(runtime, px, w, h))
            {
                grey_small(px.data(), w, h, g);
                dr_log("climb\tpad=%d held=0x%X zoom=%d", g_pad_status(), g_dr.held,
                       g_dr.base.empty() ? 0 : zoom_sign(g_dr.base, g));
                g_dr.base.swap(g);
            }
        }
        if (g_dr.frame >= g_dcfg.climb)
        {
            dr_log("climb_end");
            dr_release();
            dr_stabilize();
            g_dr.st = DR_SETTLE;
            g_dr.held_frames = -g_dcfg.settle; // extra wachten na het stijgen
            g_dr.prev.clear();
        }
        return;
    }
    if (g_dr.st == DR_FINDUP)
        return dr_findup_tick(runtime);
    bool want = g_dr.frame % std::max(1, g_dcfg.every) == 0;
    if (g_dr.st == DR_SETTLE)
    {
        g_dr.held_frames++;
        if (want || g_dr.held_frames >= g_dcfg.settle)
        {
            std::vector<unsigned char> px;
            uint32_t w = 0, h = 0;
            if (!g_dr_grab(runtime, px, w, h))
                return dr_stop(runtime, "Opname gestopt: geen screenshot", "Recording stopped: no screenshot");
            dr_track(px, w, h);
            if (g_dr.held_frames >= g_dcfg.settle)
            {
                int c = g_dr.row % 2 ? g_dcfg.cols - 1 - g_dr.col : g_dr.col;
                float scale = (float)w / DR_GW;
                // de camera schoof tegengesteld aan de inhoud
                g_dr.tiles.push_back({g_dr.row, c, -g_dr.tx * scale, -g_dr.ty * scale});
                bool saved = write_file(dr_tile_path(g_dr.row, c), encode_tile(px.data(), (int)w, (int)h, 1000, g_dcfg.out));
                if (saved)
                    g_dr.done++;
                dr_log("photo\tr=%d c=%d px=%.0f py=%.0f saved=%d w=%u h=%u", g_dr.row, c, -g_dr.tx * scale,
                       -g_dr.ty * scale, saved ? 1 : 0, w, h);
                dr_write_index();
                g_dr.held_frames = 0;
                dr_next_after_capture(runtime);
            }
        }
        return;
    }
    // DR_MOVE / DR_STEP: toets ingedrukt houden en volgen
    g_dr.held_frames++;
    if (!want)
        return;
    std::vector<unsigned char> px;
    uint32_t w = 0, h = 0;
    if (!g_dr_grab(runtime, px, w, h))
        return dr_stop(runtime, "Opname gestopt: geen screenshot", "Recording stopped: no screenshot");
    dr_track(px, w, h);
    // afstand in elke richting (de drone kan gedraaid hangen); de kortste beeldzijde als maat = altijd genoeg overlap
    float moved = std::hypot(g_dr.sx, g_dr.sy);
    float need = g_dcfg.advance / 1000.0f * DR_GH;
    bool stuck = g_dr.still_frames >= g_dcfg.stuck || g_dr.held_frames > 1800;
    if (moved >= need)
    {
        dr_log("moved\tst=%d row=%d col=%d moved=%.1f need=%.1f", g_dr.st, g_dr.row, g_dr.col, moved, need);
        dr_release();
        dr_stabilize();
        if (g_dr.st == DR_STEP)
            g_dr.row++, g_dr.col = 0;
        g_dr.st = DR_SETTLE;
        g_dr.held_frames = 0;
    }
    else if (stuck)
    {
        dr_log("stuck\tst=%d row=%d col=%d moved=%.1f still=%d held_frames=%d", g_dr.st, g_dr.row, g_dr.col, moved,
               g_dr.still_frames, g_dr.held_frames);
        dr_release();
        if (g_dr.st == DR_MOVE && g_dr.row + 1 < g_dcfg.rows)
        {
            // rand van het bereik in deze rij: zijwaarts naar de volgende rij
            g_dr.st = DR_STEP;
            g_dr.sx = g_dr.sy = 0;
            dr_press(3);
        }
        else
        {
            g_dr.finished = true;
            dr_stop(runtime, "Rand van het bereik: opname gestopt", "Edge of range: recording stopped");
        }
    }
}

void dr_test_tick()
{
    if (g_dr_test_until && GetTickCount() >= g_dr_test_until)
    {
        g_dr_test_until = 0;
        dr_release();
    }
}

void drone_ui(reshade::api::effect_runtime *runtime)
{
    ImGui::SeparatorText(tr("Opnemen met de drone (zonder geheugen)", "Record with the drone (no memory)"));
    ImGui::TextWrapped("%s", tr("Vlieg met de drone naar een vast startpunt (linksboven van het gebied), op de gewenste "
                                "hoogte, recht naar beneden kijkend. Klik 'Opnemen met de drone': het menu vliegt zelf rijen "
                                "(vooruit, opzij, achteruit) en neemt foto's met de gemeten verschuiving. F2 stopt.",
                                "Fly the drone to a fixed start point (top left of the area), at the height you want, "
                                "looking straight down. Click 'Record with the drone': the menu flies rows by itself "
                                "(forward, sideways, back) and takes photos with the measured offset. F2 stops."));
    DroneCfg &c = g_dcfg;
    ImGui::RadioButton(tr("letters (plek van W A S D, AZERTY: Z Q S D)", "letters (W A S D position)"), &c.keys, 0);
    ImGui::SameLine();
    ImGui::RadioButton(tr("pijltjes", "arrows"), &c.keys, 1);
    ImGui::Checkbox(tr("na elke beweging spatie (stabiliseren)", "space after each move (stabilise)"), &c.stabilize);
    ImGui::Checkbox(tr("toetshints van FH6 verbergen (Backspace)", "hide FH6 key hints (Backspace)"), &c.hide_hud);
    ImGui::Text("%s: %s", tr("Stijgtoets", "Ascend key"), c.up_sc ? up_key_name() : tr("nog niet gevonden", "not found yet"));
    ImGui::SameLine();
    ImGui::BeginDisabled(g_dr.st != DR_IDLE);
    if (ImGui::SmallButton(tr("Stijgtoets zoeken", "Find ascend key")))
        dr_findup_start(runtime);
    ImGui::EndDisabled();
    ImGui::BeginDisabled(g_dr.st != DR_IDLE);
    if (ImGui::SmallButton(tr("Stijgen met virtuele controller (RT)", "Ascend with virtual controller (RT)")))
    {
        c.up_sc = PAD_RT, c.up_ext = false;
        pad_connect();
    }
    ImGui::EndDisabled();
    if (g_pad_state != 0)
    {
        ImGui::SameLine();
        int ps = g_pad_status();
        ImGui::TextUnformatted(ps > 0    ? tr("controller klaar", "controller ready")
                               : ps == 0 ? tr("controller aansluiten...", "plugging in controller...")
                                         : pad_error());
    }
    ImGui::SetNextItemWidth(120);
    ImGui::InputInt(tr("eerst stijgen (beelden, 30 = ~1 s)", "climb first (frames, 30 = ~1 s)"), &c.climb, 30);
    c.climb = std::max(0, std::min(1800, c.climb));
    ImGui::SetNextItemWidth(120);
    ImGui::InputInt(tr("rijen", "rows"), &c.rows);
    ImGui::SetNextItemWidth(120);
    ImGui::InputInt(tr("foto's per rij", "photos per row"), &c.cols);
    ImGui::SetNextItemWidth(120);
    ImGui::InputInt(tr("opschuiven (promille van het beeld)", "advance (per mille of the view)"), &c.advance, 50);
    ImGui::SetNextItemWidth(120);
    ImGui::InputInt(tr("wachten na loslaten (beelden)", "wait after release (frames)"), &c.settle, 5);
    c.rows = std::max(1, std::min(200, c.rows));
    c.cols = std::max(1, std::min(200, c.cols));
    c.advance = std::max(200, std::min(900, c.advance));
    c.settle = std::max(5, std::min(300, c.settle));
    bool busy = g_dr.st != DR_IDLE || g_sat.state != SAT_IDLE;
    ImGui::BeginDisabled(busy);
    if (ImGui::Button(tr("Opnemen met de drone", "Record with the drone")))
        dr_start(runtime);
    ImGui::SameLine();
    if (ImGui::Button(tr("Toets testen: 1 s vooruit", "Test keys: 1 s forward")))
    {
        g_open = false;
        if (runtime)
            runtime->open_overlay(false, reshade::api::input_source::keyboard);
        dr_press(0);
        g_dr_test_until = GetTickCount() + 1000;
    }
    // Triggers apart testen: zo is te zien of de drone een hoogtegrens heeft (LT laat dalen, daarna moet RT weer stijgen)
    for (int t = 0; t < 2; ++t)
    {
        uint16_t k = t == 0 ? PAD_RT : PAD_LT;
        if (t)
            ImGui::SameLine();
        if (ImGui::Button(t == 0 ? tr("RT 2 s (stijgen)", "RT 2 s (ascend)") : tr("LT 2 s (dalen)", "LT 2 s (descend)")))
        {
            g_open = false;
            if (runtime)
                runtime->open_overlay(false, reshade::api::input_source::keyboard);
            dr_release();
            g_key_send(k, false, true);
            g_dr.held = k, g_dr.held_ext = false;
            g_dr_test_until = GetTickCount() + (g_pad_status() > 0 ? 2000 : 3500); // nog niet aangesloten: wachttijd erbij
            CreateDirectoryW(sat_dir().c_str(), nullptr);
            dr_log("trigger_test\t%s pad=%d", t == 0 ? "RT" : "LT", g_pad_status());
        }
    }
    ImGui::EndDisabled();
    if (!g_dr_msg.empty())
        ImGui::TextWrapped("%s", g_dr_msg.c_str());
}

// ------------------------------------------------------------------------------------------------ camera automatisch
// Zonder vliegen: de drone hangt stil en kijkt naar beneden. Eerst de gewone eerste zoekopdracht plus een paar rondes
// 'gelijk' (alles wat vanzelf beweegt valt weg). Daarna, elk beeld vanuit on_present: de helft van de kandidaten een
// paar beelden 30 m hoger zetten en het beeld vergelijken met ervoor (verkleind naar grijswaarden). Verandert het beeld
// duidelijk meer dan de ruis, dan zit de camera in die helft, anders in de andere. Na ~log2(n) stappen blijft er één
// over; die wordt nog één keer apart gecontroleerd en dan als camera ingesteld (met pointerscan).
const size_t AC_MAX = 40000;  // meer kandidaten: eerst met de hand verfijnen (elk beeld schrijven kost tijd)
const int AC_GW = 64, AC_GH = 36; // vergelijkingsbeeld
const int AC_HOLD = 4, AC_WAIT = 6;
enum AcState { AC_IDLE = 0, AC_PREP, AC_BASE, AC_BASE2, AC_HOLD_ST, AC_RESTORE };
struct AutoCam
{
    int st = AC_IDLE, frames = 0, steps = 0;
    bool verify = false;
    std::vector<CamCand> c;      // huidige kandidaten
    size_t half = 0;             // c[0..half) wordt getest
    std::vector<float> old;      // oude waarden van de testgroep
    std::vector<uint8_t> base, base2;
    float noise = 0;
};
AutoCam g_ac;
volatile LONG g_ac_request = 0;  // 1 = de voorbereiding is klaar, on_present mag beginnen

// Grijswaardenbeeld AC_GW x AC_GH uit een screenshot (RGBA8 of 10-bit).
bool ac_grab_real(reshade::api::effect_runtime *runtime, std::vector<uint8_t> &g)
{
    if (!runtime)
        return false;
    uint32_t w = 0, h = 0;
    runtime->get_screenshot_width_and_height(&w, &h);
    if (!w || !h)
        return false;
    std::vector<unsigned char> px((size_t)w * h * 4);
    if (!runtime->capture_screenshot(px.data()))
        return false;
    if (looks_rgb10(px.data(), (size_t)w * h))
        rgb10_to_rgba8(px.data(), (size_t)w * h);
    g.assign(AC_GW * AC_GH, 0);
    for (int y = 0; y < AC_GH; ++y)
        for (int x = 0; x < AC_GW; ++x)
        {
            const unsigned char *p = &px[(((size_t)(y * h / AC_GH + h / AC_GH / 2)) * w + (x * w / AC_GW + w / AC_GW / 2)) * 4];
            g[y * AC_GW + x] = (uint8_t)((p[0] * 3 + p[1] * 6 + p[2]) / 10);
        }
    return true;
}
bool (*g_ac_grab)(reshade::api::effect_runtime *, std::vector<uint8_t> &) = ac_grab_real;

float ac_diff(const std::vector<uint8_t> &a, const std::vector<uint8_t> &b)
{
    if (a.size() != b.size() || a.empty())
        return 0;
    double s = 0;
    for (size_t i = 0; i < a.size(); ++i)
        s += abs((int)a[i] - (int)b[i]);
    return (float)(s / a.size());
}

bool ac_running() { return g_ac.st != AC_IDLE; }

void ac_stop(const std::string &m)
{
    g_ac = AutoCam();
    cmsg(m);
}

DWORD WINAPI ac_prep_thread(LPVOID)
{
    cam_first_thread(nullptr);
    for (int i = 0; i < 3; ++i)
    {
        Sleep(400);
        cam_next_thread((LPVOID)(intptr_t)0);
    }
    size_t n;
    {
        Guard g(g_cam_lock);
        n = g_cam.size();
    }
    if (n == 0)
        cmsg(tr("geen kandidaten: is de positie van de auto gevonden en hangt de drone vlak bij de auto?",
                "no candidates: is the car position found and is the drone close to the car?"));
    else if (n > AC_MAX)
    {
        char b[260];
        snprintf(b, sizeof(b), tr("nog %zu kandidaten (te veel om automatisch te testen): vlieg een stukje omhoog of omlaag en klik 'Hoger' of 'Lager', daarna opnieuw 'Automatisch zoeken' -> 'Verder automatisch'",
                                  "still %zu candidates (too many to test automatically): fly up or down a bit and click 'Higher' or 'Lower', then 'Continue automatically'"),
                 n);
        cmsg(b);
    }
    else
        InterlockedExchange(&g_ac_request, 1);
    InterlockedExchange(&g_cam_busy, 0);
    return 0;
}

// Start: met fresh = true eerst een nieuwe zoekopdracht, anders verder met de huidige kandidaten.
void ac_start(bool fresh)
{
    if (g_ac.st != AC_IDLE || InterlockedExchange(&g_cam_busy, 1) != 0)
        return;
    if (fresh)
    {
        cmsg(tr("zoeken... laat de drone stil hangen", "searching... keep the drone still"));
        CreateThread(nullptr, 0, ac_prep_thread, nullptr, 0, nullptr);
        return;
    }
    size_t n;
    {
        Guard g(g_cam_lock);
        n = g_cam.size();
    }
    InterlockedExchange(&g_cam_busy, 0);
    if (n == 0 || n > AC_MAX)
        return cmsg(tr("eerst verfijnen tot hoogstens 40000 kandidaten", "refine to at most 40000 candidates first"));
    InterlockedExchange(&g_ac_request, 1);
}

void ac_write_group(bool up)
{
    for (size_t i = 0; i < g_ac.half; ++i)
    {
        const float *o = &g_ac.old[i * 3];
        float v[3] = {o[0], o[1] + (up ? 30.0f : 0.0f), o[2]};
        wr(g_ac.c[i].a, v, 12);
    }
}

void ac_next_group()
{
    if (g_ac.c.size() == 1 && g_ac.verify)
        g_ac.half = 1;
    else if (g_ac.c.size() == 1)
    {
        g_ac.verify = true;
        g_ac.half = 1;
    }
    else
        g_ac.half = (g_ac.c.size() + 1) / 2;
    g_ac.old.assign(g_ac.half * 3, 0);
    for (size_t i = 0; i < g_ac.half; ++i)
        if (!rd(g_ac.c[i].a, &g_ac.old[i * 3], 12))
            memcpy(&g_ac.old[i * 3], g_ac.c[i].v, 12);
    g_ac.st = AC_BASE;
    g_ac.frames = 0;
}

// Elk beeld vanuit on_present.
void ac_tick(reshade::api::effect_runtime *runtime)
{
    if (g_ac.st == AC_IDLE)
    {
        if (InterlockedExchange(&g_ac_request, 0) == 0)
            return;
        Guard g(g_cam_lock);
        g_ac = AutoCam();
        g_ac.c = g_cam;
        g_ac.st = AC_PREP;
        g_open = false; // geen menu in de vergelijkingsbeelden
        if (runtime)
            runtime->open_overlay(false, reshade::api::input_source::keyboard);
        return;
    }
    g_ac.frames++;
    switch (g_ac.st)
    {
    case AC_PREP:
        if (g_ac.frames >= AC_WAIT)
            ac_next_group();
        return;
    case AC_BASE:
        if (!g_ac_grab(runtime, g_ac.base))
            return ac_stop(tr("automatisch zoeken gestopt: geen screenshot mogelijk", "automatic search stopped: no screenshot"));
        g_ac.st = AC_BASE2;
        g_ac.frames = 0;
        return;
    case AC_BASE2:
        if (g_ac.frames < 2)
            return;
        if (!g_ac_grab(runtime, g_ac.base2))
            return ac_stop(tr("automatisch zoeken gestopt: geen screenshot mogelijk", "automatic search stopped: no screenshot"));
        g_ac.noise = ac_diff(g_ac.base, g_ac.base2);
        g_ac.st = AC_HOLD_ST;
        g_ac.frames = 0;
        ac_write_group(true);
        return;
    case AC_HOLD_ST:
    {
        if (g_ac.frames < AC_HOLD)
            return ac_write_group(true);
        std::vector<uint8_t> now;
        bool ok = g_ac_grab(runtime, now);
        ac_write_group(false);
        if (!ok)
            return ac_stop(tr("automatisch zoeken gestopt: geen screenshot mogelijk", "automatic search stopped: no screenshot"));
        float d = ac_diff(g_ac.base2, now);
        bool moved = d > std::max(4.0f * g_ac.noise, 6.0f);
        g_ac.steps++;
        if (g_ac.verify)
        {
            if (moved)
            {
                uintptr_t a = g_ac.c[0].a;
                char b[200];
                snprintf(b, sizeof(b), "%s (%d %s)", tr("camera automatisch gevonden", "camera found automatically"), g_ac.steps,
                         tr("stappen", "steps"));
                g_ac = AutoCam();
                use_as_camera(a);
                cmsg(b);
                return;
            }
            return ac_stop(tr("geen kandidaat bewoog het beeld: hangt de drone stil? Probeer opnieuw of verfijn met de hand",
                              "no candidate moved the view: is the drone still? Try again or refine by hand"));
        }
        if (moved)
            g_ac.c.resize(g_ac.half);
        else
            g_ac.c.erase(g_ac.c.begin(), g_ac.c.begin() + g_ac.half);
        if (g_ac.c.empty())
            return ac_stop(tr("geen kandidaat over: probeer opnieuw", "no candidate left: try again"));
        g_ac.st = AC_RESTORE;
        g_ac.frames = 0;
        char b[160];
        snprintf(b, sizeof(b), "%s: %zu %s", tr("automatisch", "automatic"), g_ac.c.size(), tr("kandidaten over", "candidates left"));
        cmsg(b);
        return;
    }
    case AC_RESTORE:
        if (g_ac.frames >= AC_WAIT)
            ac_next_group();
        return;
    }
}

void tab_map(reshade::api::effect_runtime *runtime)
{
    bool have_pos = pos_addr() != 0, have_cam = cam_addr() != 0;
    ImGui::Text("%s: %s   %s: %s", tr("Positie", "Position"), have_pos ? tr("ja", "yes") : tr("nee", "no"),
                tr("Camera", "Camera"), have_cam ? tr("ja", "yes") : tr("nee", "no"));
    if (!have_pos && !have_cam)
        ImGui::TextColored(ImVec4(1, 0.8f, 0.3f, 1), "%s",
                           tr("Geen positie nodig: zoek de camera met Camera > 'Zonder positie van de auto' (drone opzij "
                              "vliegen). Zonder positie blijft de opname binnen het bereik van de drone.",
                              "No position needed: find the camera with Camera > 'Without the car position' (fly the "
                              "drone sideways). Without a position the recording stays within drone range."));
    else if (!have_cam)
        ImGui::TextColored(ImVec4(1, 0.8f, 0.3f, 1), "%s",
                           tr("Stap 2: ga in de Drone-modus, hang stil boven de auto en kijk recht naar beneden, dan "
                              "Camera > Automatisch zoeken.",
                              "Step 2: enter Drone mode, hover above the car looking straight down, then Camera > Find "
                              "automatically."));
    ImGui::TextWrapped("%s", tr("Zet de game op middag en helder weer (fotomodus), ga in de Drone-modus en kijk recht naar "
                                "beneden. Begin met 'Proef rond mij' (3 x 3 vakken). F2 stopt de opname.",
                                "Set the game to midday and clear weather (photo mode), enter Drone mode and look straight "
                                "down. Start with 'Test around me' (3 x 3 tiles). F2 stops the recording."));
    SatCfg &c = g_satcfg;
    ImGui::SetNextItemWidth(120);
    ImGui::InputFloat(tr("stap (m)", "step (m)"), &c.step, 10, 50, "%.0f");
    ImGui::SetNextItemWidth(120);
    ImGui::InputFloat(tr("camerahoogte boven de auto (m)", "camera height above the car (m)"), &c.height, 10, 50, "%.0f");
    ImGui::SetNextItemWidth(120);
    ImGui::InputFloat(tr("wachten per vak (ms)", "wait per tile (ms)"), &c.settle, 250, 1000, "%.0f");
    ImGui::SetNextItemWidth(120);
    ImGui::InputInt(tr("uitsnede (promille)", "crop (per mille)"), &c.crop, 50, 100);
    ImGui::SetNextItemWidth(120);
    ImGui::InputInt(tr("tegel (px)", "tile (px)"), &c.out, 64, 256);
    c.crop = std::max(100, std::min(1000, c.crop));
    c.out = std::max(64, std::min(2048, c.out));
    c.settle = std::max(250.0f, c.settle);
    ImGui::SeparatorText(tr("Gebied (wereldcoördinaten)", "Area (world coordinates)"));
    ImGui::SetNextItemWidth(220);
    ImGui::InputFloat2("x min / max", &c.xmin, "%.0f");
    ImGui::SetNextItemWidth(220);
    ImGui::InputFloat2("z min / max", &c.zmin, "%.0f");
    float car[3];
    if (have_pos && car_pos(car))
    {
        ImGui::TextDisabled("%s: x %.0f  z %.0f", tr("auto nu", "car now"), car[0], car[2]);
        ImGui::SameLine();
        if (ImGui::SmallButton(tr("als hoek 1", "as corner 1")))
            c.xmin = car[0], c.zmin = car[2];
        ImGui::SameLine();
        if (ImGui::SmallButton(tr("als hoek 2", "as corner 2")))
            c.xmax = car[0], c.zmax = car[2];
        if (c.xmin > c.xmax)
            std::swap(c.xmin, c.xmax);
        if (c.zmin > c.zmax)
            std::swap(c.zmin, c.zmax);
    }
    int cols = (int)std::floor((c.xmax - c.xmin) / std::max(10.0f, c.step)) + 1;
    int rows = (int)std::floor((c.zmax - c.zmin) / std::max(10.0f, c.step)) + 1;
    ImGui::TextDisabled("%d x %d = %d %s, ~%.0f min", cols, rows, cols * rows, tr("vakken", "tiles"),
                        cols * rows * (c.settle + 300) / 60000.0);
    if (!have_cam)
        ImGui::BeginDisabled();
    if (ImGui::Button(tr("Proef rond mij", "Test around me")))
        sat_start(runtime, false, true);
    ImGui::SameLine();
    if (ImGui::Button(tr("Hele gebied opnemen", "Record the whole area")))
        sat_start(runtime, false, false);
    ImGui::SameLine();
    if (ImGui::Button(tr("Doorgaan", "Continue")))
        sat_start(runtime, true, false);
    if (!have_cam)
        ImGui::EndDisabled();
    if (!g_sat_msg.empty())
        ImGui::TextWrapped("%s", g_sat_msg.c_str());
    drone_ui(runtime);
}

void draw_menu(reshade::api::effect_runtime *runtime)
{
    if (!g_open)
        return;
    ImGui::SetNextWindowSize(ImVec2(620, 560), ImGuiCond_FirstUseEver);
    if (!ImGui::Begin("ModLab FH6 menu###modlab_fh6_menu", &g_open, ImGuiWindowFlags_NoCollapse))
    {
        ImGui::End();
        return;
    }
    if (!g_error.empty())
        ImGui::TextWrapped("%s", g_error.c_str());
    if (!g_ack)
    {
        ImGui::TextColored(ImVec4(1, 0.35f, 0.3f, 1), "%s", tr("De waarschuwing is niet bevestigd in ModLab: het menu toont alleen telemetrie.",
                                                               "The warning was not confirmed in ModLab: the menu only shows telemetry."));
        tab_live();
        ImGui::End();
        return;
    }
    if (!g_ack_ingame)
    {
        ImGui::TextColored(ImVec4(1, 0.35f, 0.3f, 1), "%s", tr("ALLEEN OFFLINE", "OFFLINE ONLY"));
        ImGui::TextWrapped("%s", tr("Speel je online (Horizon Life, veilinghuis, races), sluit dan de game en start zonder dit menu. "
                                    "Playground Games bant voor geheugenaanpassingen.",
                                    "If you play online (Horizon Life, auction house, races), close the game and start without "
                                    "this menu. Playground Games bans for memory changes."));
        if (ImGui::Button(tr("Ik speel offline", "I am playing offline")))
            g_ack_ingame = true;
        ImGui::End();
        return;
    }
    if (ImGui::BeginTabBar("##tabs"))
    {
        if (ImGui::BeginTabItem("Live")) { tab_live(); ImGui::EndTabItem(); }
        if (ImGui::BeginTabItem("Teleport")) { tab_teleport(); ImGui::EndTabItem(); }
        if (ImGui::BeginTabItem(tr("Zoeker", "Finder"))) { tab_finder(); ImGui::EndTabItem(); }
        if (ImGui::BeginTabItem(tr("Waarden", "Values"))) { tab_values(); ImGui::EndTabItem(); }
        if (ImGui::BeginTabItem("Camera")) { tab_camera(); ImGui::EndTabItem(); }
        if (ImGui::BeginTabItem(tr("Kaart", "Map"))) { tab_map(runtime); ImGui::EndTabItem(); }
        if (ImGui::BeginTabItem("Info")) { tab_info(); ImGui::EndTabItem(); }
        ImGui::EndTabBar();
    }
    ImGui::End();
}

DWORD WINAPI start_thread(LPVOID);
LONG g_started = 0; // threads, geheugen en netwerk pas na de eerste keer openen (zie DllMain)

void on_present(reshade::api::effect_runtime *runtime)
{
    dr_test_tick();
    if (g_dr.st != DR_IDLE)
    {
        if (runtime->is_key_pressed(g_key))
            return dr_stop(runtime, "Opname gestopt", "Recording stopped");
        return dr_tick(runtime);
    }
    if (g_sat.state != SAT_IDLE)
    {
        if (runtime->is_key_pressed(g_key))
            return sat_stop(runtime, "Opname gestopt", "Recording stopped");
        return sat_tick(runtime);
    }
    if (ac_running() || g_ac_request)
    {
        if (ac_running() && runtime->is_key_pressed(g_key))
        {
            for (size_t i = 0; i < g_ac.half && g_ac.st == AC_HOLD_ST; ++i)
                wr(g_ac.c[i].a, &g_ac.old[i * 3], 12);
            return ac_stop(tr("automatisch zoeken gestopt", "automatic search stopped"));
        }
        ac_tick(runtime);
        if (ac_running())
            return;
    }
    nt_test_tick(GetTickCount());
    if (g_started)
        car_cache_tick();
    if (g_cam_test)
    {
        if (GetTickCount() < g_cam_test_until)
            wr(g_cam_test, g_cam_test_v, 12);
        else
            g_cam_test = 0;
    }
    if (runtime->is_key_pressed(g_key))
    {
        g_open = !g_open;
        if (g_open && InterlockedExchange(&g_started, 1) == 0)
            CreateThread(nullptr, 0, start_thread, nullptr, 0, nullptr);
        runtime->open_overlay(g_open, reshade::api::input_source::keyboard);
    }
}

bool on_open_overlay(reshade::api::effect_runtime *, bool open, reshade::api::input_source)
{
    if (!open)
        g_open = false;
    return false;
}

void on_overlay(reshade::api::effect_runtime *runtime)
{
    bool was = g_open;
    draw_menu(runtime);
    if (was && !g_open)
        runtime->open_overlay(false, reshade::api::input_source::keyboard); // gesloten met het kruisje
}

DWORD WINAPI start_thread(LPVOID)
{
    init_module();
    load_found();
    CreateThread(nullptr, 0, tele_thread, nullptr, 0, nullptr);
    CreateThread(nullptr, 0, scan_thread, nullptr, 0, nullptr);
    CreateThread(nullptr, 0, freeze_thread, nullptr, 0, nullptr);
#ifdef _WIN32
    CreateThread(nullptr, 0, dataout_thread, nullptr, 0, nullptr);
#endif
    return 0;
}
} // namespace

BOOL APIENTRY DllMain(HMODULE module, DWORD reason, LPVOID)
{
    switch (reason)
    {
    case DLL_PROCESS_ATTACH:
        g_module = module;
        if (!reshade::register_addon(module))
            return FALSE;
        load_data();
        reshade::register_event<reshade::addon_event::reshade_present>(on_present);
        reshade::register_event<reshade::addon_event::reshade_open_overlay>(on_open_overlay);
        reshade::register_event<reshade::addon_event::reshade_overlay>(on_overlay);
        // Bij het laden niets starten: geen threads, geen geheugen lezen, geen netwerk. FH6 (20-12-2026) sloot zichzelf
        // binnen een seconde af toen de add-on dat al tijdens het opstarten deed. Alles start bij de eerste F2
        // (on_present), als de game al draait.
        break;
    case DLL_PROCESS_DETACH:
        reshade::unregister_addon(module);
        break;
    }
    return TRUE;
}
