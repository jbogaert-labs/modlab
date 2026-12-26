// ModLab GTA-menu: ReShade-add-on voor GTA III, Vice City en San Andreas (The Definitive Edition).
//
// Twee menu's:
//   F2 (instelbaar) - het MODMENU, met de muis (klikken) of de pijltjes te bedienen (Enter/rechts = kiezen,
//             Backspace/links = terug, PageUp/PageDown, Home/End, een letter = naar het volgende item met die letter).
//             De toetsen komen van ReShade zelf (is_key_down), net als F1/F2; GetAsyncKeyState blijft als reserve. Echte mods via de
//             scriptcommando's van de game: elke auto spawnen, speler, wapens, wereld, teleport. Het menu zet de
//             opdracht in een wachtrij; het CLEO Redux-script CLEO/modlab-menu[mem][dll].js (cleo/modlab-menu.js)
//             haalt die op via de geëxporteerde functies hieronder (modlab_cmd_next ...) en voert ze uit. Zonder
//             CLEO Redux toont het menu dat de brug ontbreekt.
//   F1 (instelbaar) - het cheatmenu. Tabbladen:
//   Cheats  - alle cheatcodes van de game; klik = het menu typt de code voor je (zoals de game cheats verwacht).
//   Auto's  - alle auto's in de game (modelnamen uit de pak), met beschrijving en welke ModLab-pak ze vervangt;
//             auto's waarvoor een spawn-cheat bestaat kun je hier spawnen.
//   Info    - versie en uitleg.
// Satellietkaart opnemen (F2 > Satellietkaart): de CLEO-brug hangt de camera recht naar beneden boven elk vak van een
//   raster (middag, helder weer, geen HUD/verkeer), de add-on neemt per vak een screenshot (capture_screenshot),
//   snijdt het midden uit, verkleint het en schrijft tile_<rij>_<kolom>.bmp in modlab-satmap\ naast de add-on.
//   ModLab haalt die tegels op en zet ze aan elkaar (plugins/gta_satmap.py). F2 of Esc tijdens het opnemen = stoppen.
// Het menu leest zijn gegevens uit modlab-gta-menu.txt naast deze add-on; ModLab schrijft dat bestand per game.
// Het F1-menu verandert niets in het geheugen van de game: cheats worden als toetsaanslagen verstuurd.
//
// Bouwen (op Linux): ./build.sh  ->  modlab_gta_menu.addon64
// Licenties: ReShade-API (BSD-3), Dear ImGui (MIT), zie third_party/.
//
// Compiler-opmerking: ReShade is met MSVC gebouwd, deze add-on met MinGW. Dat werkt hier omdat
// reshade::api::effect_runtime een enkele erfketen zonder overloads of virtuele destructors heeft (zelfde
// vtable-volgorde), en omdat we geen ImGui-functies gebruiken die een struct (ImVec2) teruggeven.

#include <windows.h>
#include <objbase.h>
#ifdef _WIN32
#include <mmdeviceapi.h>
#include <audioclient.h>
#endif  // MinGW: __uuidof (gebruikt in ReShade-templates die deze add-on niet aanroept)
#define ImTextureID ImU64
#include <imgui.h>
#include <reshade.hpp>

#include <algorithm>
#include <atomic>
#include <cctype>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cwchar>
#include <ctime>
#include <deque>
#include <string>
#include <vector>

extern "C" {
__declspec(dllexport) extern const char *NAME;
__declspec(dllexport) extern const char *DESCRIPTION;
}
const char *NAME = "ModLab GTA menu";
const char *DESCRIPTION =
    "F2: modmenu (muis of pijltjes, via CLEO Redux, met satellietkaart opnemen), F1: cheats en auto's voor GTA III, Vice City en San Andreas DE.";

namespace
{
struct Cheat { std::string code, nl, en; };
struct Car { std::string model, label, description, spawn, replaced, kind; int id = 0; };
struct Weapon { int type, model; std::string label; };
struct Weather { int id; std::string label; };
// Satellietkaart: raster in wereldcoördinaten (meter), camerahoogte (absolute z), uitsnede (promille van de korte kant
// van het beeld), tegelgrootte in pixels en wachttijd per vak (ms) om de omgeving te laten laden. ModLab schrijft
// dit als 'satmap'-regel; zonder regel gelden deze standaardwaarden (San Andreas).
struct SatCfg
{
    float xmin = -3000, ymin = -3000, xmax = 3000, ymax = 3000, step = 200, height = 420;
    int crop = 640, out = 512, settle = 3000, fov = 0;   // fov 0 = die van de game (alleen SA kan hem vastzetten)
};
SatCfg g_satcfg;

std::vector<Cheat> g_cheats;
std::vector<Car> g_cars;
std::vector<Weapon> g_weapons;
std::vector<Weather> g_weathers;
UINT g_modkey = VK_F2;
std::string g_game = "?", g_lang = "nl", g_version = "1.0.0", g_error;
UINT g_key = VK_F1;
bool g_open = false;
char g_filter[64] = "";
std::atomic<bool> g_typing{false};
std::string g_last;
HMODULE g_module = nullptr;

const char *tr(const char *nl, const char *en) { return g_lang == "en" ? en : nl; }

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

std::wstring data_path()
{
    wchar_t buf[MAX_PATH] = {};
    GetModuleFileNameW(g_module, buf, MAX_PATH);
    std::wstring p(buf);
    size_t s = p.find_last_of(L"\\/");
    return (s == std::wstring::npos ? L"" : p.substr(0, s + 1)) + L"modlab-gta-menu.txt";
}

// Formaat (UTF-8, tab-gescheiden, één regel per item):
//   version <v> | game <naam> | lang nl|en | key <virtuele toetscode>
//   cheat <CODE> <nl> <en>
//   car <model> <label> <beschrijving> <spawn-cheat of leeg> <vervangen door (pak) of leeg> <model-ID> <soort>
//   modkey <virtuele toetscode> | weapon <WeaponType> <model-ID of 0> <naam> | weather <WeatherType> <naam>
void build_menus();
void load_locations();

void load_data()
{
    g_cheats.clear();
    g_cars.clear();
    g_weapons.clear();
    g_weathers.clear();
    g_error.clear();
    FILE *f = _wfopen(data_path().c_str(), L"rb");
    if (!f)
    {
        g_error = "modlab-gta-menu.txt ontbreekt: installeer het menu via ModLab (GTA Trilogy -> Modmenu).";
        return;
    }
    char buf[4096];
    while (fgets(buf, sizeof(buf), f))
    {
        std::string line(buf);
        while (!line.empty() && (line.back() == '\n' || line.back() == '\r'))
            line.pop_back();
        if (line.size() >= 3 && (unsigned char)line[0] == 0xEF && (unsigned char)line[1] == 0xBB)
            line = line.substr(3);
        auto t = split_tabs(line);
        if (t.empty() || t[0].empty() || t[0][0] == '#')
            continue;
        auto at = [&](size_t i) { return i < t.size() ? t[i] : std::string(); };
        if (t[0] == "version") g_version = at(1);
        else if (t[0] == "game") g_game = at(1);
        else if (t[0] == "lang") g_lang = at(1) == "en" ? "en" : "nl";
        else if (t[0] == "key") { UINT k = (UINT)strtoul(at(1).c_str(), nullptr, 10); if (k > 0 && k < 256) g_key = k; }
        else if (t[0] == "cheat" && !at(1).empty()) g_cheats.push_back({at(1), at(2), at(3)});
        else if (t[0] == "modkey") { UINT k = (UINT)strtoul(at(1).c_str(), nullptr, 10); if (k > 0 && k < 256) g_modkey = k; }
        else if (t[0] == "car" && !at(1).empty())
        {
            Car c{at(1), at(2).empty() ? at(1) : at(2), at(3), at(4), at(5), at(7)};
            c.id = atoi(at(6).c_str());
            g_cars.push_back(c);
        }
        else if (t[0] == "weapon" && !at(3).empty()) g_weapons.push_back({atoi(at(1).c_str()), atoi(at(2).c_str()), at(3)});
        else if (t[0] == "weather" && !at(2).empty()) g_weathers.push_back({atoi(at(1).c_str()), at(2)});
        else if (t[0] == "satmap" && t.size() >= 10)
        {
            SatCfg c;
            c.xmin = (float)atof(at(1).c_str()); c.ymin = (float)atof(at(2).c_str());
            c.xmax = (float)atof(at(3).c_str()); c.ymax = (float)atof(at(4).c_str());
            c.step = (float)atof(at(5).c_str()); c.height = (float)atof(at(6).c_str());
            c.crop = atoi(at(7).c_str()); c.out = atoi(at(8).c_str()); c.settle = atoi(at(9).c_str());
            c.fov = atoi(at(10).c_str());
            if (c.xmax > c.xmin && c.ymax > c.ymin && c.step >= 20 && c.crop >= 100 && c.crop <= 1000 &&
                c.out >= 64 && c.out <= 4096 && c.out % 4 == 0 && c.settle >= 0 && c.settle <= 20000 && c.fov >= 0 && c.fov <= 120)
                g_satcfg = c;
        }
    }
    fclose(f);
}

// Cheat typen: letters/cijfers als scancodes (games lezen vaak scancodes), met korte pauzes. Eigen thread, zodat
// het beeld niet blokkeert; eerst even wachten tot het ReShade-menu dicht is en de game de toetsen weer krijgt.
DWORD WINAPI type_thread(LPVOID p)
{
    std::string *code = (std::string *)p;
    Sleep(450);
    for (char c : *code)
    {
        SHORT vk = VkKeyScanA(c);
        if (vk == -1)
            continue;
        UINT sc = MapVirtualKeyA(LOBYTE(vk), MAPVK_VK_TO_VSC);
        INPUT in[2] = {};
        in[0].type = in[1].type = INPUT_KEYBOARD;
        in[0].ki.wScan = in[1].ki.wScan = (WORD)sc;
        in[0].ki.dwFlags = KEYEVENTF_SCANCODE;
        in[1].ki.dwFlags = KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP;
        SendInput(1, &in[0], sizeof(INPUT));
        Sleep(30);
        SendInput(1, &in[1], sizeof(INPUT));
        Sleep(30);
    }
    delete code;
    g_typing = false;
    return 0;
}

void type_code(std::string code)
{
    if (g_typing.exchange(true))
        return;
    HANDLE h = CreateThread(nullptr, 0, type_thread, new std::string(code), 0, nullptr);
    if (h)
        CloseHandle(h);
    else
        g_typing = false;
}

bool matches(const std::string &s)
{
    if (!g_filter[0])
        return true;
    std::string a = s, b = g_filter;
    for (auto &c : a) c = (char)tolower((unsigned char)c);
    for (auto &c : b) c = (char)tolower((unsigned char)c);
    return a.find(b) != std::string::npos;
}

void run_cheat(reshade::api::effect_runtime *runtime, const std::string &code)
{
    g_last = code;
    g_open = false;
    runtime->open_overlay(false, reshade::api::input_source::keyboard);
    type_code(code);
}

void draw_menu(reshade::api::effect_runtime *runtime)
{
    if (!g_open)
        return;
    ImGui::SetNextWindowSize(ImVec2(560, 520), ImGuiCond_FirstUseEver);
    std::string title = std::string("ModLab GTA menu - ") + g_game + "###modlab_gta_menu";
    if (!ImGui::Begin(title.c_str(), &g_open, ImGuiWindowFlags_NoCollapse))
    {
        ImGui::End();
        return;
    }
    if (!g_error.empty())
        ImGui::TextWrapped("%s", g_error.c_str());
    if (g_typing)
        ImGui::TextDisabled("%s %s", tr("Bezig met typen:", "Typing:"), g_last.c_str());
    if (ImGui::BeginTabBar("##tabs"))
    {
        if (ImGui::BeginTabItem(tr("Cheats", "Cheats")))
        {
            ImGui::TextWrapped("%s", tr("Klik op een cheat: het menu sluit en typt de code. Cheats kunnen prestaties "
                                        "uitschakelen; sla bij twijfel niet op na een cheat.",
                                        "Click a cheat: the menu closes and types the code. Cheats may disable "
                                        "achievements; when in doubt, do not save after a cheat."));
            ImGui::InputText(tr("Zoeken", "Search"), g_filter, sizeof(g_filter));
            if (ImGui::BeginChild("##cheats", ImVec2(0, 0), ImGuiChildFlags_Borders, 0))
            {
                for (size_t i = 0; i < g_cheats.size(); ++i)
                {
                    const auto &c = g_cheats[i];
                    const std::string &label = g_lang == "en" && !c.en.empty() ? c.en : c.nl;
                    if (!matches(label) && !matches(c.code))
                        continue;
                    ImGui::PushID((int)i);
                    if (ImGui::Button(label.c_str()))
                        run_cheat(runtime, c.code);
                    ImGui::SameLine();
                    ImGui::TextDisabled("%s", c.code.c_str());
                    ImGui::PopID();
                }
            }
            ImGui::EndChild();
            ImGui::EndTabItem();
        }
        if (ImGui::BeginTabItem(tr("Auto's", "Cars")))
        {
            ImGui::TextWrapped("%s", tr("Alle auto's in deze game. 'Spawnen' werkt voor auto's met een spawn-cheat; "
                                        "voor de andere zie je de naam, de beschrijving en welke pak ze vervangt.",
                                        "All cars in this game. 'Spawn' works for cars with a spawn cheat; for the "
                                        "others you see the name, the description and which pak replaces them."));
            ImGui::InputText(tr("Zoeken", "Search"), g_filter, sizeof(g_filter));
            if (ImGui::BeginChild("##cars", ImVec2(0, 0), ImGuiChildFlags_Borders, 0))
            {
                for (size_t i = 0; i < g_cars.size(); ++i)
                {
                    const auto &c = g_cars[i];
                    if (!matches(c.label) && !matches(c.model) && !matches(c.description))
                        continue;
                    ImGui::PushID(1000 + (int)i);
                    if (!c.spawn.empty())
                    {
                        if (ImGui::SmallButton(tr("Spawnen", "Spawn")))
                            run_cheat(runtime, c.spawn);
                    }
                    else
                        ImGui::TextDisabled("%s", "  -   ");
                    ImGui::SameLine();
                    ImGui::Text("%s", c.label.c_str());
                    if (c.label != c.model)
                    {
                        ImGui::SameLine();
                        ImGui::TextDisabled("(%s)", c.model.c_str());
                    }
                    if (!c.replaced.empty())
                    {
                        ImGui::SameLine();
                        ImGui::TextColored(ImVec4(1.0f, 0.6f, 0.25f, 1.0f), "%s %s", tr("vervangen:", "replaced:"),
                                           c.replaced.c_str());
                    }
                    if (!c.description.empty())
                    {
                        ImGui::Indent();
                        ImGui::TextWrapped("%s", c.description.c_str());
                        ImGui::Unindent();
                    }
                    ImGui::PopID();
                }
            }
            ImGui::EndChild();
            ImGui::EndTabItem();
        }
        if (ImGui::BeginTabItem("Info"))
        {
            ImGui::Text("ModLab GTA menu %s", g_version.c_str());
            ImGui::Text("%s: %s", tr("Game", "Game"), g_game.c_str());
            ImGui::Text("%s: %zu   %s: %zu", tr("Cheats", "Cheats"), g_cheats.size(), tr("Auto's", "Cars"), g_cars.size());
            ImGui::TextWrapped("%s", tr("Het menu leest modlab-gta-menu.txt naast de add-on. ModLab schrijft dat bestand; "
                                        "na een wijziging in ModLab: 'Opnieuw laden'.",
                                        "The menu reads modlab-gta-menu.txt next to the add-on. ModLab writes that file; "
                                        "after a change in ModLab: 'Reload'."));
            if (ImGui::Button(tr("Opnieuw laden", "Reload")))
                load_data();
            ImGui::EndTabItem();
        }
        ImGui::EndTabBar();
    }
    ImGui::End();
    if (!g_open)
        runtime->open_overlay(false, reshade::api::input_source::keyboard);
}

// ================================================================================================ F2-modmenu
// Opdrachtcodes en statussleutels: dezelfde als in cleo/modlab-menu.js.
enum Cmd
{
    C_SPAWN = 1, C_HEAL, C_ARMOUR, C_WANTED_CLEAR, C_WANTED_ADD, C_NEVER_WANTED, C_MONEY, C_GOD, C_CAR_FIX, C_CAR_GOD,
    C_CAR_BOOST, C_CAR_COLOR, C_TIME, C_WEATHER, C_WEATHER_RELEASE, C_TRAFFIC, C_PEDS, C_TIMESCALE, C_TELEPORT, C_UP,
    C_WEAPON, C_SAT_BEGIN, C_SAT_CAM, C_SAT_END,
    C_CAR_FLIP, C_CAR_EXPLODE, C_CAR_DELETE, C_CAR_NITRO, C_CAR_DOORS, C_CLEAR_SPAWNED, C_STAMINA, C_FAST_RELOAD,
    C_POLICE_IGNORE, C_ALL_IGNORE, C_MAX_HEALTH, C_SUICIDE, C_STATS, C_NO_WEAPONS, C_FREEZE_TIME, C_CLEAR_CARS, C_FIRES,
    C_RESPRAYS
};
enum Stat
{
    S_TICK = 0, S_HOST, S_X, S_Y, S_Z, S_HEADING, S_IN_CAR, S_HEALTH, S_WANTED, S_RESULT, S_ERROR, S_VERSION, S_SAT,
    S_SPEED, S_MODEL, S_CAR_HEALTH, S_THROTTLE, S_BRAKE, // in een auto: snelheid x100, model, schade, gas/rem 0-255
    S_COUNT
};

struct Order
{
    int cmd;
    int a[4];
};
SRWLOCK g_q_lock = SRWLOCK_INIT;
std::deque<Order> g_queue;
Order g_current{0, {0, 0, 0, 0}};
volatile LONG g_stat[S_COUNT] = {};
volatile LONG g_last_poll = 0;   // GetTickCount bij de laatste vraag van de brug
volatile LONG g_bridge = 0;      // versie van de brug (0 = nooit gezien)
volatile LONG g_result_seen = 0; // aantal gemelde resultaten (om een melding te tonen)
volatile LONG g_result_count = 0;

void send(int cmd, int a0 = 0, int a1 = 0, int a2 = 0, int a3 = 0)
{
    AcquireSRWLockExclusive(&g_q_lock);
    if (g_queue.size() < 64)
        g_queue.push_back({cmd, {a0, a1, a2, a3}});
    ReleaseSRWLockExclusive(&g_q_lock);
}

bool bridge_ok() { return g_bridge && GetTickCount() - (DWORD)g_last_poll < 1500; }

// ------------------------------------------------------------------------------------------------ menuboom
enum Kind { K_SUB, K_ACT, K_TOGGLE, K_CHEAT, K_LOC };
struct Item
{
    std::string label, hint;
    int kind = K_ACT, target = 0, cmd = 0;
    int a[4] = {0, 0, 0, 0};
    bool *flag = nullptr;
    std::string code;  // K_CHEAT
    int loc = -1;      // K_LOC
};
struct Menu
{
    std::string title;
    std::vector<Item> items;
};
struct Loc
{
    std::string name;
    float x, y, z;
};

std::vector<Menu> g_menus;
std::vector<std::pair<int, int>> g_stack;  // (menu, selectie)
std::vector<Loc> g_locs;
int g_rename = -1;          // index van de plek waarvan de naam getypt wordt (-1 = geen)
char g_rename_buf[48] = {};
bool g_rename_focus = false;
bool g_mod_open = false, g_warp = true, g_never = false, g_god = false, g_cargod = false, g_slowmo = false;
bool g_stamina = false, g_reload = false, g_police = false, g_ignore = false, g_freeze = false, g_resprays = false;
bool g_scroll = false;  // selectie veranderd: in beeld schuiven
std::string g_toast;
DWORD g_toast_at = 0;

void toast(const std::string &m)
{
    g_toast = m;
    g_toast_at = GetTickCount();
}

std::wstring side_path(const wchar_t *name)
{
    wchar_t buf[MAX_PATH] = {};
    GetModuleFileNameW(g_module, buf, MAX_PATH);
    std::wstring p(buf);
    size_t s = p.find_last_of(L"\\/");
    return (s == std::wstring::npos ? L"" : p.substr(0, s + 1)) + name;
}

// Opgeslagen plekken: modlab-gta-menu-locs.txt naast de add-on (naam, x, y, z; tab-gescheiden), per game.
void load_locations()
{
    g_locs.clear();
    FILE *f = _wfopen(side_path(L"modlab-gta-menu-locs.txt").c_str(), L"rb");
    if (!f)
        return;
    char buf[512];
    while (fgets(buf, sizeof(buf), f))
    {
        std::string line(buf);
        while (!line.empty() && (line.back() == '\n' || line.back() == '\r'))
            line.pop_back();
        auto t = split_tabs(line);
        if (t.size() >= 4 && !t[0].empty() && t[0][0] != '#')
            g_locs.push_back({t[0], (float)atof(t[1].c_str()), (float)atof(t[2].c_str()), (float)atof(t[3].c_str())});
    }
    fclose(f);
}

void save_locations()
{
    std::wstring p = side_path(L"modlab-gta-menu-locs.txt"), tmp = p + L".part";
    FILE *f = _wfopen(tmp.c_str(), L"wb");
    if (!f)
        return toast(tr("Opslaan mislukt (schrijfrechten?)", "Saving failed (write access?)"));
    fprintf(f, "# ModLab GTA-menu: opgeslagen plekken (naam, x, y, z)\n");
    for (auto &l : g_locs)
        fprintf(f, "%s\t%.2f\t%.2f\t%.2f\n", l.name.c_str(), l.x, l.y, l.z);
    fclose(f);
    MoveFileExW(tmp.c_str(), p.c_str(), MOVEFILE_REPLACE_EXISTING);
}

Item sub(const char *nl, const char *en, int target)
{
    Item i;
    i.label = tr(nl, en);
    i.kind = K_SUB;
    i.target = target;
    return i;
}
Item act(const std::string &label, int cmd, int a0 = 0, int a1 = 0, int a2 = 0, int a3 = 0)
{
    Item i;
    i.label = label;
    i.cmd = cmd;
    i.a[0] = a0; i.a[1] = a1; i.a[2] = a2; i.a[3] = a3;
    return i;
}
Item toggle(const char *nl, const char *en, int cmd, bool *flag)
{
    Item i;
    i.label = tr(nl, en);
    i.kind = K_TOGGLE;
    i.cmd = cmd;
    i.flag = flag;
    return i;
}

enum MenuId { M_MAIN = 0, M_CARS, M_MYCAR, M_PLAYER, M_WEAPONS, M_WORLD, M_TELEPORT, M_CHEATS, M_SATMAP, M_STATS, M_DASH, M_COUNT };

// Snelheidsmeter (addons/gta-dash, een eigen add-on): instelling key lezen (value = -1) of zetten. -1 = staat niet in de game.
enum DashOption { DASH_ON, DASH_MPH, DASH_SIZE };   // zelfde volgorde als in modlab_gta_dash.cpp
int dash_option(int key, int value = -1)
{
    HMODULE m = GetModuleHandleW(L"modlab_gta_dash.addon64");
    auto f = m ? (int (*)(int, int))(void *)GetProcAddress(m, "modlab_dash_option") : nullptr;
    return f ? f(key, value) : -1;
}

// Welke game (uit modlab-gta-menu.txt): sommige opdrachten bestaan alleen in San Andreas of Vice City.
bool game_is(const char *word) { return g_game.find(word) != std::string::npos; }

// ------------------------------------------------------------------------------------------------ satellietkaart
enum SatState { SAT_IDLE = 0, SAT_MOVE, SAT_WAIT, SAT_SETTLE, SAT_CAPTURE };
struct SatJob
{
    int state = SAT_IDLE, rows = 0, cols = 0, i = 0, done = 0, skipped = 0, failed = 0;
    float x0 = 0, y0 = 0;   // linksboven (noordwest) van het raster
    bool resume = false;
    bool fx_was = true, fx_set = false;
    long results = 0;   // g_result_count bij het begin: een nieuwe melding van de brug = een fout bij een vak
    unsigned long run = 0;   // nummer van deze opname: ModLab gooit zijn kopie van oudere tegels dan weg   // ReShade-effecten tijdens de opname uit (geen DOF/kleurfilters op de kaart)
    DWORD t = 0;
};
SatJob g_sat;
std::string g_sat_msg;  // laatste opname, getoond in het submenu

std::wstring sat_dir() { return side_path(L"modlab-satmap"); }

// Volgorde als een slang (rij 0 west -> oost, rij 1 oost -> west, ...): opeenvolgende vakken liggen altijd naast
// elkaar, zodat de game nooit kilometers ver moet laden (grote sprongen lieten de DE crashen).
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

// Sommige games (ook de DE) hebben een 10-bits backbuffer (R10G10B10A2): dan geeft capture_screenshot de ruwe 32-bits
// pixels terug in plaats van RGBA8, en als RGBA8 gelezen worden dat felle valse kleuren. Herkennen aan de vierde byte:
// bij echte RGBA8 is die (alfa) bijna overal 255, bij 10:10:10:2 bevat hij de hoogste bits van blauw.
bool looks_rgb10(const unsigned char *px, size_t pixels)
{
    size_t step = std::max<size_t>(1, pixels / 4096), n = 0, opaque = 0;
    for (size_t i = 0; i < pixels; i += step, ++n)
        opaque += px[i * 4 + 3] == 255;
    return n && opaque * 100 < n * 95;
}

// R10G10B10A2 (little endian, rood in de laagste bits) omzetten naar RGBA8, ter plaatse.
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

// Midden van het beeld (side x side, side = crop promille van de korte kant) verkleinen naar n x n (gemiddelde per
// blok) en als 24-bits BMP teruggeven. rgba = w*h*4 bytes, bovenste rij eerst (zoals capture_screenshot).
// Nooit vergroten: is het scherm kleiner dan n (4K-stand op een Full HD-scherm), dan wordt de tegel zo groot als het
// scherm toelaat (veelvoud van 4).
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
        unsigned char *dst = &out[54 + (size_t)(n - 1 - oy) * (row + pad)];   // BMP: onderste rij eerst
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
    fprintf(f, "# ModLab satellietkaart: tegels tile_<rij>_<kolom>.bmp, rij 0 = noord, kolom 0 = west\n");
    fprintf(f, "fov\t%d\nrun\t%lu\n", c.fov, g_sat.run);
    fprintf(f, "game\t%s\nx0\t%.1f\ny0\t%.1f\nstep\t%.1f\nrows\t%d\ncols\t%d\nabove\t%.1f\ncrop\t%d\nout\t%d\n",
            g_game.c_str(), g_sat.x0, g_sat.y0, c.step, g_sat.rows, g_sat.cols, c.height, c.crop, c.out);
    fprintf(f, "done\t%d\nskipped\t%d\nfailed\t%d\nfinished\t%d\n", g_sat.done, g_sat.skipped, g_sat.failed, finished ? 1 : 0);
    fclose(f);
}

// Raster: heel het gebied (around = false) of 1,5 km rond de speler.
void sat_start(reshade::api::effect_runtime *runtime, bool resume, bool around)
{
    const SatCfg &c = g_satcfg;
    float xmin = c.xmin, xmax = c.xmax, ymin = c.ymin, ymax = c.ymax;
    if (around)
    {
        float px = g_stat[S_X] / 100.0f, py = g_stat[S_Y] / 100.0f;
        xmin = std::max(c.xmin, px - 750); xmax = std::min(c.xmax, px + 750);
        ymin = std::max(c.ymin, py - 750); ymax = std::min(c.ymax, py + 750);
    }
    g_sat = SatJob();
    g_sat.cols = (int)std::floor((xmax - xmin) / c.step) + 1;
    g_sat.rows = (int)std::floor((ymax - ymin) / c.step) + 1;
    g_sat.x0 = xmin;
    g_sat.y0 = ymax;
    g_sat.resume = resume;
    g_sat.run = (unsigned long)time(nullptr);
    g_sat.results = g_result_count;
    CreateDirectoryW(sat_dir().c_str(), nullptr);
    sat_write_index(false);
    send(C_SAT_BEGIN, c.fov);
    g_sat.state = SAT_MOVE;
    g_mod_open = false;   // geen menu op de screenshots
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
    send(C_SAT_END);
    if (runtime && g_sat.fx_set)
        runtime->set_effects_state(g_sat.fx_was);
    g_sat.fx_set = false;
    g_sat.state = SAT_IDLE;
    sat_write_index(g_sat.i >= g_sat.rows * g_sat.cols);
    char b[160];
    snprintf(b, sizeof(b), "%s: %d/%d %s, %d %s, %d %s", tr(nl, en), g_sat.done + g_sat.skipped, g_sat.rows * g_sat.cols,
             tr("vakken", "tiles"), g_sat.skipped, tr("overgeslagen", "skipped"), g_sat.failed, tr("mislukt", "failed"));
    g_sat_msg = b;
    toast(b);
}

// Elk beeld één stap: vak kiezen -> camera (brug) -> wachten tot geladen -> screenshot -> volgend vak.
void sat_tick(reshade::api::effect_runtime *runtime)
{
    if (g_sat.state == SAT_IDLE)
        return;
    const SatCfg &c = g_satcfg;
    int total = g_sat.rows * g_sat.cols;
    DWORD now = GetTickCount();
    if (!bridge_ok() && g_sat.state != SAT_MOVE)
        return sat_stop(runtime, "Opname gestopt (brug weg)", "Recording stopped (bridge gone)");
    switch (g_sat.state)
    {
    case SAT_MOVE:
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
        send(C_SAT_CAM, (int)lround((g_sat.x0 + cc * c.step) * 100), (int)lround((g_sat.y0 - r * c.step) * 100),
             (int)lround(c.height * 100), g_sat.i + 1);
        g_sat.state = SAT_WAIT;
        g_sat.t = now;
        return;
    }
    case SAT_WAIT:
        if (g_result_count != g_sat.results && g_stat[S_RESULT] == C_SAT_CAM && g_stat[S_ERROR] == 5)
            return sat_stop(runtime, "Opname gestopt: de speler is dood of gearresteerd (daarna verder met 'Doorgaan')",
                            "Recording stopped: the player is dead or busted (then carry on with 'Continue')");
        if (g_stat[S_SAT] == g_sat.i + 1 || now - g_sat.t > 15000)
        {
            g_sat.state = SAT_SETTLE;
            g_sat.t = now;
        }
        return;
    case SAT_SETTLE:
        if (now - g_sat.t >= (DWORD)c.settle)
            g_sat.state = SAT_CAPTURE;
        return;
    case SAT_CAPTURE:
    {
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
        return;
    }
    }
}

void build_menus()
{
    g_menus.assign(M_COUNT, Menu());
    auto &m = g_menus[M_MAIN];
    m.title = std::string("ModLab - ") + g_game;
    m.items = {sub("Auto spawnen", "Spawn vehicle", M_CARS), sub("Mijn voertuig", "My vehicle", M_MYCAR),
               sub("Speler", "Player", M_PLAYER), sub("Wapens", "Weapons", M_WEAPONS), sub("Wereld", "World", M_WORLD),
               sub("Teleport", "Teleport", M_TELEPORT), sub("Cheats (getypt)", "Cheats (typed)", M_CHEATS),
               sub("Satellietkaart opnemen", "Record satellite map", M_SATMAP)};
    if (dash_option(DASH_ON) >= 0)
        m.items.push_back(sub("Snelheidsmeter", "Speedometer", M_DASH));

    auto &c = g_menus[M_CARS];
    c.title = tr("Auto spawnen", "Spawn vehicle");
    Item w;
    w.label = tr("Meteen instappen", "Get in right away");
    w.kind = K_TOGGLE;
    w.flag = &g_warp;
    c.items.push_back(w);
    std::vector<const Car *> cars;
    for (auto &x : g_cars)
        if (x.id > 0)
            cars.push_back(&x);
    std::sort(cars.begin(), cars.end(), [](const Car *a, const Car *b) { return a->label < b->label; });
    for (auto *x : cars)
    {
        Item i = act(x->label, C_SPAWN, x->id);
        i.hint = x->model + (x->kind.empty() || x->kind == "car" ? "" : " - " + x->kind) +
                 (x->replaced.empty() ? "" : std::string(" - ") + tr("vervangen: ", "replaced: ") + x->replaced);
        c.items.push_back(i);
    }
    if (cars.empty())
    {
        Item i;
        i.label = tr("(geen model-ID's: ModLab kon vehicles.ide niet lezen)", "(no model IDs: ModLab could not read vehicles.ide)");
        i.kind = K_ACT;
        c.items.push_back(i);
        // dan in elk geval de auto's met een spawn-cheat (die typt het menu, zoals in F1)
        for (auto &x : g_cars)
            if (!x.spawn.empty())
            {
                Item k;
                k.label = x.label + tr(" (cheat)", " (cheat)");
                k.hint = x.spawn;
                k.kind = K_CHEAT;
                k.code = x.spawn;
                c.items.push_back(k);
            }
    }
    {
        Item cl = act(tr("Gespawnde auto's opruimen", "Clear spawned vehicles"), C_CLEAR_SPAWNED);
        cl.hint = tr("alle auto's die het menu gespawnd heeft, behalve die waarin je zit; boven de 30 verdwijnt de oudste vanzelf",
                     "every car the menu spawned except the one you are in; above 30 the oldest goes by itself");
        c.items.push_back(cl);
    }

    auto &v = g_menus[M_MYCAR];
    v.title = tr("Mijn voertuig", "My vehicle");
    v.items = {act(tr("Repareren", "Repair"), C_CAR_FIX), toggle("Onverwoestbaar", "Indestructible", C_CAR_GOD, &g_cargod),
               act(tr("Boost (vooruit)", "Boost (forward)"), C_CAR_BOOST),
               act(tr("Willekeurige kleur", "Random colour"), C_CAR_COLOR, -1),
               act(tr("Rechtzetten (op zijn wielen)", "Flip upright"), C_CAR_FLIP)};
    if (game_is("San Andreas"))
    {
        v.items.push_back(act(tr("Nitro erop", "Add nitro"), C_CAR_NITRO));
        v.items.push_back(act(tr("Alle deuren, motorkap en koffer open", "Open all doors, hood and trunk"), C_CAR_DOORS));
    }
    else if (game_is("Vice City"))
        v.items.push_back(act(tr("Kofferbak open", "Open trunk"), C_CAR_DOORS));
    v.items.push_back(act(tr("Opblazen", "Explode"), C_CAR_EXPLODE));
    v.items.push_back(act(tr("Verwijderen (je stapt uit)", "Delete (you get out)"), C_CAR_DELETE));

    auto &d = g_menus[M_DASH];
    d.title = tr("Snelheidsmeter", "Speedometer");
    const int size = dash_option(DASH_SIZE);
    d.items = {act(std::string(tr("Tonen", "Show")) + (dash_option(DASH_ON) == 1 ? tr("  [aan]", "  [on]") : tr("  [uit]", "  [off]")), -6, DASH_ON,
                   dash_option(DASH_ON) != 1),
               act(std::string(tr("Eenheid: ", "Unit: ")) + (dash_option(DASH_MPH) == 1 ? "mph" : tr("km/u", "km/h")), -6, DASH_MPH, dash_option(DASH_MPH) != 1),
               act(tr("Groter", "Larger"), -6, DASH_SIZE, size + 10), act(tr("Kleiner", "Smaller"), -6, DASH_SIZE, size - 10)};
    d.items[2].hint = d.items[3].hint = std::string(tr("nu ", "now ")) + std::to_string(size) + "%";

    auto &p = g_menus[M_PLAYER];
    p.title = tr("Speler", "Player");
    p.items = {act(tr("Gezondheid vol", "Full health"), C_HEAL), act(tr("Pantser", "Armour"), C_ARMOUR),
               act(tr("Wanted wissen", "Clear wanted level"), C_WANTED_CLEAR), act(tr("Wanted +1", "Wanted +1"), C_WANTED_ADD),
               toggle("Nooit wanted", "Never wanted", C_NEVER_WANTED, &g_never),
               toggle("Onkwetsbaar", "Invincible", C_GOD, &g_god), act(tr("Geld +10.000", "Money +10,000"), C_MONEY, 10000),
               act(tr("Geld +1.000.000", "Money +1,000,000"), C_MONEY, 1000000),
               toggle("Nooit moe (sprinten)", "Never tired (sprint)", C_STAMINA, &g_stamina),
               toggle("Snel herladen", "Fast reload", C_FAST_RELOAD, &g_reload),
               toggle("Politie negeert mij", "Police ignore me", C_POLICE_IGNORE, &g_police),
               toggle("Iedereen negeert mij", "Everyone ignores me", C_ALL_IGNORE, &g_ignore)};
    if (!game_is("III"))
        p.items.push_back(act(tr("Meer maximale gezondheid", "More maximum health"), C_MAX_HEALTH));
    if (game_is("San Andreas"))
        p.items.push_back(sub("Statistieken (lichaam, vaardigheden)", "Stats (body, skills)", M_STATS));
    p.items.push_back(act(tr("Zelfmoord", "Suicide"), C_SUICIDE));

    auto &st = g_menus[M_STATS];
    st.title = tr("Statistieken", "Stats");
    st.items = {act(tr("Gespierd (spieren max, geen vet)", "Ripped (max muscle, no fat)"), C_STATS, 1),
                act(tr("Uithouding en longinhoud max", "Max stamina and lung capacity"), C_STATS, 2),
                act(tr("Alle rijvaardigheden max (auto, motor, fiets, vliegen)", "All driving skills max (car, bike, cycle, flying)"), C_STATS, 3),
                act(tr("Alle wapenvaardigheden max", "All weapon skills max"), C_STATS, 4),
                act(tr("Lichaam terugzetten (normaal)", "Reset body (normal)"), C_STATS, 5)};

    auto &wp = g_menus[M_WEAPONS];
    wp.title = tr("Wapens", "Weapons");
    for (auto &x : g_weapons)
        wp.items.push_back(act(x.label, C_WEAPON, x.type, x.model, 500));
    if (g_weapons.empty())
        wp.items.push_back(act(tr("(geen wapenlijst van ModLab)", "(no weapon list from ModLab)"), 0));
    else
        wp.items.push_back(act(tr("Alle wapens", "All weapons"), -5));
    if (!game_is("III"))
        wp.items.push_back(act(tr("Alle wapens weg", "Remove all weapons"), C_NO_WEAPONS));

    auto &wo = g_menus[M_WORLD];
    wo.title = tr("Wereld", "World");
    const int hours[] = {0, 6, 9, 12, 15, 18, 21};
    for (int h : hours)
    {
        char b[48];
        snprintf(b, sizeof(b), "%s %02d:00", tr("Tijd", "Time"), h);
        wo.items.push_back(act(b, C_TIME, h, 0));
    }
    for (auto &x : g_weathers)
        wo.items.push_back(act(std::string(tr("Weer: ", "Weather: ")) + x.label, C_WEATHER, x.id));
    wo.items.push_back(act(tr("Weer: normaal", "Weather: normal"), C_WEATHER_RELEASE));
    wo.items.push_back(act(tr("Verkeer: geen", "Traffic: none"), C_TRAFFIC, 0));
    wo.items.push_back(act(tr("Verkeer: normaal", "Traffic: normal"), C_TRAFFIC, 100));
    wo.items.push_back(act(tr("Verkeer: druk", "Traffic: busy"), C_TRAFFIC, 250));
    wo.items.push_back(act(tr("Voetgangers: geen", "Pedestrians: none"), C_PEDS, 0));
    wo.items.push_back(act(tr("Voetgangers: normaal", "Pedestrians: normal"), C_PEDS, 100));
    wo.items.push_back(act(tr("Voetgangers: druk", "Pedestrians: busy"), C_PEDS, 250));
    wo.items.push_back(toggle("Slow motion", "Slow motion", C_TIMESCALE, &g_slowmo));
    wo.items.push_back(toggle("Tijd stilzetten", "Freeze time", C_FREEZE_TIME, &g_freeze));
    wo.items.push_back(act(tr("Auto's rond mij weghalen", "Clear cars around me"), C_CLEAR_CARS));
    wo.items.push_back(act(tr("Branden blussen", "Put out fires"), C_FIRES));
    wo.items.push_back(toggle("Gratis overspuiten (Pay 'n' Spray)", "Free resprays (Pay 'n' Spray)", C_RESPRAYS, &g_resprays));

    auto &tp = g_menus[M_TELEPORT];
    tp.title = "Teleport";
    tp.items = {act(tr("5 m omhoog (los komen)", "Up 5 m (get unstuck)"), C_UP, 5),
                act(tr("Huidige plek bewaren", "Save current spot"), -1)};
    for (size_t i = 0; i < g_locs.size(); ++i)
    {
        Item it;
        it.label = g_locs[i].name;
        it.kind = K_LOC;
        it.loc = (int)i;
        char b[64];
        snprintf(b, sizeof(b), "%.0f, %.0f, %.0f  (Ins = %s, Del = %s)", g_locs[i].x, g_locs[i].y, g_locs[i].z,
                 tr("naam", "name"), tr("wissen", "delete"));
        it.hint = b;
        tp.items.push_back(it);
    }

    auto &ch = g_menus[M_CHEATS];
    ch.title = tr("Cheats (getypt)", "Cheats (typed)");
    for (auto &x : g_cheats)
    {
        Item i;
        i.label = g_lang == "en" && !x.en.empty() ? x.en : x.nl;
        i.hint = x.code;
        i.kind = K_CHEAT;
        i.code = x.code;
        ch.items.push_back(i);
    }

    auto &sm = g_menus[M_SATMAP];
    sm.title = tr("Satellietkaart opnemen", "Record satellite map");
    {
        const SatCfg &sc = g_satcfg;
        int cols = (int)std::floor((sc.xmax - sc.xmin) / sc.step) + 1, rows = (int)std::floor((sc.ymax - sc.ymin) / sc.step) + 1;
        int mins = (int)std::ceil(rows * cols * (sc.settle + 900) / 60000.0);
        char b[200];
        snprintf(b, sizeof(b), tr("%d x %d vakken, ongeveer %d min. Camera recht naar beneden, middag, geen HUD. F2 of Esc = stoppen.",
                                  "%d x %d tiles, about %d min. Camera straight down, noon, no HUD. F2 or Esc = stop."), cols, rows, mins);
        Item a = act(tr("Hele kaart opnemen", "Record the whole map"), -2);
        a.hint = b;
        Item r = act(tr("Doorgaan (bestaande vakken overslaan)", "Continue (skip existing tiles)"), -3);
        r.hint = g_sat_msg;
        Item n = act(tr("Alleen rond mij (1,5 km)", "Only around me (1.5 km)"), -4);
        n.hint = tr("Om te testen: camerahoogte en uitsnede nakijken voor je de hele kaart doet.",
                    "To test: check camera height and crop before doing the whole map.");
        sm.items = {a, r, n};
    }

    // stapel geldig houden na opnieuw opbouwen
    if (g_stack.empty())
        g_stack.push_back({M_MAIN, 0});
    for (auto &s : g_stack)
    {
        int n = (int)g_menus[s.first].items.size();
        s.second = n ? std::min(s.second, n - 1) : 0;
    }
}

const char *error_text(int e)
{
    switch (e)
    {
    case 0: return tr("gedaan", "done");
    case 1: return tr("niet mogelijk in deze game", "not possible in this game");
    case 3: return tr("je zit niet in een voertuig", "you are not in a vehicle");
    case 4: return tr("model laadt niet", "model does not load");
    case 5: return tr("de speler is dood of gearresteerd", "the player is dead or busted");
    default: return tr("mislukt (zie CLEO/cleo_redux.log)", "failed (see CLEO/cleo_redux.log)");
    }
}

void start_rename(int i)
{
    if (i < 0 || i >= (int)g_locs.size())
        return;
    g_rename = i;
    snprintf(g_rename_buf, sizeof(g_rename_buf), "%s", g_locs[i].name.c_str());
    g_rename_focus = true;
}

void end_rename(bool keep)
{
    if (keep && g_rename >= 0 && g_rename < (int)g_locs.size())
    {
        std::string n;
        for (const char *c = g_rename_buf; *c; ++c)   // tabs en regeleinden zouden het bestand breken
            if (*c != '\t' && *c != '\n' && *c != '\r')
                n += *c;
        while (!n.empty() && n.back() == ' ')
            n.pop_back();
        if (!n.empty())
        {
            g_locs[g_rename].name = n;
            save_locations();
            build_menus();
        }
    }
    g_rename = -1;
}

void activate(reshade::api::effect_runtime *runtime)
{
    auto &top = g_stack.back();
    auto &menu = g_menus[top.first];
    if (menu.items.empty())
        return;
    Item &it = menu.items[top.second];
    // opdrachten voor de game alleen als de brug luistert (anders zouden ze later alsnog uitgevoerd worden)
    bool needs_bridge = it.kind == K_LOC || (it.kind == K_TOGGLE && it.cmd) || (it.kind == K_ACT && it.cmd > 0);
    if (needs_bridge && !bridge_ok())
        return toast(tr("CLEO Redux-brug niet actief: installeer CLEO Redux via ModLab (GTA -> Modmenu)",
                        "CLEO Redux bridge not active: install CLEO Redux via ModLab (GTA -> Mod menu)"));
    switch (it.kind)
    {
    case K_SUB:
        g_stack.push_back({it.target, 0});
        g_scroll = true;
        return;
    case K_CHEAT:
        g_mod_open = false;
        g_last = it.code;
        runtime->open_overlay(false, reshade::api::input_source::keyboard);
        type_code(it.code);
        return;
    case K_LOC:
    {
        const Loc &l = g_locs[it.loc];
        send(C_TELEPORT, (int)lround(l.x * 100), (int)lround(l.y * 100), (int)lround(l.z * 100 + 100));
        break;
    }
    case K_TOGGLE:
        *it.flag = !*it.flag;
        if (it.cmd == C_TIMESCALE)
            send(C_TIMESCALE, g_slowmo ? 40 : 100);
        else if (it.cmd)
            send(it.cmd, *it.flag ? 1 : 0);
        if (!it.cmd)
            return;
        break;
    default:
        if (it.cmd == -1)  // huidige plek bewaren
        {
            if (!bridge_ok())
                return toast(tr("Geen positie: de CLEO Redux-brug is niet actief", "No position: the CLEO Redux bridge is not active"));
            char name[48];
            snprintf(name, sizeof(name), "%s %zu", tr("Plek", "Spot"), g_locs.size() + 1);
            g_locs.push_back({name, g_stat[S_X] / 100.0f, g_stat[S_Y] / 100.0f, g_stat[S_Z] / 100.0f});
            save_locations();
            build_menus();
            start_rename((int)g_locs.size() - 1);   // meteen een naam laten typen (Enter = bewaren)
            return toast(std::string(tr("Bewaard: ", "Saved: ")) + name);
        }
        if (it.cmd == -5)  // alle wapens: één opdracht per wapen
        {
            if (!bridge_ok())
                return toast(tr("De CLEO Redux-brug is niet actief", "The CLEO Redux bridge is not active"));
            for (auto &x : g_weapons)
                send(C_WEAPON, x.type, x.model, 500);
            return toast(tr("Alle wapens gegeven", "All weapons given"));
        }
        if (it.cmd == -2 || it.cmd == -3 || it.cmd == -4)  // satellietkaart
        {
            if (!bridge_ok())
                return toast(tr("De CLEO Redux-brug is niet actief", "The CLEO Redux bridge is not active"));
            return sat_start(runtime, it.cmd == -3, it.cmd == -4);
        }
        if (it.cmd == -6)  // snelheidsmeter
        {
            dash_option(it.a[0], it.a[1]);
            return build_menus();   // 'it' bestaat hierna niet meer
        }
        if (!it.cmd)
            return;
        if (it.cmd == C_CAR_COLOR)
            send(C_CAR_COLOR, rand() % 64, rand() % 64);
        else
            send(it.cmd, it.a[0], it.a[1] ? it.a[1] : (it.cmd == C_SPAWN ? (g_warp ? 1 : 0) : 0), it.a[2], it.a[3]);
    }
    toast(std::string(tr("Bezig: ", "Working: ")) + it.label);
}

// ------------------------------------------------------------------------------------------------ toetsen
// Pijltjes met herhalen bij ingedrukt houden (350 ms, daarna elke 60 ms).
struct KeyRep
{
    bool down = false;
    DWORD next = 0;
};
KeyRep g_rep[256];

bool foreground();

// Toets ingedrukt: eerst via ReShade (ziet dezelfde invoer als F1/F2, ook als de game Raw Input gebruikt), anders
// GetAsyncKeyState als het gamevenster vooraan staat.
bool key_down(reshade::api::effect_runtime *runtime, int vk)
{
    if (runtime && runtime->is_key_down((uint32_t)vk))
        return true;
    return foreground() && (GetAsyncKeyState(vk) & 0x8000) != 0;
}

bool key_hit(reshade::api::effect_runtime *runtime, int vk, bool repeat)
{
    bool d = key_down(runtime, vk);
    KeyRep &r = g_rep[vk & 255];
    DWORD now = GetTickCount();
    bool hit = false;
    if (d && !r.down)
    {
        hit = true;
        r.next = now + 350;
    }
    else if (d && repeat && now >= r.next)
    {
        hit = true;
        r.next = now + 60;
    }
    r.down = d;
    return hit;
}

bool foreground()
{
    DWORD pid = 0;
    GetWindowThreadProcessId(GetForegroundWindow(), &pid);
    return pid == GetCurrentProcessId();
}

void move_sel(int delta, bool wrap)
{
    auto &top = g_stack.back();
    int n = (int)g_menus[top.first].items.size();
    if (!n)
        return;
    int s = top.second + delta;
    if (wrap)
        s = (s % n + n) % n;
    else
        s = std::max(0, std::min(n - 1, s));
    top.second = s;
    g_scroll = true;
}

void go_back()
{
    if (g_stack.size() > 1)
    {
        g_stack.pop_back();
        g_scroll = true;
    }
}

void mod_keys(reshade::api::effect_runtime *runtime)
{
    if (key_hit(runtime, VK_UP, true)) move_sel(-1, true);
    if (key_hit(runtime, VK_DOWN, true)) move_sel(1, true);
    if (key_hit(runtime, VK_PRIOR, true)) move_sel(-12, false);
    if (key_hit(runtime, VK_NEXT, true)) move_sel(12, false);
    if (key_hit(runtime, VK_HOME, false)) move_sel(-100000, false);
    if (key_hit(runtime, VK_END, false)) move_sel(100000, false);
    if (key_hit(runtime, VK_RETURN, false) || key_hit(runtime, VK_RIGHT, false))
        activate(runtime);
    if (key_hit(runtime, VK_BACK, false) || key_hit(runtime, VK_LEFT, false))
        go_back();
    if (key_hit(runtime, VK_INSERT, false))
    {
        auto &top = g_stack.back();
        auto &items = g_menus[top.first].items;
        if (!items.empty() && items[top.second].kind == K_LOC)
            start_rename(items[top.second].loc);
    }
    if (key_hit(runtime, VK_DELETE, false))
    {
        auto &top = g_stack.back();
        auto &items = g_menus[top.first].items;
        if (!items.empty() && items[top.second].kind == K_LOC)
        {
            g_locs.erase(g_locs.begin() + items[top.second].loc);
            save_locations();
            build_menus();
        }
    }
    // letter: naar het volgende item dat ermee begint
    for (int vk = 'A'; vk <= 'Z'; ++vk)
        if (key_hit(runtime, vk, false))
        {
            auto &top = g_stack.back();
            auto &items = g_menus[top.first].items;
            int n = (int)items.size();
            for (int k = 1; k <= n; ++k)
            {
                int i = (top.second + k) % n;
                if (!items[i].label.empty() && toupper((unsigned char)items[i].label[0]) == vk)
                {
                    top.second = i;
                    g_scroll = true;
                    break;
                }
            }
        }
}

// ------------------------------------------------------------------------------------------------ tekenen
// ------------------------------------------------------------------------------------------------ geluid opnemen
// Gedeeld met het FH6-menu: ../common/modlab_audio_rec.h. De telemetrie komt van de CLEO Redux-brug (g_stat).
#include "../common/modlab_audio_rec.h"

// Gas en rem 0-255. De brug leest alleen controllerknoppen; met het toetsenbord blijven die 0. Dan de standaardtoetsen
// van de game: de plaats van W en S (scancode, dus ook goed op AZERTY) en de pijlen omhoog en omlaag.
int pedal(double pad, UINT scancode, int arrow)
{
    if (pad > 0 || g_stat[S_IN_CAR] < 1 || g_mod_open || g_open)
        return (int)pad;
    UINT vk = MapVirtualKeyA(scancode, 3 /* MAPVK_VSC_TO_VK_EX */);
    return ((vk && key_down(nullptr, (int)vk)) || key_down(nullptr, arrow)) ? 255 : 0;
}

std::string gta_rec_row(double t)
{
    static double last_t = -1, last_speed = 0, acc = 0;
    double speed = g_stat[S_SPEED] / 100.0;
    if (t < last_t) // nieuwe opname
        last_t = -1, acc = 0;
    if (last_t >= 0 && t - last_t > 0.01)
        acc += 0.3 * ((speed - last_speed) / (t - last_t) - acc);
    last_t = t;
    last_speed = speed;
    char b[200];
    snprintf(b, sizeof(b), "%d,%.2f,%.2f,%.2f,%.2f,%d,%.3f,%d,%d,%d,%d,%.3f", bridge_ok() ? 1 : 0, g_stat[S_X] / 100.0,
             g_stat[S_Y] / 100.0, g_stat[S_Z] / 100.0, g_stat[S_HEADING] / 100.0, (int)g_stat[S_IN_CAR], speed,
             (int)g_stat[S_MODEL], (int)g_stat[S_CAR_HEALTH], pedal(g_stat[S_THROTTLE], 0x11, VK_UP), pedal(g_stat[S_BRAKE], 0x1F, VK_DOWN), acc);
    return b;
}
const bool g_gta_rec_init = (g_rec_csv_header = "bridge,x,y,z,heading,in_car,speed,model,car_health,throttle,brake,acc_long",
                             g_rec_row = gta_rec_row, true);

void draw_mod_menu(reshade::api::effect_runtime *runtime)
{
    if (!g_mod_open)
        return;
    if (g_menus.empty())
        build_menus();
    ImGui::SetNextWindowSize(ImVec2(470, 560), ImGuiCond_FirstUseEver);
    auto &top = g_stack.back();
    Menu &menu = g_menus[top.first];
    std::string title = menu.title + "###modlab_gta_modmenu";
    if (!ImGui::Begin(title.c_str(), &g_mod_open, ImGuiWindowFlags_NoCollapse))
    {
        ImGui::End();
        return;
    }
    if (bridge_ok())
    {
        ImGui::TextColored(ImVec4(0.47f, 0.82f, 0.42f, 1), "%s", tr("brug actief", "bridge active"));
        ImGui::SameLine();
        ImGui::TextDisabled("%.0f, %.0f, %.0f   %s %d   wanted %d", g_stat[S_X] / 100.0, g_stat[S_Y] / 100.0,
                            g_stat[S_Z] / 100.0, tr("gezondheid", "health"), (int)g_stat[S_HEALTH], (int)g_stat[S_WANTED]);
    }
    else
        ImGui::TextColored(ImVec4(1, 0.6f, 0.25f, 1), "%s", tr("CLEO Redux-brug niet actief (alleen cheats werken)",
                                                              "CLEO Redux bridge not active (only cheats work)"));
    if (g_result_count != g_result_seen)
    {
        g_result_seen = g_result_count;
        toast(error_text((int)g_stat[S_ERROR]));
    }
    if (!g_toast.empty() && GetTickCount() - g_toast_at < 4000)
        ImGui::TextWrapped("%s", g_toast.c_str());
    else
        ImGui::TextDisabled("%s", tr("klikken of pijltjes + Enter   Backspace: terug", "click, or arrows + Enter   Backspace: back"));
    if (ImGui::CollapsingHeader(tr("Geluid opnemen (audiomods)", "Record sound (audio mods)")))
        rec_ui();
    if (g_stack.size() > 1)
    {
        if (ImGui::Button(tr("< Terug", "< Back")))
            go_back();
    }
    if (g_rename >= 0)
    {
        ImGui::TextUnformatted(tr("Naam van de plek (Enter = bewaren, Esc = annuleren):",
                                  "Name of the spot (Enter = save, Esc = cancel):"));
        if (g_rename_focus)
        {
            ImGui::SetKeyboardFocusHere();
            g_rename_focus = false;
        }
        bool done = ImGui::InputText("##locname", g_rename_buf, sizeof(g_rename_buf),
                                     ImGuiInputTextFlags_EnterReturnsTrue | ImGuiInputTextFlags_AutoSelectAll);
        ImGui::SameLine();
        if (ImGui::Button("OK") || done)
            end_rename(true);
        else if (ImGui::IsKeyPressed(ImGuiKey_Escape))
            end_rename(false);
        if (g_rename < 0)
            for (auto &r : g_rep)   // Enter en letters van het typen niet als menukeuze laten tellen
                r.down = true;
    }
    ImGui::Separator();
    int clicked = -1;
    if (ImGui::BeginChild("##items", ImVec2(0, 0), ImGuiChildFlags_None, 0))
    {
        for (size_t i = 0; i < menu.items.size(); ++i)
        {
            const Item &it = menu.items[i];
            bool sel = (int)i == top.second;
            std::string line = it.label;
            if (it.kind == K_SUB)
                line += "  >";
            if (it.kind == K_TOGGLE)
                line += *it.flag ? tr("  [aan]", "  [on]") : tr("  [uit]", "  [off]");
            ImGui::PushID((int)i);
            if (sel)
                ImGui::PushStyleColor(ImGuiCol_Text, ImVec4(1.0f, 0.62f, 0.3f, 1));
            if (ImGui::Selectable(line.c_str(), sel, 0, ImVec2(0, 0)))
                clicked = (int)i;
            if (sel)
                ImGui::PopStyleColor(1);
            if (sel && g_scroll)
            {
                ImGui::SetScrollHereY(0.5f);
                g_scroll = false;
            }
            if (sel && !it.hint.empty())
                ImGui::TextDisabled("     %s", it.hint.c_str());
            ImGui::PopID();
        }
    }
    ImGui::EndChild();
    if (clicked >= 0 && g_rename >= 0)
        end_rename(true);
    if (clicked >= 0)   // na het tekenen: activate kan de menu's opnieuw opbouwen
    {
        g_stack.back().second = clicked;
        activate(runtime);
    }
    ImGui::End();
    if (!g_mod_open)
        runtime->open_overlay(false, reshade::api::input_source::keyboard);
}

void on_present(reshade::api::effect_runtime *runtime)
{
    if (g_sat.state != SAT_IDLE)
    {
        if (runtime->is_key_pressed(g_modkey) || runtime->is_key_pressed(VK_ESCAPE))
            sat_stop(runtime, "Opname gestopt", "Recording stopped");
        else
            sat_tick(runtime);
        return;
    }
    if (runtime->is_key_pressed(g_key))
    {
        g_open = !g_open;
        g_mod_open = false;
        runtime->open_overlay(g_open, reshade::api::input_source::keyboard);
    }
    else if (runtime->is_key_pressed(g_modkey))
    {
        g_mod_open = !g_mod_open;
        g_open = false;
        if (g_mod_open)
        {
            build_menus();
            g_scroll = true;
            for (auto &r : g_rep)  // toetsen die al ingedrukt waren niet meteen laten tellen
                r.down = true;
        }
        runtime->open_overlay(g_mod_open, reshade::api::input_source::keyboard);
    }
    if (g_mod_open && g_rename < 0)   // tijdens het typen van een naam gaan de toetsen naar het tekstveld
        mod_keys(runtime);
}

bool on_open_overlay(reshade::api::effect_runtime *, bool open, reshade::api::input_source)
{
    if (!open)
        g_open = g_mod_open = false;  // ReShade-menu dicht (bv. met Home) -> onze menu's ook
    return false;        // ReShade zelf laten beslissen
}

void on_overlay(reshade::api::effect_runtime *runtime)
{
    draw_menu(runtime);
    draw_mod_menu(runtime);
}
}  // namespace

// ------------------------------------------------------------------------------------------------ brug (CLEO Redux)
// Aangeroepen door CLEO/modlab-menu[mem][dll].js via de Dylib-plugin (DynamicLibrary.Load + Memory.Fn.X64I32).
extern "C" {
__declspec(dllexport) int modlab_bridge_hello(int version)
{
    InterlockedExchange(&g_bridge, version > 0 ? version : 1);
    InterlockedExchange(&g_last_poll, (LONG)GetTickCount());
    return 1;  // versie van de add-on-kant
}

// Volgende opdracht uit de wachtrij (0 = geen); de argumenten daarna met modlab_cmd_arg.
__declspec(dllexport) int modlab_cmd_next()
{
    InterlockedExchange(&g_last_poll, (LONG)GetTickCount());
    if (!g_bridge)
        InterlockedExchange(&g_bridge, 1);
    AcquireSRWLockExclusive(&g_q_lock);
    if (g_queue.empty())
        g_current = {0, {0, 0, 0, 0}};
    else
    {
        g_current = g_queue.front();
        g_queue.pop_front();
    }
    int c = g_current.cmd;
    ReleaseSRWLockExclusive(&g_q_lock);
    return c;
}

__declspec(dllexport) int modlab_cmd_arg(int i)
{
    return i >= 0 && i < 4 ? g_current.a[i] : 0;
}

__declspec(dllexport) int modlab_status(int key, int value)
{
    if (key < 0 || key >= S_COUNT)
        return 0;
    InterlockedExchange(&g_stat[key], value);
    if (key == S_ERROR)
        InterlockedIncrement(&g_result_count);
    return 1;
}
}

BOOL APIENTRY DllMain(HMODULE module, DWORD reason, LPVOID)
{
    switch (reason)
    {
    case DLL_PROCESS_ATTACH:
        g_module = module;
        if (!reshade::register_addon(module))
            return FALSE;
        load_data();
        load_locations();
        reshade::register_event<reshade::addon_event::reshade_present>(on_present);
        reshade::register_event<reshade::addon_event::reshade_open_overlay>(on_open_overlay);
        reshade::register_event<reshade::addon_event::reshade_overlay>(on_overlay);
        break;
    case DLL_PROCESS_DETACH:
        reshade::unregister_addon(module);
        break;
    }
    return TRUE;
}
