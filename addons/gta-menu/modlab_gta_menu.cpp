// ModLab GTA-menu: ReShade-add-on voor GTA III, Vice City en San Andreas (The Definitive Edition).
//
// De menu's:
//   F2 (instelbaar) - het MODMENU, met de muis (klikken) of de pijltjes te bedienen (Enter/rechts = kiezen,
//             Backspace/links = terug, PageUp/PageDown, Home/End, een letter = naar het volgende item met die letter).
//             De toetsen komen van ReShade zelf (is_key_down), net als F1/F2; GetAsyncKeyState blijft als reserve. Echte mods via de
//             scriptcommando's van de game: elke auto spawnen, speler, wapens, wereld, teleport. Het menu zet de
//             opdracht in een wachtrij; het CLEO Redux-script CLEO/modlab-menu[mem][dll].js (cleo/modlab-menu.js)
//             haalt die op via de geëxporteerde functies hieronder (modlab_cmd_next ...) en voert ze uit. Zonder
//             CLEO Redux toont het menu dat de brug ontbreekt.
//   F3 (alleen San Andreas) - BEELD: DLSS, filmkleur, licht, weer, nachtgloed, natte straten. Zelfde bediening als F2. Die mods zijn
//             eigen add-ons; het menu leest en zet hun standen met hun functie modlab_<naam>_option(sleutel, waarde).
//   F4 (alleen San Andreas, en pas als een van die scripts zich meldt) - ANDERE GAMES: reizen, personage, verkeer in de steden, missies, savetest.
//             De scripts daarvan (en die van rijmodel, vechtstijl, politie en aliens in F2) halen hun opdracht zelf op met
//             modlab_order(kanaal) en melden hun stand met modlab_tell(kanaal, stand); zie 'brievenbus'.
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
#include <cerrno>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cwchar>
#include <ctime>
#include <deque>
#include <map>
#include <string>
#include <vector>

extern "C" {
__declspec(dllexport) extern const char *NAME;
__declspec(dllexport) extern const char *DESCRIPTION;
}
const char *NAME = "ModLab GTA menu";
const char *DESCRIPTION =
    "F2: modmenu (muis of pijltjes, via CLEO Redux, met satellietkaart opnemen), F3: beeld (San Andreas), F1: cheats en auto's voor GTA III, Vice City en San Andreas DE.";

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

enum MenuId { M_MAIN = 0, M_CARS, M_MYCAR, M_PLAYER, M_WEAPONS, M_WORLD, M_TELEPORT, M_CHEATS, M_SATMAP, M_STATS, M_DASH,
              M_DRIVE, M_FIGHT, M_POLICE, M_MONEY, M_BUILD, M_BUILD_KEYS,                                                         // F2, alleen San Andreas
              M_PICTURE, M_DLSS, M_FILM, M_LIGHT, M_WEATHER, M_WNOW, M_WGAME, M_WFINE, M_CLOUDS, M_AURORA, M_NIGHT, M_WET, M_COMPARE,   // F3
              M_GAMES, M_TRAVEL, M_WHO, M_CITY, M_STORY, M_SAVETEST,                                       // F4
              M_LIST, M_LIST_LAST = M_LIST + 23,                                                           // F4 > Missies: een menu per lijst
              M_RESTART, M_RESTART2,                                                                       // F4 > Missies: verhaal opnieuw beginnen, ja of nee
              M_AMOUNT, M_COUNT };

// Drie menu's in hetzelfde venster; elk onthoudt waar je was.
const int ROOT_MENU[3] = {M_MAIN, M_PICTURE, M_GAMES};
const UINT ROOT_KEY[3] = {0, VK_F3, VK_F4};                   // F2 is instelbaar: g_modkey
int g_root = 0;
std::vector<std::pair<int, int>> g_kept[3];

// Snelheidsmeter (addons/gta-dash, een eigen add-on): instelling key lezen (value = -1) of zetten. -1 = staat niet in de game.
enum DashOption { DASH_ON, DASH_MPH, DASH_SIZE };   // zelfde volgorde als in modlab_gta_dash.cpp
int dash_option(int key, int value = -1)
{
    HMODULE m = GetModuleHandleW(L"modlab_gta_dash.addon64");
    auto f = m ? (int (*)(int, int))(void *)GetProcAddress(m, "modlab_dash_option") : nullptr;
    return f ? f(key, value) : -1;
}

// Beeldmods: elk een eigen add-on met modlab_<naam>_option(sleutel, waarde). Zelfde betekenis: -1 leest, antwoord -1 = doet niets.
enum Picture { P_DLSS, P_FILM, P_LIGHT, P_WEATHER, P_NIGHT, P_WET };
const struct { const wchar_t *file; const char *function; } PICTURES[] = {
    {L"modlab_gta_dlss.addon64", "modlab_dlss_option"}, {L"modlab_gta_camera.addon64", "modlab_camera_option"},
    {L"modlab_gta_light.addon64", "modlab_light_option"}, {L"modlab_gta_weather.addon64", "modlab_weather_option"},
    {L"modlab_gta_night.addon64", "modlab_night_option"}, {L"modlab_gta_wet.addon64", "modlab_wet_option"}};
bool picture_there(int mod) { return GetModuleHandleW(PICTURES[mod].file) != nullptr; }
int picture(int mod, int key, int value = -1)
{
    HMODULE m = GetModuleHandleW(PICTURES[mod].file);
    auto f = m ? (int (*)(int, int))(void *)GetProcAddress(m, PICTURES[mod].function) : nullptr;
    return f ? f(key, value) : -1;
}

// ------------------------------------------------------------------------------------------------ brievenbus
// Scripts met een eigen taak (eigen CLEO-bestanden, eigen draad) krijgen elk een kanaal. Zij halen de opdracht op en melden hun stand.
// Een opdracht die niet binnen 3 tellen opgehaald is, vervalt: een script dat vastzat voert hem niet later alsnog uit.
enum Channel { CH_NONE, CH_DRIVE, CH_POLICE, CH_ALIENS, CH_FIGHT, CH_TRAVEL, CH_WHO, CH_TRAFFIC, CH_STORY, CH_SAVETEST,
               CH_STORY_LISTS, CH_STORY2, CH_STORY2_LISTS,   // namen van de missielijsten; een tweede missiescript met zijn lijsten
               CH_BUILD, CH_WEAPONS,                         // F2: bouwmodus en wapens in de steden
               CH_STORY3, CH_STORY3_LISTS,                  // F4: ModLab Story, een derde missiescript met zijn lijsten
               CH_IMPACT,                                   // F2: barsten in muren
               CH_WANTED = 20,                              // F2: politiebalk, kaart en moeilijkheid
               CH_CAMERA = 23, CH_IMPOUND, CH_PRISON,       // F2: flitsers en boetes, gevangenis; IMPOUND bewaart alleen getallen
               CH_DEAL, CH_HUNTERS,                         // F2: corrupte agent en premiejagers
               CH_MONEY = 29,                               // F2: labs, overvallen, smokkel en race
               CHANNELS };
const DWORD STALE = 3000;
struct Box
{
    int order = 0, state = 0;
    DWORD ordered = 0, told = 0;
    bool seen = false;
    std::vector<std::string> names;   // namen die het script zelf meldt (vechtstijlen, personages, missies)
    std::vector<int> marks;           // per naam: bit 0 gehaald, bits 8-15 lijst, bits 16-23 personage + 1 (0 = maakt niet uit)
};
SRWLOCK g_box_lock = SRWLOCK_INIT;
Box g_box[CHANNELS];

Box box(int channel)
{
    AcquireSRWLockExclusive(&g_box_lock);
    Box b = g_box[channel];
    ReleaseSRWLockExclusive(&g_box_lock);
    return b;
}
void give(int channel, int order)
{
    AcquireSRWLockExclusive(&g_box_lock);
    g_box[channel].order = order;
    g_box[channel].ordered = GetTickCount();
    ReleaseSRWLockExclusive(&g_box_lock);
}

// Hulp voor de menu's hieronder. Eigen opdrachten van het menu (geen brug nodig) zijn negatief:
//   -7 stand van een beeldmod zetten (mod, sleutel, waarde, 1 = daarna menu dicht), -8 opdracht aan een script (kanaal, opdracht,
//   1 = daarna menu dicht), -9 alleen tekst of melding, -11 een menu terug, -10 getal van een beeldmod veranderen (stap; 0 = standaard)
struct Amount
{
    int mod = 0, key = 0, base = 100;
    std::string label;
};
Amount g_amount;   // welk getal in M_AMOUNT staat

Item with(Item i, const char *nl, const char *en)
{
    i.hint = tr(nl, en);
    return i;
}
std::string money(int v)
{
    std::string n = std::to_string(v < 0 ? -v : v);
    for (int i = (int)n.size() - 3; i > 0; i -= 3)
        n.insert(i, ".");
    return "$ " + n;
}
const char *const CITY[] = {"Los Santos", "San Fierro", "Las Venturas"};
std::string on_off(int v) { return v > 0 ? tr("  [aan]", "  [on]") : tr("  [uit]", "  [off]"); }
Item note(const char *nl, const char *en) { return act(tr(nl, en), -9); }
Item choice(const std::string &label, bool chosen, int cmd, int a0, int a1, int a2, int a3 = 0)
{
    return act(label + (chosen ? tr("  [gekozen]", "  [chosen]") : ""), cmd, a0, a1, a2, a3);
}
Item flip(const char *nl, const char *en, int mod, int key)
{
    const int v = picture(mod, key);
    return act(tr(nl, en) + on_off(v), -7, mod, key, v < 1);
}
Item amount(const char *nl, const char *en, int mod, int key, int base = 100)
{
    char b[96];
    snprintf(b, sizeof(b), "%s: %.2f", tr(nl, en), std::max(0, picture(mod, key)) / 100.0);
    Item i = sub(nl, en, M_AMOUNT);
    i.code = i.label;
    i.label = b;
    i.a[0] = mod; i.a[1] = key; i.a[2] = base;
    return i;
}
Item order(const std::string &label, int channel, int what, bool close = false) { return act(label, -8, channel, what, close); }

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

// F4 > Missies. Een tot drie missiescripts (CH_STORY, CH_STORY2, CH_STORY3), elk met een of meer lijsten. Is er maar een lijst, dan staat die er meteen;
// anders krijgt elke lijst een eigen menu. Zie MISSIELIJST.md voor de afspraak met de scripts.
//   met merktekens (modlab_mark): stand = nummer van de missie die loopt, opdracht = 1000 + nummer
//   zonder (de eerste versie):    stand = nummer + bits 8-30 voor de eerste 23 gehaalde missies, opdracht = nummer
void story_menus(const std::string &who)
{
    struct List { std::string title; std::vector<Item> items, extra; int passed = 0; };
    std::vector<List> lists;
    const std::vector<std::string> crew = box(CH_WHO).names;
    std::string running;
    int busy = 0;       // het script waarvan een missie loopt
    bool seen = false;
    for (const int channel : {(int)CH_STORY, (int)CH_STORY2, (int)CH_STORY3})
    {
        const Box b = box(channel);
        if (!b.seen)
            continue;
        seen = true;
        const bool marked = !b.marks.empty();
        const int now = marked ? b.state : b.state & 255;
        const Box about = box(channel == CH_STORY ? CH_STORY_LISTS : channel == CH_STORY2 ? CH_STORY2_LISTS : CH_STORY3_LISTS);
        const std::vector<std::string> &titles = about.names;
        std::vector<int> place;    // lijst van dit script -> plaats in lists, in de volgorde waarin ze voorkomen
        for (size_t i = 0; i < b.names.size(); ++i)
        {
            const int mark = marked && i < b.marks.size() ? b.marks[i] : 0, list = mark >> 8 & 255, person = (mark >> 16 & 255) - 1;
            const bool passed = marked ? mark & 1 : i < 23 && (b.state >> (i + 8) & 1);
            if ((int)place.size() <= list)
                place.resize(list + 1, -1);
            if (place[list] < 0)
            {
                if (lists.size() > M_LIST_LAST - M_LIST)
                    continue;
                place[list] = (int)lists.size();
                lists.push_back({});
                lists.back().title = marked && list < (int)titles.size() && !titles[list].empty() ? titles[list]
                                   : marked ? std::string(tr("Missies ", "Missions ")) + std::to_string(lists.size()) : tr("Missies van Vice City", "Missions of Vice City");
            }
            List &l = lists[place[list]];
            const bool runs = (int)i + 1 == now;
            if (runs)
                running = b.names[i], busy = channel;
            l.passed += passed;
            Item it = order(b.names[i] + (runs ? tr("  [bezig]", "  [running]") : passed ? tr("  [gehaald]", "  [passed]") : ""), channel, (int)i + 1 + (marked ? 1000 : 0), true);
            const std::string need = !marked ? "Tommy" : person >= 0 && person < (int)crew.size() ? crew[person] : "";
            it.hint = need.empty() || need == who ? tr("Enter = starten", "Enter = start")
                    : tr("alleen als ", "only as ") + need + tr(": kies eerst bij Personage", ": choose under Character first");
            l.items.push_back(it);
        }
        const auto first = std::find_if(place.begin(), place.end(), [](int p) { return p >= 0; });
        // Opdracht 101, verhaal opnieuw beginnen: alleen als het script zegt dat het die kent (bit 0 van merkteken 0 op zijn titelkanaal), onderaan zijn eerste lijst
        if (channel != CH_STORY3 && marked && !about.marks.empty() && about.marks[0] & 1 && first != place.end())
        {
            const int page = channel == CH_STORY ? M_RESTART : M_RESTART2, at = *first;
            const char *city = channel == CH_STORY ? "Vice City" : "Liberty City";
            Item go = sub("Verhaal opnieuw beginnen", "Restart story", page);
            go.hint = tr("eerst komt een vraag om zeker te zijn", "asks first whether you are sure");
            lists[at].extra.push_back(go);
            Menu &q = g_menus[page];
            q.title = std::string(tr("Verhaal van ", "Restart the story of ")) + city + tr(" opnieuw beginnen?", "?");
            q.items = {channel == CH_STORY ? note("Gewist: de verhaalvoortgang van Tommy en zijn bedrijven.", "Erased: the story progress of Tommy and his businesses.")
                                           : note("Gewist: de verhaalvoortgang van Claude.", "Erased: the story progress of Claude."),
                       note("Geld, wapens en gekochte huizen blijven.", "Money, weapons and houses you bought stay."),
                       channel == CH_STORY ? note("Vercetti Estate gaat dicht tot het verhaal daar komt.", "Vercetti Estate closes until the story gets there.")
                                           : note("Opslaan in Staunton en Shoreside: pas als het verhaal er is.", "Saving in Staunton and Shoreside: once the story gets there."),
                       note("Het is pas vast als je daarna opslaat.", "It is only final once you save the game."),
                       act(tr("Nee, terug", "No, go back"), -11),
                       act(tr("Ja, opnieuw beginnen", "Yes, start again"), -8, channel, 101, 2)};
        }
    }
    auto &m = g_menus[M_STORY];
    m.title = tr("Missies", "Missions");
    if (!seen)
    {
        m.items = {with(note("(deze mod is niet actief)", "(this mod is not active)"), "het script in de map CLEO heeft zich niet gemeld", "the script in the CLEO folder did not report")};
        return;
    }
    if (lists.size() == 1)
    {
        m.title = lists[0].title;
        m.items = lists[0].items;
        m.items.insert(m.items.end(), lists[0].extra.begin(), lists[0].extra.end());
    }
    else
        for (size_t i = 0; i < lists.size(); ++i)
        {
            Item s = sub("", "", M_LIST + (int)i);
            s.label = lists[i].title;
            s.hint = std::to_string(lists[i].passed) + tr(" van ", " of ") + std::to_string(lists[i].items.size()) + tr(" gehaald", " passed");
            m.items.push_back(s);
            g_menus[M_LIST + i].title = lists[i].title;
            g_menus[M_LIST + i].items = lists[i].items;
            g_menus[M_LIST + i].items.insert(g_menus[M_LIST + i].items.end(), lists[i].extra.begin(), lists[i].extra.end());
        }
    Item stop = order(tr("Missie stoppen", "Stop the mission"), busy ? busy : box(CH_STORY).seen ? CH_STORY : box(CH_STORY2).seen ? CH_STORY2 : CH_STORY3, 100, true);
    stop.hint = running;
    m.items.push_back(stop);
}

// Een van de scripts van het menu Politie heeft zich gemeld.
bool police_seen()
{
    for (int channel : {CH_POLICE, CH_ALIENS, CH_WANTED, CH_CAMERA, CH_PRISON, CH_DEAL, CH_HUNTERS})
        if (box(channel).seen)
            return true;
    return false;
}

// Geld: vier onderdelen die elk aan of uit kunnen, en waar ze te vinden zijn (modlab-gta-business.js).
//   stand = een bit per onderdeel; merken: 0-3 labs (onder nul = te koop, anders dozen + 100 * voorraad), 4-6 planners (minuten rust, + 1000 = grote klus kan),
//   7 = plek op de kaart + 1, 8 = wat er loopt + 1; opdrachten: 1-4 schakelen, 5 stoppen, 10 + n = plek n op de kaart
void money_menu()
{
    static const char *part[][2] = {{"Drugslabs", "Drug labs"}, {"Overvallen", "Heists"}, {"Smokkel", "Smuggling"}, {"Race", "Race"}};
    static const char *about[][2] = {{"kopen, voorraad halen en verkopen", "buy, fetch supplies and sell"}, {"betaal een planner en blaas geldwagens open", "pay a planner and blow armoured trucks open"},
                                     {"goedkoop kopen, duur verkopen in een andere stad", "buy cheap, sell dear in another city"}, {"van Los Santos over San Fierro naar Las Venturas", "from Los Santos through San Fierro to Las Venturas"}};
    static const char *running[][2] = {{"Stop de rit van het lab", "Call off the ride of the lab"}, {"Stop de overval", "Call off the heist"}, {"", ""}, {"Stop de race", "Call off the race"}};
    const Box b = box(CH_MONEY);
    Menu &m = g_menus[M_MONEY];
    m = {tr("Geld", "Money"), {}};
    if (!b.seen || b.marks.size() < 9)
        return;
    const auto mark = [&](int i) { return b.marks[i]; };
    if (const int j = mark(8); j >= 1 && j <= 4)
        m.items.push_back(with(order(tr(running[j - 1][0], running[j - 1][1]), CH_MONEY, 5), j == 2 ? "je inleg komt terug zolang er geen wagen open is" : "", j == 2 ? "your stake comes back until a truck is open" : ""));
    const auto place = [&](int n, const std::string &label) {
        m.items.push_back(with(order(label + (mark(7) == n + 1 ? tr("  [op de kaart]", "  [on the map]") : ""), CH_MONEY, 10 + n), "Enter = tonen op de kaart; ga er in de cirkel staan", "Enter = show on the map; stand in the circle there"));
    };
    for (int p = 0; p < 4; ++p)
    {
        const bool on = b.state >> p & 1;
        m.items.push_back(with(order(tr(part[p][0], part[p][1]) + on_off(on), CH_MONEY, 1 + p), about[p][0], about[p][1]));
        if (!on)
            continue;
        if (p == 0)
            for (int i = 0; i < 4; ++i)
            {
                const std::string name = i < 3 ? std::string(tr("Lab in ", "Lab in ")) + CITY[i] : std::string(tr("Wietkwekerij in Leafy Hollow", "Weed farm at Leafy Hollow"));
                place(i, "   " + name + ": " + (mark(i) < 0 ? tr("te koop, ", "for sale, ") + money(mark(i)) : std::to_string(mark(i) % 100) + tr(" van 20 dozen, voorraad ", " of 20 boxes, supplies ") + std::to_string(mark(i) / 100)));
            }
        if (p == 1)
            for (int i = 0; i < 3; ++i)
                place(4 + i, std::string(tr("   Planner in ", "   Planner in ")) + CITY[i] + ": " + (mark(4 + i) % 1000 ? tr("nog ", "wait ") + std::to_string(mark(4 + i) % 1000) + tr(" min wachten", " min") : mark(4 + i) >= 1000 ? tr("kleine of grote overval", "small or big heist") : tr("kleine overval", "small heist")));
        if (p == 2)
            for (int i = 0; i < 3; ++i)
                place(7 + i, std::string(tr("   Dealer in ", "   Dealer in ")) + CITY[i]);
        if (p == 3)
            place(10, tr("   Start aan het strand van Santa Maria", "   Start at Santa Maria Beach"));
    }
}

// Rijmodel, vechtstijl, politie en aliens (F2) en alles van F4: opdrachten aan scripts. De stand komt van het script zelf.
void script_menus()
{
    const Item off = with(note("(deze mod is niet actief)", "(this mod is not active)"), "het script in de map CLEO heeft zich niet gemeld",
                          "the script in the CLEO folder did not report");
    auto fill = [&](int menu, const char *nl, const char *en, int channel) -> Box
    {
        g_menus[menu].title = tr(nl, en);
        Box b = box(channel);
        if (!b.seen)
            g_menus[menu].items = {off};
        return b;
    };
    auto add = [&](int menu, const Item &i) { g_menus[menu].items.push_back(i); };

    Box b = fill(M_DRIVE, "Rijmodel", "Handling", CH_DRIVE);
    if (b.seen)
    {
        const int own = b.state % 10, mode = b.state / 10;
        add(M_DRIVE, with(order(std::string(tr("Eigen rijmodel", "Own driving model")) + (own == 2 ? tr("  [niet mogelijk]", "  [not possible]") : on_off(own)), CH_DRIVE, 1),
                          "banden die slippen, gewicht dat verschuift; voor jouw auto", "tyres that slip, weight that moves; for your car"));
        add(M_DRIVE, note("Model van de game, ook voor het verkeer:", "Model of the game, for traffic too:"));
        const char *names[] = {tr("Zoals geïnstalleerd", "As installed"), tr("Licht", "Light"), tr("Zwaar", "Heavy"), tr("Simulatie", "Simulation")};
        for (int i = 0; i < 4; ++i)
            add(M_DRIVE, choice(names[i], i == mode, -8, CH_DRIVE, 10 + i, 0));
    }

    b = fill(M_FIGHT, "Vechtstijl", "Fighting style", CH_FIGHT);
    if (b.seen)
    {
        for (size_t i = 0; i < b.names.size(); ++i)
        {
            Item it = choice(i ? b.names[i] : tr("Eigen stijl", "Own style"), (int)i == b.state % 100, -8, CH_FIGHT, (int)i + 1, 0);
            if (!i)
                it.hint = tr("wat hij in de sportschool leerde", "what he learned in the gym");
            else if (b.names[i] == "Judo" || b.names[i] == "BJJ")
                it.hint = tr("met worpen", "with throws");
            add(M_FIGHT, it);
        }
        if (std::find(b.names.begin(), b.names.end(), "Judo") != b.names.end())
            add(M_FIGHT, order(tr("Camera bij worpen", "Camera for throws") + on_off(b.state / 100), CH_FIGHT, 100));
    }

    b = box(CH_POLICE);
    g_menus[M_POLICE].title = box(CH_ALIENS).seen ? tr("Politie en aliens", "Police and aliens") : tr("Politie", "Police");
    if (!police_seen())
        g_menus[M_POLICE].items = {off};
    if (b.seen)
        add(M_POLICE, with(order(tr("Strengere politie en gevechten", "Tougher police and combat") + on_off(b.state), CH_POLICE, 1),
                           "in missies altijd zoals het origineel", "in missions always as the original"));
    b = box(CH_WANTED);                                        // stand = balk + 2 * kaart + 10 * moeilijkheid
    if (b.seen)
    {
        static const char *hard[][2] = {{"zoals in de game", "as in the game"}, {"makkelijk", "easy"}, {"normaal", "normal"}, {"realistisch", "realistic"}};
        const int h = b.state / 10 >= 0 && b.state / 10 < 4 ? b.state / 10 : 0;
        add(M_POLICE, with(order(std::string(tr("Moeilijkheid van de politie: ", "Police difficulty: ")) + tr(hard[h][0], hard[h][1]), CH_WANTED, 3),
                           "Enter = volgende; niet in missies", "Enter = next; not in missions"));
        add(M_POLICE, with(order(tr("Politiebalk onder de sterren", "Police bar under the stars") + on_off(b.state % 10 & 1), CH_WANTED, 1),
                           "stijgt vanaf je eerste misdaad", "rises from your first crime"));
        add(M_POLICE, with(order(tr("Politie op de kaart", "Police on the map") + on_off(b.state % 10 & 2), CH_WANTED, 2),
                           "alleen als je sterren hebt", "only when you have stars"));
    }
    b = box(CH_CAMERA);                                        // stand: 1 flitsers, 2 deurbezoek, 4 foto, 8 foto kan; merken = open boete per stad, onder nul = auto bij de politie
    if (b.seen)
    {
        add(M_POLICE, with(order(tr("Flitsers voor snelheid en rood licht", "Speed and red-light cameras") + on_off(b.state & 1), CH_CAMERA, 1),
                           "in de drie steden, niet in missies", "in the three cities, not in missions"));
        if (b.state & 8)
            add(M_POLICE, order(tr("Foto bij de boete", "Photo with the fine") + on_off(b.state & 4), CH_CAMERA, 9));
        add(M_POLICE, with(order(tr("Politie aan de deur bij open boetes", "Police at the door for unpaid fines") + on_off(b.state & 2), CH_CAMERA, 5),
                           "wielklem, daarna wordt je auto weggesleept", "wheel clamp, then your car is towed"));
        for (int i = 0; i < 3 && i < (int)b.marks.size(); ++i)
            if (b.marks[i] > 0)
                add(M_POLICE, with(order(std::string(tr("Boete betalen in ", "Pay the fine of ")) + CITY[i] + ": " + money(b.marks[i]), CH_CAMERA, 2 + i),
                                   "te laat = anderhalf keer zo duur", "overdue = half as much again"));
            else if (b.marks[i] < 0)
                add(M_POLICE, with(order(std::string(tr("Je auto staat bij de politie van ", "Your car is with the police of ")) + CITY[i] + ": " + money(b.marks[i]), CH_CAMERA, 2 + i),
                                   "terugkopen in de cirkel voor het bureau", "buy it back in the circle at the station"));
    }
    b = box(CH_PRISON);
    if (b.seen)
        add(M_POLICE, with(order(tr("Gevangenis vanaf 4 sterren", "Prison from 4 stars") + on_off(b.state), CH_PRISON, 1),
                           "borg betalen, of je straf uitzitten", "pay bail, or serve your time"));
    b = box(CH_DEAL);                                          // merken: 0 stand, 1 prijs, 2 minuten, 3 hoe gulzig
    if (b.seen)
    {
        add(M_POLICE, with(order(tr("Corrupte agent", "Corrupt officer") + on_off(b.state), CH_DEAL, 1),
                           "voor geld laat hij je boetes verdwijnen", "for money he makes your fines disappear"));
        const int s = b.marks.size() > 3 && b.state ? b.marks[0] : 0;
        const std::string minutes = s ? std::to_string(b.marks[2]) + " min" : "";
        if (s == 1 || s == 3)
            add(M_POLICE, with(order(std::string(s == 1 ? tr("Ga in zee met de agent: ", "Make a deal with the officer: ") : tr("Betaal de agent: ", "Pay the officer: ")) + money(b.marks[1]), CH_DEAL, 2),
                               s == 1 ? "daarna wil hij elke twee speldagen geld" : "niet betalen kan verraad worden", s == 1 ? "after that he wants money every two days in the game" : "not paying may end in betrayal"));
        if (s == 2)
            add(M_POLICE, act(tr("De agent is betaald, nog ", "The officer is paid, ") + minutes + tr("", " left"), -9));
        if (s == 3)
            add(M_POLICE, act(tr("Hij wacht nog ", "He waits another ") + minutes, -9));
        if (s >= 1 && s <= 3)
            add(M_POLICE, with(order(tr("Stop met de agent", "Stop with the officer"), CH_DEAL, 3), b.marks[3] >= 2 ? "hij is gulzig en kan je verraden" : "hij verdwijnt en je boetes blijven weer staan", b.marks[3] >= 2 ? "he is greedy and may betray you" : "he disappears and fines stay again"));
        if (s == 4)
            add(M_POLICE, act(tr("De agent is ondergedoken", "The officer is in hiding"), -9));
    }
    b = box(CH_HUNTERS);                                       // merken: 0 premie, 1 gevaar 0-100
    if (b.seen)
    {
        add(M_POLICE, with(order(tr("Premiejagers", "Bounty hunters") + on_off(b.state), CH_HUNTERS, 1),
                           "hoe rijker en beruchter, hoe vaker ze komen", "the richer and more notorious, the more often they come"));
        if (b.state && b.marks.size() > 1 && b.marks[0] > 0)
            add(M_POLICE, act(tr("Premie op je hoofd: ", "Reward on your head: ") + money(b.marks[0]) + tr(", gevaar ", ", danger ") + std::to_string(b.marks[1]) + "%", -9));
    }
    b = box(CH_ALIENS);
    if (b.seen)
        add(M_POLICE, with(order(b.state ? tr("Aliens stoppen", "Stop the aliens") : tr("Aliens laten komen", "Let the aliens come"), CH_ALIENS, 1, true),
                           "alleen buiten en niet in een missie", "only outside and not in a mission"));

    b = fill(M_BUILD, "Bouwmodus", "Build mode", CH_BUILD);
    if (b.seen)
    {
        const std::string n = std::to_string(b.state / 10);     // stand = aan of uit + 10 * het aantal stukken
        add(M_BUILD, with(order(tr("Bouwmodus", "Build mode") + on_off(b.state % 10), CH_BUILD, 1, true),
                          "alleen buiten en niet in een missie", "only outside and not in a mission"));
        Item it = order(tr("Alles opruimen", "Remove everything"), CH_BUILD, 2);
        it.hint = b.state / 10 == 1 ? tr("er staat 1 stuk", "1 piece is standing") : tr("er staan ", "") + n + tr(" stukken", " pieces are standing");
        add(M_BUILD, it);
        if (!b.names.empty())                                   // het script meldt per actie de toets van nu; het vraagt zelf om een nieuwe zodra het menu dicht is
        {
            const char *what[][2] = {{"Muur", "Wall"}, {"Vloer", "Floor"}, {"Trap", "Stairs"}, {"Dak", "Roof"}, {"Plaatsen of vakje kiezen", "Place or choose a square"},
                                     {"Draaien of weer heel", "Turn or whole again"}, {"Editen", "Edit"}, {"Weghalen", "Remove"}};
            add(M_BUILD, sub("Toetsen", "Keys", M_BUILD_KEYS));
            g_menus[M_BUILD_KEYS].title = tr("Toetsen van de bouwmodus", "Keys of the build mode");
            for (int i = 0; i < 8 && i < (int)b.names.size(); ++i)
                add(M_BUILD_KEYS, with(order(tr(what[i][0], what[i][1]) + (": " + b.names[i]), CH_BUILD, 1001 + i, true),
                                       "druk daarna de nieuwe toets of muisknop in",
                                       "then press the new key or mouse button"));
            add(M_BUILD_KEYS, order(tr("Standaardtoetsen terugzetten", "Standard keys"), CH_BUILD, 3));
            add(M_BUILD_KEYS, with(note("Extra muisknoppen: zet ze eerst op F13 tot F24", "Extra mouse buttons: set them to F13 to F24 first"),
                                   "in de software van je muis", "in the software of your mouse"));
        }
    }

    auto &g = g_menus[M_GAMES];
    g.title = tr("Andere games", "Other games");

    b = fill(M_TRAVEL, "Reizen", "Travel", CH_TRAVEL);
    if (b.seen)
    {
        const char *places[] = {"Vice City, Ocean Drive", "Liberty City, Portland", tr("Terug naar San Andreas", "Back to San Andreas")};
        for (int i = 0; i < 3; ++i)
        {
            Item it = order(places[i] + std::string((i + 1) % 3 == b.state ? tr("  [hier]", "  [here]") : ""), CH_TRAVEL, i + 1, true);
            it.hint = i < 2 ? tr("te voet, buiten en niet in een missie", "on foot, outside and not in a mission")
                            : tr("naar de plek waar je vertrok", "to the place where you left");
            add(M_TRAVEL, it);
        }
    }
    g.items = {sub("Reizen", "Travel", M_TRAVEL)};

    b = fill(M_WHO, "Personage", "Character", CH_WHO);
    std::string now = tr("niet actief", "not active");
    if (b.seen)
    {
        now = b.state >= 0 && b.state < (int)b.names.size() ? b.names[b.state] : tr("bezig", "busy");
        for (size_t i = 0; i < b.names.size(); ++i)
        {
            Item it = choice(b.names[i], (int)i == b.state, -8, CH_WHO, (int)i + 1, 1);
            it.hint = i ? tr("eigen plek, geld en wapens", "own place, money and weapons") : tr("opslaan kan alleen als CJ", "you can only save as CJ");
            add(M_WHO, it);
        }
    }
    const std::string who = now;
    g.items.push_back(sub("Personage", "Character", M_WHO));
    g.items.back().label += ": " + now;

    b = fill(M_CITY, "Verkeer in de steden", "Traffic in the cities", CH_TRAFFIC);
    if (b.seen)
        add(M_CITY, with(order(tr("Verkeer en voetgangers", "Traffic and pedestrians") + on_off(b.state), CH_TRAFFIC, 1),
                         "Vice City en Liberty City; San Andreas staat in F2 > Wereld", "Vice City and Liberty City; San Andreas is in F2 > World"));
    g.items.push_back(sub("Verkeer in de steden", "Traffic in the cities", M_CITY));
    g.items.back().label += std::string(": ") + (!b.seen ? tr("niet actief", "not active") : b.state ? tr("aan", "on") : tr("uit", "off"));

    story_menus(who);
    g.items.push_back(sub("Missies", "Missions", M_STORY));

    b = fill(M_SAVETEST, "Savetest", "Save test", CH_SAVETEST);
    if (b.seen)
        add(M_SAVETEST, with(order(tr("Merkteken zetten of wissen", "Write or remove the mark"), CH_SAVETEST, 1, true),
                             "alleen voor het verhaal; gebruik een vrije saveplek", "only for the story; use a spare save slot"));
    g.items.push_back(sub("Savetest", "Save test", M_SAVETEST));
}

// F3: beeld. Elke stand komt van de add-on zelf, dus het menu klopt ook als die hem anders zette.
void picture_menus()
{
    auto &p = g_menus[M_PICTURE];
    p.title = tr("Beeld", "Picture");
    const Item off = with(note("(deze mod is niet actief)", "(this mod is not active)"), "Home toont in de add-on waarom", "Home shows why, in the add-on");
    // Een onderdeel: regel in het hoofdmenu met de stand erbij, en het submenu met zijn keuzes. Geeft de stand, of -1.
    auto part = [&](int menu, const char *nl, const char *en, int mod, const std::vector<std::string> &names, bool choices) -> int
    {
        const int v = picture(mod, 0);
        g_menus[menu].title = tr(nl, en);
        if (mod != P_WEATHER && !picture_there(mod))            // niet in de game: geen regel. Weer blijft, dat kan ook zonder add-on
        {
            g_menus[menu].items = {off};
            return -1;
        }
        p.items.push_back(sub(nl, en, menu));
        p.items.back().label += ": " + (v < 0 ? tr("niet actief", "not active") : v < (int)names.size() ? names[v] : std::string("?"));
        if (v < 0)
            g_menus[menu].items = {off};
        else if (choices)
            for (int i = 0; i < (int)names.size(); ++i)
                g_menus[menu].items.push_back(choice(names[i], i == v, -7, mod, 0, i));
        return v;
    };
    const std::string game = tr("Van de game", "From the game"), yes = tr("aan", "on"), no = tr("uit", "off");

    if (part(M_DLSS, "DLSS", "DLSS", P_DLSS, {"Quality", "80%", "DLAA 100%"}, true) >= 0)
    {
        auto &d = g_menus[M_DLSS].items;
        d[0].hint = tr("snelst", "fastest");
        d[2].hint = tr("scherpst, kost het meest", "sharpest, costs the most");
        const int state = picture(P_DLSS, 1);
        if (state == 1 || state == 2)
            d.push_back(note("Let op: zet DLSS in het gamemenu op Quality", "Note: set DLSS to Quality in the menu of the game"));
        else if (state == 4)
            d.push_back(note("Let op: de game weigerde deze stand", "Note: the game refused this mode"));
    }
    if (part(M_FILM, "Filmkleur", "Film look", P_FILM, {no, yes}, false) >= 0)
        g_menus[M_FILM].items = {flip("Filmkleur", "Film look", P_FILM, 0), flip("Ook 's nachts", "At night too", P_FILM, 2),
                                 flip("Zachte verte", "Soft distance", P_FILM, 1), amount("Sterkte kleur", "Strength of the look", P_FILM, 3),
                                 amount("Sterkte zachte verte", "Strength of the soft distance", P_FILM, 4)};
    if (part(M_LIGHT, "Licht", "Light", P_LIGHT, {game, "ModLab", tr("ModLab vol", "ModLab full")}, true) >= 0)
        g_menus[M_LIGHT].items.push_back(amount("Schaduwen en zon", "Shadows and sun", P_LIGHT, 1));

    const int weather = part(M_WEATHER, "Weer", "Weather", P_WEATHER, {tr("van de game", "from the game"), "ModLab"}, false);
    {
        // Het weer van de game kan ook zonder de weermod (via de brug).
        auto &w = g_menus[M_WEATHER].items;
        if (weather >= 0)
            w = {with(flip("ModLab-weer", "ModLab weather", P_WEATHER, 0), "uit = weer van de game", "off = weather of the game"),
                 sub("Nu naar ander weer", "Change the weather now", M_WNOW)};
        w.push_back(sub("Weer van de game", "Weather of the game", M_WGAME));
        // Sneeuw is een weertype van de weermod zelf (bit 7), alleen waar die het echt kan; een ouder weer kent het niet.
        const int kinds = weather >= 0 ? std::max(0, picture(P_WEATHER, 14)) : 0;
        const bool snow = kinds >> 7 & 1;
        Item snowing = act(tr("Sneeuw", "Snow"), -7, P_WEATHER, 14, 7);
        if (snow && picture(P_WEATHER, 23) > 0)
            snowing.hint = tr("het sneeuwt nu", "it snows now");
        w.back().label += " (" + std::to_string(g_weathers.size() + snow) + tr(" soorten)", " kinds)");
        if (weather >= 0)
            for (auto &i : {with(flip("Mod kiest het weer", "The mod picks the weather", P_WEATHER, 1), "uit = de game kiest wanneer het weer wisselt", "off = the game picks when the weather changes"),
                            with(flip("Echte lucht", "Real sky", P_WEATHER, 2), "uit = koepel van de game", "off = dome of the game"),
                            flip("ReShade-effecten volgen het weer", "ReShade effects follow the weather", P_WEATHER, 3)})
                w.push_back(i);
        // Sterrenhemel: alleen met een weermod die deze nummers kent; de vorige antwoordt -1.
        if (weather >= 0 && picture(P_WEATHER, 16) >= 0)
            for (auto &i : {with(flip("Heldere nachten", "Clear nights", P_WEATHER, 16), "geen wolken 's nachts, wel bij regen, mist en zandstorm", "no clouds at night, except with rain, fog and sandstorms"),
                            amount("Sterren", "Stars", P_WEATHER, 17)})
                w.push_back(i);
        if (weather >= 0 && picture(P_WEATHER, 18) >= 0)
            w.push_back(amount("Melkweg", "Milky way", P_WEATHER, 18));
        const std::string lights[] = {tr("Nooit", "Never"), tr("Soms", "Sometimes"), tr("Elke heldere nacht", "Every clear night")};
        const int aurora = std::min(2, weather >= 0 ? picture(P_WEATHER, 19) : -1);
        g_menus[M_AURORA].title = tr("Noorderlicht", "Northern lights");
        if (aurora >= 0)
        {
            w.push_back(sub("Noorderlicht", "Northern lights", M_AURORA));
            w.back().label += ": " + lights[aurora];
            for (int i = 0; i < 3; ++i)
                g_menus[M_AURORA].items.push_back(choice(lights[i], i == aurora, -7, P_WEATHER, 19, i));
        }
        else
            g_menus[M_AURORA].items = {off};
        if (weather >= 0 && picture(P_WEATHER, 20) >= 0)
            w.push_back(amount("Ochtendmist", "Morning mist", P_WEATHER, 20));
        if (weather >= 0 && picture(P_WEATHER, 21) >= 0)
            w.push_back(flip("Eigen sfeer per stad", "Own mood for each city", P_WEATHER, 21));
        if (weather >= 0 && picture(P_WEATHER, 22) >= 0)
            w.push_back(flip("Bliksem verlicht de straat", "Lightning lights up the street", P_WEATHER, 22));
        if (weather >= 0)
            w.push_back(sub("Fijnregelen", "Fine tuning", M_WFINE));

        // Volgorde van weather_core.h: helder, zonnig, smog, bewolkt, regen, mist, zand. De laatste twee alleen waar ze bestaan.
        g_menus[M_WNOW].title = tr("Nu naar ander weer", "Change the weather now");
        const struct { int id; const char *nl, *en; } NOW[] = {{0, "Helder", "Clear"}, {1, "Zonnig", "Sunny"}, {3, "Bewolkt", "Cloudy"},
            {4, "Regen en onweer", "Rain and thunder"}, {5, "Mist", "Fog"}, {2, "Smog", "Smog"}, {6, "Zandstorm", "Sandstorm"}};
        for (auto &k : NOW)
        {
            const bool here = kinds >> k.id & 1;
            if (here || k.id < 2 || (k.id > 2 && k.id < 6))
                g_menus[M_WNOW].items.push_back(here ? act(tr(k.nl, k.en), -7, P_WEATHER, 14, k.id)
                                                     : with(note(k.nl, k.en), "komt in deze streek niet voor", "does not exist in this region"));
        }
        if (snow)
            g_menus[M_WNOW].items.push_back(snowing);
        g_menus[M_WGAME].title = tr("Weer van de game", "Weather of the game");
        g_menus[M_WGAME].items = {with(act(tr("Normaal", "Normal"), C_WEATHER_RELEASE), "het weer wisselt weer vanzelf", "the weather changes by itself again")};
        for (auto &x : g_weathers)
            g_menus[M_WGAME].items.push_back(act(x.label, C_WEATHER, x.id));
        if (snow)
            g_menus[M_WGAME].items.push_back(snowing);

        const std::string clouds[] = {tr("Zoals de game", "As the game"), tr("Scherper", "Sharper"), tr("Scherpst (kost fps)", "Sharpest (costs fps)")};
        const int sharp = std::min(2, std::max(0, picture(P_WEATHER, 13)));
        g_menus[M_WFINE].title = tr("Weer fijnregelen", "Fine tuning of the weather");
        g_menus[M_WFINE].items = {amount("Sterkte", "Strength", P_WEATHER, 4), amount("Helderheid van de lucht", "Brightness of the sky", P_WEATHER, 5),
                                  amount("Nevel", "Haze", P_WEATHER, 6), amount("Zon", "Sun", P_WEATHER, 7), amount("Licht 's nachts", "Light at night", P_WEATHER, 8),
                                  amount("Kans op regen", "Chance of rain", P_WEATHER, 9), amount("Grootte van de wolken", "Size of the clouds", P_WEATHER, 10, 65),
                                  amount("Hoogte van de wolken", "Height of the clouds", P_WEATHER, 11, 150),
                                  amount("Rafels van de wolken", "Ragged edges of the clouds", P_WEATHER, 12, 130),
                                  sub("Scherpte van de wolken", "Sharpness of the clouds", M_CLOUDS)};
        g_menus[M_WFINE].items.back().label += ": " + clouds[sharp];
        g_menus[M_CLOUDS].title = tr("Scherpte van de wolken", "Sharpness of the clouds");
        for (int i = 0; i < 3; ++i)
            g_menus[M_CLOUDS].items.push_back(choice(clouds[i], i == sharp, -7, P_WEATHER, 13, i));
        if (weather < 0)
            for (int id : {M_WNOW, M_WFINE, M_CLOUDS})
                g_menus[id].items = {off};
    }
    if (part(M_NIGHT, "Nachtgloed", "Night glow", P_NIGHT, {game, tr("Gloed", "Glow"), tr("Bundels zuinig", "Beams, light version"), tr("Bundels", "Beams")}, true) >= 0)
    {
        g_menus[M_NIGHT].items[1].hint = tr("overdag verandert er niets", "nothing changes by day");
        g_menus[M_NIGHT].items.push_back(amount("Sterkte nachtgloed", "Strength of the night glow", P_NIGHT, 1));
    }
    if (part(M_WET, "Natte straten", "Wet roads", P_WET, {game, tr("Nat", "Wet"), tr("Spiegel", "Mirror")}, true) >= 0)
    {
        g_menus[M_WET].items[1].hint = tr("alleen met Visuals in het gamemenu op stand 3 of 4", "only with Visuals in the menu of the game at 3 or 4");
        g_menus[M_WET].items.push_back(amount("Sterkte natte straten", "Strength of the wet roads", P_WET, 1));
    }

    auto &c = g_menus[M_COMPARE];
    c.title = tr("Vergelijkingsfoto's", "Comparison pictures");
    const struct { int mod, key; const char *nl, *en; } SHOTS[] = {{P_FILM, 5, "Filmkleur", "Film look"}, {P_LIGHT, 2, "Licht", "Light"},
        {P_WEATHER, 15, "Weer", "Weather"}, {P_NIGHT, 2, "Nachtgloed", "Night glow"}, {P_WET, 2, "Natte straten", "Wet roads"}};
    for (auto &k : SHOTS)
        if (picture_there(k.mod))
            c.items.push_back(picture(k.mod, 0) < 0 ? with(note(k.nl, k.en), "niet actief", "not active")
                                                    : with(act(tr(k.nl, k.en), -7, k.mod, k.key, 1, 1), "het menu sluit; sta stil, er worden foto's gemaakt met en zonder",
                                                           "the menu closes; stand still, pictures are taken with and without"));
    if (!c.items.empty())
        p.items.push_back(sub("Vergelijkingsfoto's", "Comparison pictures", M_COMPARE));

    auto &a = g_menus[M_AMOUNT];
    a.title = g_amount.label;
    const int v = picture(g_amount.mod, g_amount.key);
    if (v < 0)
        a.items = {off};
    else
    {
        char b[64], d[64];
        snprintf(b, sizeof(b), "%s %.2f", tr("nu", "now"), v / 100.0);
        snprintf(d, sizeof(d), "%s %.2f", tr("terug naar", "back to"), g_amount.base / 100.0);
        a.items = {act(tr("Meer", "More"), -10, 10), act(tr("Minder", "Less"), -10, -10), act(tr("Standaard", "Default"), -10, 0)};
        a.items[0].hint = a.items[1].hint = b;
        a.items[2].hint = d;
    }
}

void build_menus()
{
    g_menus.assign(M_COUNT, Menu());
    auto &m = g_menus[M_MAIN];
    m.title = std::string("ModLab - ") + g_game;
    const bool sa = game_is("San Andreas");
    m.items = {sub("Auto spawnen", "Spawn vehicle", M_CARS), sub("Mijn voertuig", "My vehicle", M_MYCAR)};
    if (sa && box(CH_DRIVE).seen)                               // regels van een script: pas als het zich gemeld heeft
        m.items.push_back(sub("Rijmodel", "Handling", M_DRIVE));
    if (dash_option(DASH_ON) >= 0)
        m.items.push_back(sub("Snelheidsmeter", "Speedometer", M_DASH));
    m.items.push_back(sub("Speler", "Player", M_PLAYER));
    if (sa && box(CH_FIGHT).seen)
        m.items.push_back(sub("Vechtstijl", "Fighting style", M_FIGHT));
    m.items.push_back(sub("Wapens", "Weapons", M_WEAPONS));
    if (const Box b = box(CH_WEAPONS); sa && b.seen)       // pas als het script er is
        m.items.push_back(with(order(tr("Wapens in de steden", "Weapons in the cities") + on_off(b.state), CH_WEAPONS, 1),
                               "winkels en losse wapens in Vice City en Liberty City", "shops and loose weapons in Vice City and Liberty City"));
    if (sa && police_seen())
        m.items.push_back(box(CH_ALIENS).seen ? sub("Politie en aliens", "Police and aliens", M_POLICE) : sub("Politie", "Police", M_POLICE));
    if (money_menu(); sa && box(CH_MONEY).seen)
        m.items.push_back(sub("Geld", "Money", M_MONEY));
    if (sa && box(CH_BUILD).seen)
        m.items.push_back(sub("Bouwmodus", "Build mode", M_BUILD));
    if (const Box b = box(CH_IMPACT); sa && b.seen)
        m.items.push_back(with(order(tr("Barsten in muren", "Cracks in walls") + on_off(b.state), CH_IMPACT, 1),
                               "waar een auto hard tegen een muur rijdt", "where a car hits a wall hard"));
    for (auto &i : {sub("Wereld", "World", M_WORLD), sub("Teleport", "Teleport", M_TELEPORT), sub("Cheats (getypt)", "Cheats (typed)", M_CHEATS),
                    sub("Satellietkaart opnemen", "Record satellite map", M_SATMAP)})
        m.items.push_back(i);
    if (sa)
    {
        script_menus();
        picture_menus();
    }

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
    if (!sa)   // in San Andreas staat het weer in F3
    {
        for (auto &x : g_weathers)
            wo.items.push_back(act(std::string(tr("Weer: ", "Weather: ")) + x.label, C_WEATHER, x.id));
        wo.items.push_back(act(tr("Weer: normaal", "Weather: normal"), C_WEATHER_RELEASE));
    }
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
        g_stack.push_back({ROOT_MENU[g_root], 0});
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

// Keuzes die niet via de brug gaan: beeldmods en scripts met een eigen kanaal. Een kopie van het item: de menu's worden opnieuw gemaakt.
void choose_own(reshade::api::effect_runtime *runtime, const Item it)
{
    if (it.cmd == -9)
        return it.hint.empty() ? void() : toast(it.hint);
    if (it.cmd == -11)
        return g_stack.size() > 1 ? g_stack.pop_back() : void();
    bool close = false;
    if (it.cmd == -8)
    {
        const Box b = box(it.a[0]);
        if (!b.seen || GetTickCount() - b.told > STALE)
            return toast(tr("Deze mod antwoordt nu niet: nog bezig, of gestopt", "This mod does not answer now: still busy, or stopped"));
        give(it.a[0], it.a[1]);
        close = it.a[2] != 0;
        if (it.a[2] == 2 && g_stack.size() > 1)       // na een ja/nee-vraag: niet weer op 'ja' staan bij het volgende openen
            g_stack.pop_back();
        toast(std::string(tr("Bezig: ", "Working: ")) + it.label.substr(0, it.label.find("  [")));   // zonder de oude stand erachter
    }
    else if (it.cmd == -10)
    {
        const int v = picture(g_amount.mod, g_amount.key);
        if (v < 0)
            return;
        char b[32];
        snprintf(b, sizeof(b), ": %.2f", picture(g_amount.mod, g_amount.key, it.a[0] ? std::max(0, v + it.a[0]) : g_amount.base) / 100.0);
        toast(g_amount.label + b);
    }
    else
    {
        close = it.a[3] != 0;
        if (picture(it.a[0], it.a[1], it.a[2]) < 0)
        {
            close = false;
            toast(tr("Deze mod is niet actief", "This mod is not active"));
        }
        else
            toast("");
    }
    build_menus();
    if (close)
    {
        g_mod_open = false;
        if (runtime)
            runtime->open_overlay(false, reshade::api::input_source::keyboard);
    }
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
        g_scroll = true;
        if (it.target == M_AMOUNT)
        {
            g_amount.mod = it.a[0]; g_amount.key = it.a[1]; g_amount.base = it.a[2]; g_amount.label = it.code;
            g_stack.push_back({M_AMOUNT, 0});
            return build_menus();   // 'it' bestaat hierna niet meer
        }
        g_stack.push_back({it.target, 0});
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
        if (it.cmd <= -7 && it.cmd >= -11)
            return choose_own(runtime, it);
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
#include "modlab_ticket.h"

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
    if (g_root == 0 && ImGui::CollapsingHeader(tr("Geluid opnemen (audiomods)", "Record sound (audio mods)")))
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

// F3 en F4 zijn alleen in San Andreas van ons, en Alt+F4 blijft van Windows.
// F4 bestaat pas als een van zijn scripts zich gemeld heeft: zonder die scripts blijft de toets vrij voor een ander.
bool root_ours(int i)
{
    if (!game_is("San Andreas") || ROOT_KEY[i] == g_modkey || ROOT_KEY[i] == g_key)
        return false;
    if (i != 2)
        return true;
    for (const int ch : {(int)CH_TRAVEL, (int)CH_WHO, (int)CH_TRAFFIC, (int)CH_STORY, (int)CH_STORY2, (int)CH_STORY3, (int)CH_SAVETEST})
        if (box(ch).seen)
            return true;
    return false;
}
bool root_free(reshade::api::effect_runtime *runtime, int i) { return root_ours(i) && !key_down(runtime, VK_MENU); }

// F2, F3 of F4: dezelfde toets sluit, een andere wisselt van menu.
void press_root(int i)
{
    if (g_rename >= 0)
        end_rename(false);
    g_mod_open = !(g_mod_open && g_root == i);
    g_open = false;
    if (!g_mod_open)
        return;
    if (g_root != i)
    {
        g_kept[g_root] = g_stack;
        g_stack = g_kept[i];
        g_root = i;
    }
    while (g_stack.size() > 1 && (g_stack.back().first == M_RESTART || g_stack.back().first == M_RESTART2))
        g_stack.pop_back();                             // een vraag die open bleef staan, vervalt
    build_menus();
    g_scroll = true;
    for (auto &r : g_rep)  // toetsen die al ingedrukt waren niet meteen laten tellen
        r.down = true;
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
    else
        for (int i = 0; i < 3; ++i)
            if (runtime->is_key_pressed(i ? ROOT_KEY[i] : g_modkey) && (!i || root_free(runtime, i)))
            {
                press_root(i);
                runtime->open_overlay(g_mod_open, reshade::api::input_source::keyboard);
                break;
            }
    if (g_mod_open && g_rename < 0)   // tijdens het typen van een naam gaan de toetsen naar het tekstveld
    {
        static DWORD built = 0;
        if (GetTickCount() - built > 500)   // standen veranderen ook buiten het menu om: een script dat klaar is, een ander personage
        {
            built = GetTickCount();
            build_menus();
        }
        mod_keys(runtime);
    }
}

bool on_open_overlay(reshade::api::effect_runtime *, bool open, reshade::api::input_source)
{
    if (!open)
        g_open = g_mod_open = false;  // ReShade-menu dicht (bv. met Home) -> onze menu's ook
    return false;        // ReShade zelf laten beslissen
}

void on_overlay(reshade::api::effect_runtime *runtime)
{
    draw_ticket();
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

// Brievenbus voor de scripts met een eigen kanaal (enum Channel). Alles wordt gekopieerd achter een eigen slot.
// De opdracht die klaarligt, 0 = geen. Ophalen wist hem.
__declspec(dllexport) int modlab_order(int channel)
{
    if (channel <= CH_NONE || channel >= CHANNELS)
        return 0;
    AcquireSRWLockExclusive(&g_box_lock);
    Box &b = g_box[channel];
    const int o = b.order && GetTickCount() - b.ordered <= STALE ? b.order : 0;
    b.order = 0;
    ReleaseSRWLockExclusive(&g_box_lock);
    return o;
}

// Een opdracht klaarleggen alsof hij in het menu gekozen is (voor het keuzescherm, modlab-gta-start).
__declspec(dllexport) int modlab_post(int channel, int order)
{
    if (channel <= CH_NONE || channel >= CHANNELS || order <= 0)
        return 0;
    AcquireSRWLockExclusive(&g_box_lock);
    Box &b = g_box[channel];
    b.order = order;
    b.ordered = GetTickCount();
    ReleaseSRWLockExclusive(&g_box_lock);
    return 1;
}

// De stand van het script; ook het teken dat het nog loopt.
__declspec(dllexport) int modlab_tell(int channel, int state)
{
    if (channel <= CH_NONE || channel >= CHANNELS)
        return 0;
    AcquireSRWLockExclusive(&g_box_lock);
    Box &b = g_box[channel];
    b.state = state;
    b.told = GetTickCount();
    b.seen = true;
    ReleaseSRWLockExclusive(&g_box_lock);
    return 1;
}

// Een naam in de lijst van het script, vier tekens per keer (het eerste in de laagste byte). index -1 wist de lijst.
__declspec(dllexport) int modlab_item(int channel, int index, int part, int chars)
{
    if (channel <= CH_NONE || channel >= CHANNELS || index < -1 || index >= 512 || part < 0 || part >= 12)
        return 0;
    AcquireSRWLockExclusive(&g_box_lock);
    auto &names = g_box[channel].names;
    if (index < 0)
        names.clear(), g_box[channel].marks.clear();
    else
    {
        if ((int)names.size() <= index)
            names.resize(index + 1);
        std::string &n = names[index];
        n.resize(part * 4, ' ');
        for (int i = 0; i < 4; ++i)
        {
            const char c = (char)((unsigned)chars >> (8 * i) & 255);
            if (!c)
                break;
            n += c >= 32 && c < 127 ? c : '?';
        }
    }
    ReleaseSRWLockExclusive(&g_box_lock);
    return 1;
}

// Merkteken bij een naam (zie Box::marks). Het eerste merkteken zet het hele kanaal op de nieuwe afspraak; index -1 bij modlab_item wist ze.
__declspec(dllexport) int modlab_mark(int channel, int index, int mark)
{
    if (channel <= CH_NONE || channel >= CHANNELS || index < 0 || index >= 512)
        return 0;
    AcquireSRWLockExclusive(&g_box_lock);
    auto &marks = g_box[channel].marks;
    if ((int)marks.size() <= index)
        marks.resize(index + 1, 0);
    marks[index] = mark;
    ReleaseSRWLockExclusive(&g_box_lock);
    return 1;
}

// Getallen die een script wil bewaren (scripts mogen zelf geen bestanden schrijven): modlab-gta-keep.ini naast de add-on, per regel kanaal, plek, getal.
// Werkt vanaf het laden van de add-on. Een kanaal dat dit menu niet kent (van een nieuwere versie) blijft in het bestand staan.
}   // extern "C"
namespace
{
SRWLOCK g_keep_lock = SRWLOCK_INIT;
std::map<std::pair<int, int>, int> g_keep;
int g_keep_state = 0;    // 0 nog niet gelezen, 1 gelezen of nieuw, -1 bestaat maar is niet te lezen (dan nooit overschrijven)
void read_keep()         // achter g_keep_lock
{
    if (g_keep_state > 0)
        return;
    errno = 0;
    FILE *f = _wfopen(side_path(L"modlab-gta-keep.ini").c_str(), L"rb");
    if (!f)
    {
        g_keep_state = errno == ENOENT ? 1 : -1;
        return;
    }
    char buf[128];
    int c, s, v;
    while (fgets(buf, sizeof(buf), f))
        if (sscanf(buf, "%d %d %d", &c, &s, &v) == 3 && c > 0 && s >= 0 && s < 64)
            g_keep[{c, s}] = v;
    g_keep_state = ferror(f) ? -1 : 1;
    fclose(f);
}
bool write_keep()
{
    const std::wstring p = side_path(L"modlab-gta-keep.ini"), tmp = p + L".part";
    FILE *f = _wfopen(tmp.c_str(), L"wb");
    if (!f)
        return false;
    bool ok = fprintf(f, "; ModLab: keuzes van scripts (kanaal, plek, getal)\n") > 0;
    for (auto &k : g_keep)
        ok = fprintf(f, "%d %d %d\n", k.first.first, k.first.second, k.second) > 0 && ok;
    ok = fclose(f) == 0 && ok;
    return ok && MoveFileExW(tmp.c_str(), p.c_str(), MOVEFILE_REPLACE_EXISTING);
}
}
extern "C"
{
// Het bewaarde getal, 0 = niets bewaard.
__declspec(dllexport) int modlab_load(int channel, int slot)
{
    if (channel <= CH_NONE || channel >= CHANNELS || slot < 0 || slot >= 64)
        return 0;
    AcquireSRWLockExclusive(&g_keep_lock);
    read_keep();
    const auto k = g_keep.find({channel, slot});
    const int v = k == g_keep.end() ? 0 : k->second;
    ReleaseSRWLockExclusive(&g_keep_lock);
    return v;
}

// 1 = staat op schijf, 0 = mislukt. Schrijft alleen als het getal verandert; 0 bewaren wist de plek.
__declspec(dllexport) int modlab_save(int channel, int slot, int value)
{
    if (channel <= CH_NONE || channel >= CHANNELS || slot < 0 || slot >= 64)
        return 0;
    AcquireSRWLockExclusive(&g_keep_lock);
    read_keep();
    const std::pair<int, int> at{channel, slot};
    const auto k = g_keep.find(at);
    const int was = k == g_keep.end() ? 0 : k->second;
    bool ok = g_keep_state > 0;
    if (ok && was != value)
    {
        const auto set = [&](int v) { if (v) g_keep[at] = v; else g_keep.erase(at); };
        set(value);
        ok = write_keep();
        if (!ok)
            set(was);        // zodat een volgende poging weer schrijft
    }
    ReleaseSRWLockExclusive(&g_keep_lock);
    return ok;
}

// Een kaartje bovenaan het scherm (modlab_ticket.h): soort, stad, bedrag en twee getallen.
__declspec(dllexport) int modlab_ticket(int kind, int city, int amount, int a, int b)
{
    if (kind < 1 || kind > TICKET_KINDS || city < 0 || city > 2)
        return 0;
    AcquireSRWLockExclusive(&g_ticket_lock);
    g_ticket = {kind, city, amount, a, b, GetTickCount()};
    ReleaseSRWLockExclusive(&g_ticket_lock);
    return 1;
}
// Staat er een menu open? Dan zijn de letters voor het menu en niet voor een script.
__declspec(dllexport) int modlab_menu_open() { return g_mod_open || g_open; }

// Voor de andere add-ons van ModLab: is deze toets van een menu? Dan doen zij er niets mee.
__declspec(dllexport) int modlab_menu_key(int key)
{
    return key == (int)g_modkey || key == (int)g_key || (key == VK_F3 && root_ours(1)) || (key == VK_F4 && root_ours(2));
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
