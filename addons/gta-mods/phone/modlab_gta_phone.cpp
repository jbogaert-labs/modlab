// ModLab phone for GTA San Andreas - The Definitive Edition: a ReShade add-on that shows an old mobile phone in the corner. P takes it out and puts it away.
// It only draws, makes its own beeps and hears the keys. What is chosen goes to the script (modlab-gta-phone.js), which does everything in the game.
// It writes nothing in the game and reads one byte: is it paused. The keys are not taken away from the game, so the player can walk and drive with the phone out.
// Put away it costs one question about one key per frame. The picture (CLEO\modlab-gta-phone.rgba) is read once, when the phone is first used.
#include <windows.h>
#include <mmsystem.h>
#define ImTextureID ImU64
#include <imgui.h>
#include <reshade.hpp>
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <string>
#include <thread>
#include <vector>
#include "letters.h"
using namespace reshade::api;

extern "C" { __declspec(dllexport) extern const char *NAME; __declspec(dllexport) extern const char *DESCRIPTION; }
const char *NAME = "ModLab phone";
const char *DESCRIPTION = "An old mobile phone: call friends, pay fines and order supplies.";

namespace {
constexpr int VERSION = 1, KEY = 'P', W = 96, H = 64;                                 // W, H: the dots of the little screen
constexpr float LCD[4] = {84.f / 480, 206.f / 1040, 396.f / 480, 414.f / 1040}, TALL = .5f, SLIDE = .22f;      // LCD: its place in the picture (picture.py); TALL: of the height of the screen
constexpr double SILENT = 3, ANSWER = 12;                                             // seconds without the script, seconds that a call may ring
constexpr uint32_t IMAGE_SIZE = 0x5ca4400;
constexpr uint32_t BUILDS[][2] = {{0x66fc70b2, 0x522bcf3}, {0x66fc8849, 0x521f62a}};   // time stamp of the game (the second is the Epic Games Store), and where it says that it is paused

const char *FRIENDS[2] = {"HOMIE 1", "HOMIE 2"};
// what the script lets the screen say (phone_show): two lines
const char *SAYS[][2] = {{"", ""}, {"ON MY WAY,", "BRO"}, {"NO ANSWER", ""}, {"CANNOT REACH", "YOU THERE"}, {"OK, LATER", ""}, {"NOT NOW", ""}};
enum { NO_ANSWER = 2, NO_SIGNAL = 3, NOT_NOW = 5 };
enum Allow { NO, YES, INDOORS, MISSION };
enum Page { OFF, MAIN, LIST, SUPPLIES, ROWS, SURE, CALL, SAY };                      // LIST: who to call; ROWS: what the script put there; SURE: the price, and yes or no

// The board: the script puts rows on a page and hears what was chosen. The money and the rules stay with the script.
constexpr int APPS = 5, ROWS_MOST = 12, SEEN = 3;                                     // SEEN: rows that fit on the screen
constexpr double SILENT_APP = 5, TAKE_FOR = 5;
struct Row { char text[16] = {}; int price = 0, kind = 0; };                          // kind: 0 only to read, 1 asks "sure?" with the price, 2 is chosen at once
struct App { Row rows[ROWS_MOST]; int n = 0, take = 0; double alive = -1e9, taken = 0; } g_apps[APPS];
struct Sheet { const char *title; int apps[2]; };
const Sheet SHEETS[] = {{"POLICE", {1, 2}}, {"WEAPONS", {3, 0}}, {"STOCK", {4, 0}}};  // 1 fines, 2 the officer, 3 weapons, 4 the labs
const char *MAIN_ROWS[] = {"CALL", "POLICE", "SUPPLIES"}, *SUPPLY_ROWS[] = {"WEAPONS", "STOCK"};
const char *ANSWERS[] = {"", "DONE", "NOT ENOUGH MONEY", "NOT NOW", "ON THE MAP"};
enum { DONE = 1, REFUSED = 3, ON_MAP = 4 };

int g_sheet = 0, g_flash = 0, g_asked_app = 0, g_asked_row = 0; double g_flash_until = 0; Row g_asked;
std::wstring g_dir; const uint8_t *g_exe = nullptr; uint32_t g_paused = 0;
std::recursive_mutex g_m;
Page g_page = OFF; int g_allow = NO, g_help[2] = {}, g_clock = 0, g_at = 0, g_who = 0, g_action = 0, g_say = 0; bool g_plain = false;
double g_tick = -1e9, g_since = 0, g_until = 0, g_slide_at = 0; float g_out = 0;      // g_out: 0 away, 1 in view
resource g_tex{0}; resource_view g_view{0}; bool g_tried = false; std::vector<uint8_t> g_px; uint32_t g_w = 0, g_h = 0;
uint8_t g_dots[H][W]; std::vector<uint8_t> g_wave[4];

double now()
{
    static const double f = [] { LARGE_INTEGER q; QueryPerformanceFrequency(&q); return 1. / (double)q.QuadPart; }();
    LARGE_INTEGER c; QueryPerformanceCounter(&c); return (double)c.QuadPart * f;
}
void note(const char *fmt, ...)
{
    static int lines = 0; if (lines >= 1000) return;
    FILE *f = _wfopen((g_dir + L"modlab-phone.log").c_str(), lines++ ? L"a" : L"w"); if (!f) return;
    SYSTEMTIME t; GetLocalTime(&t); fprintf(f, "%02d:%02d:%02d ", t.wHour, t.wMinute, t.wSecond);
    va_list a; va_start(a, fmt); vfprintf(f, fmt, a); va_end(a); fputc('\n', f); fclose(f);
}
bool paused() { return g_exe && g_exe[g_paused]; }

// ---- sounds, made here
enum { KEY_BEEP, DIAL, ANSWERED, IMPOSSIBLE, SILENCE = -1 };
struct Tone { double hz, hz2, ms, rest; };
std::vector<uint8_t> wave(const std::vector<Tone> &l, double loud)
{
    const int R = 22050; std::vector<int16_t> s;
    for (const auto &t : l) {
        const int n = (int)(R * t.ms / 1000), e = R / 250;
        for (int i = 0; i < n; ++i) {
            const double k = std::min({1., (double)i / e, (double)(n - i) / e}), x = 6.28318530718 * i / R;
            s.push_back((int16_t)(32000 * loud * k * (t.hz2 > 0 ? (sin(x * t.hz) + sin(x * t.hz2)) / 2 : sin(x * t.hz))));
        }
        s.insert(s.end(), (size_t)(R * t.rest / 1000), 0);
    }
    const uint32_t n = (uint32_t)s.size() * 2, h[11] = {0x46464952, 36 + n, 0x45564157, 0x20746d66, 16, 0x00010001, (uint32_t)R, (uint32_t)R * 2, 0x00100002, 0x61746164, n};
    std::vector<uint8_t> b(44 + n); memcpy(b.data(), h, 44); memcpy(b.data() + 44, s.data(), n); return b;
}
void make_sounds()
{
    std::vector<Tone> dial; const double low[] = {697, 770, 852}, high[] = {1209, 1336, 1477};
    for (int i : {3, 1, 5, 2, 7, 4}) dial.push_back({low[i / 3], high[i % 3], 70, 45});
    dial.push_back({0, 0, 1, 350}); for (int i = 0; i < 3; ++i) dial.push_back({425, 0, 900, 1500});
    g_wave[KEY_BEEP] = wave({{1450, 0, 38, 5}}, .10); g_wave[DIAL] = wave(dial, .12);
    g_wave[ANSWERED] = wave({{900, 0, 25, 20}, {620, 0, 25, 5}}, .12); g_wave[IMPOSSIBLE] = wave({{425, 0, 180, 120}, {425, 0, 180, 120}, {425, 0, 180, 20}}, .10);
}
std::mutex g_card; std::atomic<int> g_turn{0};              // the sound card does one thing at a time, and only what was asked last
void play(int i)                                            // on a thread of its own: opening the sound card may take a moment
{
    std::thread([i, turn = ++g_turn] {
        std::lock_guard<std::mutex> g(g_card); if (turn != g_turn) return;
        PlaySoundW(i < 0 ? nullptr : (LPCWSTR)g_wave[i].data(), nullptr, i < 0 ? 0 : SND_MEMORY | SND_ASYNC | SND_NODEFAULT);
    }).detach();
}

// ---- the picture
bool read_picture()
{
    FILE *f = _wfopen((g_dir + L"CLEO\\modlab-gta-phone.rgba").c_str(), L"rb"); if (!f) return false;
    uint32_t q[2] = {}; bool ok = fread(q, 4, 2, f) == 2 && q[0] >= 16 && q[1] >= 16 && q[0] <= 2048 && q[1] <= 2048;
    if (ok) { g_w = q[0]; g_h = q[1]; g_px.resize((size_t)g_w * g_h * 4); ok = fread(g_px.data(), 1, g_px.size(), f) == g_px.size(); }
    fclose(f); return ok;
}
void make(device *d)
{
    if (g_tried) return;
    g_tried = true; if (!read_picture()) { note("no picture"); return; }
    const format f = format::r8g8b8a8_unorm;
    if (!d->create_resource(resource_desc(g_w, g_h, 1, 1, f, 1, memory_heap::default_, resource_usage::shader_resource | resource_usage::copy_dest), nullptr, resource_usage::shader_resource, &g_tex)) { note("cannot make the picture"); return; }
    if (!d->create_resource_view(g_tex, resource_usage::shader_resource, resource_view_desc(f), &g_view)) { d->destroy_resource(g_tex); g_tex = {0}; g_view = {0}; note("cannot show the picture"); return; }
    subresource_data s; s.data = g_px.data(); s.row_pitch = g_w * 4; s.slice_pitch = s.row_pitch * g_h;
    d->update_texture_region(s, g_tex, 0); std::vector<uint8_t>().swap(g_px);
}
void on_gone(effect_runtime *rt)
{
    std::lock_guard<std::recursive_mutex> g(g_m); device *d = rt->get_device();
    if (g_view.handle) d->destroy_resource_view(g_view);
    if (g_tex.handle) d->destroy_resource(g_tex);
    g_tex = {0}; g_view = {0}; g_tried = false; g_page = OFF; g_out = 0;
}

// ---- the little screen
void dot(int x, int y, bool on) { if (x >= 0 && y >= 0 && x < W && y < H) g_dots[y][x] = on; }
void bar(int x, int y, int w, int h) { for (int j = 0; j < h; ++j) for (int i = 0; i < w; ++i) dot(x + i, y + j, true); }
void text(int x, int y, const char *s, bool inside = false)
{
    for (; *s; ++s, x += 6)
        if (const char *const *l = letter(*s)) for (int j = 0; j < 7; ++j) for (int i = 0; i < 5; ++i) if (l[j][i] == '#') dot(x + i, y + j, !inside);
}
void middle(int y, const char *s) { text((W - 6 * (int)strlen(s) + 1) / 2, y, s); }
void line(int n, const char *s, bool at) { const int y = 21 + 12 * n; if (at) bar(0, y - 2, W, 11); text(4, y, s, at); }
struct Shown { int app, row; const Row *r; };
std::vector<Shown> rows()
{
    std::vector<Shown> l; const double t = now();
    for (int a : SHEETS[g_sheet].apps) if (a && t - g_apps[a].alive < SILENT_APP) for (int i = 0; i < g_apps[a].n; ++i) l.push_back({a, i, &g_apps[a].rows[i]});
    return l;
}
std::string money(int v)
{
    const std::string d = std::to_string(std::max(0, v)); std::string s = "$"; const int l = (int)d.size();
    for (int i = 0; i < l; ++i) { s += d[i]; if ((l - i) % 3 == 1 && i < l - 1) s += ','; }
    return s;
}
void list(const char *title, const std::vector<std::string> &l, int at)      // three at a time, with a mark where there is more
{
    text(1, 11, title); const int n = (int)l.size(), top = std::clamp(at - 1, 0, std::max(0, n - SEEN));
    for (int i = 0; i < SEEN && top + i < n; ++i) line(i, l[top + i].c_str(), top + i == at);
    if (top > 0) for (int i = 0; i < 3; ++i) bar(90 - i, 12 + i, 1 + 2 * i, 1);
    if (top + SEEN < n) for (int i = 0; i < 3; ++i) bar(90 - i, 17 - i, 1 + 2 * i, 1);
}
int count() { return g_page == MAIN ? 3 : g_page == LIST || g_page == SUPPLIES ? 2 : g_page == ROWS ? (int)rows().size() : 0; }
bool menu_page() { return g_page != OFF && g_page != CALL && g_page != SAY; }
void screen(double t)
{
    memset(g_dots, 0, sizeof g_dots); char b[24]; const char *title = SHEETS[g_sheet].title;
    const int bars = g_allow == INDOORS ? 0 : 4; for (int i = 0; i < 4; ++i) if (i < bars) bar(1 + 3 * i, 6 - 2 * i, 2, 1 + 2 * i); else bar(1 + 3 * i, 6, 2, 1);
    snprintf(b, sizeof b, "%02d:%02d", g_clock / 60 % 24, g_clock % 60); text(W / 2 - 14, 0, b);
    bar(84, 0, 10, 1); bar(84, 6, 10, 1); bar(83, 0, 1, 7); bar(94, 0, 1, 7); bar(95, 2, 1, 3); bar(85, 2, 7, 3);      // the battery
    for (int x = 0; x < W; x += 2) dot(x, 9, true);
    if (g_page == MAIN) list("MENU", {MAIN_ROWS, MAIN_ROWS + 3}, g_at);
    if (g_page == SUPPLIES) list("SUPPLIES", {SUPPLY_ROWS, SUPPLY_ROWS + 2}, g_at);
    if (g_page == LIST) { std::vector<std::string> l; for (int i = 0; i < 2; ++i) l.push_back(std::string(FRIENDS[i]) + (!g_help[i] ? "" : g_help[i] == 2 ? ": LEAVE" : " ...")); list("CALL:", l, g_at); }
    if (g_page == ROWS) {
        const auto l = rows(); g_at = std::clamp(g_at, 0, std::max(0, (int)l.size() - 1)); std::vector<std::string> n; for (const auto &q : l) n.push_back(q.r->text);
        if (t < g_flash_until || l.empty()) { text(1, 11, title); middle(32, l.empty() && t >= g_flash_until ? "NOTHING HERE" : ANSWERS[g_flash]); } else list(title, n, g_at);
    }
    if (g_page == SURE) { text(1, 11, title); middle(22, g_asked.text); middle(34, money(g_asked.price).c_str()); middle(45, "SURE?"); }
    if (menu_page()) { const bool sure = g_page == SURE, first = g_page == MAIN; text(1, 56, sure ? "ENTER YES" : "ENTER"); text(first ? 65 : sure ? 71 : 41, 56, first ? "P OFF" : sure ? "BACK" : "BACKSPACE"); }
    if (g_page == CALL) { middle(20, "CALLING"); middle(32, FRIENDS[g_who]); const int n = (int)((t - g_since) * 3) % 4; for (int i = 0; i < n; ++i) bar(41 + 6 * i, 46, 3, 3); }
    if (g_page == SAY) { if (!g_plain) text(1, 11, FRIENDS[g_who]); middle(27, SAYS[g_say][0]); middle(38, SAYS[g_say][1]); }
}

// ---- what happens
void away(const char *why) { if (g_page != OFF) { note("away: %s", why); if (g_page == CALL) play(SILENCE); } g_page = OFF; }
void say(int n, double seconds, bool plain) { g_page = SAY; g_say = n; g_plain = plain; g_until = now() + seconds; }
bool menu_open()
{
    static FARPROC p = nullptr; static double at = -1e9;
    if (!p && now() - at > 5) { at = now(); if (HMODULE m = GetModuleHandleW(L"modlab_gta_menu.addon64")) p = GetProcAddress(m, "modlab_menu_open"); }
    return p && ((int (*)())(void *)p)() != 0;
}
void open(Page p, int at) { g_page = p; g_at = at; g_flash_until = 0; }
void take_out(effect_runtime *rt)
{
    make(rt->get_device()); g_at = 0; g_action = 0; g_flash_until = 0; note("taken out");
    if (g_allow == YES) { g_page = MAIN; play(KEY_BEEP); } else { play(IMPOSSIBLE); say(g_allow == INDOORS ? NO_SIGNAL : NOT_NOW, 2, true); }
}
void back()
{
    play(KEY_BEEP); g_flash_until = 0;
    if (g_page == MAIN) away("backspace"); else if (g_page == LIST) open(MAIN, 0); else if (g_page == SUPPLIES) open(MAIN, 2);
    else if (g_page == SURE) g_page = ROWS; else if (g_sheet) open(SUPPLIES, g_sheet - 1); else open(MAIN, 1);
}
void take(double t) { App &a = g_apps[g_asked_app]; a.take = g_asked_row + 1; a.taken = t; }
void enter(double t)
{
    if (g_page == LIST) { g_who = g_at; g_action = 10 * (g_who + 1) + (g_help[g_who] ? 3 : 1); note("chosen: %s %s", FRIENDS[g_who], g_help[g_who] ? "send away" : "come"); g_page = CALL; g_since = t; play(DIAL); return; }
    if (g_page == ROWS) {
        const auto l = rows(); if (t < g_flash_until) { g_flash_until = 0; return; }
        if (g_at >= (int)l.size() || !l[g_at].r->kind) { play(IMPOSSIBLE); return; }
        play(KEY_BEEP); g_asked = *l[g_at].r; g_asked_app = l[g_at].app; g_asked_row = l[g_at].row; if (g_asked.kind == 1) g_page = SURE; else take(t);
        return;
    }
    if (g_page == SURE) {                                   // only if it is still the same thing for the same price
        const App &a = g_apps[g_asked_app]; g_page = ROWS;
        const bool same = t - a.alive < SILENT_APP && g_asked_row < a.n && a.rows[g_asked_row].kind == 1 && a.rows[g_asked_row].price == g_asked.price && !strcmp(a.rows[g_asked_row].text, g_asked.text);
        if (!same) { play(IMPOSSIBLE); g_flash = REFUSED; g_flash_until = t + 2; return; }
        play(KEY_BEEP); take(t); note("chosen: %s, %d", g_asked.text, g_asked.price); return;
    }
    play(KEY_BEEP);
    if (g_page == SUPPLIES) { g_sheet = 1 + g_at; open(ROWS, 0); }
    else if (g_page == MAIN) { if (g_at == 0) open(LIST, 0); else if (g_at == 2) open(SUPPLIES, 0); else { g_sheet = 0; open(ROWS, 0); } }
}
void draw(double t)
{
    const ImVec2 size = ImGui::GetIO().DisplaySize; if (size.x < 100 || size.y < 100) return;
    if (g_page != OFF) screen(t);                           // on its way out it shows what it showed
    const float h = size.y * TALL, w = h * 480 / 1040, e = 1 - (1 - g_out) * (1 - g_out), x = size.x - w - size.y * .035f, y = size.y - e * (h + size.y * .02f);
    const float lx = x + LCD[0] * w, ly = y + LCD[1] * h, p = (LCD[2] - LCD[0]) * w / (W + 4), q = (LCD[3] - LCD[1]) * h / (H + 4);
    auto *l = ImGui::GetForegroundDrawList();
    if (g_view.handle) l->AddImage((ImTextureID)g_view.handle, ImVec2(x, y), ImVec2(x + w, y + h), ImVec2(0, 0), ImVec2(1, 1), 0xffffffff);
    else { l->AddRectFilled(ImVec2(x, y), ImVec2(x + w, y + h), 0xff30201c); l->AddRectFilled(ImVec2(lx, ly), ImVec2(x + LCD[2] * w, y + LCD[3] * h), 0xff58ac92); }
    for (int j = 0; j < H; ++j) for (int i = 0; i < W;) {   // neighbours in one piece
        if (!g_dots[j][i]) { ++i; continue; }
        int k = i; while (k < W && g_dots[j][k]) ++k;
        l->AddRectFilled(ImVec2(lx + (i + 2) * p, ly + (j + 2) * q), ImVec2(lx + (k + 2) * p, ly + (j + 3) * q), 0xf01c2c1e); i = k;
    }
}
void on_overlay(effect_runtime *rt)
{
    const bool key = rt->is_key_pressed(KEY); std::lock_guard<std::recursive_mutex> g(g_m);
    const double t = now(), d = std::min(.1, t - g_slide_at); g_slide_at = t;
    if ((g_page == OFF && g_out <= 0 && !key) || paused()) return;       // paused: it stays in his hand, out of sight
    if (g_page != OFF) {
        if (t - g_tick > SILENT) away("the script is silent"); else if (g_allow == NO) away("not now"); else if (menu_open()) away("a menu is open");
        else if (g_page == SAY && t > g_until) away("done"); else if (g_page == CALL && t - g_since > ANSWER) { play(IMPOSSIBLE); say(NO_ANSWER, 2, true); }
        else if (menu_page() && g_allow != YES) say(g_allow == INDOORS ? NO_SIGNAL : NOT_NOW, 2, true);
    }
    if (key) {
        if (g_page != OFF) { g_action = g_page == CALL && !g_action ? 99 : g_action == 99 ? 99 : 0; play(KEY_BEEP); away("P"); }      // 99: he hangs up
        else if (t - g_tick < SILENT && g_allow != NO && !menu_open() && !rt->is_key_down(VK_CONTROL) && !rt->is_key_down(VK_MENU)) take_out(rt);
    } else if (menu_page()) {
        const bool up = rt->is_key_pressed(VK_UP), down = rt->is_key_pressed(VK_DOWN); const int n = count();
        if ((up || down) && n > 1) { g_at = (g_at + (down ? 1 : n - 1)) % n; play(KEY_BEEP); }
        if (rt->is_key_pressed(VK_BACK)) back(); else if (rt->is_key_pressed(VK_RETURN)) enter(t);
    }
    g_out = std::clamp(g_out + (float)(g_page != OFF ? d : -d) / SLIDE, 0.f, 1.f); if (g_out > 0) draw(t);
}
App *app_of(int app) { return app < 1 || app >= APPS ? nullptr : &g_apps[app]; }
}  // namespace

extern "C" {
__declspec(dllexport) int phone_hello(int v) { return v == VERSION ? 1 : -1; }
// The script tells every step what is so. allow: 0 no phone, 1 yes, 2 inside a building, 3 in a mission. help: for each friend 1 or 4 times: 0 he is not here, 1 on his way, 2 there. clock: minutes since midnight.
// Answer: is it out (1), + 256 * what was chosen: 10 * (friend + 1) + 1 come and help, 3 go away; 99 he hung up. That is told once.
__declspec(dllexport) int phone_tick(int allow, int help, int clock)
{
    std::lock_guard<std::recursive_mutex> g(g_m); g_tick = now(); g_allow = allow; g_clock = clock; for (int i = 0; i < 2; ++i) g_help[i] = help >> (2 * i) & 3;
    const int a = g_action; g_action = 0; return (g_page != OFF) + 256 * a;
}
// what the other side says, for so many milliseconds; possible: he answered, otherwise the tone that it did not work
__declspec(dllexport) int phone_show(int n, int ms, int possible)
{
    std::lock_guard<std::recursive_mutex> g(g_m); if (g_page == OFF || n < 1 || n >= (int)(sizeof SAYS / sizeof *SAYS)) return 0;
    play(possible ? ANSWERED : IMPOSSIBLE); say(n, ms / 1000., !possible); return 1;
}
__declspec(dllexport) int phone_away() { std::lock_guard<std::recursive_mutex> g(g_m); away("the script"); return 1; }
// ---- the board
__declspec(dllexport) int phone_alive(int app) { std::lock_guard<std::recursive_mutex> g(g_m); App *a = app_of(app); if (a) a->alive = now(); return a != nullptr; }
// row -1 clears the page
__declspec(dllexport) int phone_row(int app, int row, int price, int kind)
{
    std::lock_guard<std::recursive_mutex> g(g_m); App *a = app_of(app); if (!a) return 0;
    a->alive = now(); if (row == -1) { a->n = 0; return 1; }
    if (row < 0 || row >= ROWS_MOST || kind < 0 || kind > 2) return 0;
    a->rows[row] = {}; a->rows[row].price = price; a->rows[row].kind = kind; a->n = std::max(a->n, row + 1); return 1;
}
// four letters of a row, the first in the lowest byte; at most 15 in all
__declspec(dllexport) int phone_text(int app, int row, int part, int chars)
{
    std::lock_guard<std::recursive_mutex> g(g_m); App *a = app_of(app); if (!a || row < 0 || row >= a->n || part < 0 || part > 3) return 0;
    for (int i = 0; i < 4 && part * 4 + i < 15; ++i) { char c = (char)((unsigned)chars >> 8 * i & 255); if (c >= 'a' && c <= 'z') c -= 32; a->rows[row].text[part * 4 + i] = c && !letter(c) ? ' ' : c; }
    return 1;
}
// what was chosen, row + 1; told once, and forgotten when nobody asks
__declspec(dllexport) int phone_take(int app) { std::lock_guard<std::recursive_mutex> g(g_m); App *a = app_of(app); if (!a) return 0; const int v = now() - a->taken < TAKE_FOR ? a->take : 0; a->take = 0; return v; }
__declspec(dllexport) int phone_answer(int app, int code, int ms)
{
    std::lock_guard<std::recursive_mutex> g(g_m); const auto &s = SHEETS[g_sheet].apps;
    if (!app_of(app) || code < 1 || code >= (int)(sizeof ANSWERS / sizeof *ANSWERS) || g_page != ROWS || std::find(std::begin(s), std::end(s), app) == std::end(s)) return 0;
    g_flash = code; g_flash_until = now() + std::clamp(ms, 500, 6000) / 1000.; play(code == DONE || code == ON_MAP ? ANSWERED : IMPOSSIBLE); return 1;
}
__declspec(dllexport) const uint8_t *phone_dots() { return &g_dots[0][0]; }           // for the test
}

BOOL APIENTRY DllMain(HMODULE module, DWORD reason, LPVOID)
{
    if (reason == DLL_PROCESS_ATTACH) {
        wchar_t p[MAX_PATH]; GetModuleFileNameW(module, p, MAX_PATH); g_dir = p; g_dir.resize(g_dir.find_last_of(L'\\') + 1);
        DisableThreadLibraryCalls(module); if (!reshade::register_addon(module)) return FALSE;
        const auto *e = (const uint8_t *)GetModuleHandleW(nullptr); const auto *n = (const IMAGE_NT_HEADERS64 *)(e + ((const IMAGE_DOS_HEADER *)e)->e_lfanew);
        for (const auto &b : BUILDS) if (n->FileHeader.TimeDateStamp == b[0] && n->OptionalHeader.SizeOfImage == IMAGE_SIZE) { g_exe = e; g_paused = b[1]; }
        make_sounds(); note("ModLab phone %d: loaded", VERSION);
        reshade::register_event<reshade::addon_event::reshade_overlay>(on_overlay); reshade::register_event<reshade::addon_event::destroy_effect_runtime>(on_gone);
    } else if (reason == DLL_PROCESS_DETACH) reshade::unregister_addon(module);
    return TRUE;
}
