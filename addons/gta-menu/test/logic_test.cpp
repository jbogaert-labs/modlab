// Linux-test van het F2-modmenu: gegevensbestand inlezen, menuboom, pijltjes/Enter/Backspace/letters, wachtrij naar de
// CLEO Redux-brug (exports) en opgeslagen plekken. De Windows-API is nagebootst; ImGui/ReShade worden niet getekend.
#include <windows.h>
#include <winhttp.h>
#include <cstdio>
#include <cstring>
#include <string>
#include <map>
static std::map<int, bool> KEYS;
static DWORD NOW = 1000;
static std::string n(const wchar_t *w) { std::string s; for (; *w; ++w) s += *w == L'\\' ? '/' : (char)*w; return s; }  // \ -> /
DWORD GetTickCount() { return NOW; }
SHORT GetAsyncKeyState(int vk) { return KEYS[vk] ? (SHORT)0x8000 : 0; }
HWND GetForegroundWindow() { return (HWND)1; }
DWORD GetWindowThreadProcessId(HWND, DWORD *p) { *p = 42; return 1; }
DWORD GetCurrentProcessId() { return 42; }
DWORD GetModuleFileNameW(HMODULE, LPWSTR b, DWORD) { wcscpy(b, L"./modlab_gta_menu.addon64"); return 1; }
FILE *_wfopen(const wchar_t *p, const wchar_t *m) { return fopen(n(p).c_str(), n(m).c_str()); }
BOOL MoveFileExW(LPCWSTR a, LPCWSTR b, DWORD) { return rename(n(a).c_str(), n(b).c_str()) == 0; }
void AcquireSRWLockExclusive(PSRWLOCK) {}
void ReleaseSRWLockExclusive(PSRWLOCK) {}
LONG InterlockedExchange(volatile LONG *p, LONG v) { LONG o = *p; *p = v; return o; }
LONG InterlockedIncrement(volatile LONG *p) { return ++*p; }
UINT SendInput(UINT, INPUT *, int) { return 1; }
SHORT VkKeyScanA(char c) { return c; }
UINT MapVirtualKeyA(UINT a, UINT) { return a; }
BOOL CloseHandle(HANDLE) { return 1; }
static int THREADS = 0;
HANDLE CreateThread(void *, SIZE_T, LPTHREAD_START_ROUTINE f, LPVOID p, DWORD, LPDWORD) { THREADS++; f(p); return (HANDLE)1; }
void Sleep(DWORD) {}
HANDLE GetCurrentProcess() { return 0; }
extern "C" BOOL K32EnumProcessModules(HANDLE, HMODULE *, DWORD, LPDWORD n) { *n = 0; return 0; }
static int DASH[3] = {-1, 0, 100};     // de nagebootste snelheidsmeter; DASH[0] = -1: staat niet in de game
static int dash_stub(int key, int value) { if (value >= 0) DASH[key] = value; return DASH[key]; }
static std::map<std::string, std::map<int, int>> MODS;   // nagebootste beeldmods: stand per sleutel; niet genoemd = staat niet in de game
template <int N> static int mod_stub(int key, int value);
static const char *const MOD_NAMES[] = {"dlss", "camera", "light", "weather", "night", "wet"};
template <int N> static int mod_stub(int key, int value)
{
    auto &m = MODS[MOD_NAMES[N]];
    if (!m.count(key)) return -1;
    if (value >= 0 && !(N == 3 && key == 14)) m[key] = value;
    if (N == 3 && key == 14 && value >= 0) m[99] = value;
    return m[key];
}
static void *const STUBS[] = {(void *)mod_stub<0>, (void *)mod_stub<1>, (void *)mod_stub<2>, (void *)mod_stub<3>, (void *)mod_stub<4>, (void *)mod_stub<5>};
HMODULE GetModuleHandleW(LPCWSTR p)
{
    if (!p) return 0;
    if (DASH[0] >= 0 && n(p) == "modlab_gta_dash.addon64") return (HMODULE)1;
    for (auto *k : MOD_NAMES) if (MODS.count(k) && n(p) == std::string("modlab_gta_") + k + ".addon64") return (HMODULE)1;
    return 0;
}
BOOL GetModuleHandleExW(DWORD, LPCWSTR, HMODULE *h) { *h = 0; return 0; }
static void *mod_function(const char *f) { for (int i = 0; i < 6; ++i) if (std::string("modlab_") + MOD_NAMES[i] + "_option" == f) return STUBS[i]; return nullptr; }
void *GetProcAddress(HMODULE, LPCSTR f) { return !strcmp(f, "modlab_dash_option") ? (void *)dash_stub : mod_function(f); }
HMODULE LoadLibraryW(LPCWSTR) { return 0; }
#include <sys/stat.h>
#include <unistd.h>
BOOL CreateDirectoryW(LPCWSTR p, void *) { return mkdir(n(p).c_str(), 0755) == 0; }

#include "../modlab_gta_menu.cpp"

struct FakeRuntime : reshade::api::effect_runtime {};
static int fails = 0;
#define CHECK(c, name) do { bool ok_ = (c); printf("%s %s\n", ok_ ? "OK  " : "FOUT", name); if (!ok_) fails++; } while (0)

static void press(int vk)
{
    if (g_bridge) modlab_bridge_hello(1);  // brug blijft pollen
    KEYS[vk] = true; mod_keys(nullptr); NOW += 20;
    KEYS[vk] = false; mod_keys(nullptr); NOW += 20;
}
static int at(int menu, int in = M_MAIN) { auto &l = g_menus[in].items; for (size_t i = 0; i < l.size(); ++i) if (l[i].kind == K_SUB && l[i].target == menu) return (int)i; return -1; }
static bool pick(const std::string &label) { auto &t = g_stack.back(); auto &l = g_menus[t.first].items; for (size_t i = 0; i < l.size(); ++i) if (l[i].label.rfind(label, 0) == 0) { t.second = (int)i; press(VK_RETURN); return true; } return false; }
static void root(int i) { press_root(i); if (g_mod_open) mod_keys(nullptr); }
static bool shows(int menu, const std::string &label) { for (auto &i : g_menus[menu].items) if (i.label == label) return true; return false; }
static const Item &cur() { auto &t = g_stack.back(); return g_menus[t.first].items[t.second]; }

int main()
{
    FILE *f = fopen("modlab-gta-menu.txt", "wb");
    fputs("version\t1.1.0\ngame\tGTA San Andreas DE\nlang\tnl\nkey\t112\nmodkey\t113\n"
          "cheat\tHESOYAM\tGezondheid, pantser, geld\tHealth\n"
          "car\tinfernus\tInfernus\tsnel\t\t\t411\tcar\ncar\tadmiral\tAdmiral\t\t\t\t445\tcar\n"
          "car\tbanshee\tBanshee\t\t\t970-ModLab-Cars_P.pak\t429\tcar\ncar\thunter\tHunter\t\tOHDUDE\t\t425\theli\n"
          "car\tnoid\tZonder ID\t\t\t\t0\tcar\n"
          "weapon\t24\t348\tDesert Eagle\nweapon\t31\t356\tM4\nweather\t0\tExtra zonnig LA\nweather\t8\tRegen SF\n"
          "satmap\t-200\t-100\t200\t100\t100\t400\t500\t64\t0\n", f);
    fclose(f);
    remove("modlab-gta-menu-locs.txt");
    load_data();
    load_locations();
    CHECK(g_modkey == 0x71 && g_key == 0x70 && g_cars.size() == 5 && g_cars[0].id == 411 && g_cars[3].kind == "heli",
          "gegevens: F2/F1, auto's met model-ID en soort");
    CHECK(g_weapons.size() == 2 && g_weapons[0].model == 348 && g_weathers.size() == 2, "gegevens: wapens en weer");

    build_menus();
    CHECK(g_menus[M_MAIN].items.size() == 8 && g_menus[M_MAIN].items[0].kind == K_SUB && g_menus[M_MAIN].items[7].target == M_SATMAP,
          "hoofdmenu met 8 submenu's (laatste: satellietkaart), niets van scripts die er niet zijn");
    auto &cars = g_menus[M_CARS].items;
    CHECK(cars.size() == 6 && cars[0].kind == K_TOGGLE && cars[1].label == "Admiral" && cars[4].label == "Infernus" &&
          cars[5].cmd == C_CLEAR_SPAWNED, "auto's: instap-schakelaar + alfabetisch, zonder ID weggelaten, opruimen als laatste");
    CHECK(cars[2].hint.find("vervangen: 970-ModLab-Cars_P.pak") != std::string::npos && cars[3].hint.find("heli") != std::string::npos,
          "auto's: hint met model, soort en vervangen-pak");

    // navigatie: Enter in submenu, pijltjes met omloop, letter, terug
    press(VK_RETURN);
    CHECK(g_stack.size() == 2 && g_stack.back().first == M_CARS, "Enter opent 'Auto spawnen'");
    press(VK_UP);
    CHECK(cur().cmd == C_CLEAR_SPAWNED, "pijl omhoog op het eerste item springt naar het laatste");
    press('B');
    CHECK(cur().label == "Banshee", "letter B springt naar Banshee");

    // zonder brug: melding, niets in de wachtrij
    press(VK_RETURN);
    CHECK(!bridge_ok() && g_toast.find("CLEO Redux") != std::string::npos && g_queue.empty(),
          "zonder brug: melding dat CLEO Redux ontbreekt, geen opdracht in de wachtrij");
    CHECK(modlab_bridge_hello(1) == 1 && bridge_ok(), "brug meldt zich");
    press(VK_RETURN);
    CHECK(modlab_cmd_next() == C_SPAWN && modlab_cmd_arg(0) == 429 && modlab_cmd_arg(1) == 1, "spawn Banshee (429) met instappen");
    CHECK(modlab_cmd_next() == 0, "wachtrij daarna leeg");

    // instappen uitzetten en opnieuw spawnen
    press(VK_HOME);
    press(VK_RETURN);
    CHECK(!g_warp, "schakelaar 'meteen instappen' uit");
    press(VK_DOWN);
    press(VK_RETURN);
    CHECK(modlab_cmd_next() == C_SPAWN && modlab_cmd_arg(0) == 445 && modlab_cmd_arg(1) == 0, "spawn Admiral zonder instappen");

    // ingedrukt houden herhaalt
    press(VK_BACK);
    CHECK(g_stack.size() == 1, "Backspace gaat terug naar het hoofdmenu");
    KEYS[VK_DOWN] = true;
    mod_keys(nullptr);
    for (int i = 0; i < 10; ++i) { NOW += 60; mod_keys(nullptr); }
    KEYS[VK_DOWN] = false;
    mod_keys(nullptr);
    CHECK(g_stack.back().second > 2, "pijl ingedrukt houden schuift door (herhalen)");

    // speler-schakelaar stuurt aan/uit
    g_stack = {{M_MAIN, at(M_PLAYER)}};
    press(VK_RIGHT);
    int nw = 0;
    for (size_t i = 0; i < g_menus[M_PLAYER].items.size(); ++i)
        if (g_menus[M_PLAYER].items[i].cmd == C_NEVER_WANTED) nw = (int)i;
    g_stack.back().second = nw;
    press(VK_RETURN);
    CHECK(g_never && modlab_cmd_next() == C_NEVER_WANTED && modlab_cmd_arg(0) == 1, "'Nooit wanted' aan -> opdracht met 1");
    press(VK_RETURN);
    CHECK(!g_never && modlab_cmd_next() == C_NEVER_WANTED && modlab_cmd_arg(0) == 0, "'Nooit wanted' uit -> opdracht met 0");

    // wapen: type + model
    g_stack = {{M_MAIN, at(M_WEAPONS)}};
    press(VK_RETURN);
    press(VK_RETURN);
    CHECK(modlab_cmd_next() == C_WEAPON && modlab_cmd_arg(0) == 24 && modlab_cmd_arg(1) == 348 && modlab_cmd_arg(2) == 500,
          "wapen: Desert Eagle (type 24, model 348, 500 kogels)");

    // teleport: plek bewaren met positie van de brug, teleporteren, wissen
    modlab_status(S_X, 123456); modlab_status(S_Y, -7890); modlab_status(S_Z, 1500);
    g_stack = {{M_MAIN, at(M_TELEPORT)}};
    press(VK_RETURN);
    press(VK_DOWN);
    press(VK_RETURN);
    CHECK(g_locs.size() == 1 && g_locs[0].x > 1234.5f && g_locs[0].x < 1234.6f && g_menus[M_TELEPORT].items.size() == 3,
          "huidige plek bewaard (positie van de brug)");
    CHECK(g_rename == 0 && std::string(g_rename_buf) == "Plek 1", "na bewaren: naam typen (voorgevuld met Plek 1)");
    snprintf(g_rename_buf, sizeof(g_rename_buf), "Grove\tStreet  ");
    end_rename(true);
    CHECK(g_rename < 0 && g_locs[0].name == "GroveStreet" && g_menus[M_TELEPORT].items[2].label == "GroveStreet",
          "naam bewaard (zonder tab en spaties op het eind)");
    start_rename(0);
    snprintf(g_rename_buf, sizeof(g_rename_buf), "   ");
    end_rename(true);
    CHECK(g_locs[0].name == "GroveStreet", "lege naam: de oude naam blijft");
    g_locs[0].name = "Plek 1"; save_locations(); build_menus();
    FILE *lf = fopen("modlab-gta-menu-locs.txt", "rb");
    CHECK(lf != nullptr, "plekken opgeslagen in modlab-gta-menu-locs.txt");
    if (lf) fclose(lf);
    g_locs.clear(); load_locations(); build_menus();
    CHECK(g_locs.size() == 1 && g_locs[0].name == "Plek 1", "plekken na opnieuw laden terug");
    press(VK_DOWN);
    press(VK_RETURN);
    CHECK(modlab_cmd_next() == C_TELEPORT && modlab_cmd_arg(0) == 123456 && modlab_cmd_arg(1) == -7890 && modlab_cmd_arg(2) == 1600,
          "teleport naar de plek (x100, 1 m hoger)");
    press(VK_INSERT);
    CHECK(g_rename == 0, "Ins: naam van de gekozen plek wijzigen");
    end_rename(false);
    CHECK(g_rename < 0 && g_locs[0].name == "Plek 1", "Esc: naam blijft");
    press(VK_DELETE);
    CHECK(g_locs.empty() && g_menus[M_TELEPORT].items.size() == 2, "Del wist de plek");

    // resultaat van de brug
    modlab_status(S_ERROR, 3);
    CHECK(g_result_count == 1 && std::string(error_text(3)).find("voertuig") != std::string::npos, "foutcode van de brug wordt een melding");
    CHECK(modlab_status(99, 1) == 0, "onbekende statussleutel geweigerd");

    // cheat vanuit het modmenu typt de code
    g_stack = {{M_MAIN, at(M_CHEATS)}};
    g_mod_open = true;
    press(VK_RETURN);
    THREADS = 0;
    FakeRuntime *rt = nullptr;
    (void)rt;
    // de cheat-actie roept open_overlay op de runtime aan: niet in deze test; we controleren alleen het menu-item
    CHECK(cur().kind == K_CHEAT && cur().code == "HESOYAM", "cheatmenu bevat de codes");


    // ---------------- uitbreidingen (game: GTA San Andreas DE)
    {
        auto has = [](int m, int cmd) { for (auto &i : g_menus[m].items) if (i.cmd == cmd) return true; return false; };
        CHECK(has(M_MYCAR, C_CAR_NITRO) && has(M_MYCAR, C_CAR_FLIP) && has(M_MYCAR, C_CAR_DELETE) && has(M_PLAYER, C_STAMINA) &&
              has(M_WORLD, C_FREEZE_TIME) && has(M_WEAPONS, C_NO_WEAPONS) && g_menus[M_STATS].items.size() == 5,
              "SA: nitro, rechtzetten, verwijderen, nooit moe, tijd stil, wapens weg, statistieken");
        while (modlab_cmd_next()) {}
        modlab_bridge_hello(1);
        int all = -1;
        for (size_t i = 0; i < g_menus[M_WEAPONS].items.size(); ++i) if (g_menus[M_WEAPONS].items[i].cmd == -5) all = (int)i;
        g_stack = {{M_MAIN, at(M_WEAPONS)}, {M_WEAPONS, all}};
        press(VK_RETURN);
        CHECK(modlab_cmd_next() == C_WEAPON && modlab_cmd_arg(0) == 24 && modlab_cmd_next() == C_WEAPON && modlab_cmd_arg(0) == 31 &&
              modlab_cmd_next() == 0, "alle wapens: één opdracht per wapen");
        g_stack = {{M_MAIN, 0}};
    }
    // ---------------- satellietkaart
    CHECK(g_satcfg.xmin == -200 && g_satcfg.step == 100 && g_satcfg.out == 64 && g_satcfg.settle == 0, "satmap-regel ingelezen");
    {
        // uitsnede + verkleinen: 8x4 beeld, linkerhelft rood, rechterhelft blauw; midden 4x4 (crop 1000) -> 4x4 BMP
        std::vector<unsigned char> px(8 * 4 * 4, 0);
        for (int y = 0; y < 4; ++y) for (int x = 0; x < 8; ++x) { unsigned char *p = &px[(y * 8 + x) * 4]; p[x < 4 ? 0 : 2] = 200; p[3] = 255; }
        auto bmp = encode_tile(px.data(), 8, 4, 1000, 4);
        int pix0 = 54;   // onderste rij, eerste pixel (BGR): links = rood
        CHECK(bmp.size() == 54 + 4 * 12 && bmp[0] == 'B' && bmp[1] == 'M' && bmp[18] == 4 && bmp[22] == 4 && bmp[28] == 24,
              "tegel: 24-bits BMP met de juiste maat");
        CHECK(bmp[pix0 + 2] == 200 && bmp[pix0] == 0 && bmp[pix0 + 9] == 200 && bmp[pix0 + 11] == 0,
              "tegel: midden van het beeld uitgesneden (links rood, rechts blauw)");
    }
    {
        // 4K-stand op een kleiner scherm: nooit vergroten, de tegel wordt zo groot als het scherm (veelvoud van 4)
        std::vector<unsigned char> px(16 * 10 * 4, 128);
        auto big = encode_tile(px.data(), 16, 10, 1000, 64);
        CHECK(big.size() > 26 && big[18] == 8 && big[22] == 8, "tegel niet groter dan het scherm (10 px hoog -> 8 x 8)");
        auto same = encode_tile(px.data(), 16, 10, 1000, 8);
        CHECK(same[18] == 8 && same[22] == 8, "tegel van de volle korte kant blijft op ware grootte");
    }
    {
        // 10-bits backbuffer: ruwe R10G10B10A2 wordt herkend en omgezet (rood 1000, groen 400, blauw 100 van 1023)
        std::vector<unsigned char> px(64 * 4);
        for (int i = 0; i < 64; ++i)
        {
            uint32_t v = 1000u | (400u << 10) | (100u << 20) | (3u << 30);
            memcpy(&px[i * 4], &v, 4);
        }
        CHECK(looks_rgb10(px.data(), 64), "10-bits beeld herkend");
        rgb10_to_rgba8(px.data(), 64);
        CHECK(px[0] == 250 && px[1] == 100 && px[2] == 25 && px[3] == 255 && !looks_rgb10(px.data(), 64),
              "10-bits omgezet naar gewone kleuren");
    }
    g_stack = {{M_MAIN, at(M_SATMAP)}};
    press(VK_RETURN);
    CHECK(g_stack.back().first == M_SATMAP && g_menus[M_SATMAP].items.size() == 3 &&
          g_menus[M_SATMAP].items[0].hint.find("5 x 3") != std::string::npos, "satellietmenu: 5 x 3 vakken voor dit gebied");
    while (modlab_cmd_next()) {}
    modlab_bridge_hello(1);
    press(VK_RETURN);   // hele kaart opnemen
    CHECK(g_sat.state == SAT_MOVE && g_sat.rows == 3 && g_sat.cols == 5 && !g_mod_open && modlab_cmd_next() == C_SAT_BEGIN,
          "opname start: menu dicht, brug krijgt BEGIN");
    sat_tick(nullptr);
    CHECK(modlab_cmd_next() == C_SAT_CAM && modlab_cmd_arg(0) == -20000 && modlab_cmd_arg(1) == 10000 &&
          modlab_cmd_arg(2) == 40000 && modlab_cmd_arg(3) == 1, "eerste vak: noordwest (-200, 100), hoogte 400, volgnummer 1");
    sat_tick(nullptr);
    CHECK(g_sat.state == SAT_WAIT, "wacht op de brug");
    modlab_bridge_hello(1);
    modlab_status(S_SAT, 1);
    sat_tick(nullptr); sat_tick(nullptr); sat_tick(nullptr);   // klaar -> wachten (0 ms) -> screenshot (zonder runtime: mislukt)
    CHECK(g_sat.i == 1 && g_sat.failed == 1 && g_sat.state == SAT_MOVE, "na het vak: volgend vak");
    sat_tick(nullptr);
    CHECK(modlab_cmd_next() == C_SAT_CAM && modlab_cmd_arg(0) == -10000 && modlab_cmd_arg(1) == 10000 && modlab_cmd_arg(3) == 2,
          "tweede vak: 100 m oostelijker");
    sat_stop(nullptr, "Opname gestopt", "Recording stopped");
    CHECK(g_sat.state == SAT_IDLE && modlab_cmd_next() == C_SAT_END && g_sat_msg.find("Opname gestopt") == 0, "stoppen: brug krijgt END");
    FILE *ix = fopen("modlab-satmap/satmap.txt", "rb");
    char ib[512] = {};
    if (ix) { fread(ib, 1, sizeof(ib) - 1, ix); fclose(ix); }
    CHECK(strstr(ib, "rows\t3") && strstr(ib, "cols\t5") && strstr(ib, "x0\t-200.0") && strstr(ib, "finished\t0"),
          "satmap.txt met raster en status");
    // doorgaan slaat bestaande tegels over
    FILE *tf = fopen("modlab-satmap/tile_000_000.bmp", "wb"); if (tf) { fputs("x", tf); fclose(tf); }
    sat_start(nullptr, true, false);
    while (modlab_cmd_next() == C_SAT_BEGIN) {}
    sat_tick(nullptr);
    CHECK(g_sat.skipped == 1 && modlab_cmd_next() == C_SAT_CAM && modlab_cmd_arg(3) == 2, "doorgaan: bestaande tegel overgeslagen");
    sat_tick(nullptr);
    CHECK(g_sat.state == SAT_WAIT, "doorgaan: wacht op de brug");
    modlab_bridge_hello(1);
    modlab_status(S_RESULT, C_SAT_CAM);
    modlab_status(S_ERROR, 5);
    sat_tick(nullptr);
    CHECK(g_sat.state == SAT_IDLE && g_sat_msg.find("de speler is dood") != std::string::npos,
          "speler dood (wasted): opname stopt in plaats van steeds opnieuw te beginnen");
    while (modlab_cmd_next()) {}
    sat_stop(nullptr, "x", "x");
    { g_sat.cols = 5; int r, c; sat_rc(5, r, c); int r2, c2; sat_rc(9, r2, c2);
      CHECK(r == 1 && c == 4 && r2 == 1 && c2 == 0, "slangvolgorde: rij 1 loopt van oost naar west"); }
    remove("modlab-satmap/tile_000_000.bmp"); remove("modlab-satmap/satmap.txt"); rmdir("modlab-satmap");

    // opname: gas en rem met het toetsenbord (de brug kent alleen controllerknoppen)
    {
        KEYS.clear();
        g_open = g_mod_open = false;
        g_stat[S_IN_CAR] = 1;
        CHECK(pedal(0, 0x11, VK_UP) == 0 && pedal(180, 0x11, VK_UP) == 180, "gas: los = 0, controller gaat voor");
        KEYS[0x11] = true;
        CHECK(pedal(0, 0x11, VK_UP) == 255 && pedal(0, 0x1F, VK_DOWN) == 0, "gas met de W-plaats op het toetsenbord");
        KEYS[0x11] = false; KEYS[VK_DOWN] = true;
        CHECK(pedal(0, 0x1F, VK_DOWN) == 255, "remmen met pijl omlaag");
        g_mod_open = true;
        CHECK(pedal(0, 0x1F, VK_DOWN) == 0, "menu open: pijltjes tellen niet als rem");
        g_mod_open = false;
        g_stat[S_IN_CAR] = 0;
        CHECK(pedal(0, 0x1F, VK_DOWN) == 0, "te voet: geen gas of rem");
        KEYS[VK_DOWN] = false;
    }

    // snelheidsmeter: submenu alleen als de add-on in de game zit
    {
        DASH[0] = 1;
        build_menus();
        CHECK(g_menus[M_MAIN].items.size() == 9 && at(M_DASH) == 2, "snelheidsmeter: submenu als de add-on er is");
        g_stack = {{M_MAIN, at(M_DASH)}, {M_DASH, 0}};
        activate(nullptr);
        CHECK(DASH[0] == 0 && cur().label.find("[uit]") != std::string::npos, "snelheidsmeter: uitzetten");
        activate(nullptr);
        g_stack.back().second = 1; activate(nullptr);
        CHECK(DASH[0] == 1 && DASH[1] == 1 && cur().label.find("mph") != std::string::npos, "snelheidsmeter: aan, en in mph");
        g_stack.back().second = 2; activate(nullptr); activate(nullptr);
        CHECK(DASH[2] == 120 && cur().hint == "nu 120%", "snelheidsmeter: groter");
        CHECK(modlab_cmd_next() == 0, "snelheidsmeter: geen opdracht voor de game");
        DASH[0] = -1;
        build_menus();
    }

    // ---------------- F3 en F4
    {
        g_locs.clear(); g_stack.clear(); g_root = 0; g_mod_open = false;
        build_menus();
        CHECK(shows(M_DRIVE, "(deze mod is niet actief)") && g_menus[M_PICTURE].items.size() == 1 && shows(M_PICTURE, "Weer: niet actief"),
              "zonder beeldmods en scripts: alleen het weer van de game in F3");
        CHECK(root_free(nullptr, 1) && !root_free(nullptr, 2) && modlab_menu_key(VK_F3) && !modlab_menu_key(VK_F4) && modlab_menu_key(VK_F2) && !modlab_menu_key(0x74),
              "zonder scripts van F4 is die toets niet van het menu");
        bool dubbel = false;
        for (auto &i : g_menus[M_WORLD].items) dubbel |= i.cmd == C_WEATHER || i.cmd == C_WEATHER_RELEASE;
        CHECK(!dubbel && shows(M_WGAME, "Extra zonnig LA") && shows(M_WGAME, "Normaal"), "SA: het weer van de game staat in F3 en niet meer in F2");

        MODS["dlss"] = {{0, 2}, {1, 1}}; MODS["camera"] = {{0, 0}, {1, 0}, {2, 0}, {3, 100}, {4, 100}, {5, 0}}; MODS["light"] = {{0, 0}, {1, 100}, {2, 0}};
        MODS["weather"] = {{0, 1}, {1, 1}, {2, 1}, {3, 1}, {4, 100}, {5, 100}, {6, 100}, {7, 100}, {8, 100}, {9, 100}, {10, 65}, {11, 150}, {12, 130}, {13, 1}, {14, 0x3b}, {15, 0}};
        MODS["night"] = {{0, 0}, {1, 100}, {2, 0}}; MODS["wet"] = {{0, 1}, {1, 100}, {2, 0}};
        root(1);
        CHECK(g_mod_open && g_root == 1 && g_stack.size() == 1 && g_stack[0].first == M_PICTURE, "F3 opent Beeld");
        CHECK(shows(M_PICTURE, "DLSS: DLAA 100%") && shows(M_PICTURE, "Filmkleur: uit") && shows(M_PICTURE, "Licht: Van de game") && shows(M_PICTURE, "Weer: ModLab") &&
              shows(M_PICTURE, "Natte straten: Nat") && g_menus[M_PICTURE].items.size() == 7, "F3: elke stand staat erbij");
        CHECK(shows(M_DLSS, "Let op: zet DLSS in het gamemenu op Quality"), "DLSS: melding als het gamemenu niet goed staat");
        CHECK(pick("DLSS") && pick("Quality") && MODS["dlss"][0] == 0 && cur().label == "Quality  [gekozen]", "DLSS op Quality gezet");
        press(VK_BACK);
        CHECK(pick("Licht") && pick("ModLab vol") && MODS["light"][0] == 2 && pick("Schaduwen en zon") && g_stack.back().first == M_AMOUNT && g_menus[M_AMOUNT].title == "Schaduwen en zon",
              "licht: vol, en het getal openen");
        CHECK(pick("Minder") && pick("Minder") && MODS["light"][1] == 80 && cur().hint == "nu 0.80" && pick("Meer") && MODS["light"][1] == 90 && pick("Standaard") && MODS["light"][1] == 100, "getal: minder, meer, standaard");
        press(VK_BACK); press(VK_BACK);
        CHECK(pick("Filmkleur") && pick("Filmkleur") && MODS["camera"][0] == 1 && cur().label == "Filmkleur  [aan]" && pick("Ook 's nachts") && MODS["camera"][2] == 1 && pick("Zachte verte") && MODS["camera"][1] == 1 &&
              pick("Filmkleur") && MODS["camera"][0] == 0, "filmkleur: schakelaars");
        press(VK_BACK);
        CHECK(pick("Weer") && pick("Nu naar") && pick("Regen") && MODS["weather"][99] == 4 && !shows(M_WNOW, "Zandstorm") && !shows(M_WNOW, "Smog"), "weer: nu naar regen; zand en smog alleen waar ze bestaan");
        press(VK_BACK);
        CHECK(!shows(M_WEATHER, "Heldere nachten  [aan]") && g_menus[M_WEATHER].items.size() == 7, "weer: zonder nieuwe weermod geen regels voor de sterren");
        MODS["weather"][16] = 1; MODS["weather"][17] = 100; MODS["weather"][18] = 100; build_menus();
        CHECK(g_menus[M_WEATHER].items.size() == 10 && pick("Heldere nachten") && MODS["weather"][16] == 0 && cur().label == "Heldere nachten  [uit]" && pick("Heldere nachten") && MODS["weather"][16] == 1, "weer: heldere nachten aan en uit");
        CHECK(pick("Sterren") && pick("Meer") && MODS["weather"][17] == 110 && pick("Standaard") && MODS["weather"][17] == 100, "weer: sterren"); press(VK_BACK);
        CHECK(pick("Melkweg") && pick("Minder") && MODS["weather"][18] == 90 && MODS["weather"][17] == 100 && pick("Standaard") && MODS["weather"][18] == 100, "weer: melkweg"); press(VK_BACK);
        CHECK(!shows(M_WNOW, "Sneeuw") && !shows(M_WGAME, "Sneeuw") && shows(M_WEATHER, "Weer van de game (2 soorten)") && !shows(M_WEATHER, "Noorderlicht: Soms"), "weer: zonder bit 7 geen sneeuw, zonder nummer 19 geen noorderlicht");
        MODS["weather"][19] = 1; MODS["weather"][20] = 100; MODS["weather"][21] = 1; MODS["weather"][22] = 0; MODS["weather"][23] = 0; MODS["weather"][14] = 0xbb; build_menus();
        CHECK(g_menus[M_WEATHER].items.size() == 14 && shows(M_WEATHER, "Weer van de game (3 soorten)") && g_menus[M_WGAME].items.back().label == "Sneeuw" && g_menus[M_WNOW].items.back().label == "Sneeuw", "weer: sneeuw op twee plekken en meegeteld");
        MODS["weather"][99] = 0; CHECK(pick("Nu naar") && pick("Sneeuw") && MODS["weather"][99] == 7, "weer: nu naar sneeuw"); press(VK_BACK);
        while (modlab_cmd_next()) {}
        MODS["weather"][99] = 0; MODS["weather"][23] = 1; CHECK(pick("Weer van de game") && pick("Sneeuw") && MODS["weather"][99] == 7 && cur().hint == "het sneeuwt nu" && !modlab_cmd_next(), "weer: sneeuw bij het weer van de game, niet via de brug"); press(VK_BACK);
        CHECK(pick("Noorderlicht: Soms") && pick("Elke") && MODS["weather"][19] == 2 && cur().label == "Elke heldere nacht  [gekozen]", "weer: noorderlicht kiezen"); press(VK_BACK);
        CHECK(shows(M_WEATHER, "Noorderlicht: Elke heldere nacht") && pick("Ochtendmist") && pick("Meer") && MODS["weather"][20] == 110 && pick("Standaard") && MODS["weather"][20] == 100, "weer: ochtendmist"); press(VK_BACK);
        CHECK(pick("Eigen sfeer") && MODS["weather"][21] == 0 && pick("Bliksem") && MODS["weather"][22] == 1 && cur().label == "Bliksem verlicht de straat  [aan]", "weer: sfeer per stad en bliksem");
        MODS["weather"][14] = 0x3b; build_menus();
        CHECK(pick("Fijnregelen") && pick("Grootte") && pick("Meer") && MODS["weather"][10] == 75 && pick("Standaard") && MODS["weather"][10] == 65, "weer: grootte van de wolken, standaard 0.65");
        press(VK_BACK);
        CHECK(pick("Scherpte") && pick("Zoals") && MODS["weather"][13] == 0, "weer: scherpte van de wolken");
        press(VK_BACK); press(VK_BACK);
        while (modlab_cmd_next()) {}
        CHECK(pick("Weer van de game (2 soorten)") && pick("Regen SF") && modlab_cmd_next() == C_WEATHER && modlab_cmd_arg(0) == 8 && pick("Normaal") && modlab_cmd_next() == C_WEATHER_RELEASE, "weer van de game via de brug");
        press(VK_BACK); press(VK_BACK);
        CHECK(pick("Nachtgloed") && pick("Gloed") && MODS["night"][0] == 1, "nachtgloed"); press(VK_BACK);
        CHECK(pick("Natte") && pick("Spiegel") && MODS["wet"][0] == 2, "natte straten"); press(VK_BACK);
        CHECK(pick("Vergelijk") && pick("Nachtgloed") && MODS["night"][2] == 1 && !g_mod_open, "vergelijken: start de foto's en sluit het menu");
        root(1);
        CHECK(g_mod_open && g_stack.back().first == M_COMPARE, "F3 opnieuw: terug waar je was");
        root(1);
        CHECK(!g_mod_open, "F3 nog een keer: dicht");

        // scripts: brievenbus
        auto name = [](int ch, int i, const std::string &s) { for (int p = 0; p * 4 < (int)s.size(); ++p) { unsigned v = 0; for (int k = 0; k < 4 && p * 4 + k < (int)s.size(); ++k) v |= (unsigned)(unsigned char)s[p * 4 + k] << (8 * k); modlab_item(ch, i, p, (int)v); } };
        const char *styles[] = {"Own style", "Boxing", "Kickboxing", "Karate", "Taekwondo", "MMA", "Judo", "BJJ"}, *crew[] = {"CJ", "Tommy", "Claude"}, *story[] = {"First mission", "Second mission"};
        for (int i = 0; i < 8; ++i) name(CH_FIGHT, i, styles[i]);
        for (int i = 0; i < 3; ++i) name(CH_WHO, i, crew[i]);
        for (int i = 0; i < 2; ++i) name(CH_STORY, i, story[i]);
        auto tell = [] { modlab_tell(CH_DRIVE, 21); modlab_tell(CH_FIGHT, 103); modlab_tell(CH_POLICE, 1); modlab_tell(CH_ALIENS, 0); modlab_tell(CH_TRAVEL, 0); modlab_tell(CH_WHO, 1);
            modlab_tell(CH_TRAFFIC, 1); modlab_tell(CH_STORY, 2 | 1 << 8); modlab_tell(CH_SAVETEST, 0); };
        tell(); root(2);
        CHECK(modlab_menu_key(VK_F4) && at(M_FIGHT) >= 0 && at(M_DRIVE) >= 0 && shows(M_MAIN, "Politie en aliens"), "scripts gemeld: hun regels in F2, en F4 is van het menu");
        CHECK(!shows(M_MAIN, "Barsten in muren  [aan]"), "barsten: geen regel zonder script");
        modlab_tell(CH_IMPACT, 1); build_menus();
        CHECK(shows(M_MAIN, "Barsten in muren  [aan]"), "barsten: regel met de stand");
        CHECK(g_root == 2 && shows(M_GAMES, "Personage: Tommy") && shows(M_GAMES, "Verkeer in de steden: aan") && g_menus[M_GAMES].items.size() == 5, "F4: stand van personage en verkeer");
        CHECK(shows(M_TRAVEL, "Terug naar San Andreas  [hier]") && shows(M_WHO, "Tommy  [gekozen]") && shows(M_STORY, "First mission  [gehaald]") && shows(M_STORY, "Second mission  [bezig]"), "F4: waar, wie, gehaald en bezig");
        CHECK(shows(M_DRIVE, "Eigen rijmodel  [aan]") && shows(M_DRIVE, "Zwaar  [gekozen]") && shows(M_FIGHT, "Karate  [gekozen]") && shows(M_FIGHT, "Camera bij worpen  [aan]") && shows(M_FIGHT, "Eigen stijl") &&
              shows(M_POLICE, "Strengere politie en gevechten  [aan]") && shows(M_POLICE, "Aliens laten komen"), "F2: standen van rijmodel, vechtstijl, politie en aliens");
        CHECK(pick("Reizen") && pick("Liberty City") && !g_mod_open && modlab_order(CH_TRAVEL) == 2 && modlab_order(CH_TRAVEL) == 0, "reizen: opdracht 2, een keer op te halen, menu dicht");
        root(2); press(VK_BACK);
        CHECK(pick("Personage") && pick("Claude") && modlab_order(CH_WHO) == 3 && !g_mod_open, "personage: rechtstreeks Claude");
        root(2); press(VK_BACK);
        CHECK(pick("Missies") && pick("First mission") && modlab_order(CH_STORY) == 1, "missie: First mission");
        root(2);
        CHECK(pick("Missie stoppen") && modlab_order(CH_STORY) == 100, "missie stoppen");
        root(2); press(VK_BACK);
        CHECK(pick("Verkeer") && pick("Verkeer") && modlab_order(CH_TRAFFIC) == 1 && g_mod_open, "verkeer: schakelen, menu blijft open"); press(VK_BACK);
        CHECK(pick("Savetest") && pick("Merkteken") && modlab_order(CH_SAVETEST) == 1, "savetest");
        root(0);
        CHECK(g_root == 0 && g_stack[0].first == M_MAIN, "F2 terwijl F4 aan de beurt was: het modmenu");
        CHECK(pick("Vechtstijl") && pick("MMA") && modlab_order(CH_FIGHT) == 6 && g_mod_open && pick("Camera") && modlab_order(CH_FIGHT) == 100, "vechtstijl: rechtstreeks MMA, en de camera"); press(VK_BACK);
        CHECK(pick("Rijmodel") && pick("Simulatie") && modlab_order(CH_DRIVE) == 13 && pick("Eigen") && modlab_order(CH_DRIVE) == 1, "rijmodel"); press(VK_BACK);
        CHECK(pick("Politie") && pick("Streng") && modlab_order(CH_POLICE) == 1 && pick("Aliens") && modlab_order(CH_ALIENS) == 1 && !g_mod_open, "politie en aliens");
        // wapens in de steden: een regel in het hoofdmenu van F2, alleen als het script er is
        root(0); if (!g_mod_open) root(0);
        press(VK_BACK); build_menus();
        CHECK(CH_BUILD == 13 && CH_WEAPONS == 14 && !shows(M_MAIN, "Wapens in de steden"), "wapens in de steden: zonder script geen regel");
        // politie: moeilijkheid, flitsers, corrupte agent en premiejagers
        g_mod_open = false; g_stack.clear();
        CHECK(CH_WANTED == 20 && CH_CAMERA == 23 && CH_PRISON == 25 && CH_DEAL == 26 && CH_HUNTERS == 27, "politie: kanalen zoals in de scripts");
        CHECK(!shows(M_POLICE, "Flitsers voor snelheid en rood licht  [aan]") && !shows(M_POLICE, "Corrupte agent  [aan]"), "politie: zonder script geen regel");
        modlab_tell(CH_WANTED, 33); modlab_tell(CH_CAMERA, 3); modlab_mark(CH_CAMERA, 0, -900); modlab_mark(CH_CAMERA, 1, 1250); modlab_mark(CH_CAMERA, 2, 0); build_menus();
        CHECK(shows(M_POLICE, "Moeilijkheid van de politie: realistisch") && shows(M_POLICE, "Politiebalk onder de sterren  [aan]") && shows(M_POLICE, "Politie op de kaart  [aan]"), "politie: moeilijkheid, balk en kaart");
        CHECK(shows(M_POLICE, "Flitsers voor snelheid en rood licht  [aan]") && shows(M_POLICE, "Boete betalen in San Fierro: $ 1.250") && shows(M_POLICE, "Je auto staat bij de politie van Los Santos: $ 900") &&
              !shows(M_POLICE, "Boete betalen in Las Venturas: $ 0") && !shows(M_POLICE, "Foto bij de boete  [uit]"), "politie: alleen open boetes, en geen foto zonder die add-on");
        root(0);
        CHECK(pick("Politie") && pick("Boete betalen in San Fierro") && modlab_order(CH_CAMERA) == 3 && pick("Moeilijkheid") && modlab_order(CH_WANTED) == 3 && g_mod_open, "politie: opdrachten, menu blijft open");
        g_mod_open = false; g_stack.clear();
        modlab_tell(CH_PRISON, 0); build_menus(); CHECK(shows(M_POLICE, "Gevangenis vanaf 4 sterren  [uit]"), "politie: gevangenis");
        modlab_tell(CH_DEAL, 1); modlab_mark(CH_DEAL, 0, 3); modlab_mark(CH_DEAL, 1, 1500); modlab_mark(CH_DEAL, 2, 12); modlab_mark(CH_DEAL, 3, 1);
        modlab_tell(CH_HUNTERS, 1); modlab_mark(CH_HUNTERS, 0, 20000); modlab_mark(CH_HUNTERS, 1, 40); build_menus();
        CHECK(shows(M_POLICE, "Betaal de agent: $ 1.500") && shows(M_POLICE, "Hij wacht nog 12 min") && shows(M_POLICE, "Stop met de agent") && shows(M_POLICE, "Premie op je hoofd: $ 20.000, gevaar 40%"), "politie: agent en jagers");
        modlab_mark(CH_DEAL, 0, 0); modlab_mark(CH_HUNTERS, 0, 0); build_menus();
        CHECK(shows(M_POLICE, "Corrupte agent  [aan]") && !shows(M_POLICE, "Stop met de agent"), "politie: agent zonder deal");
        {
            const Box was[] = {g_box[CH_POLICE], g_box[CH_ALIENS]};
            g_box[CH_POLICE] = g_box[CH_ALIENS] = Box(); build_menus();
            CHECK(shows(M_MAIN, "Politie") && shows(M_POLICE, "Politie op de kaart  [aan]") && !shows(M_POLICE, "(deze mod is niet actief)"), "politie: menu ook zonder de strengere politie");
            g_box[CH_POLICE] = was[0]; g_box[CH_ALIENS] = was[1];
        }
        CHECK(modlab_ticket(2, 1, 350, 95, 70) == 1 && g_ticket.a == 95 && !modlab_ticket(TICKET_KINDS + 1, 0, 0, 0, 0) && !modlab_ticket(1, 3, 0, 0, 0) && !modlab_ticket(0, 0, 0, 0, 0), "kaartje: grenzen");
        CHECK(ticket_lines(g_ticket)[0] == "GEFLITST: 95 km/u waar 70 mag" && ticket_lines(g_ticket)[1] == "Boete: $ 350, betalen in F2" && ticket_head(g_ticket) == "San Fierro, politie" && money(-1234567) == "$ 1.234.567", "kaartje: tekst");
        for (int k = 1; k <= TICKET_KINDS; ++k)
            if (k < 15 || k > 16)
                CHECK(ticket_lines({k, 1, 900, 3, 70}).size() == 3 && ticket_lines({k, 1, 900, 3, 70})[0].size() > 5 && ticket_lines({k, 2, 0, 0, 0}).size() == 3, "kaartje: elke soort heeft drie regels");
        for (int k = CH_WANTED; k <= CH_HUNTERS; ++k) g_box[k] = Box();
        root(0);
        // geld: labs, overvallen, smokkel en race
        g_mod_open = false; g_stack.clear(); build_menus();
        CHECK(CH_MONEY == 29 && !shows(M_MAIN, "Geld"), "geld: zonder script geen regel");
        modlab_tell(CH_MONEY, 1 | 2 | 8);
        { const int marks[] = {1407, -15000, -40000, -150000, 0, 1012, 1000, 6, 2}; for (int i = 0; i < 9; ++i) modlab_mark(CH_MONEY, i, marks[i]); }
        build_menus();
        CHECK(shows(M_MONEY, "Drugslabs  [aan]") && shows(M_MONEY, "Smokkel  [uit]") && shows(M_MONEY, "   Lab in Los Santos: 7 van 20 dozen, voorraad 14") && shows(M_MONEY, "   Wietkwekerij in Leafy Hollow: te koop, $ 150.000"), "geld: labs");
        CHECK(shows(M_MONEY, "   Planner in Los Santos: kleine overval") && shows(M_MONEY, "   Planner in San Fierro: nog 12 min wachten  [op de kaart]") && shows(M_MONEY, "   Planner in Las Venturas: kleine of grote overval") && !shows(M_MONEY, "   Dealer in Los Santos"), "geld: planners, en geen plekken van wat uit staat");
        root(0);
        CHECK(pick("Geld") && pick("   Planner in Las Venturas") && modlab_order(CH_MONEY) == 16 && pick("Stop de overval") && modlab_order(CH_MONEY) == 5 && pick("Race") && modlab_order(CH_MONEY) == 4 && pick("   Start aan") && modlab_order(CH_MONEY) == 20 && g_mod_open, "geld: opdrachten");
        g_mod_open = false; g_stack.clear(); g_box[CH_MONEY] = Box(); root(0);
        modlab_tell(CH_WEAPONS, 1); build_menus();
        CHECK(shows(M_MAIN, "Wapens in de steden  [aan]") && pick("Wapens in de steden") && modlab_order(CH_WEAPONS) == 1 && g_mod_open, "wapens in de steden: schakelen, menu blijft open");
        modlab_tell(CH_WEAPONS, 0); build_menus();
        CHECK(shows(M_MAIN, "Wapens in de steden  [uit]") && pick("Wapens") && g_stack.back().first == M_WEAPONS, "wapens in de steden: uit, en het gewone wapenmenu blijft bereikbaar"); press(VK_BACK); 
        CHECK(!shows(M_MAIN, "Bouwmodus"), "bouwmodus: zonder script geen regel");
        modlab_tell(CH_BUILD, 0); build_menus();
        CHECK(shows(M_MAIN, "Bouwmodus") && shows(M_BUILD, "Bouwmodus  [uit]") && g_menus[M_BUILD].items[1].hint == "er staan 0 stukken", "bouwmodus: uit");
        CHECK(pick("Bouwmodus") && pick("Bouwmodus") && modlab_order(CH_BUILD) == 1 && !g_mod_open, "bouwmodus: aanzetten, menu dicht");
        modlab_tell(CH_BUILD, 601); root(0);
        CHECK(shows(M_BUILD, "Bouwmodus  [aan]") && g_menus[M_BUILD].items[1].hint == "er staan 60 stukken" && pick("Alles opruimen") && modlab_order(CH_BUILD) == 2 && g_mod_open, "bouwmodus: aan met 60 stukken, opruimen, menu blijft open");
        CHECK(g_menus[M_BUILD].items.size() == 2, "bouwmodus: script zonder toetsen, geen ondermenu");
        const char *keys[] = {"1", "2", "3", "4", "B", "R", "X", "Mouse 4"};
        for (int i = 0; i < 8; ++i) name(CH_BUILD, i, keys[i]);
        build_menus();
        CHECK(pick("Toetsen") && g_menus[M_BUILD_KEYS].items.size() == 10 && shows(M_BUILD_KEYS, "Muur: 1") && shows(M_BUILD_KEYS, "Weghalen: Mouse 4"), "bouwmodus: acht toetsen met hun naam");
        CHECK(pick("Standaard") && modlab_order(CH_BUILD) == 3 && g_mod_open, "bouwmodus: standaardtoetsen, menu blijft open");
        const char *acts[] = {"Muur", "Vloer", "Trap", "Dak", "Plaatsen", "Draaien", "Editen", "Weghalen"}; bool all = true;
        for (int i = 0; i < 8; ++i) { if (!g_mod_open) root(0); modlab_tell(CH_BUILD, 0); all = pick(acts[i]) && modlab_order(CH_BUILD) == 1001 + i && !g_mod_open && all; }
        CHECK(all, "bouwmodus: 1001 tot 1008, menu dicht na elke keuze");
        root(0); press(VK_BACK); press(VK_BACK); pick("Politie"); root(0);   // terug waar de volgende proef begint
        // bewaren voor scripts
        {
            const std::wstring kp = side_path(L"modlab-gta-keep.ini"); const std::string file(kp.begin(), kp.end());
            auto fresh = [] { g_keep.clear(); g_keep_state = 0; };
            auto inode = [&] { struct stat s; return stat(file.c_str(), &s) ? (ino_t)0 : s.st_ino; };
            remove(file.c_str()); fresh();
            CHECK(modlab_load(CH_BUILD, 0) == 0 && inode() == 0, "bewaren: niets bewaard is 0, lezen maakt geen bestand");
            CHECK(modlab_save(CH_BUILD, 0, 0x7c) == 1 && modlab_save(CH_BUILD, 7, 226) == 1 && modlab_save(CH_WEAPONS, 63, -5) == 1, "bewaren: drie getallen");
            const auto was = inode();
            CHECK(modlab_save(CH_BUILD, 0, 0x7c) == 1 && inode() == was, "bewaren: zelfde getal schrijft niet opnieuw");
            fresh(); CHECK(modlab_load(CH_BUILD, 0) == 0x7c && modlab_load(CH_BUILD, 7) == 226 && modlab_load(CH_WEAPONS, 63) == -5 && modlab_load(CH_BUILD, 1) == 0, "bewaren: na een nieuwe start terug");
            CHECK(!modlab_save(CH_BUILD, 64, 1) && !modlab_save(CH_BUILD, -1, 1) && !modlab_save(99, 0, 1) && !modlab_load(99, 0) && !modlab_load(CH_BUILD, 64), "bewaren: buiten bereik geweigerd");
            FILE *f = fopen(file.c_str(), "ab"); fputs("99 3 77\nrommel\n13 2 88\r\n13 200 5\n13 5", f); fclose(f); fresh();
            CHECK(modlab_load(CH_BUILD, 2) == 88 && modlab_load(CH_BUILD, 5) == 0 && modlab_save(CH_BUILD, 2, 0) == 1, "bewaren: rommel overgeslagen, 0 wist");
            fresh(); modlab_load(CH_BUILD, 0); CHECK(g_keep.count({99, 3}) && !g_keep.count({13, 2}) && modlab_load(CH_BUILD, 0) == 0x7c, "bewaren: onbekend kanaal blijft staan");
            const std::string part = file + ".part"; mkdir(part.c_str(), 0755);      // schrijven kan niet
            CHECK(modlab_save(CH_BUILD, 0, 65) == 0 && modlab_load(CH_BUILD, 0) == 0x7c, "bewaren: mislukt is 0, oude getal blijft"); rmdir(part.c_str());
            CHECK(modlab_save(CH_BUILD, 0, 65) == 1, "bewaren: daarna lukt het weer"); remove(file.c_str());
            mkdir(file.c_str(), 0755); fresh(); modlab_load(CH_BUILD, 0);
            CHECK(modlab_save(CH_BUILD, 0, 66) == 0, "bewaren: een bestand dat niet te lezen is wordt niet overschreven"); rmdir(file.c_str()); fresh();
        }
        // te laat of dood
        root(0); tell(); pick("Aliens"); NOW += 3500;
        CHECK(modlab_order(CH_ALIENS) == 0, "opdracht van meer dan 3 tellen oud vervalt");
        root(0); pick("Aliens");
        CHECK(g_mod_open && modlab_order(CH_ALIENS) == 0 && g_toast.find("antwoordt nu niet") != std::string::npos, "script dat zwijgt: melding, geen opdracht");
        CHECK(modlab_order(0) == 0 && modlab_order(99) == 0 && !modlab_tell(-1, 0) && !modlab_item(CH_WHO, 512, 0, 65) && !modlab_item(CH_WHO, 0, 12, 65), "verkeerde kanalen en nummers geweigerd");
        // missies met merktekens: 96 van Vice City in twee lijsten, en GTA III uit een tweede script
        modlab_item(CH_STORY, -1, 0, 0);
        for (int i = 0; i < 96; ++i) name(CH_STORY, i, "VC" + std::to_string(i + 1));
        modlab_tell(CH_STORY, 5); modlab_tell(CH_WHO, 1); g_stack = {{M_GAMES, 0}}; g_root = 2; g_mod_open = true; build_menus();
        CHECK(shows(M_STORY, "VC5  [bezig]") && g_menus[M_STORY].items.size() == 97, "missies, oude afspraak: 96 in een lijst");
        modlab_tell(CH_STORY, 0);
        for (int i = 0; i < 96; ++i) modlab_mark(CH_STORY, i, (i % 2) | (i < 64 ? 0 : 1) << 8 | 2 << 16);
        name(CH_STORY_LISTS, 0, "Vice City 1"); name(CH_STORY_LISTS, 1, "Vice City 2"); build_menus();
        CHECK(shows(M_STORY, "Vice City 1") && shows(M_STORY, "Vice City 2") && g_menus[M_STORY].items.size() == 3 && g_menus[M_LIST].items.size() == 64 && g_menus[M_LIST + 1].items.size() == 32 &&
              g_menus[M_STORY].items[1].hint == "16 van 32 gehaald", "missies: twee lijsten van 64 en 32");
        CHECK(shows(M_LIST + 1, "VC96  [gehaald]") && shows(M_LIST + 1, "VC95") && g_menus[M_LIST].items[0].hint == "Enter = starten", "missies: gehaald ook bij nummer 96");
        CHECK(pick("Missies") && pick("Vice City 2") && pick("VC96") && !g_mod_open && modlab_order(CH_STORY) == 1096, "missies: nummer 96 starten = 1096");
        modlab_tell(CH_STORY, 100); build_menus();
        for (int i = 0; i < 300; ++i) name(CH_STORY2, i, "L" + std::to_string(i + 1));
        for (int i = 0; i < 300; ++i) modlab_mark(CH_STORY2, i, 1 | 3 << 16);
        name(CH_STORY2_LISTS, 0, "GTA III"); modlab_tell(CH_STORY2, 300); modlab_tell(CH_STORY, 0); build_menus();
        CHECK(g_menus[M_STORY].items.size() == 4 && shows(M_STORY, "GTA III") && shows(M_LIST + 2, "L300  [bezig]") && g_menus[M_LIST + 2].items[0].hint == "alleen als Claude: kies eerst bij Personage", "GTA III uit een tweede script, 300 missies, alleen als Claude");
        root(2); g_mod_open = false; root(2); g_stack = {{M_GAMES, 0}, {M_STORY, 0}};
        CHECK(pick("Missie stoppen") && modlab_order(CH_STORY2) == 100 && modlab_order(CH_STORY) == 0, "stoppen gaat naar het script waarvan de missie loopt");
        // verhaal opnieuw beginnen: alleen als het script opdracht 101 kent
        {
            auto find = [](int m, const std::string &s) { int n = 0; for (auto &i : g_menus[m].items) n += i.label == s; return n; };
            const std::string R = "Verhaal opnieuw beginnen"; modlab_tell(CH_STORY, 0); modlab_tell(CH_STORY2, 0); modlab_tell(CH_WHO, 1); build_menus();
            int any = 0; for (int i = 0; i < 24; ++i) any += find(M_LIST + i, R);
            CHECK(!any && !find(M_STORY, R) && g_menus[M_RESTART].items.empty(), "opnieuw beginnen: niet bij scripts die 101 niet kennen");
            modlab_mark(CH_STORY_LISTS, 0, 1); build_menus();
            CHECK(find(M_LIST, R) == 1 && !find(M_LIST + 1, R) && !find(M_LIST + 2, R) && g_menus[M_LIST].items.size() == 65 && g_menus[M_STORY].items[0].hint == "32 van 64 gehaald" && g_menus[M_LIST].items.back().label == R, "opnieuw beginnen: onderaan de eerste lijst van Tommy, de telling blijft gelijk");
            modlab_mark(CH_STORY2_LISTS, 0, 1); build_menus();
            CHECK(find(M_LIST + 2, R) == 1 && g_menus[M_RESTART].title == "Verhaal van Vice City opnieuw beginnen?" && g_menus[M_RESTART2].title == "Verhaal van Liberty City opnieuw beginnen?" && g_menus[M_RESTART].items.size() == 6 && g_menus[M_RESTART2].items.size() == 6 && shows(M_RESTART, "Gewist: de verhaalvoortgang van Tommy en zijn bedrijven.") && shows(M_RESTART, "Vercetti Estate gaat dicht tot het verhaal daar komt.") && shows(M_RESTART2, "Gewist: de verhaalvoortgang van Claude.") && shows(M_RESTART2, "Opslaan in Staunton en Shoreside: pas als het verhaal er is."), "opnieuw beginnen: ook bij Claude, elk met de eigen vraag");
            auto ask = [&](const char *list) { if (!g_mod_open || g_root != 2) root(2); g_stack = {{M_GAMES, 0}, {M_STORY, 0}}; return pick(list) && pick(R); };
            CHECK(ask("Vice City 1") && g_stack.back().first == M_RESTART && g_stack.back().second == 0 && !modlab_order(CH_STORY), "opnieuw beginnen: eerst de vraag, nog geen opdracht");
            press(VK_RETURN); CHECK(g_mod_open && g_stack.back().first == M_RESTART && !modlab_order(CH_STORY), "opnieuw beginnen: Enter op de uitleg doet niets");
            CHECK(pick("Nee, terug") && g_mod_open && g_stack.back().first == M_LIST && !modlab_order(CH_STORY) && !modlab_order(CH_STORY2), "opnieuw beginnen: nee gaat terug zonder opdracht");
            CHECK(ask("Vice City 1") && pick("Ja, opnieuw") && !g_mod_open && modlab_order(CH_STORY) == 101 && !modlab_order(CH_STORY) && !modlab_order(CH_STORY2), "opnieuw beginnen: ja stuurt een keer 101 op kanaal 8, menu dicht");
            root(2); CHECK(g_stack.back().first == M_LIST, "opnieuw beginnen: daarna staat het menu weer op de lijst");
            CHECK(ask("GTA III") && pick("Ja, opnieuw") && modlab_order(CH_STORY2) == 101 && !modlab_order(CH_STORY), "opnieuw beginnen: Claude op kanaal 11");
            CHECK(ask("Vice City 1"), "vraag open"); root(2); root(2); CHECK(g_mod_open && g_stack.back().first == M_LIST, "opnieuw beginnen: een vraag die open bleef vervalt bij het sluiten");
            CHECK(ask("Vice City 1"), "vraag open"); root(0); root(2); CHECK(g_stack.back().first == M_LIST, "opnieuw beginnen: ook via F2 en terug");
            modlab_item(CH_STORY_LISTS, -1, 0, 0); name(CH_STORY_LISTS, 0, "Vice City 1"); name(CH_STORY_LISTS, 1, "Vice City 2"); modlab_item(CH_STORY2_LISTS, -1, 0, 0); name(CH_STORY2_LISTS, 0, "GTA III"); build_menus();
            CHECK(!find(M_LIST, R) && !find(M_LIST + 2, R), "opnieuw beginnen: weg na een ouder script"); if (g_mod_open) root(g_root);
        }
        // ModLab Story: een derde script, een missie, voor iedereen
        CHECK(CH_STORY3 == 15 && CH_STORY3_LISTS == 16 && !shows(M_STORY, "ModLab Story"), "ModLab Story: zonder script geen map");
        name(CH_STORY3, 0, "Begin"); modlab_mark(CH_STORY3, 0, 0); name(CH_STORY3_LISTS, 0, "ModLab Story"); modlab_tell(CH_STORY3, 0); modlab_tell(CH_STORY2, 0); modlab_tell(CH_STORY, 0); build_menus();
        CHECK(g_menus[M_STORY].items.size() == 5 && g_menus[M_STORY].items[3].label == "ModLab Story" && g_menus[M_STORY].items[3].hint == "0 van 1 gehaald" && g_menus[M_LIST + 3].items[0].hint == "Enter = starten", "ModLab Story: map na Vice City en Liberty City");
        root(2); if (!g_mod_open) root(2); g_stack = {{M_GAMES, 0}, {M_STORY, 0}};
        CHECK(pick("ModLab Story") && pick("Begin") && !g_mod_open && modlab_order(CH_STORY3) == 1001 && !modlab_order(CH_STORY) && !modlab_order(CH_STORY2), "ModLab Story: missie starten gaat alleen naar kanaal 15");
        modlab_mark(CH_STORY3, 0, 1 | 1 << 16); modlab_tell(CH_STORY3, 1); root(2); g_stack = {{M_GAMES, 0}, {M_STORY, 0}}; build_menus();
        CHECK(shows(M_LIST + 3, "Begin  [bezig]") && g_menus[M_LIST + 3].items[0].hint == "alleen als CJ: kies eerst bij Personage" && g_menus[M_STORY].items[3].hint == "1 van 1 gehaald", "ModLab Story: bezig, gehaald en personage uit het merkteken");
        CHECK(pick("Missie stoppen") && modlab_order(CH_STORY3) == 100 && !modlab_order(CH_STORY) && !modlab_order(CH_STORY2), "ModLab Story: stoppen"); modlab_tell(CH_STORY3, 0);
        // meer lijsten dan er plaats is: 24 in beeld, de rest niet, en geen fout
        modlab_item(CH_STORY3, -1, 0, 0); for (int i = 0; i < 30; ++i) name(CH_STORY3, i, "M" + std::to_string(i + 1)); for (int i = 0; i < 30; ++i) modlab_mark(CH_STORY3, i, i << 8); build_menus();
        CHECK(g_menus[M_STORY].items.size() == 25 && shows(M_LIST_LAST, "M21") && !shows(M_STORY, "Missies 25"), "hooguit 24 lijsten");
        modlab_item(CH_STORY3, -1, 0, 0); modlab_item(CH_STORY3_LISTS, -1, 0, 0);
        modlab_item(CH_STORY, -1, 0, 0); modlab_item(CH_STORY2, -1, 0, 0); name(CH_STORY, 0, "First mission"); modlab_tell(CH_STORY, 1 << 8); build_menus();
        CHECK(shows(M_STORY, "First mission  [gehaald]") && g_menus[M_STORY].items.size() == 2 && g_menus[M_STORY].title == "Missies van Vice City", "terug naar een ouder missiescript: weer de eerste afspraak");
        CHECK(!modlab_mark(CH_STORY, 512, 1) && !modlab_mark(99, 0, 1), "merktekens buiten bereik geweigerd");
        modlab_item(CH_WHO, -1, 0, 0); build_menus();
        CHECK(box(CH_WHO).names.empty() && g_menus[M_WHO].items.empty(), "lijst gewist");
        root(2); press(VK_BACK); root(0);
        const int before = g_stack.back().second; (void)before;
        CHECK(modlab_menu_open() == 1, "menu open gemeld aan de scripts");
        root(0);
        CHECK(modlab_menu_open() == 0, "menu dicht gemeld");
        // andere game: geen F3 of F4, weer blijft in Wereld
        const std::string was = g_game; g_game = "GTA Vice City DE"; g_stack.clear(); g_kept[0].clear(); g_root = 0; build_menus();
        CHECK(!root_free(nullptr, 1) && !root_free(nullptr, 2) && at(M_DRIVE) < 0 && at(M_FIGHT) < 0 && at(M_POLICE) < 0 && !shows(M_MAIN, "Wapens in de steden") && !shows(M_MAIN, "Bouwmodus") && shows(M_WORLD, "Weer: normaal"), "Vice City: alles zoals het was");
        g_game = was;
        CHECK(root_free(nullptr, 1) && root_free(nullptr, 2), "San Andreas: F3 en F4 vrij");
        KEYS[VK_MENU] = true; CHECK(!root_free(nullptr, 2), "Alt+F4 blijft van Windows"); KEYS[VK_MENU] = false;
        g_modkey = VK_F3; CHECK(!root_free(nullptr, 1), "modkey op F3: F3 blijft het modmenu"); g_modkey = 0x71;
    }

    printf("\n%s\n", fails ? "FOUTEN" : "ALLES OK");
    return fails ? 1 : 0;
}
