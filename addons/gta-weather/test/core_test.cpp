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
    place_colour(SAN_ANDREAS, CLOUDY, ZENITH, 10.4f, t, x.rgb); hue(x, r, g, b); CHECK(b == 1 && r < 0.75f, "blue between the clouds");
    for (float h : {6.0f, 12.0f, 20.0f}) for (int c : {CLOUDY, RAIN, FOG}) {
        place_colour(SAN_ANDREAS, c, SUN, h, t, x.rgb); hue(x, r, g, b); CHECK(r < 1.03f * b, "no warm light on the haze under clouds");
    }
    place_colour(SAN_ANDREAS, RAIN, HORIZON, 12, t, x.rgb); hue(x, r, g, b); CHECK(b == 1 && r > 0.6f && r < 0.9f, "rain is blue grey");
    place_colour(SAN_ANDREAS, EXTRASUNNY, AMBIENT, 11.5f, t, x.rgb); hue(x, r, g, b); CHECK(r > 0.6f, "shade is not blue paint");
    place_colour(SAN_ANDREAS, SUNNY, SUN, 22.5f, t, x.rgb); hue(x, r, g, b); CHECK(b == 1, "moonlight, no orange, at night");
    CHECK(real_sky(false, SUNNY, 12) && real_sky(true, RAIN, 19) && !real_sky(true, SUNNY, 23) && !real_sky(false, SUNNY, 2), "the sky of the engine by day, the stars of the game at night");
    CHECK(!real_sky(true, SAND, 12) && !real_sky(true, NONE, 12), "not in a sandstorm or a special scene");
    int flips = 0;
    bool shown = false;
    for (int m = 0; m < 48 * 60; ++m) { const bool now = real_sky(shown, SUNNY, m / 60.0f); flips += now != shown; shown = now; }
    CHECK(flips == 4, "one change in the morning and one in the evening");
    for (float e = -90; e < 90; e += 0.5f) CHECK(sky_light(e) > 0 && sky_light(e + 0.5f) < 0.1f, "usable sky brightness");
    CHECK(sky_light(-4) < sky_light(0) && sky_light(0) < sky_light(20), "brighter as the sun climbs");
    place_colour(SAN_ANDREAS, SUNNY, SUN, 20, t, x.rgb); hue(x, r, g, b); CHECK(r == 1 && g > 0.45f && g < 0.7f && b > 0.2f && b < 0.5f, "clouds are gold at sunset, not orange paint");
    place_colour(SAN_ANDREAS, SUNNY, ZENITH, 13, t, x.rgb); hue(x, r, g, b); CHECK(b == 1 && r < 0.45f, "deep blue by day");
    for (Title title : {SAN_ANDREAS, VICE_CITY, GTA3}) for (int c : {EXTRASUNNY, SUNNY, CLOUDY, RAIN}) for (int f : {ZENITH, HORIZON, CLOUD}) for (int m = 0; m < 24 * 60; m += 2) {
        place_colour(title, c, f, m / 60.0f, t, x.rgb); hue(x, r, g, b); CHECK((title == VICE_CITY && dusk_of(m / 60.0f) > 0 ? g > 0.6f * (r + b) / 2 : g > 0.93f * (r + b) / 2), "no purple sky or clouds");
    }
    for (int c = 0; c < CLASSES; ++c) for (int f = 0; f < FIELDS; ++f) for (int m = 0; m < 24 * 60; m += 2) {
        place_colour(SAN_ANDREAS, c, f, m / 60.0f, t, x.rgb);
        CHECK(std::fabs(luma(x.rgb) - 1) < 0.02f, "our colours do not change the brightness");
        hue(x, r, g, b); CHECK(!(g > r * 1.03f && g > b * 1.03f), "never green in the game");
    }
    for (Title title : {VICE_CITY, GTA3}) for (int c : {EXTRASUNNY, SUNNY, CLOUDY, RAIN, FOG}) for (int f = 0; f < FIELDS; ++f) for (int m = 0; m < 24 * 60; m += 2) {
        place_colour(title, c, f, m / 60.0f, t, x.rgb);
        CHECK(std::fabs(luma(x.rgb) - 1) < 0.02f, "our colours do not change the brightness of the older games");
        hue(x, r, g, b); CHECK(!(g > r * 1.03f && g > b * 1.03f), "never green in the older games");
    }
    CHECK(class_of(VICE_CITY, 5) == RAIN && class_of(VICE_CITY, 6) == NONE && class_of(GTA3, 4) == NONE && class_of(SAN_ANDREAS, 20) == NONE, "weather types per game");
    CHECK(night_of(12, t) == 1 && night_of(0, t) == 1, "night slider neutral");
    t.night = 0.5f; CHECK(night_of(12, t) == 1 && night_of(0, t) < 0.6f, "night slider"); t.night = 1;

    std::mt19937 rng(1);
    std::uniform_real_distribution<float> u(0, 1);
    for (int region = 0; region < REGIONS; ++region) {
        const Title title = region == VICE ? VICE_CITY : region == LIBERTY ? GTA3 : SAN_ANDREAS;
        int now = SUNNY, count[CLASSES] = {}, n = 24 * 4000;
        for (int h = 0; h < n; ++h) {
            const int next = next_class(now, region, h % 24, 1, u(rng), u(rng));
            CHECK(next >= 0 && next < CLASSES && type_of(next, region) >= 0, "valid weather");
            CHECK(class_of(title, type_of(next, region)) == next, "the type belongs to the class");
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
    // the height of the sun
    CHECK(sun_height(13, 56) == 56 && std::fabs(sun_height(20, 30) - 1.5f) < 0.2f && std::fabs(sun_height(6, 30) - 1.5f) < 0.2f && sun_height(1, 30) == -8, "the sun rises before six and sets after eight");
    for (float h = 0; h < 24; h += 1 / 60.0f) CHECK(std::fabs(sun_height(h + 1 / 60.0f, 50) - sun_height(h, 50)) < 0.3f, "the sun does not jump");
    printf(bad ? "%d failed\n" : "ok\n", bad);
    return bad != 0;
}
