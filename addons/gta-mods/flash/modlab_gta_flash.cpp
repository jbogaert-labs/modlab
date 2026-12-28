// ModLab flash photo for GTA San Andreas - The Definitive Edition: a ReShade add-on that takes the picture of a speed or red-light camera and shows it
// next to the fine. The script modlab-gta-cameras asks for it. The picture is copied on the video card and read a few frames later, so the game never waits.
// For the few frames that the camera of the game stands at the roadside, the last normal picture stays on the screen. Nothing in the memory of the game is touched.
#include <windows.h>
#define ImTextureID ImU64
#include <imgui.h>
#include <reshade.hpp>
#include <algorithm>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>
using namespace reshade::api;

extern "C" { __declspec(dllexport) extern const char *NAME; __declspec(dllexport) extern const char *DESCRIPTION; }
const char *NAME = "ModLab flash photo";
const char *DESCRIPTION = "Shows the photo of the speed camera with the fine (ModLab, GTA San Andreas DE).";

namespace {
constexpr int VERSION = 1, OUT_W = 960, OUT_H = 600, SETTLE = 5, AFTER = 3, LATE = 4, PROBE = 64;       // frames: before the picture is good, after the camera is back, before it can be read
constexpr double COVER_MOST = .7, SHOW = 6, FADE = .7;                       // seconds; SHOW and FADE as the ticket of the menu
enum State { NONE, ASKED, FROZEN, AIMED, SHOT, FAILED };
std::wstring g_dir;
double now() { static LARGE_INTEGER f = [] { LARGE_INTEGER q; QueryPerformanceFrequency(&q); return q; }(); LARGE_INTEGER t; QueryPerformanceCounter(&t); return (double)t.QuadPart / f.QuadPart; }
void note(const char *text)
{
    static int lines = 0; if (lines >= 200) return;
    if (FILE *f = _wfopen((g_dir + L"modlab-flash.log").c_str(), lines++ ? L"a" : L"w")) { fprintf(f, "%s\n", text); fclose(f); }
}
// Visual C++ hands back a struct of a member function in another way than MinGW does
template <class T, class O, class M, class... A> T ask(O *o, M member, A... a) { uint64_t at; memcpy(&at, &member, 8); using F = T *(*)(O *, T *, A...); T r; (*(F **)o)[(at - 1) / 8](o, &r, a...); return r; }

struct Info { int city = 0, camera = 0, kmh = 0, limit = 0, clock = 0; };    // limit 0: a red light; clock: minutes of the day in the game
struct Picture { std::vector<uint32_t> px; std::atomic<bool> done{false}; };
struct Read { resource r{0}; uint32_t w = 0, h = 0; int age = -1; };
std::recursive_mutex g_m;
State g_state = NONE; Info g_info; double g_at = -99, g_cover_at = 0; bool g_cover = false, g_white = false, g_probe = false, g_failed = false;
int g_opaque = -1, g_left = 0, g_end = -1; float g_crop = .6f, g_down = 0;   // g_opaque: is the fourth channel of the picture full; not known: -1
std::shared_ptr<Picture> g_picture;
struct Gpu { device *d = nullptr; resource still{0}, photo{0}; resource_view still_view{0}, photo_view{0}; uint32_t w = 0, h = 0; format f = format::unknown; Read shot, probe; bool shown = false; } g_gpu;

void drop(device *d, Read &x) { if (x.r.handle) d->destroy_resource(x.r); x = Read{}; }
void drop_still(device *d) { if (g_gpu.still_view.handle) d->destroy_resource_view(g_gpu.still_view); if (g_gpu.still.handle) d->destroy_resource(g_gpu.still); g_gpu.still_view = {0}; g_gpu.still = {0}; }
void drop(device *d)
{
    drop_still(d); drop(d, g_gpu.shot); drop(d, g_gpu.probe);
    if (g_gpu.photo_view.handle) d->destroy_resource_view(g_gpu.photo_view);
    if (g_gpu.photo.handle) d->destroy_resource(g_gpu.photo);
    g_gpu = Gpu{};
}
bool start(device *d, command_list *c, resource back, const resource_desc &bd, Read &x, const subresource_box &box)
{
    const uint32_t w = box.right - box.left, h = box.bottom - box.top;
    if (x.w != w || x.h != h) drop(d, x);
    if (!x.r.handle && !d->create_resource(resource_desc(w, h, 1, 1, bd.texture.format, 1, memory_heap::readback, resource_usage::copy_dest), nullptr, resource_usage::copy_dest, &x.r)) return false;
    x.w = w; x.h = h; x.age = 0; c->copy_texture_region(back, 0, &box, x.r, 0, nullptr); return true;
}
bool get(device *d, Read &x, std::vector<uint32_t> &px)
{
    subresource_data s; x.age = -1; if (!d->map_texture_region(x.r, 0, nullptr, map_access::read_only, &s)) return false;
    px.resize((size_t)x.w * x.h); for (uint32_t y = 0; y < x.h; ++y) memcpy(px.data() + (size_t)y * x.w, (const uint8_t *)s.data + (size_t)y * s.row_pitch, x.w * 4u);
    d->unmap_texture_region(x.r, 0); return true;
}
bool full(const std::vector<uint32_t> &px, bool ten) { size_t n = 0; for (const uint32_t v : px) n += ten ? v >> 30 == 3 : v >> 24 >= 250; return n == px.size(); }
// smaller by averaging, lighter when it is dark, and a little less colour: a photo of the police
void develop(std::shared_ptr<Picture> out, std::vector<uint32_t> px, int w, int h, bool ten)
{
    try {
        std::vector<float> f((size_t)OUT_W * OUT_H * 3); double sum = 0;
        for (int y = 0; y < OUT_H; ++y) for (int x = 0; x < OUT_W; ++x) {
            const int xa = (int)((int64_t)x * w / OUT_W), xb = std::max(xa + 1, (int)((int64_t)(x + 1) * w / OUT_W)), ya = (int)((int64_t)y * h / OUT_H), yb = std::max(ya + 1, (int)((int64_t)(y + 1) * h / OUT_H));
            float s[3] = {}; const float n = (float)((xb - xa) * (yb - ya)) * (ten ? 1023 : 255);
            for (int j = ya; j < yb; ++j) for (int i = xa; i < xb; ++i) { const uint32_t v = px[(size_t)j * w + i]; for (int k = 0; k < 3; ++k) s[k] += (float)(ten ? v >> (10 * k) & 1023 : v >> (8 * k) & 255); }
            for (int k = 0; k < 3; ++k) { s[k] /= n; f[((size_t)y * OUT_W + x) * 3 + k] = s[k]; sum += s[k]; }
        }
        const float mean = (float)(sum / f.size()), gain = std::clamp(.34f / std::max(mean, .01f), 1.f, 1.8f);
        out->px.resize((size_t)OUT_W * OUT_H);
        for (int y = 0; y < OUT_H; ++y) for (int x = 0; x < OUT_W; ++x) {
            const float *p = &f[((size_t)y * OUT_W + x) * 3], dx = 2.f * x / OUT_W - 1, dy = 2.f * y / OUT_H - 1, edge = 1 - .22f * (dx * dx + dy * dy) / 2, grey = .3f * p[0] + .59f * p[1] + .11f * p[2]; uint32_t v = 0xff;
            for (int k = 0; k < 3; ++k) { float q = (grey + (p[k] - grey) * .72f) * gain * edge; q = q > .8f ? .8f + (q - .8f) * .5f : q; v = v << 8 | (uint32_t)(std::clamp(q, 0.f, 1.f) * 255 + .5f); }
            out->px[(size_t)y * OUT_W + x] = v;             // blue lowest
        }
    } catch (...) { out->px.clear(); }
    out->done = true;
}
void cover_off() { g_cover = false; g_end = -1; }
void draw_photo(double t)
{
    static const char *POLICE[] = {"LOS SANTOS POLICE DEPT.", "SAN FIERRO POLICE DEPT.", "LAS VENTURAS POLICE DEPT."};
    const double age = t - g_at; const ImVec2 all = ImGui::GetIO().DisplaySize; if (!g_gpu.shown || age < 0 || age >= SHOW || all.x < 100 || all.y < 100) return;
    static double from = 0, of = -1; if (of != g_at) { of = g_at; from = t; }                             // since it is seen
    const float in = (float)std::min(1., (t - from) / .22), out = age > SHOW - FADE ? (float)((SHOW - age) / FADE) : 1, u = all.y / 1080;
    const ImU32 al = (ImU32)(255 * in * out + .5f) << 24; const float w = 384 * u, h = 240 * u, b = 9 * u, x = all.x / 2 - 300 * u - w - 2 * b - 30 * u * (1 - in), y = 70 * u, strip = 52 * u;
    if (x < 0) return;                                      // a narrow screen: only the text
    auto *l = ImGui::GetForegroundDrawList(); ImFont *f = ImGui::GetFont(); const Info &q = g_info; char line[96];
    l->AddRectFilled(ImVec2(x + 5 * u, y + 6 * u), ImVec2(x + w + 2 * b + 5 * u, y + h + b + strip + 6 * u), (al >> 24) * 90 / 255 << 24, 3 * u);
    l->AddRectFilled(ImVec2(x, y), ImVec2(x + w + 2 * b, y + h + b + strip), al | 0xe6ecee, 3 * u);
    l->AddImage((ImTextureID)g_gpu.photo_view.handle, ImVec2(x + b, y + b), ImVec2(x + b + w, y + b + h), ImVec2(0, 0), ImVec2(1, 1), al | 0xffffff);
    snprintf(line, sizeof line, "%s   CAMERA %02d", POLICE[q.city], q.camera); l->AddText(f, 16 * u, ImVec2(x + b + 2 * u, y + b + h + 5 * u), al | 0x2a2420, line);
    if (q.limit) snprintf(line, sizeof line, "1992   %02d:%02d   %d KM/H   MAX %d", q.clock / 60, q.clock % 60, q.kmh, q.limit); else snprintf(line, sizeof line, "1992   %02d:%02d   %d KM/H   RED LIGHT", q.clock / 60, q.clock % 60, q.kmh);
    l->AddText(f, 19 * u, ImVec2(x + b + 2 * u, y + b + h + 23 * u), al | 0x2020b4, line);
}
void fail(const char *why) { note(why); g_failed = true; g_state = FAILED; cover_off(); }
void on_overlay(effect_runtime *rt)
{
    std::lock_guard<std::recursive_mutex> g(g_m); const double t = now();
    const bool work = g_state == ASKED || g_state == AIMED || g_cover || g_probe || g_picture || g_gpu.shot.age >= 0 || g_gpu.probe.age >= 0;
    if (!work) { if (g_gpu.shown) { if (t - g_at < SHOW) draw_photo(t); else { g_gpu.shown = false; drop_still(g_gpu.d); } } return; }
    device *d = rt->get_device(); if (g_failed) { g_probe = false; cover_off(); return; }
    if (d->get_api() != device_api::d3d11) { g_probe = false; fail("this way of drawing is not known"); return; }
    const resource back = ask<resource>(rt, &effect_runtime::get_back_buffer, (uint32_t)rt->get_current_back_buffer_index()); const resource_desc bd = ask<resource_desc>(d, &device::get_resource_desc, back);
    const format f = format_to_typeless(bd.texture.format); const uint32_t W = bd.texture.width, H = bd.texture.height;
    const bool ten = f == format_to_typeless(format::r10g10b10a2_unorm), eight = f == format_to_typeless(format::r8g8b8a8_unorm);
    if ((!ten && !eight) || bd.texture.samples != 1 || W < 320 || H < 200) { g_probe = false; fail("unknown kind of picture"); return; }
    if (g_gpu.w != W || g_gpu.h != H || g_gpu.f != bd.texture.format) { if (g_gpu.d) { drop(d); if (g_state != NONE) g_state = FAILED; cover_off(); } g_gpu.d = d; g_gpu.w = W; g_gpu.h = H; g_gpu.f = bd.texture.format; g_opaque = -1; }
    command_list *c = rt->get_command_queue()->get_immediate_command_list();
    if (g_probe && g_gpu.probe.age < 0) { g_probe = false; const uint32_t l = (W - PROBE) / 2, o = (H - PROBE) / 2; if (!start(d, c, back, bd, g_gpu.probe, subresource_box{l, o, 0, l + PROBE, o + PROBE, 1})) { fail("no room to read"); return; } }
    else if (g_gpu.probe.age >= 0 && ++g_gpu.probe.age >= LATE) { std::vector<uint32_t> px; if (get(d, g_gpu.probe, px)) g_opaque = full(px, ten); }
    if (g_gpu.shot.age >= 0 && ++g_gpu.shot.age >= LATE) {
        std::vector<uint32_t> px;
        if (get(d, g_gpu.shot, px)) { g_opaque = full(px, ten); g_picture = std::make_shared<Picture>(); std::thread(develop, g_picture, std::move(px), (int)g_gpu.shot.w, (int)g_gpu.shot.h, ten).detach(); }
    }
    if (g_picture && g_picture->done) {
        if (!g_picture->px.empty()) {
            if (!g_gpu.photo.handle && (!d->create_resource(resource_desc(OUT_W, OUT_H, 1, 1, format::b8g8r8x8_unorm, 1, memory_heap::default_, resource_usage::shader_resource | resource_usage::copy_dest), nullptr, resource_usage::shader_resource, &g_gpu.photo) ||
                !d->create_resource_view(g_gpu.photo, resource_usage::shader_resource, resource_view_desc(format::b8g8r8x8_unorm), &g_gpu.photo_view))) { fail("cannot make the photo"); return; }
            subresource_data s; s.data = g_picture->px.data(); s.row_pitch = OUT_W * 4; s.slice_pitch = s.row_pitch * OUT_H; d->update_texture_region(s, g_gpu.photo, 0); g_gpu.shown = true;
        }
        g_picture.reset();
    }
    if (g_state == ASKED) {                                 // the picture stands still from here
        g_white = g_opaque != 1;
        if (!g_white && !g_gpu.still.handle && (!d->create_resource(resource_desc(W, H, 1, 1, bd.texture.format, 1, memory_heap::default_, resource_usage::shader_resource | resource_usage::copy_dest), nullptr, resource_usage::shader_resource, &g_gpu.still) ||
            !d->create_resource_view(g_gpu.still, resource_usage::shader_resource, resource_view_desc(format_to_default_typed(bd.texture.format)), &g_gpu.still_view))) { drop_still(d); g_white = true; }
        if (!g_white) c->copy_texture_region(back, 0, nullptr, g_gpu.still, 0, nullptr);
        g_cover = true; g_cover_at = t; g_end = -1; g_state = FROZEN;
    } else if (g_state == AIMED && --g_left <= 0) {
        const uint32_t w = std::min(W, (uint32_t)(H * g_crop * OUT_W / OUT_H)), h = (uint32_t)(w * (uint64_t)OUT_H / OUT_W), l = (W - w) / 2, o = std::min(H - h, (uint32_t)((H - h) / 2 + H * g_down));
        if (g_gpu.shot.age < 0 && !start(d, c, back, bd, g_gpu.shot, subresource_box{l, o, 0, l + w, o + h, 1})) { fail("no room for the photo"); return; }
        g_state = SHOT;
    }
    if (g_cover) {
        if (t - g_cover_at > COVER_MOST || (g_end >= 0 && g_end-- == 0)) cover_off();
        else {
            const ImVec2 size = ImGui::GetIO().DisplaySize; auto *l = ImGui::GetBackgroundDrawList();       // below the text of the fine
            if (g_white) l->AddRectFilled(ImVec2(0, 0), size, 0xffe8e8e8); else l->AddImage((ImTextureID)g_gpu.still_view.handle, ImVec2(0, 0), size, ImVec2(0, 0), ImVec2(1, 1), 0xffffffff);
        }
    }
    draw_photo(t);
}
void on_gone(effect_runtime *rt) { std::lock_guard<std::recursive_mutex> g(g_m); if (g_gpu.d) drop(rt->get_device()); g_picture.reset(); cover_off(); if (g_state != NONE) g_state = FAILED; }
}  // namespace

extern "C" {
// 1: ready for photos, -1: the script is of another version
__declspec(dllexport) long long flash_hello(int v)
{
    if (v != VERSION) return -1;
    std::lock_guard<std::recursive_mutex> g(g_m); g_probe = true; return 1;
}
// What stands under the photo; the time of the photo starts here, together with the ticket
__declspec(dllexport) long long flash_info(int city, int camera, int kmh, int limit, int clock)
{
    std::lock_guard<std::recursive_mutex> g(g_m); if (g_failed) return 0;
    g_info = {std::clamp(city, 0, 2), std::clamp(camera, 0, 99), std::clamp(kmh, 0, 999), std::clamp(limit, 0, 999), std::clamp(clock, 0, 1439)}; g_at = now(); g_gpu.shown = false; g_picture.reset(); g_state = NONE; return 1;
}
__declspec(dllexport) long long flash_freeze() { std::lock_guard<std::recursive_mutex> g(g_m); if (g_failed || g_cover) return 0; g_state = ASKED; return 1; }
// The camera stands right. wait: not at once, but when the picture is good; crop: how much of the height, down: how far below the middle, in thousandths
__declspec(dllexport) long long flash_take(int wait, int crop, int down)
{
    std::lock_guard<std::recursive_mutex> g(g_m); if (g_failed) return 0;
    g_crop = std::clamp(crop, 150, 1000) / 1000.f; g_down = std::clamp(down, 0, 300) / 1000.f; g_left = wait ? SETTLE : 1; g_state = AIMED; return 1;
}
__declspec(dllexport) long long flash_state() { std::lock_guard<std::recursive_mutex> g(g_m); return g_state; }
// The camera of the game is back
__declspec(dllexport) long long flash_done() { std::lock_guard<std::recursive_mutex> g(g_m); if (g_cover) g_end = AFTER; if (g_state != SHOT) g_state = NONE; return 1; }
}

BOOL APIENTRY DllMain(HMODULE module, DWORD reason, LPVOID)
{
    if (reason == DLL_PROCESS_ATTACH) {
        wchar_t p[MAX_PATH]; const DWORD n = GetModuleFileNameW(module, p, MAX_PATH); g_dir.assign(p, n); g_dir.resize(g_dir.rfind(L'\\') + 1);
        if (!reshade::register_addon(module)) return FALSE;
        HMODULE self; GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN, (LPCWSTR)&NAME, &self);        // the script keeps the addresses
        reshade::register_event<reshade::addon_event::reshade_overlay>(on_overlay);
        reshade::register_event<reshade::addon_event::destroy_effect_runtime>(on_gone);
    } else if (reason == DLL_PROCESS_DETACH) reshade::unregister_addon(module);
    return TRUE;
}
