// Colours and weather plan, without a game: g++ -std=c++17 -o /tmp/t core_test.cpp && /tmp/t
#include <cstdio>
#include <random>
#include "../weather_core.h"
using namespace mlw;
static int bad = 0;
#define CHECK(c, what) do { if (!(c)) { ++bad; printf("FAIL %s\n", what); } } while (0)

static void hue(const Colour &c, float &r, float &g, float &b) {
    const float m = std::max({c.rgb[0], c.rgb[1], c.rgb[2]});
    r = c.rgb[0] / m; g = c.rgb[1] / m; b = c.rgb[2] / m;
}

int main() {
    Tuning t;
    float r, g, b;
    for (int c = 0; c < CLASSES; ++c) for (int f = 0; f < FIELDS; ++f) {
        float last = -1;
        for (int m = 0; m <= 24 * 60; m += 2) {
            const Colour x = sky_colour(c, f, m / 60.0f, t);
            CHECK(std::isfinite(x.level) && x.level >= 0 && x.level < 3, "level in range");
            for (float v : x.rgb) CHECK(std::isfinite(v) && v >= 0, "colour in range");
            if (last >= 0) CHECK(std::fabs(x.level - last) < 0.08f, "no jumps in brightness");
            last = x.level;
            hue(x, r, g, b);
            CHECK(!(g > r * 1.03f && g > b * 1.03f), "never green");
        }
        CHECK(std::fabs(sky_colour(c, f, 13, t).level - 1) < 1e-4f, "noon is 1");
        CHECK(std::fabs(sky_colour(c, f, 23.99f, t).level - sky_colour(c, f, 0, t).level) < 0.01f, "midnight joins");
    }
    hue(sky_colour(EXTRASUNNY, ZENITH, 13, t), r, g, b); CHECK(b == 1 && r < 0.55f, "clear sky is blue");
    hue(sky_colour(RAIN, ZENITH, 13, t), r, g, b); CHECK(r > 0.85f && g > 0.85f && b > 0.85f, "rain sky is grey");
    hue(sky_colour(SUNNY, SUN, 19.8f, t), r, g, b); CHECK(r == 1 && b < 0.3f, "low sun is orange");
    hue(sky_colour(EXTRASUNNY, HORIZON, 22, t), r, g, b); CHECK(b == 1, "no sunset glow left at 22:00");
    CHECK(sky_colour(SUNNY, SUN, 23, t).level == 0, "no sun at night");

    Colour x;
    place_colour(CLOUDY, ZENITH, 10.4f, t, x.rgb); hue(x, r, g, b); CHECK(b == 1 && r < 0.75f, "blue between the clouds");
    for (float h : {6.0f, 12.0f, 20.0f}) for (int c : {CLOUDY, RAIN, FOG}) {
        place_colour(c, SUN, h, t, x.rgb); hue(x, r, g, b); CHECK(r < 1.03f * b, "no warm light on the haze under clouds");
    }
    place_colour(RAIN, HORIZON, 12, t, x.rgb); hue(x, r, g, b); CHECK(b == 1 && r > 0.6f && r < 0.9f, "rain is blue grey");
    place_colour(EXTRASUNNY, AMBIENT, 11.5f, t, x.rgb); hue(x, r, g, b); CHECK(r > 0.6f, "shade is not blue paint");
    place_colour(SUNNY, SUN, 22.5f, t, x.rgb); hue(x, r, g, b); CHECK(b == 1, "moonlight, no orange, at night");
    for (int c = 0; c < CLASSES; ++c) for (int f = 0; f < FIELDS; ++f) for (int m = 0; m < 24 * 60; m += 2) {
        place_colour(c, f, m / 60.0f, t, x.rgb);
        CHECK(std::fabs(luma(x.rgb) - 1) < 0.02f, "our colours do not change the brightness");
        hue(x, r, g, b); CHECK(!(g > r * 1.03f && g > b * 1.03f), "never green in the game");
    }
    CHECK(night_of(12, t) == 1 && night_of(0, t) == 1, "night slider neutral");
    t.night = 0.5f; CHECK(night_of(12, t) == 1 && night_of(0, t) < 0.6f, "night slider"); t.night = 1;

    std::mt19937 rng(1);
    std::uniform_real_distribution<float> u(0, 1);
    for (int region = 0; region < REGIONS; ++region) {
        int now = SUNNY, count[CLASSES] = {}, n = 24 * 4000;
        for (int h = 0; h < n; ++h) {
            const int next = next_class(now, region, h % 24, 1, u(rng), u(rng));
            CHECK(next >= 0 && next < CLASSES && type_of(next, region) >= 0, "valid weather");
            CHECK(class_of(type_of(next, region)) == next, "the type belongs to the class");
            CHECK(next != RAIN || now == CLOUDY || now == RAIN, "rain comes from clouds");
            CHECK(next != SAND || region == DESERT, "sand only in the desert");
            CHECK(next != SMOG || region == LA, "smog only in Los Santos");
            now = next;
            ++count[now];
        }
        printf("region %d:", region);
        for (int c : count) printf(" %4.1f%%", 100.0f * c / n);
        printf("\n");
        CHECK(count[RAIN] > 0 && count[RAIN] < n / 4, "rain everywhere, not too often");
        for (int h = 0; h < 5000; ++h) { now = next_class(now, region, h % 24, 0, u(rng), u(rng)); CHECK(now != RAIN, "no rain at 0"); }
    }
    printf(bad ? "%d failed\n" : "ok\n", bad);
    return bad != 0;
}
