// ModLab Wheel: drives a game of ModLab with a real steering wheel, on this PC or on another one over the network.
// The wheel is read here (device.h) and goes to the game as small packets (protocol.h); the game answers with what the tyres do,
// and this program turns that into force feedback (feedback.h). For every other game the wheel becomes an Xbox controller (pad.h).
// Nothing is installed and no administrator rights are needed; only the Xbox controller needs a driver, ViGEmBus.
// Settings: %APPDATA%\ModLab\wheel.ini. This file is only the window; the work is done in worker.h.
#include "worker.h"
#include <commctrl.h>
#include <shlobj.h>
#include "texts.h"
#include "version.h"

namespace {
enum Id { SET_UP = 100, HERE, ELSEWHERE, ADDRESS, WHEEL_DEGREES, GAME_DEGREES, FORCE_ON, STRENGTH, SHAKE, DAMPER, LANGUAGE, EVERY, DEAD,
          STATE = 200, NAME, METERS, HINT, L_WHEEL_DEGREES, L_GAME_DEGREES, V_GAME_DEGREES, L_STRENGTH, V_STRENGTH, L_SHAKE, V_SHAKE, L_DAMPER, V_DAMPER, FORCE_STATE,
          G_WHEEL, G_GAME, G_STEERING, G_FORCE, L_DEAD, V_DEAD, STEP_TEXT = 300, STEP_SEEN, STEP_NEXT, STEP_CANCEL };
constexpr int WIDTH = 540, HEIGHT = 664;
HINSTANCE g_self;
HWND g_window, g_steps;
HFONT g_font, g_bold;
int g_dpi = 96, g_lang = 1;
bool g_filling = false, g_testing = false;
Worker *g_work;
Status g_now;
std::wstring g_file;

int px(int v) { return MulDiv(v, g_dpi, 96); }
std::wstring wide(const std::string &s) { wchar_t w[1024] = L""; MultiByteToWideChar(CP_UTF8, 0, s.c_str(), -1, w, 1024); return w; }
std::wstring T(Text t) { return wide(TEXT[t][g_lang]); }
HWND item(int id) { return GetDlgItem(g_window, id); }
void say(HWND h, const std::wstring &s)         // only when it changes: no flicker, and a screen reader is not told twice
{
    wchar_t old[1024]; GetWindowTextW(h, old, 1024);
    if (s != old) SetWindowTextW(h, s.c_str());
}

// ---- settings
std::string get(const char *section, const char *key)
{
    wchar_t v[512]; GetPrivateProfileStringW(wide(section).c_str(), wide(key).c_str(), L"", v, 512, g_file.c_str());
    return utf8(v);
}
void put(const char *section, const char *key, const std::string &v) { WritePrivateProfileStringW(wide(section).c_str(), wide(key).c_str(), wide(v).c_str(), g_file.c_str()); }
int number(const char *section, const char *key, int normal, int low, int high)
{
    const std::string s = get(section, key); char *end; const long v = strtol(s.c_str(), &end, 10);
    return s.empty() || *end ? normal : (int)std::max((long)low, std::min((long)high, v));
}
void save(const Settings &s)
{
    const auto axis = [](const char *name, const setup::Axis &a) { char b[128]; snprintf(b, sizeof b, "%s %d %.4f %.4f", a.id.c_str(), a.n, a.rest, a.full); put("axes", name, a.id.empty() ? "" : b); };
    axis("steer", s.axes.steer); axis("gas", s.axes.gas); axis("brake", s.axes.brake);
    const auto button = [](const char *name, const setup::Button &b) { put("axes", name, b.id.empty() ? "" : b.id + " " + std::to_string(b.n)); };
    button("handbrake", s.axes.hand); button("gear_up", s.axes.up); button("gear_down", s.axes.down);
    put("game", "xbox", s.pad ? "1" : "0"); put("game", "dead_zone", std::to_string(s.dead));
    put("game", "elsewhere", s.elsewhere ? "1" : "0"); put("game", "address", s.address);
    put("wheel", "degrees", std::to_string(s.wheel_degrees)); put("wheel", "full_lock", std::to_string(s.game_degrees));
    put("force", "on", s.force ? "1" : "0"); put("force", "flipped", s.flipped ? "1" : "0");
    put("force", "strength", std::to_string(s.strength)); put("force", "shake", std::to_string(s.shake)); put("force", "damper", std::to_string(s.damper));
    put("window", "language", g_lang ? "en" : "nl");
}
Settings load()
{
    Settings s, normal;
    const auto axis = [](const char *name, setup::Axis &a) {
        char id[64]; setup::Axis x;
        if (sscanf(get("axes", name).c_str(), "%63s %d %f %f", id, &x.n, &x.rest, &x.full) == 4) { x.id = id; if (setup::usable(x)) a = x; }
    };
    axis("steer", s.axes.steer); axis("gas", s.axes.gas); axis("brake", s.axes.brake);
    const auto button = [](const char *name, setup::Button &b) { char id[64]; int n; if (sscanf(get("axes", name).c_str(), "%63s %d", id, &n) == 2) b = {id, n}; };
    button("handbrake", s.axes.hand); button("gear_up", s.axes.up); button("gear_down", s.axes.down);
    s.pad = number("game", "xbox", 0, 0, 1); s.dead = number("game", "dead_zone", normal.dead, 0, 40);
    s.elsewhere = number("game", "elsewhere", 0, 0, 1); if (const std::string a = get("game", "address"); !a.empty()) s.address = a;
    s.wheel_degrees = number("wheel", "degrees", normal.wheel_degrees, 90, 2880); s.game_degrees = number("wheel", "full_lock", normal.game_degrees, 90, 2880);
    s.force = FORCE_FEEDBACK && number("force", "on", 0, 0, 1); s.flipped = number("force", "flipped", 0, 0, 1);
    s.strength = number("force", "strength", normal.strength, 5, 100); s.shake = number("force", "shake", normal.shake, 0, 100); s.damper = number("force", "damper", normal.damper, 0, 100);
    const std::string l = get("window", "language");
    g_lang = l == "nl" ? 0 : l == "en" ? 1 : PRIMARYLANGID(GetUserDefaultUILanguage()) != LANG_DUTCH;
    return s;
}

// ---- the window
HWND make(HWND to, const wchar_t *what, int id, DWORD style, int x, int y, int w, int h, HFONT font = nullptr)
{
    HWND c = CreateWindowExW(!wcscmp(what, L"EDIT") ? WS_EX_CLIENTEDGE : 0, what, L"", WS_CHILD | WS_VISIBLE | style, px(x), px(y), px(w), px(h), to, (HMENU)(INT_PTR)id, g_self, nullptr);
    SendMessageW(c, WM_SETFONT, (WPARAM)(font ? font : g_font), 0);
    return c;
}
void slider(int id, int label, int y, int low, int high, int page)
{
    make(g_window, L"STATIC", label, 0, 28, y + 4, 176, 18);
    HWND h = make(g_window, TRACKBAR_CLASSW, id, WS_TABSTOP | TBS_NOTICKS, 204, y, 232, 26);
    SendMessageW(h, TBM_SETRANGE, TRUE, MAKELPARAM(low, high)); SendMessageW(h, TBM_SETPAGESIZE, 0, page);
    make(g_window, L"STATIC", label + 1, SS_RIGHT, 440, y + 4, 60, 18);
}
void build()
{
    make(g_window, L"STATIC", STATE, SS_NOPREFIX, 16, 12, 508, 38, g_bold);
    make(g_window, L"BUTTON", G_WHEEL, BS_GROUPBOX, 12, 52, 516, 142);
    make(g_window, L"STATIC", NAME, SS_NOPREFIX | SS_ENDELLIPSIS, 28, 80, 350, 18); make(g_window, L"BUTTON", SET_UP, WS_TABSTOP, 392, 74, 120, 28);
    make(g_window, L"ModLabMeters", METERS, 0, 28, 108, 484, 78);
    make(g_window, L"BUTTON", G_GAME, BS_GROUPBOX, 12, 200, 516, 122);
    make(g_window, L"BUTTON", HERE, WS_TABSTOP | WS_GROUP | BS_AUTORADIOBUTTON, 28, 220, 300, 22);
    make(g_window, L"BUTTON", ELSEWHERE, BS_AUTORADIOBUTTON, 28, 244, 268, 22); make(g_window, L"BUTTON", EVERY, BS_AUTORADIOBUTTON, 28, 268, 484, 22);
    make(g_window, L"EDIT", ADDRESS, WS_TABSTOP | WS_GROUP | ES_AUTOHSCROLL, 300, 243, 140, 24);
    make(g_window, L"STATIC", HINT, 0, 28, 296, 484, 18);
    make(g_window, L"BUTTON", G_STEERING, BS_GROUPBOX, 12, 328, 516, 112);
    make(g_window, L"STATIC", L_WHEEL_DEGREES, 0, 28, 352, 260, 18); make(g_window, L"EDIT", WHEEL_DEGREES, WS_TABSTOP | ES_NUMBER | ES_RIGHT, 300, 349, 60, 24);
    slider(GAME_DEGREES, L_GAME_DEGREES, 378, 18, 90, 9); slider(DEAD, L_DEAD, 406, 0, 40, 5);
    make(g_window, L"BUTTON", G_FORCE, BS_GROUPBOX, 12, 446, 516, 174);
    make(g_window, L"BUTTON", FORCE_ON, WS_TABSTOP | BS_CHECKBOX, 28, 466, 120, 22);
    slider(STRENGTH, L_STRENGTH, 492, 5, 100, 5); slider(SHAKE, L_SHAKE, 520, 0, 100, 10); slider(DAMPER, L_DAMPER, 548, 0, 100, 10);
    make(g_window, L"STATIC", FORCE_STATE, SS_NOPREFIX, 28, 578, 484, 36);
    make(g_window, L"BUTTON", LANGUAGE, WS_TABSTOP, 408, 628, 120, 26);
}
void values()                                   // what stands behind the sliders
{
    const auto at = [](int id) { return (int)SendMessageW(item(id), TBM_GETPOS, 0, 0); };
    say(item(V_GAME_DEGREES), std::to_wstring(at(GAME_DEGREES) * 10) + L"\u00b0");
    for (int id : {STRENGTH, SHAKE, DAMPER, DEAD}) say(item(id == DEAD ? V_DEAD : id == STRENGTH ? V_STRENGTH : id == SHAKE ? V_SHAKE : V_DAMPER), std::to_wstring(at(id)) + L"%");
}
void usable()                                   // only what does something in the chosen game
{
    const bool pad = IsDlgButtonChecked(g_window, EVERY);
    EnableWindow(item(ADDRESS), IsDlgButtonChecked(g_window, ELSEWHERE)); EnableWindow(item(DEAD), pad);
    for (int id : {STRENGTH, SHAKE, DAMPER}) EnableWindow(item(id), FORCE_FEEDBACK && !pad);
}
void words()
{
    const struct { int id; Text t; } all[] = {{G_WHEEL, T_G_WHEEL}, {SET_UP, T_SET_UP}, {G_GAME, T_G_GAME}, {HERE, T_HERE}, {ELSEWHERE, T_ELSEWHERE}, {HINT, IsDlgButtonChecked(g_window, EVERY) ? T_EVERY_HINT : T_ADDRESS_HINT}, {EVERY, T_EVERY}, {L_DEAD, T_DEAD},
        {G_STEERING, T_G_STEERING}, {L_WHEEL_DEGREES, T_WHEEL_DEGREES}, {L_GAME_DEGREES, T_GAME_DEGREES}, {G_FORCE, T_G_FORCE}, {FORCE_ON, T_FORCE_ON},
        {L_STRENGTH, T_STRENGTH}, {L_SHAKE, T_SHAKE}, {L_DAMPER, T_DAMPER}, {LANGUAGE, T_LANGUAGE}};
    for (auto &a : all) say(item(a.id), T(a.t));
    SetWindowTextW(g_window, (T(T_TITLE) + L" " VERSION_TEXT).c_str());
    InvalidateRect(item(METERS), nullptr, TRUE);
}
void fill(const Settings &s)
{
    g_filling = true;
    for (int id : {HERE, ELSEWHERE, EVERY}) CheckDlgButton(g_window, id, id == (s.pad ? EVERY : s.elsewhere ? ELSEWHERE : HERE) ? BST_CHECKED : BST_UNCHECKED);
    say(item(ADDRESS), wide(s.address));  say(item(WHEEL_DEGREES), std::to_wstring(s.wheel_degrees));
    SendMessageW(item(GAME_DEGREES), TBM_SETPOS, TRUE, s.game_degrees / 10);
    SendMessageW(item(STRENGTH), TBM_SETPOS, TRUE, s.strength); SendMessageW(item(SHAKE), TBM_SETPOS, TRUE, s.shake); SendMessageW(item(DAMPER), TBM_SETPOS, TRUE, s.damper);
    SendMessageW(item(DEAD), TBM_SETPOS, TRUE, s.dead);
    values(); usable();
    g_filling = false;
}
void taken()                                    // the window changed: tell the worker
{
    if (g_filling || !g_work) return;
    const bool pad = IsDlgButtonChecked(g_window, EVERY), elsewhere = pad ? g_work->settings().elsewhere : (bool)IsDlgButtonChecked(g_window, ELSEWHERE);     // comes back after another game
    wchar_t a[64]; GetWindowTextW(item(ADDRESS), a, 64);
    std::string address = utf8(a); address.erase(std::remove_if(address.begin(), address.end(), [](char c) { return c == ' ' || c == '\t'; }), address.end());
    const int degrees = (int)GetDlgItemInt(g_window, WHEEL_DEGREES, nullptr, FALSE);
    const auto at = [](int id) { return (int)SendMessageW(item(id), TBM_GETPOS, 0, 0); };
    const int lock = at(GAME_DEGREES) * 10, strength = at(STRENGTH), shake = at(SHAKE), damper = at(DAMPER), dead = at(DEAD);
    values(); usable(); say(item(HINT), T(pad ? T_EVERY_HINT : T_ADDRESS_HINT));
    g_work->apply([&](Settings &s) {
        s.pad = pad; s.dead = dead; s.elsewhere = elsewhere; s.address = address; if (degrees >= 90 && degrees <= 2880) s.wheel_degrees = degrees;
        s.game_degrees = lock; s.strength = strength; s.shake = shake; s.damper = damper;
    });
}
void show()                                     // 20 times a second: how it is going
{
    const Status s = g_work->status();
    const bool pad = g_work->settings().pad;
    const Text t = state_text(s, pad);
    std::wstring line = T(t);
    if (t == T_WHEEL && s.trip > 0) { wchar_t b[32]; swprintf(b, 32, L"  (%.1f ms)", s.trip); line += b; }
    say(item(STATE), line);
    say(item(NAME), s.wheel.empty() ? T(T_NOTHING_FOUND) : wide(s.wheel));
    EnableWindow(item(SET_UP), s.any);
    const bool can = s.set_up && s.plugged, on = !pad && s.force == Force::ON && g_work->settings().force;
    EnableWindow(item(FORCE_ON), FORCE_FEEDBACK && !pad && can && s.force != Force::BUSY);
    CheckDlgButton(g_window, FORCE_ON, on || s.force == Force::BUSY ? BST_CHECKED : BST_UNCHECKED);
    say(item(FORCE_STATE), T(!FORCE_FEEDBACK ? T_FORCE_LATER : pad ? T_FORCE_GAME : s.force == Force::BUSY ? T_FORCE_BUSY : on ? T_FORCE_GOOD : s.force == Force::STILL ? T_FORCE_STILL : s.force == Force::ROLLS ? T_FORCE_ROLLS : s.force == Force::NONE ? T_FORCE_NONE : s.force == Force::FAILED ? T_FORCE_FAILED : T_FORCE_OFF));
    if (g_testing && s.force != Force::BUSY) { g_testing = false; save(g_work->settings()); }
    g_now = s;
    InvalidateRect(item(METERS), nullptr, FALSE);
    if (g_steps) {
        const Text step = s.step == setup::REST ? T_S_REST : s.step == setup::STEER ? T_S_STEER : s.step == setup::GAS ? T_S_GAS : s.step == setup::BRAKE ? T_S_BRAKE : s.step == setup::HAND ? T_S_HAND : s.step == setup::UP ? T_S_UP : s.step == setup::DOWN ? T_S_DOWN : T_S_DONE;
        const setup::Setup r = g_work->result();
        const bool asks = s.step == setup::HAND || s.step == setup::UP || s.step == setup::DOWN, button = asks && (s.step == setup::HAND ? r.hand : s.step == setup::UP ? r.up : r.down).n >= 0;
        say(GetDlgItem(g_steps, STEP_TEXT), T(step));
        say(GetDlgItem(g_steps, STEP_SEEN), button || (s.found && s.step != setup::REST && !asks && s.step != setup::DONE) ? T(T_S_SEEN) : L"");
        say(GetDlgItem(g_steps, STEP_NEXT), T(s.step == setup::DONE ? T_FINISH : asks && !button ? T_SKIP : T_NEXT));
        EnableWindow(GetDlgItem(g_steps, STEP_NEXT), s.found || s.step == setup::DONE);
    }
}

LRESULT CALLBACK on_meters(HWND h, UINT m, WPARAM w, LPARAM l)
{
    if (m == WM_ERASEBKGND) return 1;
    if (m != WM_PAINT) return DefWindowProcW(h, m, w, l);
    PAINTSTRUCT p; HDC to = BeginPaint(h, &p); RECT r; GetClientRect(h, &r);
    HDC d = CreateCompatibleDC(to); HBITMAP bm = CreateCompatibleBitmap(to, r.right, r.bottom); HGDIOBJ old = SelectObject(d, bm);
    FillRect(d, &r, GetSysColorBrush(COLOR_BTNFACE)); SelectObject(d, g_font); SetBkMode(d, TRANSPARENT); SetTextColor(d, GetSysColor(COLOR_WINDOWTEXT));
    HBRUSH back = CreateSolidBrush(RGB(210, 208, 218)), bar = CreateSolidBrush(RGB(216, 84, 24)), dark = CreateSolidBrush(RGB(90, 86, 104));
    const bool good = g_now.plugged;
    const auto row = [&](int y, Text t, float from, float till) {
        RECT a{0, px(y), px(90), px(y + 18)}; DrawTextW(d, T(t).c_str(), -1, &a, DT_SINGLELINE | DT_VCENTER);
        RECT b{px(92), px(y + 3), r.right, px(y + 15)}; FillRect(d, &b, back);
        const int wide_ = b.right - b.left; RECT c{b.left + (int)(wide_ * from), b.top, b.left + (int)(wide_ * till), b.bottom}; if (good) FillRect(d, &c, bar);
        return b;
    };
    const float s = g_now.now.steer / 2 + .5f;
    RECT b = row(0, T_STEER, std::min(s, .5f), std::max(s, .5f)); const int mid = (b.left + b.right) / 2; RECT line{mid - px(1), b.top - px(2), mid + px(1), b.bottom + px(2)}; FillRect(d, &line, dark);
    row(20, T_GAS, 0, g_now.now.gas); row(40, T_BRAKE, 0, g_now.now.brake);
    RECT a{0, px(60), px(90), px(78)}; DrawTextW(d, T(T_HAND).c_str(), -1, &a, DT_SINGLELINE | DT_VCENTER);
    RECT q{px(92), px(63), px(104), px(75)}; FillRect(d, &q, good && g_now.now.buttons & wheel::HANDBRAKE ? bar : back);
    BitBlt(to, 0, 0, r.right, r.bottom, d, 0, 0, SRCCOPY);
    SelectObject(d, old); DeleteObject(bm); DeleteDC(d); DeleteObject(back); DeleteObject(bar); DeleteObject(dark); EndPaint(h, &p);
    return 0;
}

// ---- setting up, step by step
void end_steps(bool keep)
{
    if (!g_steps) return;
    if (keep) { const setup::Setup r = g_work->result(); g_work->apply([&](Settings &s) { if (r.steer.id != s.axes.steer.id || r.steer.n != s.axes.steer.n) s.force = false; s.axes = r; }); save(g_work->settings()); }
    g_work->find(false);
    EnableWindow(g_window, TRUE);
    HWND h = g_steps; g_steps = nullptr; DestroyWindow(h); SetForegroundWindow(g_window);
}
LRESULT CALLBACK on_steps(HWND h, UINT m, WPARAM w, LPARAM l)
{
    if (m == WM_COMMAND && (LOWORD(w) == STEP_CANCEL || LOWORD(w) == IDCANCEL)) { end_steps(false); return 0; }
    if (m == WM_COMMAND && LOWORD(w) == STEP_NEXT) { if (g_work->status().step == setup::DONE) end_steps(true); else g_work->next(); return 0; }
    if (m == WM_CLOSE) { end_steps(false); return 0; }
    if (m == WM_CTLCOLORSTATIC) { SetBkMode((HDC)w, TRANSPARENT); return (LRESULT)GetSysColorBrush(COLOR_BTNFACE); }
    return DefWindowProcW(h, m, w, l);
}
void begin_steps()
{
    g_work->find(true);
    RECT r{0, 0, px(420), px(190)}, o; AdjustWindowRectEx(&r, WS_CAPTION | WS_SYSMENU, FALSE, WS_EX_DLGMODALFRAME); GetWindowRect(g_window, &o);
    const int w = r.right - r.left, h = r.bottom - r.top;
    g_steps = CreateWindowExW(WS_EX_DLGMODALFRAME, L"ModLabWheelSteps", T(T_G_WHEEL).c_str() + 3, WS_POPUP | WS_CAPTION | WS_SYSMENU, (o.left + o.right - w) / 2, o.top + px(90), w, h, g_window, nullptr, g_self, nullptr);
    make(g_steps, L"STATIC", STEP_TEXT, SS_NOPREFIX, 20, 18, 380, 84); make(g_steps, L"STATIC", STEP_SEEN, 0, 20, 108, 380, 20, g_bold);
    make(g_steps, L"BUTTON", STEP_NEXT, WS_TABSTOP | BS_DEFPUSHBUTTON, 196, 146, 100, 28); make(g_steps, L"BUTTON", STEP_CANCEL, WS_TABSTOP, 304, 146, 100, 28);
    say(GetDlgItem(g_steps, STEP_CANCEL), T(T_CANCEL));
    show();
    EnableWindow(g_window, FALSE); ShowWindow(g_steps, SW_SHOW); SetFocus(GetDlgItem(g_steps, STEP_NEXT));
}
void force_clicked()
{
    if (g_work->settings().force) { g_work->apply([](Settings &s) { s.force = false; }); save(g_work->settings()); return; }
    if (MessageBoxW(g_window, T(T_FORCE_ASK).c_str(), T(T_TITLE).c_str(), MB_YESNO | MB_ICONWARNING | MB_DEFBUTTON2) != IDYES) return;
    g_testing = true; g_work->test();
}
LRESULT CALLBACK on_window(HWND h, UINT m, WPARAM w, LPARAM l)
{
    switch (m) {
    case WM_COMMAND:
        switch (LOWORD(w)) {
        case SET_UP: if (!g_steps) begin_steps(); break;
        case HERE: case ELSEWHERE: case EVERY: if (HIWORD(w) == BN_CLICKED) taken(); break;
        case ADDRESS: case WHEEL_DEGREES: if (HIWORD(w) == EN_CHANGE) taken(); break;
        case FORCE_ON: force_clicked(); break;
        case LANGUAGE: g_lang = !g_lang; words(); show(); break;
        }
        return 0;
    case WM_HSCROLL: taken(); return 0;
    case WM_TIMER: show(); return 0;
    case WM_CTLCOLORSTATIC: {
        const int id = GetDlgCtrlID((HWND)l);
        SetBkMode((HDC)w, TRANSPARENT);
        if (id == HINT || id == FORCE_STATE) SetTextColor((HDC)w, RGB(80, 78, 92));
        return (LRESULT)GetSysColorBrush(COLOR_BTNFACE); }
    case WM_QUERYENDSESSION: return TRUE;
    case WM_ENDSESSION: if (!w) return 0; [[fallthrough]];
    case WM_DESTROY: if (g_work) { KillTimer(h, 1); save(g_work->settings()); delete g_work; g_work = nullptr; } PostQuitMessage(0); return 0;      // the motor stops here
    }
    return DefWindowProcW(h, m, w, l);
}
}  // namespace

int WINAPI wWinMain(HINSTANCE self, HINSTANCE, LPWSTR, int how)
{
    g_self = self;
    CreateMutexW(nullptr, FALSE, L"ModLabWheel");
    if (GetLastError() == ERROR_ALREADY_EXISTS) {           // two programs would fight over the wheel
        if (HWND h = FindWindowW(L"ModLabWheel", nullptr)) { ShowWindow(h, SW_RESTORE); SetForegroundWindow(h); }
        return 0;
    }
    WSADATA net; if (WSAStartup(MAKEWORD(2, 2), &net)) return 1;
    INITCOMMONCONTROLSEX all{sizeof all, ICC_BAR_CLASSES | ICC_STANDARD_CLASSES}; InitCommonControlsEx(&all);
    wchar_t folder[MAX_PATH] = L"";
    SHGetFolderPathW(nullptr, CSIDL_APPDATA, nullptr, 0, folder);
    g_file = std::wstring(folder) + L"\\ModLab"; CreateDirectoryW(g_file.c_str(), nullptr); g_file += L"\\wheel.ini";
    const Settings s = load();

    HDC d = GetDC(nullptr); g_dpi = GetDeviceCaps(d, LOGPIXELSX); ReleaseDC(nullptr, d);
    const auto font = [](int weight) { return CreateFontW(-px(12), 0, 0, 0, weight, 0, 0, 0, DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, L"Segoe UI"); };
    g_font = font(FW_NORMAL); g_bold = font(FW_SEMIBOLD);
    WNDCLASSW c{}; c.hInstance = self; c.hCursor = LoadCursorW(nullptr, IDC_ARROW); c.hbrBackground = GetSysColorBrush(COLOR_BTNFACE); c.hIcon = LoadIconW(self, MAKEINTRESOURCEW(1));
    c.lpfnWndProc = on_window; c.lpszClassName = L"ModLabWheel"; RegisterClassW(&c);
    c.lpfnWndProc = on_steps; c.lpszClassName = L"ModLabWheelSteps"; RegisterClassW(&c);
    c.lpfnWndProc = on_meters; c.lpszClassName = L"ModLabMeters"; RegisterClassW(&c);
    RECT r{0, 0, px(WIDTH), px(HEIGHT)}; const DWORD style = WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX; AdjustWindowRect(&r, style, FALSE);
    g_window = CreateWindowExW(WS_EX_CONTROLPARENT, L"ModLabWheel", L"", style, CW_USEDEFAULT, CW_USEDEFAULT, r.right - r.left, r.bottom - r.top, nullptr, nullptr, self, nullptr);
    build(); words(); fill(s);
    g_work = new Worker(g_window, s);
    show(); SetTimer(g_window, 1, 50, nullptr);
    ShowWindow(g_window, how);
    MSG m;
    while (GetMessageW(&m, nullptr, 0, 0) > 0) {
        if ((g_steps && IsDialogMessageW(g_steps, &m)) || IsDialogMessageW(g_window, &m)) continue;
        TranslateMessage(&m); DispatchMessageW(&m);
    }
    WSACleanup();
    return 0;
}
