// The real modlab-wheel.exe with a made-up wheel (fake_dinput8.cpp) and the game's end of the line (link.h): clicks its window like a user.
//   drive.exe [seconds to wait at each picture, for screenshots]
#include <winsock2.h>
#include "fake.h"
#include <commctrl.h>
#include <atomic>
#include <cstdio>
#include <functional>
#include <string>
#include <thread>
#include "../net.h"
#include "../link.h"
static int bad = 0; static DWORD g_wait = 0;
#define OK(c, ...) do { const bool y_ = (c); if (!y_) ++bad; printf("%s ", y_ ? "OK  " : "FAIL"); printf(__VA_ARGS__); printf("\n"); fflush(stdout); } while (0)
static bool until(double s, std::function<bool()> f) { const double e = seconds() + s; while (seconds() < e) { if (f()) return true; Sleep(2); } return f(); }

struct Game {               // 60 pictures a second, a car at 100 km/h whose tyres pull the wheel straight
    std::atomic<bool> run{true}, analog{false}, alive{false}, hand{false}; std::atomic<float> steer{0}, gas{0}, brake{0}, key{0}; std::atomic<int> packets{0};
    std::thread th{[this] {
        wheel::Link l; if (!l.open("127.0.0.1", wheel::PORT)) { printf("port in use\n"); exit(3); }
        wheel::Driver d; double next = seconds(); uint32_t was = 0;
        while (run) {
            next += 1 / 60.; while (seconds() < next) Sleep(1);
            const double t = seconds(); l.poll(t); alive = l.alive(t); const auto o = d.take(l.now, l.alive(t), key, 0, 0, 28);
            analog = o.analog; steer = o.steer; gas = o.gas; brake = o.brake; hand = o.handbrake; if (l.now.seq != was) { ++packets; was = l.now.seq; }
            wheel::Feel f{}; f.flags = wheel::DRIVING | (d.wheel ? 0 : wheel::KEYBOARD); f.speed = 28; f.torque = std::max(-1.f, std::min(1.f, -o.steer * 5)); f.rpm = .5f; l.send(f, t);
        }
        l.close();
    }};
    ~Game() { run = false; th.join(); }
};
struct Rim {                // a wheel of 3.9 Nm, let go: only the motor moves it. sign: which way plus pushes
    std::atomic<bool> run{true}, free{false}; int sign; std::atomic<float> most{0};
    std::thread th;
    explicit Rim(int s) : sign(s), th([this] {
        double last = seconds(); float at = 0, v = 0;
        while (run) {
            Sleep(1); const double t = seconds(); const float h = (float)std::min(.004, t - last); last = t;
            if (!free) { at = (fake()->axis[0] / 65535.f * 2 - 1) * 450 / 57.3f; v = 0; continue; }
            most = std::max<float>(most, std::fabs(motor() / 10000.f));
            const float push = sign * 3.9f * motor() / 10000.f, drag = .08f; v += h * push / .012f; v -= std::copysign(std::min(std::fabs(v), h * drag / .012f), v);
            at += v * h; if (std::fabs(at) > 7.85f) { at = std::copysign(7.85f, at); v = 0; }
            fake()->axis[0] = (LONG)((at * 57.3f / 450 + 1) / 2 * 65535);
        }
    }) {}
    ~Rim() { run = false; th.join(); }
};
static HWND W() { return FindWindowW(L"ModLabWheel", nullptr); }
static HWND S() { return FindWindowW(L"ModLabWheelSteps", nullptr); }
static std::string text(HWND w, int id) { char b[1024] = ""; SendMessageA(GetDlgItem(w, id), WM_GETTEXT, sizeof b, (LPARAM)b); return b; }
static void click(HWND w, int id) { PostMessageW(GetDlgItem(w, id), BM_CLICK, 0, 0); }
static void slide(int id, int v) { SendMessageW(GetDlgItem(W(), id), TBM_SETPOS, TRUE, v); SendMessageW(W(), WM_HSCROLL, TB_ENDTRACK, (LPARAM)GetDlgItem(W(), id)); }
static bool says(HWND w, int id, const char *what, double s = 3) { return until(s, [&] { return text(w, id).find(what) != std::string::npos; }); }
static void picture(const char *name) { if (g_wait) { printf("PICTURE %s\n", name); fflush(stdout); Sleep(g_wait); } }
static void steer(float v) { fake()->axis[0] = (LONG)((v + 1) / 2 * 65535); }
static PROCESS_INFORMATION g_pi;
static bool start()
{
    STARTUPINFOW s{}; s.cb = sizeof s; wchar_t c[] = L"modlab-wheel.exe";
    return CreateProcessW(nullptr, c, nullptr, nullptr, FALSE, 0, nullptr, nullptr, &s, &g_pi) && until(20, [] { return W() != nullptr && !text(W(), 200).empty(); });
}
static bool stop() { PostMessageW(W(), WM_CLOSE, 0, 0); const bool ok = WaitForSingleObject(g_pi.hProcess, 5000) == WAIT_OBJECT_0; DWORD c = 9; GetExitCodeProcess(g_pi.hProcess, &c); CloseHandle(g_pi.hProcess); CloseHandle(g_pi.hThread); return ok && c == 0; }
// answers the question about force feedback
static bool answer(int button) { HWND q = nullptr; if (!until(3, [&] { q = FindWindowW(L"#32770", nullptr); return q != nullptr; })) return false; Sleep(200); picture("question"); PostMessageW(q, WM_COMMAND, button, 0); return until(3, [&] { return !IsWindow(q); }); }
enum { SET_UP = 100, HERE, ELSEWHERE, ADDRESS, WHEEL_DEGREES, GAME_DEGREES, FORCE_ON, STRENGTH, SHAKE, DAMPER, LANGUAGE, EVERY, DEAD, STATE = 200, NAME, FORCE_STATE = 213 };

int main(int n, char **v)
{
    const bool shipped = n > 1 && !strcmp(v[1], "shipped");
    if (n > 1) g_wait = atoi(v[1]) * 1000;
    WSADATA net; WSAStartup(MAKEWORD(2, 2), &net); timeBeginPeriod(1); memset((void *)fake(), 0, sizeof(Fake));
    Fake &f = *fake();
    if (shipped) {          // the program as users get it: whatever its ini says, it cannot reach the motor
        wchar_t ini[MAX_PATH]; wsprintfW(ini, L"%s\\ModLab", _wgetenv(L"APPDATA")); CreateDirectoryW(ini, nullptr); lstrcatW(ini, L"\\wheel.ini"); WritePrivateProfileStringW(L"force", L"on", L"1", ini); WritePrivateProfileStringW(L"window", L"language", L"en", ini);
        f.vendor = 0x346e; f.axis[0] = 32768; f.here = 1; OK(start() && says(W(), STATE, "Ready", 5), "as shipped: starts"); picture("shipped"); click(W(), EVERY); OK(says(W(), STATE, "ViGEmBus is missing"), "other games without the driver: says so"); picture("other-games"); click(W(), HERE); OK(says(W(), STATE, "Ready"), "and back");
        OK(!IsWindowEnabled(GetDlgItem(W(), FORCE_ON)) && says(W(), FORCE_STATE, "Comes later"), "force feedback cannot be turned on"); PostMessageW(W(), WM_COMMAND, FORCE_ON, 0); if (HWND q = (Sleep(500), FindWindowW(L"#32770", nullptr))) PostMessageW(q, WM_COMMAND, IDYES, 0);
        { Game g; steer(.3f); OK(until(2, [&] { return g.analog && std::fabs(g.steer - .5f) < .02f; }), "drives"); Sleep(1500); }
        OK(!f.effects && !f.updates && !f.sent && !f.exclusive, "nothing was ever sent to the motor"); OK(stop(), "closes");
        DeleteFileW(ini); printf(bad ? "%d FAILED\n" : "all passed\n", bad); return bad != 0;
    }
    OK(start(), "starts"); if (text(W(), LANGUAGE) == "English") click(W(), LANGUAGE);
    OK(says(W(), STATE, "No wheel found"), "no wheel: says so"); picture("no-wheel");
    // a wheel whose pedals run backwards
    f.vendor = 0x1234; steer(.05f); f.axis[2] = f.axis[5] = 65535; f.axis[1] = 30000; f.here = 1;
    OK(says(W(), STATE, "Click Set up", 5) && text(W(), NAME) == "Test wheel", "wheel plugged in: asks to set it up"); OK(!IsWindowEnabled(GetDlgItem(W(), FORCE_ON)), "no force before it is set up");
    { Game g; steer(.5f); f.axis[2] = 0; Sleep(600); OK(g.packets == 0, "not set up: nothing goes to the game"); steer(0); f.axis[2] = 65535; }
    click(W(), SET_UP); OK(until(3, [] { return S() != nullptr; }) && says(S(), 300, "straight"), "set up: first everything loose"); picture("step-rest"); Sleep(100);
    click(S(), 302); OK(says(S(), 300, "RIGHT") && !IsWindowEnabled(GetDlgItem(S(), 302)), "asks to turn right, and waits"); steer(.3f); OK(says(S(), 301, "Got it"), "turning seen"); picture("step-right"); click(S(), 302);
    OK(says(S(), 300, "GAS"), "asks for the gas"); steer(0); f.axis[2] = 2000; OK(says(S(), 301, "Got it"), "gas seen"); Sleep(100); f.axis[2] = 65535; click(S(), 302);
    OK(says(S(), 300, "BRAKE"), "asks for the brake"); f.axis[5] = 20000; OK(says(S(), 301, "Got it"), "brake seen"); Sleep(100); f.axis[5] = 65535; click(S(), 302);
    OK(says(S(), 300, "HANDBRAKE") && text(S(), 302) == "Skip", "asks for the handbrake"); f.button[3] = 1; OK(says(S(), 301, "Got it"), "button seen"); f.button[3] = 0; Sleep(50); click(S(), 302);
    OK(says(S(), 300, "Everything is set up"), "done"); click(S(), 302); OK(until(3, [] { return S() == nullptr; }) && says(W(), STATE, "Ready"), "ready to drive: %s", text(W(), STATE).c_str());
    SetDlgItemInt(W(), WHEEL_DEGREES, 900, FALSE); slide(GAME_DEGREES, 90);
    {
        Game g; Sleep(700); OK(g.packets == 0, "wheel lies still: the keyboard drives");
        steer(-.4f); OK(until(1, [&] { return g.analog && std::fabs(g.steer + .4f) < .003f; }), "turning takes over, left is left"); OK(says(W(), STATE, "You drive with the wheel"), "the window says so: %s", text(W(), STATE).c_str());
        float worst = 0, slow = 0; for (int i = 0; i < 60; ++i) { const float s = (rand() % 1900 - 950) / 1000.f; const double t = seconds(); steer(s); until(.3, [&] { return std::fabs(g.steer - s) < .003f; }); slow = std::max(slow, (float)(seconds() - t)); worst = std::max(worst, std::fabs(g.steer - s)); Sleep(rand() % 20); }
        OK(worst < .003f && slow < .06f, "60 stands arrive, the slowest after %.0f ms (a picture is 17)", slow * 1000);
        f.axis[2] = 30000; f.axis[5] = 40000; f.button[3] = 1; OK(until(1, [&] { return std::fabs(g.gas - .57f) < .03f && std::fabs(g.brake - .57f) < .03f && g.hand; }), "gas %.2f, brake %.2f, handbrake", (double)g.gas, (double)g.brake); picture("driving"); f.axis[2] = f.axis[5] = 65535; f.button[3] = 0;
        slide(GAME_DEGREES, 45); steer(.3f); OK(until(1, [&] { return std::fabs(g.steer - .6f) < .003f; }), "full lock at 450 degrees: twice as quick"); slide(GAME_DEGREES, 90);
        until(1, [&] { return std::fabs(g.steer - .3f) < .003f; }); g.key = .7f; OK(until(1, [&] { return !g.alive; }), "a key: the wheel lets go"); g.key = 0; Sleep(300); OK(!g.analog && g.steer == 0 && says(W(), STATE, "Ready", 2), "and does not pull the car aside");
        f.here = 0; Sleep(300); OK(says(W(), STATE, "no longer plugged in") || says(W(), STATE, "No wheel found", 1), "wheel pulled out"); f.here = 1; steer(0); OK(says(W(), STATE, "Ready", 6), "and back");
        OK(!f.effects && !f.updates && !f.sent && !f.exclusive, "force off: nothing was ever sent to the motor");
    }
    steer(0);
    for (int sign : {1, -1}) {
        Rim rim(sign); Game g; slide(STRENGTH, 30); Sleep(100);
        click(W(), FORCE_ON); OK(answer(IDNO), "asks whether the wheel is clamped"); Sleep(200); OK(!f.effects && text(W(), FORCE_STATE).find("Off") == 0, "no: stays off");
        click(W(), FORCE_ON); rim.free = true; answer(IDYES); OK(says(W(), FORCE_STATE, "On.", 6), "yes: finds the direction, motor %+d, wheel now at %.0f degrees", sign, (fake()->axis[0] / 65535.f * 2 - 1) * 450); picture("force"); OK(rim.most <= .3f, "with at most %.2f", (double)rim.most);
        rim.free = false; steer(.12f); Sleep(20); OK(until(2, [&] { return g.analog.load(); }), "drives"); Sleep(1300);
        OK(motor() * sign < -300, "held to the right: pushes back to the middle, %ld", motor()); rim.most = 0; rim.free = true; Sleep(4000);
        const float left = std::fabs(fake()->axis[0] / 65535.f * 2 - 1) * 450; OK(left < 12 && rim.most <= .301f, "let go: comes to rest %.0f degrees from the middle, at most %.2f of the motor", left, (double)rim.most);
        if (sign < 0) { rim.free = false; steer(.12f); Sleep(1500); f.refuse = 1; steer(-.12f); OK(says(W(), FORCE_STATE, "refused"), "motor refuses: says so"); steer(.2f); OK(until(1, [&] { return std::fabs(g.steer - .2f) < .003f; }), "steering goes on"); f.refuse = 0; click(W(), FORCE_ON); rim.free = true; answer(IDYES); OK(says(W(), FORCE_STATE, "On.", 6), "on again"); rim.free = false; }
        else { click(W(), FORCE_ON); OK(until(2, [&] { return !f.effects && !f.exclusive && !f.level; }), "off: effect gone, wheel shared again"); }
        steer(0); Sleep(300);
    }
    {   // the game goes away while the motor pushes
        Sleep(500); Rim rim(-1); { Game g; Sleep(200); steer(.12f); until(3, [&] { return g.analog.load(); }); Sleep(1300); OK(std::abs(motor()) > 300, "pushes, %ld", motor()); } Sleep(450); OK(motor() == 0, "game gone: no force");
    }
    OK(stop() && !f.effects && !f.level && !f.playing && !f.rude, "closes, and the motor is off");
    f.updates = f.sent = 0; steer(0); OK(start() && says(W(), STATE, "Ready", 5) && SendDlgItemMessageW(W(), STRENGTH, TBM_GETPOS, 0, 0) == 30 && says(W(), FORCE_STATE, "On."), "remembers everything");
    click(W(), FORCE_ON); OK(until(2, [&] { return !f.effects; }), "force off again"); click(W(), ELSEWHERE); SetDlgItemTextW(W(), ADDRESS, L"203.0.113.300"); OK(says(W(), STATE, "Fill in the address"), "wrong address: says so");
    { Game g; SetDlgItemTextW(W(), ADDRESS, L"127.0.0.1"); Sleep(300); steer(.3f); OK(until(2, [&] { return g.analog.load(); }), "another address: drives"); FILETIME a, b, k, u, k2, u2; GetProcessTimes(g_pi.hProcess, &a, &b, &k, &u); const double t = seconds(); Sleep(3000); GetProcessTimes(g_pi.hProcess, &a, &b, &k2, &u2);
      printf("     processor: %.1f%% of one core while driving\n", (double)(k2.dwLowDateTime - k.dwLowDateTime + u2.dwLowDateTime - u.dwLowDateTime) / 1e7 / (seconds() - t) * 100); }
    {   // every other game
        f.axis[2] = f.axis[5] = 65535; steer(0); const LONG sent = f.updates; Game g; OK(!f.plugs, "for San Andreas there never was a controller"); click(W(), EVERY); OK(says(W(), STATE, "ViGEmBus is missing"), "no driver: says so"); OK(says(W(), FORCE_STATE, "only works in San Andreas") && !IsWindowEnabled(GetDlgItem(W(), FORCE_ON)), "no force there");
        f.taken = 1; f.driver = 1; OK(says(W(), STATE, "Games see an Xbox controller", 5) && f.pads == 1, "driver there: one controller"); steer(.3f); OK(until(1, [&] { return std::abs(f.stick - 9830) < 60; }) && says(W(), STATE, "as an Xbox controller"), "stick %ld", f.stick);
        f.axis[2] = 0; f.axis[5] = 32768; f.button[3] = 1; OK(until(1, [&] { return f.gas == 255 && std::abs(f.brake - 187) < 6 && f.keys == 0x1000; }), "gas %ld, brake %ld, A", f.gas, f.brake); picture("xbox"); OK(!g.analog, "San Andreas hears nothing"); f.axis[2] = f.axis[5] = 65535; f.button[3] = 0;
        slide(DEAD, 20); steer(.05f); OK(until(1, [&] { return std::abs(f.stick - 7864) < 80; }), "the dead zone is skipped: %ld", f.stick); f.driver = 0; steer(.1f); OK(says(W(), STATE, "ViGEmBus is missing", 5), "driver gone: says so"); f.driver = 1; OK(says(W(), STATE, "Xbox controller", 5), "and back");
        OK(stop() && !f.pads, "closes, and takes the controller away"); OK(start() && until(5, [&] { return f.pads == 1; }), "remembers the choice"); click(W(), HERE); OK(until(2, [&] { return !f.pads; }), "back to San Andreas: controller gone"); steer(.3f); OK(until(3, [&] { return g.analog.load(); }), "drives"); OK(f.updates == sent, "nothing went to the motor"); steer(0);
    }
    click(W(), LANGUAGE); OK(says(W(), SET_UP, "Instellen"), "Dutch"); picture("dutch"); OK(stop(), "closes");
    DeleteFileW((std::wstring(_wgetenv(L"APPDATA")) + L"\\ModLab\\wheel.ini").c_str());
    // a Moza drives without setting up
    f.vendor = 0x346e; f.axis[0] = 32768; f.axis[2] = f.axis[5] = 0; OK(start(), "starts afresh"); { Game g; if (text(W(), LANGUAGE) == "English") click(W(), LANGUAGE); OK(says(W(), STATE, "Ready", 5), "a Moza is known"); f.axis[2] = 65535; OK(until(2, [&] { return g.analog && g.gas == 1 && g.brake == 0; }), "and drives"); }
    OK(!f.effects && says(W(), FORCE_STATE, "Off."), "with the force off"); OK(stop(), "closes");
    printf(bad ? "%d FAILED\n" : "all passed\n", bad);
    return bad != 0;
}
