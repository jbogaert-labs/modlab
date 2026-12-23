// ModLab speedometer: what the dial shows and how it is drawn. Plain C++17 without Windows, ReShade or ImGui, so the test can
// draw it as well (test/core_test.cpp).
//
// Engine speed and gear come from the ModLab engine sound when that plays the car, so the needle and the sound agree. For
// every other car the same Drivetrain works them out from the road speed: San Andreas itself has no engine speed.
#pragma once
#include "../gta-engine/engine_core.h"

namespace dash {
enum Kind { SPEED_ONLY = 0, CAR = 1, BIKE = 2, HEAVY = 3, KINDS };      // same as in the script; the first has no gearbox

inline mle::Config config(int kind)
{
    mle::Config c;                          // a car: 6200 rpm, five gears
    c.top_speed = 0;
    if (kind == BIKE) { c.idle_rpm = 1300; c.redline = 11000; c.launch_rpm = 4500; c.gears = 6; c.ratio = {.30f, .45f, .60f, .74f, .87f, 1, 1, 1, 1, 1}; c.shift_s = .10f; }
    if (kind == HEAVY) { c.idle_rpm = 600; c.redline = 2600; c.launch_rpm = 1200; c.gears = 6; c.ratio = {.14f, .25f, .38f, .55f, .76f, 1, 1, 1, 1, 1}; c.wheel_top = 38; c.shift_s = .30f; }
    return c;
}

struct Report {                 // one frame of the game
    bool in_car = false, reverse = false, air = false;
    int id = 0, kind = SPEED_ONLY;
    float speed = 0;            // m/s
};
struct Engine {                 // what the engine sound says; valid: it plays this car
    bool valid = false;
    float rpm = 0, redline = 0;
    int gear = 0;               // -1: reverse
};

struct Dial {                   // what is on the screen
    float shown = 0;            // 0..1, fades in and out
    float speed = 0, rpm = 0, redline = 6200;
    int gear = 1, kind = SPEED_ONLY;

    void step(const Report &r, const Engine &e, float dt)
    {
        dt = std::max(0.f, std::min(dt, .1f));
        const bool show = r.in_car;
        shown = mle::clamp01(shown + (show ? dt : -dt) / .25f);
        if (!show) { id = 0; return; }              // keeps its last numbers while it fades out
        const bool fresh = r.id != id || r.kind != kind;
        if (fresh) { id = r.id; kind = r.kind; drive = {}; cfg = config(kind); }
        const float v = std::fabs(r.speed);
        speed = fresh ? v : speed + (v - speed) * (1 - std::exp(-dt / .06f));
        if (kind == SPEED_ONLY) return;
        mle::Input in;
        in.in_car = true; in.speed = v; in.air = r.air;
        in.throttle = r.reverse ? 0.f : -1.f;       // nobody reports the pedals: work them out from the speed
        in.brake = r.reverse ? .5f : 0.f;
        drive.reverse = r.reverse;
        for (float left = dt; left > 0; left -= .005f) drive.step(cfg, in, std::min(left, .005f));     // also steady at 20 fps
        const float to = e.valid ? e.rpm : drive.rpm;
        redline = e.valid ? e.redline : cfg.redline;
        gear = e.valid ? e.gear : r.reverse ? -1 : drive.gear;
        rpm = fresh ? to : rpm + (to - rpm) * (1 - std::exp(-dt / .03f));
    }
    // End of the scale: whole thousands above the redline.
    int scale() const { return std::max(3, (int)std::ceil(redline * 1.04f / 1000)); }

private:
    int id = 0;
    mle::Drivetrain drive;
    mle::Config cfg;
};

struct Style { bool mph = false, dutch = true; float size = 1; };

struct P { float x, y; };
constexpr uint32_t rgba(uint32_t rgb, uint32_t a) { return (rgb >> 16 & 255) | (rgb & 0xff00) | (rgb & 255) << 16 | a << 24; }   // ImU32

// Numbers and letters as lines with round ends. The font of ReShade is made of coarse pixels, and each player can change it.
// A letter is one unit high, y goes down.
class Pen {
public:
    std::vector<std::vector<P>> lines;
    float width = 0;

    explicit Pen(char c)
    {
        switch (c) {
        case '0': arc(.3f, .3f, .3f, .3f, 180, 360); arc(.3f, .7f, .3f, .3f, 0, 180); to(0, .3f); width = .6f; break;
        case '1': at(.04f, .2f); to(.3f, 0); at(.3f, 0); to(.3f, 1); width = .34f; break;
        case '2': arc(.3f, .29f, .28f, .29f, 188, 398); to(.02f, 1); at(.02f, 1); to(.6f, 1); width = .6f; break;
        case '3': arc(.28f, .25f, .25f, .25f, 200, 450); up(); arc(.28f, .75f, .3f, .25f, 270, 520); width = .58f; break;
        case '4': at(.46f, 1); to(.46f, 0); at(.46f, 0); to(0, .7f); at(0, .7f); to(.64f, .7f); width = .64f; break;
        case '5': at(.54f, 0); to(.1f, 0); at(.1f, 0); to(.06f, .46f); at(.06f, .46f); arc(.28f, .68f, .3f, .32f, 223, 518); width = .58f; break;
        case '6': arc(.3f, .69f, .3f, .31f, 0, 360); up(); arc(.52f, .69f, .52f, .69f, 180, 262); width = .6f; break;
        case '7': at(0, 0); to(.58f, 0); at(.58f, 0); to(.2f, 1); width = .58f; break;
        case '8': arc(.3f, .25f, .25f, .25f, 0, 360); up(); arc(.3f, .75f, .3f, .25f, 0, 360); width = .6f; break;
        case '9': arc(.3f, .31f, .3f, .31f, 0, 360); up(); arc(.08f, .31f, .52f, .69f, 0, 82); width = .6f; break;
        case 'R': at(0, 1); to(0, 0); at(0, 0); to(.28f, 0); arc(.28f, .28f, .28f, .28f, 270, 450); to(0, .56f); at(.3f, .56f); to(.58f, 1); width = .58f; break;
        case 'k': at(0, 0); to(0, 1); at(.42f, .34f); to(0, .74f); at(.17f, .6f); to(.44f, 1); width = .44f; break;
        case 'm': at(0, 1); to(0, .34f); at(0, .56f); arc(.19f, .56f, .19f, .22f, 180, 360); to(.38f, 1); at(.38f, .56f); arc(.57f, .56f, .19f, .22f, 180, 360); to(.76f, 1); width = .76f; break;
        case 'u': at(0, .34f); to(0, .76f); arc(.21f, .76f, .21f, .24f, 180, 0); to(.42f, .34f); at(.42f, .5f); to(.42f, 1); width = .42f; break;
        case 'h': at(0, 0); to(0, 1); at(0, .56f); arc(.21f, .56f, .21f, .22f, 180, 360); to(.42f, 1); width = .42f; break;
        case 'p': at(0, .34f); to(0, 1.28f); arc2(.22f, .67f, .22f, .33f); width = .44f; break;
        case '/': at(.34f, -.04f); to(0, 1.1f); width = .34f; break;
        }
    }

private:
    void up() { lines.emplace_back(); }
    void at(float x, float y) { lines.push_back({{x, y}}); }
    void to(float x, float y) { lines.back().push_back({x, y}); }
    void arc2(float x, float y, float rx, float ry) { up(); arc(x, y, rx, ry, 0, 360); }
    void arc(float x, float y, float rx, float ry, float a, float b)
    {
        if (lines.empty()) up();
        const int n = std::max(3, (int)(std::fabs(b - a) / 9));
        for (int i = 0; i <= n; ++i) {
            const float t = (a + (b - a) * i / n) * mle::PI / 180;
            const P p{x + rx * std::cos(t), y + ry * std::sin(t)};
            if (!lines.back().empty() && std::hypot(lines.back().back().x - p.x, lines.back().back().y - p.y) < .005f) continue;
            lines.back().push_back(p);
        }
    }
};

// Draw needs line(const P *, int n, uint32_t colour, float width) and disc(P centre, float radius, uint32_t colour).
template <class Draw> void write(Draw &d, const std::string &s, P mid, float h, float w, uint32_t col)
{
    std::vector<Pen> pens;
    const float gap = w / h + .11f;             // between the edges of two strokes
    float total = -gap;
    for (char c : s) { pens.emplace_back(c); total += pens.back().width + gap; }
    float x = mid.x - total * h / 2;
    const float y = mid.y - h / 2;
    for (const Pen &p : pens) {
        for (std::vector<P> l : p.lines) {
            if (l.size() < 2) continue;
            for (P &q : l) q = {x + q.x * h, y + q.y * h};
            d.line(l.data(), (int)l.size(), col, w);
            d.disc(l.front(), w / 2, col); d.disc(l.back(), w / 2, col);        // also closes a loop without a seam
        }
        x += (p.width + gap) * h;
    }
}

constexpr float R = 146;        // of the disc, on a screen 1080 pixels high

// Middle of the dial: right, above the line where the game writes the name of the area.
inline P place(float w, float h, float size) { const float s = h / 1080; return {w - (52 + R * size) * s, h - (132 + R * size) * s}; }

template <class Draw> void paint(Draw &d, const Dial &g, const Style &st, float w, float h)
{
    if (g.shown <= 0 || w < 100 || h < 100) return;
    const float s = h / 1080 * st.size, from = 140 * mle::PI / 180, sweep = 260 * mle::PI / 180;
    const P m = place(w, h, st.size);
    auto col = [&](uint32_t rgb, float a) { return rgba(rgb, (uint32_t)std::lround(255 * a * g.shown)); };
    auto on = [&](float r, float t) { return P{m.x + r * s * std::cos(from + sweep * t), m.y + r * s * std::sin(from + sweep * t)}; };
    auto arc = [&](float a, float b, uint32_t c) {
        if (b - a < .002f) return;
        std::vector<P> p;
        const int n = std::max(2, (int)std::ceil((b - a) * 90));
        for (int i = 0; i <= n; ++i) p.push_back(on(126, a + (b - a) * i / n));
        d.line(p.data(), (int)p.size(), c, 10 * s);
    };
    const uint32_t orange = 0xff9f1c, red = 0xff3b30, white = 0xffffff;
    d.disc(m, R * s, col(0x0a0d12, .62f));
    const bool gears = g.kind != SPEED_ONLY;
    if (gears) {
        const int top = g.scale();
        const float full = top * 1000.f, now = mle::clamp01(g.rpm / full), limit = g.redline / full;
        const bool hot = g.rpm > g.redline * .96f;
        arc(now, limit, col(white, .16f));
        arc(std::max(now, limit), 1, col(red, .75f));
        arc(0, now, col(hot ? red : orange, 1));
        const int half = top > 9 ? top : top * 2, every = top > 9 ? 2 : 1;      // a bike: a mark per 1000, a number per 2000
        for (int i = 0; i <= half; ++i) {
            const float k = (float)i * top / half, t = k / top;
            const bool big = std::fabs(k - std::round(k / every) * every) < .01f, over = k * 1000 >= g.redline;
            const P l[2] = {on(116, t), on(big ? 104.f : 110.f, t)};
            d.line(l, 2, over ? col(0xff5a4f, 1) : col(white, big ? .95f : .5f), (big ? 3 : 2) * s);
            if (big) write(d, std::to_string((int)std::lround(k)), on(89, t), 13 * s, 2.1f * s, over ? col(0xff5a4f, 1) : col(0xdfe5ee, 1));
        }
        const P n[2] = {on(98, now), on(130, now)};
        d.line(n, 2, col(white, 1), 5 * s);
        d.disc(n[0], 2.5f * s, col(white, 1)); d.disc(n[1], 2.5f * s, col(white, 1));
    }
    const int v = std::min(999, (int)std::lround(g.speed * (st.mph ? 2.236936f : 3.6f)));
    write(d, std::to_string(v), {m.x, m.y - 2 * s}, (v > 99 ? 43 : 50) * s, 8.4f * s, col(white, 1));
    write(d, st.mph ? "mph" : st.dutch ? "km/u" : "km/h", {m.x, m.y + 42 * s}, 14 * s, 2 * s, col(0xc3ccd8, 1));
    if (gears) {
        const P b[2] = {{m.x, m.y + 88 * s}, {m.x, m.y + 98 * s}};      // a square with round corners: a fat short line and discs
        const float r = 9 * s, x = 23 * s, y0 = b[0].y - 20 * s, y1 = b[1].y + 15 * s;
        const uint32_t c = col(orange, 1);
        const P up[2] = {{m.x, y0}, {m.x, y1}}, wide[2] = {{m.x, y0 + r}, {m.x, y1 - r}};
        d.line(up, 2, c, 2 * (x - r)); d.line(wide, 2, c, 2 * x);
        for (float sx : {-1.f, 1.f}) for (float cy : {y0 + r, y1 - r}) d.disc({m.x + sx * (x - r), cy}, r, c);
        write(d, g.gear < 0 ? "R" : std::to_string(std::max(1, std::min(9, g.gear))), {m.x, (y0 + y1) / 2}, 25 * s, 5.2f * s, col(0x14100a, 1));
    }
}
}  // namespace dash
