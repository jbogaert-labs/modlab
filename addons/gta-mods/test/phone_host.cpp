// The phone with a made-up ReShade (Windows or Wine): host.exe modlab_gta_phone.addon64 [folder for pictures of the little screen]
#include <windows.h>
#define ImTextureID ImU64
#include <imgui.h>
#include <reshade_events.hpp>
#include <reshade_overlay.hpp>
#include <cstdio>
#include <cstring>
#include <map>
#include <set>
#include <string>
using namespace reshade::api;
static std::map<int, void *> ev; static imgui_function_table_19250 T; static ImGuiIO *io; static ImDrawList *dl;
extern "C" {
__declspec(dllexport) bool ReShadeRegisterAddon(void *, uint32_t v) { return v == 20; }
__declspec(dllexport) void ReShadeUnregisterAddon(void *) {}
__declspec(dllexport) const void *ReShadeGetImGuiFunctionTable(uint32_t) { return &T; }
__declspec(dllexport) void ReShadeRegisterEvent(int e, void *f) { ev[e] = f; }
__declspec(dllexport) void ReShadeRegisterEventForAddon(void *, int e, void *f) { ev[e] = f; }
}
static void stub() { puts("FAIL unexpected call"); fflush(stdout); ExitProcess(3); }
#define CHECK(x) do { if (!(x)) { printf("FAIL line %d: %s\n", __LINE__, #x); fflush(stdout); ExitProcess(1); } } while (0)
static void *vd[120], *vr[140]; struct Obj { void **v; } D{vd}, R{vr};
template <class M> int slot(M m) { uint64_t v; memcpy(&v, &m, 8); return (int)(v - 1) / 8; }
static int textures = 0, views = 0, uploads = 0, images = 0, rects = 0; static ImVec2 corner;
static bool create(void *, const resource_desc &d, const subresource_data *, resource_usage, resource *o, void **) { CHECK(d.texture.width == 480 && d.texture.height == 1040); ++textures; o->handle = 7; return true; }
static void destroy(void *, resource r) { CHECK(r.handle == 7); --textures; }
static bool view(void *, resource, resource_usage, const resource_view_desc &, resource_view *o) { ++views; o->handle = 8; return true; }
static void unview(void *, resource_view) { --views; }
static void update(void *, const subresource_data &s, resource, uint32_t, const subresource_box *) { CHECK(s.row_pitch == 480 * 4); ++uploads; }
static void *dev(void *) { return &D; }
static std::set<uint32_t> pressed, held;
static bool is_pressed(void *, uint32_t k) { return pressed.count(k) != 0; }
static bool is_down(void *, uint32_t k) { return held.count(k) != 0; }
static ImGuiIO &getio() { return *io; }
static ImDrawList *fg(ImGuiViewport *) { return dl; }
static void img(ImDrawList *, ImTextureRef r, const ImVec2 &, const ImVec2 &b, const ImVec2 &, const ImVec2 &, ImU32) { CHECK(r._TexID == 8); ++images; corner = b; }
static void fill(ImDrawList *, const ImVec2 &, const ImVec2 &, ImU32, float, ImDrawFlags) { ++rects; }

using Fn = int (*)(...);
int main(int n, char **a)
{
    for (auto &v : vd) v = (void *)stub;
    for (auto &v : vr) v = (void *)stub;
    void **raw = (void **)&T; for (size_t i = 0; i < sizeof T / 8; ++i) raw[i] = (void *)stub;
    vd[slot(&device::create_resource)] = (void *)create; vd[slot(&device::destroy_resource)] = (void *)destroy; vd[slot(&device::create_resource_view)] = (void *)view; vd[slot(&device::destroy_resource_view)] = (void *)unview; vd[slot(&device::update_texture_region)] = (void *)update;
    vr[slot(&effect_runtime::get_device)] = (void *)dev; vr[slot(&effect_runtime::is_key_pressed)] = (void *)is_pressed; vr[slot(&effect_runtime::is_key_down)] = (void *)is_down;
    io = (ImGuiIO *)calloc(1, sizeof(ImGuiIO)); dl = (ImDrawList *)calloc(1, sizeof(ImDrawList)); io->DisplaySize = ImVec2(1920, 1080);
    T.GetIO = getio; T.GetForegroundDrawList = fg; T.ImDrawList_AddImage = img; T.ImDrawList_AddRectFilled = fill;

    HMODULE m = LoadLibraryA(a[1]); CHECK(m);
    const auto f = [&](const char *s) { auto p = (Fn)(void *)GetProcAddress(m, s); CHECK(p); return p; };
    auto over = (void (*)(void *))ev[(int)reshade::addon_event::reshade_overlay], gone = (void (*)(void *))ev[(int)reshade::addon_event::destroy_effect_runtime]; CHECK(over && gone);
    const Fn hello = f("phone_hello"), tick = f("phone_tick"), show = f("phone_show"), away = f("phone_away"), alive = f("phone_alive"), row = f("phone_row"), text = f("phone_text"), take = f("phone_take"), answer = f("phone_answer");
    const auto dots = (const uint8_t *(*)())(void *)GetProcAddress(m, "phone_dots"); CHECK(hello(1) == 1 && hello(2) == -1 && dots);
    int allow = 1, help = 0, act = 0; bool out = false;
    const auto step = [&] { const int r = tick(allow, help, 754); out = r & 1; if (r >> 8) act = r >> 8; };
    const auto told = [&] { const int v = act; act = 0; return v; };
    const auto run = [&](int ms, bool script = true) { const DWORD e = GetTickCount() + ms; while (GetTickCount() < e) { if (script) step(); over(&R); Sleep(10); } };
    const auto key = [&](uint32_t k) { pressed.insert(k); over(&R); pressed.clear(); step(); };
    const auto shot = [&](const char *name) { over(&R); if (n < 3) return; FILE *o = fopen((std::string(a[2]) + "\\" + name + ".bin").c_str(), "wb"); CHECK(o); fwrite(dots(), 1, 96 * 64, o); fclose(o); };
    const auto put = [&](int app, int i, const char *s, int price, int kind) {
        CHECK(row(app, i, price, kind) == 1);
        for (int d = 0; d * 4 < (int)strlen(s); ++d) { int v = 0; for (int q = 0; q < 4 && d * 4 + q < (int)strlen(s); ++q) v |= (uint8_t)s[d * 4 + q] << 8 * q; CHECK(text(app, i, d, v) == 1); }
    };

    key('P'); step(); run(3300, false); run(50); CHECK(!out); images = rects = uploads = 0; run(200); CHECK(!images && !rects && !uploads);
    allow = 0; run(50); key('P'); CHECK(!out); allow = 1; run(50); held.insert(VK_CONTROL); key('P'); CHECK(!out); held.clear(); puts("OK   put away it does nothing, and not without the script"); fflush(stdout);

    key('P'); CHECK(out); run(400); CHECK(images > 5 && rects > 50 && corner.x < 1920 && corner.y < 1080 && corner.y > 1040 && textures == 1); shot("menu");
    key(VK_RETURN); shot("call"); CHECK(!told()); key(VK_DOWN); key(VK_RETURN); CHECK(told() == 21); run(600); shot("calling"); CHECK(show(1, 700, 1) == 1); shot("coming"); run(300); CHECK(out); run(800); CHECK(!out);
    help = 2 + 4; run(50); key('P'); key(VK_RETURN); shot("friends"); key(VK_RETURN); CHECK(told() == 13); key('P'); CHECK(told() == 99 && !out); help = 0;
    run(400); key('P'); key(VK_RETURN); key(VK_RETURN); CHECK(told() == 11); run(12500); shot("no-answer"); CHECK(out); run(2500); CHECK(!out);
    allow = 2; run(50); key('P'); CHECK(out); shot("inside"); run(2300); CHECK(!out); allow = 3; run(50); key('P'); CHECK(out); shot("mission"); allow = 0; run(50); CHECK(!out); allow = 1; run(50);
    key('P'); run(3400, false); step(); CHECK(!out); key('P'); key(VK_BACK); CHECK(!out); puts("OK   calling, hanging up, no answer, indoors and missions"); fflush(stdout);

    CHECK(!row(0, 0, 0, 0) && !row(5, 0, 0, 0) && !row(1, 12, 0, 1) && !row(1, 0, 0, 3) && !text(1, 0, 0, 65));
    put(1, 0, "FINE LS", 400, 1); put(1, 1, "LV CAR: STATION", 0, 0); put(2, 0, "Pay the cop", 3000, 1); put(2, 1, "NO MORE DEAL", 0, 2);
    key('P'); key(VK_DOWN); key(VK_RETURN); shot("police"); key(VK_RETURN); shot("sure"); CHECK(!take(1)); key(VK_BACK); CHECK(out && !take(1)); key(VK_RETURN); key(VK_RETURN); CHECK(take(1) == 1 && !take(1) && !take(2));
    CHECK(answer(1, 1, 1500) == 1 && !answer(3, 1, 1500)); shot("done"); key(VK_RETURN); CHECK(!take(1)); key(VK_DOWN); key(VK_RETURN); CHECK(!take(1));       // the answer goes first; a row to read only
    key(VK_DOWN); key(VK_DOWN); shot("police-2"); key(VK_RETURN); CHECK(take(2) == 2); key(VK_UP); key(VK_RETURN); put(2, 0, "PAY THE COP", 3300, 1); key(VK_RETURN); CHECK(!take(2)); shot("other-price");
    run(5200); shot("silent"); key(VK_RETURN); CHECK(!take(1) && !take(2)); alive(2); key(VK_RETURN); CHECK(!take(2)); puts("OK   prices, answers and a script that falls silent"); fflush(stdout);
    key(VK_BACK); if (out) key(VK_BACK); CHECK(out); key(VK_DOWN); key(VK_RETURN); shot("supplies"); key(VK_RETURN);
    for (int i = 0; i < 12; ++i) put(3, i, "SNIPER RIFLE", 6500, 1);
    shot("weapons"); for (int i = 0; i < 11; ++i) key(VK_DOWN);
    shot("weapons-2"); key(VK_RETURN); row(3, -1, 0, 0); key(VK_RETURN); CHECK(!take(3)); key(VK_BACK); key(VK_DOWN); key(VK_RETURN); put(4, 0, "FARM 16/20 BOX", 0, 2); shot("stock"); key(VK_RETURN); CHECK(take(4) == 1); answer(4, 4, 600); shot("map");
    key(VK_BACK); key(VK_BACK); key(VK_BACK); CHECK(!out); run(400); puts("OK   supplies"); fflush(stdout);

    key('P'); run(100); gone(&R); CHECK(!textures && !views); step(); CHECK(!out); key('P'); run(300); CHECK(textures == 1); away(); run(400); gone(&R); CHECK(!textures); puts("OK   everything let go\nall passed"); fflush(stdout); ExitProcess(0);
}
