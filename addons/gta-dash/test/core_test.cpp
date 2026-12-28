// Tests of dash_core.h: the numbers on the dial and everything that is drawn. With a folder it saves pictures of the dial.
#include "../dash_core.h"
#include <cstdio>
#include <fstream>
#include <sstream>

using namespace dash;
#define CHECK(x) do { if (!(x)) { std::printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #x); std::exit(1); } } while (0)

struct Svg {                    // draws, and keeps the edges of what was drawn
    std::ostringstream out;
    float x0 = 1e9f, y0 = 1e9f, x1 = -1e9f, y1 = -1e9f;
    int items = 0;
    void see(P p, float r)
    {
        CHECK(std::isfinite(p.x) && std::isfinite(p.y) && std::isfinite(r) && r > 0);
        x0 = std::min(x0, p.x - r); y0 = std::min(y0, p.y - r); x1 = std::max(x1, p.x + r); y1 = std::max(y1, p.y + r);
        ++items;
    }
    static std::string paint(const char *what, uint32_t c)
    {
        char b[96];
        std::snprintf(b, sizeof b, "%s=\"rgb(%u,%u,%u)\" %s-opacity=\"%.3f\"", what, c & 255, c >> 8 & 255, c >> 16 & 255, what, (c >> 24) / 255.f);
        return b;
    }
    void line(const P *p, int n, uint32_t c, float w)
    {
        CHECK(n >= 2);
        out << "<polyline fill=\"none\" stroke-width=\"" << w << "\" " << paint("stroke", c) << " points=\"";
        for (int i = 0; i < n; ++i) { see(p[i], w / 2); out << p[i].x << "," << p[i].y << " "; }
        out << "\"/>\n";
    }
    void disc(P m, float r, uint32_t c) { see(m, r); out << "<circle cx=\"" << m.x << "\" cy=\"" << m.y << "\" r=\"" << r << "\" " << paint("fill", c) << "/>\n"; }
};

static const float DT = 1 / 60.f;
static Report car(float v, int kind = CAR, int id = 5) { Report r; r.in_car = true; r.speed = v; r.kind = kind; r.id = id; return r; }

static void numbers()
{
    Dial d;
    for (int i = 0; i < 60; ++i) d.step(car(0), {}, DT);
    CHECK(d.shown == 1 && d.speed == 0 && d.gear == 1 && std::fabs(d.rpm - 720) < 80);
    int top = 1, back = 0;
    float most = 0;
    for (int i = 0; i < 60 * 25; ++i) {         // flat out to 158 km/h
        d.step(car(std::min(44.f, i * DT * 3)), {}, DT);
        if (d.gear < top) ++back;
        top = std::max(top, d.gear);
        most = std::max(most, d.rpm);
    }
    CHECK(top == 5 && back == 0 && most > 5000 && most < 6200 * 1.02f && std::fabs(d.speed - 44) < .1f);
    for (int i = 0; i < 60 * 6; ++i) d.step(car(std::max(0.f, 44 - i * DT * 9)), {}, DT);
    CHECK(d.gear == 1 && d.speed < .1f && d.rpm < 1000);
    Report r = car(-4);
    r.reverse = true;
    for (int i = 0; i < 60; ++i) d.step(r, {}, DT);
    CHECK(d.gear == -1 && std::fabs(d.speed - 4) < .1f && d.rpm > 900);
    for (int i = 0; i < 30; ++i) d.step(car(4), {}, DT);
    CHECK(d.gear == 1);

    Engine e;                                   // the engine sound knows better
    e.valid = true; e.rpm = 6190; e.redline = 7309; e.gear = 3;
    for (int i = 0; i < 60; ++i) d.step(car(21), e, DT);
    CHECK(d.gear == 3 && std::fabs(d.rpm - 6190) < 5 && d.redline == 7309 && d.scale() == 8);
    d.step(car(21, BIKE, 6), {}, DT);           // another vehicle: no sweep from the old numbers
    CHECK(d.scale() == 12 && d.speed == 21);
    d.step(car(8, HEAVY, 7), {}, DT);
    CHECK(d.scale() == 3);
    for (int i = 0; i < 5; ++i) d.step({}, {}, DT);
    CHECK(d.shown > 0 && d.shown < 1);
    for (int i = 0; i < 60; ++i) d.step({}, {}, DT);
    CHECK(d.shown == 0);
    d.step(car(8), {}, 30);                     // after a loading screen
    CHECK(std::isfinite(d.rpm) && std::isfinite(d.speed));
    std::puts("OK   speed, engine speed and gear");
}

static void picture(const char *dir)
{
    struct { const char *name; float v, rpm, red; int gear, kind; bool mph, dutch; float w, h, size; } all[] = {
        {"car", 21.1f, 6190, 7309, 3, CAR, false, true, 1920, 1080, 1}, {"fast", 53, 7250, 7309, 6, CAR, false, false, 3840, 2160, 1},
        {"bike", 30.5f, 9400, 11000, 4, BIKE, true, true, 1920, 1080, 1}, {"truck", 13.1f, 1900, 2600, 5, HEAVY, false, true, 1920, 1080, 1.6f},
        {"plane", 72.4f, 0, 6200, 1, SPEED_ONLY, false, true, 1920, 1080, 1}, {"reverse", 3.4f, 1800, 6200, -1, CAR, false, true, 1280, 720, .6f},
        {"wide", 24.9f, 2400, 6200, 4, CAR, false, true, 3440, 1440, 1}};
    for (auto &a : all) {
        Dial d;
        d.shown = 1; d.speed = a.v; d.rpm = a.rpm; d.redline = a.red; d.gear = a.gear; d.kind = a.kind;
        Svg s;
        paint(s, d, {a.mph, a.dutch, a.size}, a.w, a.h);
        const P m = place(a.w, a.h, a.size);
        const float r = R * a.size * a.h / 1080 + .5f;
        CHECK(s.items > 5);
        CHECK(s.x0 >= m.x - r && s.x1 <= m.x + r && s.y0 >= m.y - r && s.y1 <= m.y + r);      // nothing outside the disc
        CHECK(s.x1 < a.w && s.y1 < a.h * (1 - 120 / 1080.f) && s.x0 > a.w / 2 && s.y0 > a.h / 4);     // clear of the name of the area and the weapon
        if (dir) {
            std::ofstream f(std::string(dir) + "/" + a.name + ".svg");
            f << "<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"" << m.x - r - 10 << " " << m.y - r - 10 << " " << 2 * r + 20 << " " << 2 * r + 20
              << "\" width=\"320\" height=\"320\"><rect x=\"0\" y=\"0\" width=\"100%\" height=\"100%\" transform=\"translate(" << m.x - r - 10 << " " << m.y - r - 10 << ")\" fill=\"#5b4a35\"/>\n"
              << s.out.str() << "</svg>\n";
        }
    }
    Dial d;
    Svg s;
    paint(s, d, {}, 1920, 1080);
    CHECK(s.items == 0);                        // not driving: nothing on the screen
    for (char c : std::string("0123456789Rkmuhp/")) CHECK(Pen(c).width > 0 && !Pen(c).lines.empty());
    std::puts("OK   the dial on every screen size");
}

int main(int argc, char **argv)
{
    numbers();
    picture(argc > 1 ? argv[1] : nullptr);
    return 0;
}
