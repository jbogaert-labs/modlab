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
static std::string n(const wchar_t *w) { std::string s; for (; *w; ++w) s += (char)*w; return s; }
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
HMODULE GetModuleHandleW(LPCWSTR) { return 0; }
BOOL GetModuleHandleExW(DWORD, LPCWSTR, HMODULE *h) { *h = 0; return 0; }
void *GetProcAddress(HMODULE, LPCSTR) { return nullptr; }
HMODULE LoadLibraryW(LPCWSTR) { return 0; }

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
          "weapon\t24\t348\tDesert Eagle\nweapon\t31\t356\tM4\nweather\t0\tExtra zonnig LA\nweather\t8\tRegen SF\n", f);
    fclose(f);
    remove("modlab-gta-menu-locs.txt");
    load_data();
    load_locations();
    CHECK(g_modkey == 0x71 && g_key == 0x70 && g_cars.size() == 5 && g_cars[0].id == 411 && g_cars[3].kind == "heli",
          "gegevens: F2/F1, auto's met model-ID en soort");
    CHECK(g_weapons.size() == 2 && g_weapons[0].model == 348 && g_weathers.size() == 2, "gegevens: wapens en weer");

    build_menus();
    CHECK(g_menus[M_MAIN].items.size() == 7 && g_menus[M_MAIN].items[0].kind == K_SUB, "hoofdmenu met 7 submenu's");
    auto &cars = g_menus[M_CARS].items;
    CHECK(cars.size() == 5 && cars[0].kind == K_TOGGLE && cars[1].label == "Admiral" && cars[4].label == "Infernus",
          "auto's: instap-schakelaar + alfabetisch, zonder ID weggelaten");
    CHECK(cars[2].hint.find("vervangen: 970-ModLab-Cars_P.pak") != std::string::npos && cars[3].hint.find("heli") != std::string::npos,
          "auto's: hint met model, soort en vervangen-pak");

    // navigatie: Enter in submenu, pijltjes met omloop, letter, terug
    press(VK_RETURN);
    CHECK(g_stack.size() == 2 && g_stack.back().first == M_CARS, "Enter opent 'Auto spawnen'");
    press(VK_UP);
    CHECK(cur().label == "Infernus", "pijl omhoog op het eerste item springt naar het laatste");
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
    FILE *lf = fopen("modlab-gta-menu-locs.txt", "rb");
    CHECK(lf != nullptr, "plekken opgeslagen in modlab-gta-menu-locs.txt");
    if (lf) fclose(lf);
    g_locs.clear(); load_locations(); build_menus();
    CHECK(g_locs.size() == 1 && g_locs[0].name == "Plek 1", "plekken na opnieuw laden terug");
    press(VK_DOWN);
    press(VK_RETURN);
    CHECK(modlab_cmd_next() == C_TELEPORT && modlab_cmd_arg(0) == 123456 && modlab_cmd_arg(1) == -7890 && modlab_cmd_arg(2) == 1600,
          "teleport naar de plek (x100, 1 m hoger)");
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

    printf("\n%s\n", fails ? "FOUTEN" : "ALLES OK");
    return fails ? 1 : 0;
}
