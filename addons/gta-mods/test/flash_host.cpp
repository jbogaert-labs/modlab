// The flash photo with a made-up ReShade (Windows or Wine): host.exe modlab_gta_flash.addon64. Pictures are plain memory; calls go the way Visual C++ makes them.
#include <windows.h>
#define ImTextureID ImU64
#include <imgui.h>
#include <reshade_events.hpp>
#include <reshade_overlay.hpp>
#include <cstdio>
#include <cmath>
#include <map>
#include <string>
#include <vector>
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
struct Tex { resource_desc d; std::vector<uint32_t> px; bool mapped = false; }; static std::map<uint64_t, Tex> tex; static uint64_t next = 100; static int images = 0, rects = 0, uploads = 0, views = 0; static ImU32 lastcol = 0; static uint32_t shown = 0; static bool d3d11 = true;
static void *vd[120], *vr[140], *vq[40], *vc[80]; struct Obj { void **v; } D{vd}, R{vr}, Q{vq}, C{vc};
template <class M> int slot(M m) { uint64_t v; memcpy(&v, &m, 8); return (int)(v - 1) / 8; }
static uint32_t W = 1920, H = 1080; static format F = format::r10g10b10a2_unorm;
static device_api api(void *) { return d3d11 ? device_api::d3d11 : device_api::vulkan; }
static resource *bb(void *, resource *o, uint32_t) { o->handle = 1; return o; }
static uint32_t idx(void *) { return 0; }
static resource_desc *desc(void *, resource_desc *o, resource r) { *o = tex.at(r.handle).d; return o; }
static bool create(void *, const resource_desc &d, const subresource_data *, resource_usage, resource *o, void **) { const uint64_t h = next++; tex[h].d = d; tex[h].px.resize((size_t)d.texture.width * d.texture.height); o->handle = h; return true; }
static void destroy(void *, resource r) { CHECK(tex.count(r.handle)); CHECK(!tex[r.handle].mapped); tex.erase(r.handle); }
static bool view(void *, resource r, resource_usage, const resource_view_desc &, resource_view *o) { ++views; o->handle = r.handle + 1000000; return true; }
static void unview(void *, resource_view) { --views; }
static bool map(void *, resource r, uint32_t, const subresource_box *, map_access, subresource_data *o) { auto &t = tex.at(r.handle); CHECK(t.d.heap == memory_heap::readback); t.mapped = true; o->data = t.px.data(); o->row_pitch = t.d.texture.width * 4; return true; }
static void unmap(void *, resource r, uint32_t) { tex.at(r.handle).mapped = false; }
static void update(void *, const subresource_data &s, resource r, uint32_t, const subresource_box *) { auto &t = tex.at(r.handle); CHECK(s.row_pitch == t.d.texture.width * 4); memcpy(t.px.data(), s.data, t.px.size() * 4); shown = t.px[t.px.size() / 2 + t.d.texture.width / 2]; ++uploads; }
static void copy(void *, resource a, uint32_t, const subresource_box *b, resource z, uint32_t, const subresource_box *, filter_mode) { auto &s = tex.at(a.handle), &t = tex.at(z.handle); const uint32_t l = b ? b->left : 0, o = b ? b->top : 0; CHECK(s.d.texture.format == t.d.texture.format); for (uint32_t y = 0; y < t.d.texture.height; ++y) memcpy(&t.px[(size_t)y * t.d.texture.width], &s.px[(size_t)(y + o) * s.d.texture.width + l], t.d.texture.width * 4); }
static void *dev(void *) { return &D; } static void *que(void *) { return &Q; } static void *lst(void *) { return &C; }
static ImGuiIO &getio() { return *io; } static ImDrawList *fgl, *bgl; static ImDrawList *fg(ImGuiViewport *) { return fgl; } static ImDrawList *bgd(ImGuiViewport *) { return bgl; } static ImFont *font() { return (ImFont *)8; }
static int full_ = 0, whites = 0, photos = 0, texts = 0; static std::string words;
static void img(ImDrawList *l, ImTextureRef t, const ImVec2 &a, const ImVec2 &b, const ImVec2 &, const ImVec2 &, ImU32 c) { const uint64_t h = (uint64_t)t._TexID - 1000000; CHECK(tex.count(h)); if (l == bgl) { CHECK(a.x == 0 && b.x == W && c == 0xffffffff); ++full_; } else { CHECK(tex[h].d.texture.width == 960); ++photos; } }
static void fill(ImDrawList *l, const ImVec2 &a, const ImVec2 &b, ImU32 c, float r, ImDrawFlags) { if (l == bgl) { CHECK(a.x == 0 && b.x == W); ++whites; } }
static void text(ImDrawList *, ImFont *, float s, const ImVec2 &p, ImU32 c, const char *t, const char *, float, const ImVec4 *) { ++texts; words = t; }
static void size(uint32_t w, uint32_t h, format f) { W = w; H = h; F = f; auto &t = tex[1]; t.d = resource_desc(w, h, 1, 1, f, 1, memory_heap::default_, resource_usage::render_target); t.px.assign((size_t)w * h, 0xffffffff); io->DisplaySize = ImVec2((float)w, (float)h); }
static void paint(uint32_t v) { for (auto &p : tex[1].px) p = v; }
using Fn = long long (*)(...);
int main(int, char **a)
{
    for (auto **v : {vd, vr, vq, vc}) for (int i = 0; i < (v == vd ? 120 : v == vr ? 140 : v == vq ? 40 : 80); ++i) v[i] = (void *)stub;
    void **raw = (void **)&T; for (size_t i = 0; i < sizeof T / 8; ++i) raw[i] = (void *)stub;
    vd[slot(&device::get_api)] = (void *)api; vd[slot(&device::get_resource_desc)] = (void *)desc; vd[slot(&device::create_resource)] = (void *)create; vd[slot(&device::destroy_resource)] = (void *)destroy; vd[slot(&device::create_resource_view)] = (void *)view; vd[slot(&device::destroy_resource_view)] = (void *)unview;
    vd[slot(&device::map_texture_region)] = (void *)map; vd[slot(&device::unmap_texture_region)] = (void *)unmap; vd[slot(&device::update_texture_region)] = (void *)update; vr[slot(&effect_runtime::get_back_buffer)] = (void *)bb; vr[slot(&effect_runtime::get_current_back_buffer_index)] = (void *)idx; vr[slot(&effect_runtime::get_device)] = (void *)dev; vr[slot(&effect_runtime::get_command_queue)] = (void *)que;
    vq[slot(&command_queue::get_immediate_command_list)] = (void *)lst; vc[slot(&command_list::copy_texture_region)] = (void *)copy;
    io = (ImGuiIO *)calloc(1, sizeof(ImGuiIO)); fgl = (ImDrawList *)calloc(1, sizeof(ImDrawList)); bgl = (ImDrawList *)calloc(1, sizeof(ImDrawList));
    T.GetIO = getio; T.GetForegroundDrawList = fg; T.GetBackgroundDrawList = bgd; T.GetFont = font; T.ImDrawList_AddImage = img; T.ImDrawList_AddRectFilled = fill; T.ImDrawList_AddText2 = text;
    size(1920, 1080, F); HMODULE m = LoadLibraryA(a[1]); CHECK(m); const auto f = [&](const char *n) { auto p = (Fn)(void *)GetProcAddress(m, n); CHECK(p); return p; };
    auto over = (void (*)(void *))ev[(int)reshade::addon_event::reshade_overlay], gone = (void (*)(void *))ev[(int)reshade::addon_event::destroy_effect_runtime]; CHECK(over && gone);
    const Fn hello = f("flash_hello"), info = f("flash_info"), freeze = f("flash_freeze"), take = f("flash_take"), state = f("flash_state"), done = f("flash_done");
    const auto run = [&](int n) { while (n--) { full_ = whites = photos = texts = 0; over(&R); Sleep(12); } };
    run(5); CHECK(tex.size() == 1 && !photos); CHECK(hello(2) == -1 && hello(1) == 1); run(8);
    for (const format q : {format::r10g10b10a2_unorm, format::r8g8b8a8_unorm}) for (const int alpha : {1, 0}) {       // both kinds of picture, with and without a full fourth channel
        size(q == format::r8g8b8a8_unorm ? 2560 : 1920, q == format::r8g8b8a8_unorm ? 1440 : 1080, q); const bool ten = q == format::r10g10b10a2_unorm; const uint32_t A_ = alpha ? ten ? 3u << 30 : 255u << 24 : 0, red = A_ | (ten ? 800 : 200), green = A_ | (ten ? 800 << 10 : 200 << 8);
        paint(red); run(1); hello(1); run(8); CHECK(info(1, 7, 92, 0, 146) == 1); CHECK(freeze() == 1); run(1); CHECK(state() == 2); if (alpha) CHECK(full_ == 1 && !whites); else CHECK(whites == 1 && !full_);
        CHECK(take(1, 500, 0) == 1); paint(green); int n = 0; while (state() == 3 && n < 20) { run(1); CHECK(full_ + whites == 1); ++n; } CHECK(state() == 4 && n == 5); paint(red); done(); run(3); CHECK(full_ + whites == 1); run(1); CHECK(!full_ && !whites);
        for (n = 0; !photos && n < 60; ++n) run(1); CHECK(photos == 1 && texts == 2 && n < 40); CHECK((shown >> 8 & 255) > 150 && (shown >> 16 & 255) < 90 && (shown & 255) < 90); printf("OK   %d bits, fourth channel %d: photo after %d frames\n", ten ? 10 : 8, alpha, n); fflush(stdout); }
    Sleep(6200); run(2); CHECK(!photos && !texts); CHECK(tex.size() <= 4);
    paint(0xffffffff); hello(1); run(8); info(0, 1, 50, 30, 0); freeze(); run(1); take(1, 500, 0); Sleep(800); run(1); CHECK(!full_); done(); puts("OK   the picture never stays frozen"); fflush(stdout); run(80);
    info(0, 1, 50, 30, 0); take(0, 620, 40); run(1); CHECK(state() == 4 && !full_ && !whites); for (int n = 0; !photos && n < 60; ++n) run(1); CHECK(photos == 1 && words.find("MAX 30") != std::string::npos); puts("OK   a photo without moving the camera"); fflush(stdout);
    info(0, 1, 50, 30, 0); freeze(); run(1); size(1280, 720, F); run(1); CHECK(state() == 5 && !full_); puts("OK   another screen size halfway"); fflush(stdout); gone(&R); CHECK(tex.size() == 1 && views == 0); puts("OK   everything let go"); fflush(stdout);
    d3d11 = false; size(1920, 1080, F); gone(&R); hello(1); info(0, 1, 50, 30, 0); freeze(); run(2); CHECK(state() == 5 && info(0, 1, 50, 30, 0) == 0); puts("OK   another way of drawing: nothing\nall passed"); fflush(stdout); ExitProcess(0);
}
