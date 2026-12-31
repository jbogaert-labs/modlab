// The real program for Linux with a made-up wheel (fake_evdev.h) and the game's end of the line (link.h): types in its terminal like a user.
//   drive_linux <program> <0 or 1: built with force feedback> <empty folder>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <fcntl.h>
#include <functional>
#include <linux/input.h>
#include <string>
#include <sys/wait.h>
#include <thread>
#include <unistd.h>
#include <vector>
#include <cerrno>
#include "fake_evdev.h"
#include "../net.h"
#include "../link.h"
static int bad = 0; static Evdev *f; static pid_t g_pid; static int g_in, g_out; static std::string g_said;
#define OK(c, ...) do { const bool y_ = (c); if (!y_) { ++bad; } printf("%s ", y_ ? "OK  " : "FAIL"); printf(__VA_ARGS__); printf("\n"); fflush(stdout); } while (0)
static bool until(double s, std::function<bool()> ok) { const double e = seconds() + s; while (seconds() < e) { if (ok()) return true; usleep(1000); } return ok(); }
static void start(const char *program, std::vector<const char *> more = {})
{
    int a[2], b[2]; if (pipe(a) || pipe(b)) exit(3);
    std::vector<char *> v{(char *)program}; for (const char *m : more) v.push_back((char *)m);
    v.push_back(nullptr); g_said.clear();
    if (!(g_pid = fork())) { dup2(a[0], 0); dup2(b[1], 1); for (int x : {a[0], a[1], b[0], b[1]}) close(x); execv(program, v.data()); _exit(9); }
    close(a[0]); close(b[1]); g_in = a[1]; g_out = b[0]; fcntl(g_out, F_SETFL, O_NONBLOCK);
}
static bool says(const char *what, double s = 4)        // and forgets everything up to there
{
    return until(s, [&] { char b[4096]; ssize_t n; while ((n = read(g_out, b, sizeof b)) > 0) g_said.append(b, (size_t)n); const size_t i = g_said.find(what); if (i == std::string::npos) return false; g_said.erase(0, i + strlen(what)); return true; });
}
static void type(const char *t) { const std::string l = std::string(t) + "\n"; if (write(g_in, l.data(), l.size()) < 0) ++bad; }
static bool stop() { kill(g_pid, SIGTERM); int c = 1; const bool ok = until(3, [&] { return waitpid(g_pid, &c, WNOHANG) == g_pid; }); close(g_in); close(g_out); return ok && WIFEXITED(c) && !WEXITSTATUS(c); }
static void steer(float v) { f->value[0] = (int)((v + 1) / 2 * 65535); }
struct Game {
    std::atomic<bool> run{true}, analog{false}, hand{false}; std::atomic<float> steer{0}, gas{0}, brake{0};
    std::thread th{[this] {
        wheel::Link l; if (!l.open("127.0.0.1", wheel::PORT)) { printf("port in use\n"); exit(3); }
        wheel::Driver d; double next = seconds();
        while (run) {
            next += 1 / 60.; while (seconds() < next) usleep(500);
            const double t = seconds(); l.poll(t); const auto o = d.take(l.now, l.alive(t), 0, 0, 0, 28);
            analog = o.analog; steer = o.steer; gas = o.gas; brake = o.brake; hand = o.handbrake;
            wheel::Feel x{}; x.flags = wheel::DRIVING | (d.wheel ? 0u : (uint32_t)wheel::KEYBOARD); x.speed = 28; x.torque = std::max(-1.f, std::min(1.f, -o.steer * 5)); l.send(x, t);
        }
        l.close();
    }};
    ~Game() { run = false; th.join(); }
};
struct Rim {                    // hardly any friction, like a good base; let go: only the motor moves it
    std::atomic<bool> run{true}, free{false}; int sign; std::atomic<float> most{0}; std::thread th;
    explicit Rim(int s) : sign(s), th([this] {
        double last = seconds(); float at = 0, v = 0;
        while (run) {
            usleep(1000); const double t = seconds(); const float h = (float)std::min(.004, t - last); last = t;
            if (!free) { at = ((float)f->value[0] / 65535 * 2 - 1) * 450; v = 0; continue; }
            const float m = (float)f->motor() / 32767; most = std::max<float>(most, std::fabs(m));
            v += h * (float)sign * m * 15000; v -= std::copysign(std::min(std::fabs(v), 60 * h), v); at += v * h; if (std::fabs(at) > 450) { at = std::copysign(450.f, at); v = 0; }
            f->value[0] = (int)((at / 450 + 1) / 2 * 65535);
        }
    }) {}
    ~Rim() { run = false; th.join(); }
};
int main(int n, char **v)
{
    if (n != 4) return 2;
    const bool force = atoi(v[2]); const std::string at = v[3];
    setenv("WHEEL_FAKE", (at + "/wheel").c_str(), 1); setenv("XDG_CONFIG_HOME", at.c_str(), 1); setenv("XDG_RUNTIME_DIR", at.c_str(), 1); setenv("LC_ALL", "en_US.UTF-8", 1); setenv("MODLAB_WHEEL_ASK", "1", 1); signal(SIGPIPE, SIG_IGN);
    f = Evdev::map((at + "/wheel").c_str()); f->gone = 1; f->vendor = 0x1234; steer(0); f->value[2] = f->value[9] = 65535;       // pedals that run backwards; the gas on an axis that DirectInput does not have
    start(v[1]); OK(says("No wheel found"), "no wheel: says so and waits"); f->gone = 0; OK(says("Test wheel"), "wheel plugged in"); OK(says("which game"), "asks for which game"); type("");
    OK(says("1/5"), "asks for everything loose"); type(""); OK(says("2/5"), "turn right"); type(""); OK(says("Nothing seen"), "does not go on without it"); steer(.3f); OK(says("Got it"), "seen"); type("");
    OK(says("3/5"), "gas"); steer(0); f->value[9] = 2000; OK(says("Got it"), "seen"); usleep(100000); f->value[9] = 65535; type("");
    OK(says("4/5"), "brake"); f->value[2] = 20000; OK(says("Got it"), "seen"); usleep(100000); f->value[2] = 65535; type("");
    OK(says("5/5"), "handbrake"); f->down[3] = 1; OK(says("Got it"), "seen"); f->down[3] = 0; type(""); OK(says("Everything is set up"), "done");
    type("x9"); OK(says("degrees") && says("degrees"), "a wrong number: asks again"); type(""); OK(says("another PC"), "asks where the game runs"); type("300.1.1.1"); OK(says("Fill in the address") && says("another PC"), "wrong address: asks again"); type("");
    OK(says("Ready"), "ready"); OK(!f->writable, "the wheel is open for reading only");
    {
        Game g; usleep(300000); steer(-.3f); OK(until(1, [&] { return g.analog && std::fabs(g.steer + .5f) < .003f; }), "turning takes over: %.2f", (double)g.steer); OK(says("You drive with the wheel"), "and it says so");
        float slow = 0, worst = 0; for (int i = 0; i < 60; ++i) { const float s = (float)(rand() % 1100 - 550) / 1000; const double t = seconds(); steer(s); until(.3, [&] { return std::fabs(g.steer - s / .6f) < .003f; }); slow = std::max(slow, (float)(seconds() - t)); worst = std::max(worst, std::fabs(g.steer - s / .6f)); usleep((unsigned)(rand() % 20) * 1000); }
        OK(worst < .003f && slow < .06f, "60 stands arrive, the slowest after %.0f ms (a picture is 17)", (double)slow * 1000);
        f->value[9] = 30000; f->value[2] = 40000; f->down[3] = 1; OK(until(1, [&] { return std::fabs(g.gas - .57f) < .03f && std::fabs(g.brake - .57f) < .03f && g.hand; }), "gas %.2f, brake %.2f, handbrake", (double)g.gas, (double)g.brake); f->value[9] = f->value[2] = 65535; f->down[3] = 0;
        f->gone = 1; OK(says("no longer plugged in") || says("No wheel", 1), "wheel pulled out"); until(1, [&] { return !g.analog; }); OK(!g.analog, "the keyboard drives"); f->gone = 0; steer(0); OK(says("Ready", 6), "and back");
    }
    { const pid_t first = g_pid; const int in = g_in, out = g_out; const std::string said = g_said; start(v[1]); int c = 0; OK(until(2, [&] { return waitpid(g_pid, &c, WNOHANG) == g_pid; }) && WEXITSTATUS(c) == 1, "a second one does not start"); close(g_in); close(g_out); g_pid = first; g_in = in; g_out = out; g_said = said; }
    OK(stop() && !f->updates && !f->writes, "stops; nothing was ever sent to the motor");
    {   // every other game
        OK(!f->plugs, "for San Andreas there never was a controller"); f->no_pad = EACCES; steer(0); start(v[1], {"--xbox"}); OK(says("udev"), "may not make a controller: says how to allow it"); f->no_pad = ENOENT; OK(says("modprobe", 5), "no uinput: says so"); f->no_pad = 0;
        OK(says("Games see an Xbox controller", 5) && f->pads == 1 && !f->wrong, "one controller"); Game g; steer(.3f); OK(until(1, [&] { return std::abs(f->stick - 16383) < 60; }), "stick %d", f->stick.load()); OK(says("as an Xbox controller"), "and it says so");
        float slow = 0; for (int i = 0; i < 60; ++i) { const float p = (float)(rand() % 1100 - 550) / 1000; const double t = seconds(); steer(p); until(.3, [&] { return std::abs((float)f->stick - p / .6f * 32767) < 80; }); slow = std::max(slow, (float)(seconds() - t)); usleep((unsigned)(rand() % 20) * 1000); } OK(slow < .03f, "60 stands arrive, the slowest after %.0f ms", (double)slow * 1000);
        f->value[9] = 0; f->value[2] = 32768; f->down[3] = 1; OK(until(1, [&] { return f->gas == 255 && std::abs(f->brake - 187) < 6 && f->keys == 1; }), "gas %d, brake %d, A", f->gas.load(), f->brake.load()); OK(!g.analog, "San Andreas hears nothing");
        const int r = f->reports; usleep(300000); OK(f->reports == r, "nothing moves: nothing is sent"); f->gone = 1; OK(says("No wheel", 2) || says("no longer", 1), "wheel pulled out"); OK(until(1, [&] { return !f->stick && !f->gas && !f->brake && !f->keys; }) && f->pads == 1, "the controller stays, at rest");
        f->gone = 0; f->value[9] = f->value[2] = 65535; f->down[3] = 0; steer(0); OK(says("Games see", 6), "and back"); OK(stop() && !f->pads && f->plugs == 1 && !f->wrong, "stops, and takes the controller away"); OK(!f->updates && !f->writes && !f->writable, "nothing went to the motor");
        start(v[1], {"--setup"}); OK(says("which game"), "set up again"); type("2"); OK(says("1/7"), "seven steps"); type(""); says("2/7"); steer(.3f); says("Got it"); type(""); says("3/7"); steer(0); f->value[9] = 2000; says("Got it"); usleep(100000); f->value[9] = 65535; type(""); says("4/7"); f->value[2] = 20000; says("Got it"); usleep(100000); f->value[2] = 65535; type("");
        OK(says("5/7"), "handbrake: skipped"); type(""); OK(says("6/7"), "gear up"); f->down[5] = 1; OK(says("Got it"), "seen"); f->down[5] = 0; type(""); OK(says("7/7"), "gear down"); f->down[4] = 1; OK(says("Got it"), "seen"); f->down[4] = 0; type(""); OK(says("degrees"), "degrees"); type(""); OK(says("Games see"), "no address asked");
        f->down[5] = 1; OK(until(1, [&] { return f->keys == 2; }), "gear up is B"); f->down[5] = 0; f->down[4] = 1; OK(until(1, [&] { return f->keys == 8; }), "gear down is X, %d", f->keys.load()); f->down[4] = 0; stop();
        start(v[1], {"--dead", "20"}); OK(says("Games see"), "remembers the choice"); steer(.03f); OK(until(1, [&] { return std::abs(f->stick - 7864) < 80; }), "the dead zone is skipped: %d", f->stick.load()); steer(0); stop();
        start(v[1], {"--gta"}); OK(says("Ready") && !f->pads, "back to San Andreas: no controller"); steer(.3f); OK(until(2, [&] { return g.analog.load(); }), "drives"); steer(0); OK(stop(), "stops");
    }
    if (!force) { start(v[1], {"--force"}); OK(says("Comes later") && says("Ready"), "as shipped: force feedback cannot be turned on"); Game g; steer(.3f); until(2, [&] { return g.analog.load(); }); sleep(1); OK(stop() && !f->updates && !f->writes && !f->writable, "nothing was sent to the motor"); }
    else for (int sign : {1, -1}) {
        steer(0); Rim rim(sign); start(v[1], {"--force", "30"}); OK(says("clamped"), "asks whether the wheel is clamped"); type("no"); OK(says("Off.") && !f->updates == (sign > 0), "no: stays off"); stop();
        start(v[1], {"--force", "30"}); says("yes/no"); rim.free = true; type("yes"); OK(says("On.", 6), "yes: finds the direction, motor %+d, the rim at %.0f degrees, at most %.2f", sign, (double)((float)f->value[0] / 65535 * 2 - 1) * 450, (double)rim.most);
        {
            Game g; usleep(200000); rim.free = false; steer(.12f); until(2, [&] { return g.analog.load(); }); sleep(3); const int m = f->motor(); OK(m * sign < -900, "held to the right: pushes back to the middle, %d", m);
            rim.most = 0; rim.free = true; sleep(5); const float left = std::fabs((float)f->value[0] / 65535 * 2 - 1) * 450; OK(left < 15 && rim.most <= .301f, "let go: comes to rest %.0f degrees from the middle, at most %.2f of the motor", (double)left, (double)rim.most);
            rim.free = false; steer(.12f); sleep(3);
            if (sign > 0) OK(stop() && !f->playing && !f->effects && !f->rude, "stops, and the motor is off");
            else { kill(g_pid, SIGSTOP); usleep(150000); OK(f->motor() == 0, "the program hangs: the motor lets go by itself"); kill(g_pid, SIGCONT); sleep(1); }
        }
        if (sign < 0) { usleep(300000); OK(f->motor() == 0, "game gone: no force"); OK(stop() && !f->playing && !f->effects && !f->rude, "stops, and the motor is off"); }
    }
    printf(bad ? "%d FAILED\n" : "all passed\n", bad);
    return bad != 0;
}
