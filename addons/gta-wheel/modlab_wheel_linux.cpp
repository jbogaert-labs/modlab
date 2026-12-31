// ModLab Wheel for Linux: the same program as modlab_wheel.cpp, in a terminal instead of a window. The work is done in worker.h.
//   modlab-wheel            drives; the first time it asks what it needs to know
//   modlab-wheel --help     the rest
// Settings: ~/.config/modlab/wheel.ini (or $XDG_CONFIG_HOME). No driver, no root, nothing is installed.
// For every game but San Andreas the wheel becomes an Xbox controller (pad.h).
#include "worker.h"
#include <csignal>
#include <cstdarg>
#include <map>
#include <sys/file.h>
#include <sys/stat.h>
#include "texts.h"
#include "version.h"

namespace {
volatile sig_atomic_t g_stop = 0;
int g_lang = 1;
const char *T(Text t) { return TEXT[t][g_lang]; }
const char *L(const char *nl, const char *en) { return g_lang ? en : nl; }
__attribute__((format(printf, 1, 2))) void say(const char *f, ...) { va_list a; va_start(a, f); vprintf(f, a); va_end(a); putchar('\n'); fflush(stdout); }

// ---- settings: the same names as in the ini of the Windows program
std::string trim(const std::string &s) { const size_t a = s.find_first_not_of(" \t\r\n"), b = s.find_last_not_of(" \t\r\n"); return a == std::string::npos ? "" : s.substr(a, b - a + 1); }
struct File {
    std::string path;
    bool there = false;
    std::map<std::string, std::string> all;             // "section.key"
    int number(const char *key, int normal, int low, int high) const
    {
        const auto i = all.find(key); if (i == all.end()) return normal;
        char *end; const long v = strtol(i->second.c_str(), &end, 10);
        return i->second.empty() || *end ? normal : (int)std::max((long)low, std::min((long)high, v));
    }
    std::string text(const char *key) const { const auto i = all.find(key); return i == all.end() ? "" : i->second; }
    void load()
    {
        FILE *f = fopen(path.c_str(), "r"); if (!f) return;
        there = true; char b[512]; std::string section;
        while (fgets(b, sizeof b, f)) {
            const std::string s = trim(b); const size_t eq = s.find('=');
            if (s.empty() || s[0] == ';' || s[0] == '#') continue;
            if (s[0] == '[') section = s.substr(1, s.find(']') - 1); else if (eq != std::string::npos) all[section + "." + trim(s.substr(0, eq))] = trim(s.substr(eq + 1));
        }
        fclose(f);
    }
};
std::string place()
{
    const char *x = getenv("XDG_CONFIG_HOME"), *h = getenv("HOME");
    return (x && *x ? std::string(x) : std::string(h ? h : ".") + "/.config") + "/modlab/wheel.ini";
}
Settings load(const File &f)
{
    Settings s, n;
    const auto axis = [&](const char *key, setup::Axis &a) {
        char id[64]; setup::Axis x; if (sscanf(f.text(key).c_str(), "%63s %d %f %f", id, &x.n, &x.rest, &x.full) == 4) { x.id = id; if (setup::usable(x)) a = x; }
    };
    axis("axes.steer", s.axes.steer); axis("axes.gas", s.axes.gas); axis("axes.brake", s.axes.brake);
    const auto button = [&](const char *key, setup::Button &b) { char id[64]; int k; if (sscanf(f.text(key).c_str(), "%63s %d", id, &k) == 2) b = {id, k}; };
    button("axes.handbrake", s.axes.hand); button("axes.gear_up", s.axes.up); button("axes.gear_down", s.axes.down);
    s.pad = f.number("game.xbox", 0, 0, 1); s.dead = f.number("game.dead_zone", n.dead, 0, 40);
    s.elsewhere = f.number("game.elsewhere", 0, 0, 1); if (!f.text("game.address").empty()) s.address = f.text("game.address");
    s.wheel_degrees = f.number("wheel.degrees", n.wheel_degrees, 90, 2880); s.game_degrees = f.number("wheel.full_lock", n.game_degrees, 90, 2880);
    s.force = FORCE_FEEDBACK && f.number("force.on", 0, 0, 1); s.flipped = f.number("force.flipped", 0, 0, 1);
    s.strength = f.number("force.strength", n.strength, 5, 100); s.shake = f.number("force.shake", n.shake, 0, 100); s.damper = f.number("force.damper", n.damper, 0, 100);
    return s;
}
bool save(const std::string &path, const Settings &s)
{
    for (size_t i = path.find('/', 1); i != std::string::npos; i = path.find('/', i + 1)) mkdir(path.substr(0, i).c_str(), 0755);
    const std::string fresh = path + ".new";            // never half a file
    FILE *f = fopen(fresh.c_str(), "w"); if (!f) { say("%s: %s", path.c_str(), strerror(errno)); return false; }
    const auto axis = [&](const char *name, const setup::Axis &a) { if (!a.id.empty()) fprintf(f, "%s=%s %d %.4f %.4f\n", name, a.id.c_str(), a.n, (double)a.rest, (double)a.full); };
    fprintf(f, "; ModLab Wheel. Stop the program before you change this.\n[axes]\n"); axis("steer", s.axes.steer); axis("gas", s.axes.gas); axis("brake", s.axes.brake);
    const auto button = [&](const char *name, const setup::Button &b) { if (!b.id.empty()) fprintf(f, "%s=%s %d\n", name, b.id.c_str(), b.n); };
    button("handbrake", s.axes.hand); button("gear_up", s.axes.up); button("gear_down", s.axes.down);
    fprintf(f, "[game]\n; elsewhere=1: the game runs on another PC, with this address\nelsewhere=%d\naddress=%s\n; xbox=1: every other game; the wheel is an Xbox controller\nxbox=%d\n; percent of the stick that the game ignores around the middle\ndead_zone=%d\n", s.elsewhere, s.address.c_str(), s.pad, s.dead);
    fprintf(f, "[wheel]\n; degrees your wheel turns in total, and for full lock in the game\ndegrees=%d\nfull_lock=%d\n", s.wheel_degrees, s.game_degrees);
    fprintf(f, "[force]\n; turn it on with: modlab-wheel --force   strength, shake and damper are percentages\non=%d\nflipped=%d\nstrength=%d\nshake=%d\ndamper=%d\n[window]\nlanguage=%s\n", s.force, s.flipped, s.strength, s.shake, s.damper, g_lang ? "en" : "nl");
    if (fclose(f) || rename(fresh.c_str(), path.c_str())) { say("%s: %s", path.c_str(), strerror(errno)); return false; }
    return true;
}

// ---- asking
bool typed(std::string &line, int ms)                   // true: a line, or the end of the input (then g_stop)
{
    pollfd p{0, POLLIN, 0};
    if (poll(&p, 1, ms) <= 0) return false;
    line.clear(); char c; ssize_t n;
    while ((n = ::read(0, &c, 1)) == 1 && c != '\n') line += c;
    if (n <= 0) g_stop = 1;
    line = trim(line);
    return true;
}
std::string ask(const std::string &question)
{
    printf("%s ", question.c_str()); fflush(stdout);
    std::string a; while (!g_stop && !typed(a, 200)) {}
    return g_stop ? "" : a;
}
bool yes(const std::string &a) { return !a.empty() && strchr("jJyY", a[0]); }
bool find_axes(Worker &w)
{
    w.find(true);
    int told = -1; bool seen = false;
    while (!g_stop) {
        const Status s = w.status(); const setup::Setup got = w.result(); const bool asks = s.step >= setup::HAND && s.step < setup::DONE, button = asks && (s.step == setup::HAND ? got.hand : s.step == setup::UP ? got.up : got.down).n >= 0;
        if ((int)s.step != told) {
            told = s.step; seen = false;
            if (s.step == setup::DONE) { const setup::Setup r = w.result(); w.apply([&](Settings &x) { if (r.steer.id != x.axes.steer.id || r.steer.n != x.axes.steer.n) x.force = false; x.axes = r; }); w.find(false); say("%s\n", T(T_S_DONE)); return true; }
            const char *const text[][2] = {
                {"Zet het stuur recht. Trap het gas en de rem een keer in en laat alles weer los. Druk dan op Enter.", "Put the wheel straight. Press the gas and the brake once and let everything go again. Then press Enter."},
                {TEXT[T_S_STEER][0], TEXT[T_S_STEER][1]}, {TEXT[T_S_GAS][0], TEXT[T_S_GAS][1]}, {TEXT[T_S_BRAKE][0], TEXT[T_S_BRAKE][1]},
                {"Druk op de knop voor de HANDREM. Geen handrem? Druk op Enter.", "Press the button for the HANDBRAKE. No handbrake? Press Enter."},
                {"Druk op de knop of flipper om OP te schakelen. Liever automaat? Druk op Enter.", "Press the button or paddle for a gear UP. Rather automatic? Press Enter."},
                {"Druk op de knop of flipper om TERUG te schakelen, of druk op Enter.", "Press the button or paddle for a gear DOWN, or press Enter."}};
            say("\n%d/%d  %s", told + 1, w.settings().pad ? 7 : 5, text[told][g_lang]);
        }
        if (!seen && (button || (s.found && s.step != setup::REST && !asks))) { seen = true; say("     %s", L("Gezien. Druk op Enter.", "Got it. Press Enter.")); }
        std::string l;
        if (typed(l, 50) && !g_stop) { if (s.step == setup::REST || asks || w.status().found) { w.next(); usleep(60000); } else say("     %s", L("Nog niets gezien.", "Nothing seen yet.")); }
    }
    w.find(false);
    return false;
}
bool which(Worker &w)
{
    const std::string a = ask(L("\nVoor welk spel?  Enter = San Andreas   2 = alle andere spellen, als Xbox-controller", "\nFor which game?  Enter = San Andreas   2 = all other games, as an Xbox controller"));
    if (g_stop) return false;
    if (!a.empty() && a != "1" && a != "2") return which(w);
    w.apply([&](Settings &s) { s.pad = a == "2"; });
    return true;
}
bool where(Worker &w)
{
    const std::string a = ask(L("\nDraait het spel op een andere pc? Typ dan zijn IP-adres. Op deze pc: druk op Enter.", "\nDoes the game run on another PC? Then type its IP address. On this PC: press Enter."));
    if (g_stop) return false;
    if (!a.empty() && !Net::address(a)) { say("%s", T(T_BAD_ADDRESS)); return where(w); }
    w.apply([&](Settings &s) { s.elsewhere = !a.empty(); if (!a.empty()) s.address = a; });
    say("%s", L("Kies in ModLab, op de pagina Stuur, dezelfde stand.", "Choose the same in ModLab, on the Steering wheel page."));
    return true;
}
bool turn(Worker &w)
{
    const std::string a = ask(L("\nHoeveel graden draait je stuur in totaal? Enter = 900.", "\nHow many degrees does your wheel turn in total? Enter = 900."));
    if (g_stop) return false;
    const int d = a.empty() ? 900 : atoi(a.c_str());
    if (d < 90 || d > 2880) return turn(w);
    w.apply([&](Settings &s) { s.wheel_degrees = d; });
    return true;
}
Text of(Force f) { return !FORCE_FEEDBACK ? T_FORCE_LATER : f == Force::BUSY ? T_FORCE_BUSY : f == Force::ON ? T_FORCE_GOOD : f == Force::STILL ? T_FORCE_STILL : f == Force::ROLLS ? T_FORCE_ROLLS : f == Force::NONE ? T_FORCE_NONE : f == Force::FAILED ? T_FORCE_FAILED : T_FORCE_OFF; }
bool force(Worker &w)
{
    if (!FORCE_FEEDBACK) { say("%s", T(T_FORCE_LATER)); return false; }
    if (!yes(ask(std::string(L("\nZit je stuur stevig vast aan een bureau of rek? Een los stuur kan wegspringen en je hand bezeren.\nTyp ja en haal je handen weg. Het stuur draait zelf een klein stukje, zodat ModLab weet welke kant de motor op duwt.\nja/nee:",
        "\nIs your wheel firmly clamped to a desk or a rig? A loose wheel can jump and hurt your hand.\nType yes and take your hands off. The wheel turns a little by itself, so that ModLab knows which way the motor pushes.\nyes/no:"))))) { say("%s", T(T_FORCE_OFF)); return false; }
    w.test();
    while (!g_stop && w.status().force == Force::BUSY) usleep(20000);
    const Force f = w.status().force; say("%s", T(of(f)));
    return f == Force::ON;
}
int help()
{
    printf("ModLab %s %s\n\n", L("Stuur", "Wheel"), VERSION);
    printf("%s", L("modlab-wheel               rijden; de eerste keer vraagt het wat het moet weten\nmodlab-wheel --setup       stuur, pedalen en het adres van het spel opnieuw instellen\nmodlab-wheel --xbox        voor alle andere spellen: het stuur is een Xbox-controller\nmodlab-wheel --dead [20]   sla de dode zone van zo'n spel over, in procent van de stick\nmodlab-wheel --gta         weer voor San Andreas\nmodlab-wheel --force [20]  force feedback aan, met deze kracht in procent\nmodlab-wheel --no-force    force feedback uit\nmodlab-wheel --find        welke sturen en pedalen deze pc ziet\n",
        "modlab-wheel               drive; the first time it asks what it needs to know\nmodlab-wheel --setup       set up the wheel, the pedals and the address of the game again\nmodlab-wheel --xbox        for all other games: the wheel is an Xbox controller\nmodlab-wheel --dead [20]   skip the dead zone of such a game, in percent of the stick\nmodlab-wheel --gta         for San Andreas again\nmodlab-wheel --force [20]  force feedback on, with this strength in percent\nmodlab-wheel --no-force    force feedback off\nmodlab-wheel --find        which wheels and pedals this PC sees\n"));
    if (!FORCE_FEEDBACK) say("\nForce feedback: %s", T(T_FORCE_LATER));
    printf("\n%s %s\n", L("Instellingen:", "Settings:"), place().c_str());
    return 0;
}
int find()
{
    Devices d(nullptr); d.look();
    for (auto &x : d.all) {
        say("%s  %s  (%s)  force feedback: %s", x->state.id.c_str(), x->name.c_str(), x->path.c_str(), x->can_push ? L("ja", "yes") : L("nee", "no"));
        for (int i = 0; i < setup::AXES; ++i) if (x->state.has[i]) say("    %s %-2d %3.0f%%", L("as", "axis"), i, (double)x->state.axis[i] * 100);
    }
    if (d.all.empty()) say("%s", T(T_NO_WHEEL));
    if (d.denied) say("%s", L("Je mag een toestel niet lezen. Voeg jezelf toe aan de groep input (sudo usermod -aG input $USER) en meld opnieuw aan.", "You may not read a device. Add yourself to the group input (sudo usermod -aG input $USER) and log in again."));
    return d.all.empty();
}
}  // namespace

int main(int n, char **v)
{
    File file; file.path = place(); file.load();
    const auto env = [](const char *k) { const char *x = getenv(k); return std::string(x ? x : ""); };
    std::string lang = file.text("window.language"); if (lang.empty()) lang = env("LC_ALL"); if (lang.empty()) lang = env("LC_MESSAGES"); if (lang.empty()) lang = env("LANG");
    g_lang = lang.compare(0, 2, "nl") != 0;
    bool again = false, want = false, off = false; int strength = 0, pad = -1, dead = -1;
    for (int i = 1; i < n; ++i) {
        const std::string a = v[i];
        if (a == "--find") return find();
        if (a == "--setup") again = true;
        else if (a == "--no-force") off = true;
        else if (a == "--xbox") pad = 1;
        else if (a == "--gta") pad = 0;
        else if (a == "--dead" && i + 1 < n) dead = std::max(0, std::min(40, atoi(v[++i])));
        else if (a == "--force") { want = true; if (i + 1 < n && atoi(v[i + 1]) > 0) strength = std::max(5, std::min(100, atoi(v[++i]))); }
        else { help(); return a == "--help" || a == "-h" ? 0 : 2; }
    }
    struct sigaction a{}; a.sa_handler = [](int) { g_stop = 1; };
    for (int s : {SIGINT, SIGTERM, SIGHUP}) sigaction(s, &a, nullptr);
    signal(SIGPIPE, SIG_IGN);
    const std::string folder = env("XDG_RUNTIME_DIR").empty() ? "/tmp" : env("XDG_RUNTIME_DIR");
    const int lock = ::open((folder + "/modlab-wheel-" + std::to_string(getuid()) + ".lock").c_str(), O_CREAT | O_RDWR | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (lock >= 0 && flock(lock, LOCK_EX | LOCK_NB)) { say("%s", L("ModLab Stuur draait al.", "ModLab Wheel is running already.")); return 1; }       // two would fight over the wheel

    Settings begin = load(file); if (off) begin.force = false; if (strength) begin.strength = strength;
    if (pad >= 0) begin.pad = pad;
    if (dead >= 0) begin.dead = dead;
    Worker w(nullptr, begin);
    const bool person = isatty(0) || !env("MODLAB_WHEEL_ASK").empty();
    say("ModLab %s %s", L("Stuur", "Wheel"), VERSION);
    Status s; const double t = seconds();               // the worker looks for the wheel first
    do { usleep(50000); s = w.status(); } while (!g_stop && !s.any && seconds() - t < 1.5);
    if (!s.any) find();
    while (!g_stop && !s.any && person) { usleep(200000); s = w.status(); }
    if (s.any) say("%s", s.wheel.c_str());
    if (!g_stop && person) {
        usleep(100000); s = w.status();
        const bool fresh = again || !file.there;
        if (fresh && pad < 0) which(w);
        const bool xbox = w.settings().pad, ok = !g_stop && ((!fresh && s.set_up) || (fresh && !again && s.set_up && !xbox) || find_axes(w));
        if (ok && !g_stop && fresh && turn(w) && !xbox) where(w);
        if (ok && !g_stop && want && !xbox) force(w);
    }
    if (!g_stop || again) save(file.path, w.settings());
    if (!g_stop) say("%s\n", L("\nCtrl+C stopt het programma.", "\nCtrl+C stops the program."));
    int told = -1; Force was = Force::BUSY;
    while (!g_stop) {
        s = w.status(); const bool xbox = w.settings().pad; const Text now = state_text(s, xbox); const Force f = s.force;
        if ((int)now != told) { told = now; if (now == T_WHEEL && s.trip > 0) say("%s  (%.1f ms)", T(now), (double)s.trip); else say("%s", now == T_SET_UP_FIRST ? L("Nog niet ingesteld: modlab-wheel --setup", "Not set up yet: modlab-wheel --setup") : now == T_P_DRIVER ? L("Linux mist de module uinput. Typ: sudo modprobe uinput", "Linux misses the module uinput. Type: sudo modprobe uinput") : T(now));
            if (now == T_P_DENIED) say("\n  echo 'KERNEL==\"uinput\", TAG+=\"uaccess\", OPTIONS+=\"static_node=uinput\"' | sudo tee /etc/udev/rules.d/60-modlab-wheel.rules\n  sudo udevadm control --reload && sudo udevadm trigger /dev/uinput\n"); }
        if (f != was && !xbox) { was = f; say("Force feedback: %s", T(of(f))); }
        usleep(100000);
    }
    say("%s", L("Gestopt.", "Stopped."));
    return 0;                                           // the motor stops in ~Worker
}
