// Tests of ambience_core.h and ogg.h:  core_test <a 48 kHz ogg file>
#include "../ogg.h"
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iterator>
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); exit(1); } } while (0)
using namespace amb;

static Input at(float x, float y, float hour, float city = 0) { Input i; i.x = x; i.y = y; i.z = 20; i.hour = hour; i.city = city; return i; }
static SoundPtr tone(float hz, float sec, float level)
{
    auto s = std::make_shared<Sound>();
    for (int i = 0; i < (int)(sec * RATE); ++i) s->pcm.push_back((int16_t)(32767 * level * std::sin(2 * PI * hz * i / RATE)));
    return s;
}
static float rms(const std::vector<float> &b, int c = -1)
{
    double e = 0; int n = 0;
    for (size_t i = 0; i < b.size(); ++i) if (c < 0 || (int)(i % 2) == c) { e += b[i] * b[i]; ++n; }
    return (float)std::sqrt(e / n);
}
static float play(Mixer &m, const Input &in, float sec, bool live = true, int c = -1)
{
    std::vector<float> b(480 * 2), last;
    for (int i = 0, n = (int)(sec * 100); i < n; ++i) { m.render(in, live, b.data(), 480); if (i >= n - 20) last.insert(last.end(), b.begin(), b.end()); for (float v : b) CHECK(std::fabs(v) <= .901f); }
    return rms(last, c);
}
static std::vector<Layer> scene(const char *t)
{
    std::vector<Layer> l; std::string e;
    CHECK(parse_scene(t, l, e));
    for (auto &x : l) for (size_t i = 0; i < x.files.size(); ++i) x.sounds.push_back(tone(1000, .5f, .5f));
    return l;
}

int main(int argc, char **argv)
{
    float s[SIGNALS];
    signals(at(2490, -1670, 13, 1), s);         // Grove Street at noon
    CHECK(s[CITY_DAY] > .95f && s[CITY_NIGHT] < .01f && s[DESERT_DAY] == 0 && s[SEA] == 0);
    signals(at(2490, -1670, 1, 1), s);
    CHECK(s[CITY_NIGHT] > .95f && s[CITY_DAY] < .01f);
    signals(at(100, 1900, 13), s);              // Bone County
    CHECK(s[DESERT_DAY] > .9f && s[COUNTRY_DAY] < .05f && s[WIND] > .7f && s[CITY_DAY] == 0);
    signals(at(-1500, 2500, 23.5f), s);         // Tierra Robada
    CHECK(s[DESERT_NIGHT] > .9f);
    signals(at(-1000, -1500, 13), s);           // Flint County
    CHECK(s[COUNTRY_DAY] > .9f && s[DESERT_DAY] < .05f);
    signals(at(-1000, -1500, 6.5f), s);
    CHECK(s[DAWN] > .9f);
    Input b = at(400, -1950, 13, .5f); b.water = .45f; b.water_distance = 15;
    signals(b, s);
    CHECK(s[SEA] > .9f);
    b.water_distance = 200; signals(b, s); CHECK(s[SEA] == 0);
    b = at(2490, -1670, 13, 1); b.z = 500; signals(b, s); CHECK(s[CITY_DAY] < .3f && s[WIND] > .95f);
    for (float h = 0; h < 24; h += .1f)         // no gap and no double at any hour, no jump at midnight
        { signals(at(2490, -1670, h, 1), s); CHECK(std::fabs(s[CITY_DAY] + s[CITY_NIGHT] - 1) < .01f); }
    float before = 0;
    for (float y = 300; y < 900; y += 2) { signals(at(100, y, 13), s); CHECK(s[DESERT_DAY] >= before - .001f && s[DESERT_DAY] - before < .03f); before = s[DESERT_DAY]; }
    b.x = NAN; b.water = INFINITY; b.rain = NAN; signals(b, s);
    for (float v : s) CHECK(v >= 0 && v <= 1);
    puts("OK   signals per place and hour");

    std::vector<Layer> l; std::string e;
    CHECK(parse_scene("# comment\nloop sea -20 sea.ogg\r\nshot city_night -12 30 90 a.ogg b.ogg # x\nhit -3 0.4 1 t.ogg\n", l, e) && l.size() == 3);
    CHECK(l[0].kind == Layer::LOOP && l[0].signal == SEA && l[1].files.size() == 2 && l[1].max == 90 && l[2].kind == Layer::HIT);
    for (const char *t : {"", "loop sea -20", "loop sea x a.ogg", "loop moon -20 a.ogg", "loop sea -20 ..\\a.ogg", "loop sea -20 c:a.ogg", "loop sea 40 a.ogg", "loop sea -20 a.ogg b.ogg",
                          "shot sea -20 0 5 a.ogg", "shot sea -20 9 5 a.ogg", "hit -3 0 9 a.ogg", "hit -3 .5 .2 a.ogg", "play sea -20 a.ogg"}) { l.clear(); CHECK(!parse_scene(t, l, e)); }
    puts("OK   scene.txt, wrong lines refused");

    Input town = at(2490, -1670, 13, 1), dry = at(100, 1900, 13);
    Mixer m(scene("loop city_day 0 a.ogg"));
    float open = play(m, town, 3);
    CHECK(std::fabs(open - .3535f) < .02f);
    std::vector<float> one(960);
    m.render(dry, true, one.data(), 480); CHECK(rms(one) > open * .95f);   // moving away is gradual
    CHECK(play(m, dry, 25) < .001f);
    play(m, town, 25);
    Input car = town; car.in_car = true; car.speed = 30;
    float driving = play(m, car, 3); CHECK(driving < open * .4f && driving > open * .1f);
    Input room = at(2000, 1000, 13); room.z = 1000; room.indoors = true;
    float in = play(m, room, 5); CHECK(in > 0 && in < open * .05f);
    CHECK(play(m, town, 3, false) == 0);        // paused
    CHECK(play(m, town, 3) > open * .9f);
    puts("OK   loops fade between places, car, indoors and pause");

    Mixer sea(scene("loop sea 0 a.ogg"));
    Input beach = at(400, -1950, 13); beach.water = .5f; beach.water_distance = 15; beach.water_pan = 1;
    float left = play(sea, beach, 6, true, 0), right = play(sea, beach, .5f, true, 1);
    CHECK(right > left * 2);
    Mixer shot(scene("shot city_day 0 2 4 a.ogg b.ogg"), 5);
    int count = 0; size_t was = 0;
    for (int i = 0; i < 6000; ++i) { shot.render(town, true, one.data(), 480); if (shot.playing() > was) ++count; was = shot.playing(); }
    CHECK(count >= 14 && count <= 32);           // about one every 3 s in a minute
    Mixer hit(scene("hit 0 0 .5 far.ogg\nhit 0 .5001 1 near.ogg"));
    play(hit, town, 1); hit.strike(1);
    CHECK(play(hit, town, .2f) > .1f && hit.playing() == 1);
    play(hit, town, 1); CHECK(hit.playing() == 0);
    hit.strike(.2f); CHECK(hit.playing() == 1);
    for (int i = 0; i < 100; ++i) hit.strike(1);
    CHECK(hit.playing() <= 12); play(hit, town, 1);     // stays below the limit
    town.rain = .2f; signals(town, s); CHECK(s[RAIN] > .4f && s[RAIN_HEAVY] == 0 && s[RAIN_ROOF] == 0);
    town.rain = 1; signals(town, s); CHECK(s[RAIN] == 1 && s[RAIN_HEAVY] == 1);
    Mixer roof(scene("loop rain_roof 0 a.ogg"));
    CHECK(play(roof, town, 5) < 1e-6f);
    car.rain = 1; CHECK(play(roof, car, 25) > open * .9f);   // full sound in the car
    Mixer two(scene("loop city_day 0 a.ogg\nloop rain 0 a.ogg\nhit 0 0 1 t.ogg"));
    town.rain = 0; two.place = false; CHECK(play(two, town, 5) < 1e-6f);        // F6: only the rain and the thunder are left
    two.strike(1); CHECK(two.playing() == 1 && play(two, town, .2f) > .1f); play(two, town, 1);
    town.rain = 1; CHECK(play(two, town, 25) > .1f);
    two.sky = false; two.strike(1); CHECK(two.playing() == 0 && (play(two, town, 5), play(two, town, 1)) < 1e-6f);
    two.place = true; town.rain = 0; CHECK(play(two, town, 25) > .1f);
    puts("OK   sea from its side, distant sounds, thunder far and near, rain, rain on the roof, limit");

    if (argc > 1) {
        std::ifstream f(argv[1], std::ios::binary);
        std::vector<uint8_t> d((std::istreambuf_iterator<char>(f)), {});
        auto o = read_ogg(d, e);
        CHECK(o && o->frames() > 1000);
        for (size_t cut = 0; cut < d.size(); cut += d.size() / 60 + 1) { std::vector<uint8_t> h(d.begin(), d.begin() + cut); read_ogg(h, e); }
        uint32_t r = 7;
        for (int i = 0; i < 60; ++i) { auto h = d; for (int k = 0; k < 8; ++k) { r = r * 1664525 + 1013904223; h[r % h.size()] ^= (uint8_t)(r >> 24); } read_ogg(h, e); }
        puts("OK   Ogg file read; cut and damaged files do no harm");
    }
}
