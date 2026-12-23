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
HMODULE GetModuleHandleW(LPCWSTR p) { return p && DASH[0] >= 0 && n(p) == "modlab_gta_dash.addon64" ? (HMODULE)1 : 0; }
BOOL GetModuleHandleExW(DWORD, LPCWSTR, HMODULE *h) { *h = 0; return 0; }
void *GetProcAddress(HMODULE, LPCSTR f) { return !strcmp(f, "modlab_dash_option") ? (void *)dash_stub : nullptr; }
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
          "hoofdmenu met 8 submenu's (laatste: satellietkaart)");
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
    g_stack = {{M_MAIN, 2}};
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
    g_stack = {{M_MAIN, 3}};
    press(VK_RETURN);
    press(VK_RETURN);
    CHECK(modlab_cmd_next() == C_WEAPON && modlab_cmd_arg(0) == 24 && modlab_cmd_arg(1) == 348 && modlab_cmd_arg(2) == 500,
          "wapen: Desert Eagle (type 24, model 348, 500 kogels)");

    // teleport: plek bewaren met positie van de brug, teleporteren, wissen
    modlab_status(S_X, 123456); modlab_status(S_Y, -7890); modlab_status(S_Z, 1500);
    g_stack = {{M_MAIN, 5}};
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
    g_stack = {{M_MAIN, 6}};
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
        g_stack = {{M_MAIN, 3}, {M_WEAPONS, all}};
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
    g_stack = {{M_MAIN, 7}};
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
        CHECK(g_menus[M_MAIN].items.size() == 9 && g_menus[M_MAIN].items[8].target == M_DASH, "snelheidsmeter: submenu als de add-on er is");
        g_stack = {{M_MAIN, 8}, {M_DASH, 0}};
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

    printf("\n%s\n", fails ? "FOUTEN" : "ALLES OK");
    return fails ? 1 : 0;
}
