// Testhost voor de ModLab GTA-menu-add-on, draait onder Wine: doet zich voor als ReShade (exporteert
// ReShadeRegisterAddon e.d.), laadt de add-on, drukt F1, tekent het menu met nep-ImGui-functies en schrijft op wat
// er verschijnt. Test de logica (gegevens inlezen, tabbladen, knoppen, cheat-flow), niet de echte ReShade.
//
// Bouwen + draaien: ../test.sh
#include <windows.h>
#include <objbase.h>
#define ImTextureID ImU64
#include <imgui.h>
#include <cstdint>
#include <reshade_events.hpp>
#include <reshade_overlay.hpp>
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <map>
#include <string>
#include <vector>

static imgui_function_table_19250 g_table;
static std::map<int, void *> g_events;
static std::vector<std::string> g_buttons, g_texts;
static int g_open_calls = 0, g_last_open = -1;
static bool g_f1 = false;
static std::string g_click;  // label van de knop die 'ingedrukt' wordt

extern "C" __declspec(dllexport) bool ReShadeRegisterAddon(void *, uint32_t) { return true; }
extern "C" __declspec(dllexport) void ReShadeUnregisterAddon(void *) {}
extern "C" __declspec(dllexport) const void *ReShadeGetImGuiFunctionTable(uint32_t v) { return v == 19250 ? &g_table : nullptr; }
extern "C" __declspec(dllexport) void ReShadeRegisterEvent(int ev, void *cb) { g_events[ev] = cb; }
extern "C" __declspec(dllexport) void ReShadeRegisterEventForAddon(void *, int ev, void *cb) { g_events[ev] = cb; }
extern "C" __declspec(dllexport) void ReShadeUnregisterEvent(int, void *) {}
extern "C" __declspec(dllexport) void ReShadeUnregisterEventForAddon(void *, int, void *) {}

// nep-effect_runtime: alleen de vtable-plekken die de add-on gebruikt (12 = is_key_down, 13 = is_key_pressed, 74 = open_overlay)
static bool __cdecl rt_is_key_down(void *, uint32_t) { return false; }
static bool __cdecl rt_is_key_pressed(void *, uint32_t key) { return key == VK_F1 && g_f1; }
static bool __cdecl rt_open_overlay(void *, bool open, int) { ++g_open_calls; g_last_open = open; return true; }
static void __cdecl rt_stub() { fprintf(stderr, "onverwachte vtable-aanroep\n"); ExitProcess(3); }
struct FakeRuntime { void **vtbl; };

static std::string fmt(const char *f, va_list a) { char b[1024]; vsnprintf(b, sizeof b, f, a); return b; }
static bool t_true1(const char *, bool *, ImGuiWindowFlags) { return true; }
static void t_void() {}
static bool t_child(const char *, const ImVec2 &, ImGuiChildFlags, ImGuiWindowFlags) { return true; }
static void t_size(const ImVec2 &, ImGuiCond) {}
static void t_same(float, float) {}
static void t_indent(float) {}
static void t_pushs(const char *) {}
static void t_pushi(int) {}
static void t_text(const char *f, va_list a) { g_texts.push_back(fmt(f, a)); }
static void t_textc(const ImVec4 &, const char *f, va_list a) { g_texts.push_back(fmt(f, a)); }
static bool t_button(const char *l, const ImVec2 &) { g_buttons.push_back(l); return g_click == l; }
static bool t_small(const char *l) { g_buttons.push_back(std::string("[s]") + l); return g_click == std::string("[s]") + l; }
static bool t_input(const char *, char *, size_t, ImGuiInputTextFlags, ImGuiInputTextCallback, void *) { return false; }
static bool t_tabbar(const char *, ImGuiTabBarFlags) { return true; }
static bool t_tabitem(const char *, bool *, ImGuiTabItemFlags) { return true; }

int main(int argc, char **argv)
{
    // alle onbekende ImGui-functies: stoppen met een melding (de add-on mag alleen de verwachte functies gebruiken)
    void **raw = reinterpret_cast<void **>(&g_table);
    for (size_t i = 0; i < sizeof(g_table) / sizeof(void *); ++i) raw[i] = (void *)rt_stub;
    g_table.Begin = t_true1; g_table.End = t_void; g_table.BeginChild = t_child; g_table.EndChild = t_void;
    g_table.SetNextWindowSize = t_size; g_table.SameLine = t_same; g_table.Indent = t_indent; g_table.Unindent = t_indent;
    g_table.PushID = t_pushs; g_table.PushID4 = t_pushi; g_table.PopID = t_void;
    g_table.TextV = t_text; g_table.TextDisabledV = t_text; g_table.TextWrappedV = t_text; g_table.TextColoredV = t_textc;
    g_table.Button = t_button; g_table.SmallButton = t_small; g_table.InputText = t_input;
    g_table.BeginTabBar = t_tabbar; g_table.EndTabBar = t_void; g_table.BeginTabItem = t_tabitem; g_table.EndTabItem = t_void;

    void *vt[80];
    for (auto &p : vt) p = (void *)rt_stub;
    vt[12] = (void *)rt_is_key_down;
    vt[13] = (void *)rt_is_key_pressed;
    vt[74] = (void *)rt_open_overlay;
    FakeRuntime rt{vt};

    const char *addon = argc > 1 ? argv[1] : "modlab_gta_menu.addon64";
    HMODULE m = LoadLibraryA(addon);
    if (!m) { printf("FOUT laden %lu\n", GetLastError()); return 1; }
    auto present = (void (*)(void *))g_events[(int)reshade::addon_event::reshade_present];
    auto overlay = (void (*)(void *))g_events[(int)reshade::addon_event::reshade_overlay];
    if (!present || !overlay) { printf("FOUT events niet geregistreerd\n"); return 1; }

    overlay(&rt);  // menu dicht: niets tekenen
    printf("dicht_getekend=%zu\n", g_texts.size() + g_buttons.size());
    g_f1 = true; present(&rt); g_f1 = false;  // F1
    printf("f1_open=%d calls=%d\n", g_last_open, g_open_calls);
    overlay(&rt);
    for (auto &b : g_buttons) printf("knop:%s\n", b.c_str());
    for (auto &t : g_texts) printf("tekst:%s\n", t.c_str());
    // klik op een cheat: menu moet dicht en ReShade-overlay sluiten
    g_buttons.clear(); g_texts.clear();
    g_click = argc > 2 ? argv[2] : "";
    overlay(&rt);
    printf("na_klik_open=%d calls=%d\n", g_last_open, g_open_calls);
    g_click.clear(); g_buttons.clear(); g_texts.clear();
    overlay(&rt);
    printf("na_klik_getekend=%zu\n", g_texts.size() + g_buttons.size());
    printf("KLAAR\n");
    fflush(stdout);
    ExitProcess(0);  // niet wachten op de typ-thread
}
