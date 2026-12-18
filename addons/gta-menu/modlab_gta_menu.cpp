// ModLab GTA-menu: ReShade-add-on voor GTA III, Vice City en San Andreas (The Definitive Edition).
//
// F1 (instelbaar) opent het menu. Tabbladen:
//   Cheats  - alle cheatcodes van de game; klik = het menu typt de code voor je (zoals de game cheats verwacht).
//   Auto's  - alle auto's in de game (modelnamen uit de pak), met beschrijving en welke ModLab-pak ze vervangt;
//             auto's waarvoor een spawn-cheat bestaat kun je hier spawnen.
//   Info    - versie en uitleg.
// Het menu leest zijn gegevens uit modlab-gta-menu.txt naast deze add-on; ModLab schrijft dat bestand per game.
// Het menu verandert niets in het geheugen van de game: cheats worden als toetsaanslagen verstuurd.
//
// Bouwen (op Linux): ./build.sh  ->  modlab_gta_menu.addon64
// Licenties: ReShade-API (BSD-3), Dear ImGui (MIT), zie third_party/.
//
// Compiler-opmerking: ReShade is met MSVC gebouwd, deze add-on met MinGW. Dat werkt hier omdat
// reshade::api::effect_runtime een enkele erfketen zonder overloads of virtuele destructors heeft (zelfde
// vtable-volgorde), en omdat we geen ImGui-functies gebruiken die een struct (ImVec2) teruggeven.

#include <windows.h>
#include <objbase.h>  // MinGW: __uuidof (gebruikt in ReShade-templates die deze add-on niet aanroept)
#define ImTextureID ImU64
#include <imgui.h>
#include <reshade.hpp>

#include <atomic>
#include <cstdio>
#include <cstring>
#include <string>
#include <thread>
#include <vector>

extern "C" {
__declspec(dllexport) extern const char *NAME;
__declspec(dllexport) extern const char *DESCRIPTION;
}
const char *NAME = "ModLab GTA menu";
const char *DESCRIPTION =
    "F1: cheats en auto's voor GTA III, Vice City en San Andreas DE (gegevens van ModLab).";

namespace
{
struct Cheat { std::string code, nl, en; };
struct Car { std::string model, label, description, spawn, replaced; };

std::vector<Cheat> g_cheats;
std::vector<Car> g_cars;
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
//   car <model> <label> <beschrijving> <spawn-cheat of leeg> <vervangen door (pak) of leeg>
void load_data()
{
    g_cheats.clear();
    g_cars.clear();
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
        else if (t[0] == "car" && !at(1).empty()) g_cars.push_back({at(1), at(2).empty() ? at(1) : at(2), at(3), at(4), at(5)});
    }
    fclose(f);
}

// Cheat typen: letters/cijfers als scancodes (games lezen vaak scancodes), met korte pauzes. Eigen thread, zodat
// het beeld niet blokkeert; eerst even wachten tot het ReShade-menu dicht is en de game de toetsen weer krijgt.
void type_code(std::string code)
{
    if (g_typing.exchange(true))
        return;
    std::thread([code]() {
        Sleep(450);
        for (char c : code)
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
        g_typing = false;
    }).detach();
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

void on_present(reshade::api::effect_runtime *runtime)
{
    if (runtime->is_key_pressed(g_key))
    {
        g_open = !g_open;
        runtime->open_overlay(g_open, reshade::api::input_source::keyboard);
    }
}

bool on_open_overlay(reshade::api::effect_runtime *, bool open, reshade::api::input_source)
{
    if (!open)
        g_open = false;  // ReShade-menu dicht (bv. met Home) -> ons menu ook
    return false;        // ReShade zelf laten beslissen
}

void on_overlay(reshade::api::effect_runtime *runtime)
{
    draw_menu(runtime);
}
}  // namespace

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
        break;
    case DLL_PROCESS_DETACH:
        reshade::unregister_addon(module);
        break;
    }
    return TRUE;
}
