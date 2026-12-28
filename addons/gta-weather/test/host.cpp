// Runs the add-on's own code against a made-up game object, on Linux (winstub/ stands in for Windows): ../test.sh
// With LibertyCity.exe, ViceCity.exe or SanAndreas.exe as arguments: also check that every function and address is found in that file (read only).
#include <fstream>
#include <iterator>
#include "../modlab_gta_weather.cpp"

DWORD g_ticks = 1000;
MH_STATUS WINAPI MH_Initialize() { return MH_OK; }
MH_STATUS WINAPI MH_Uninitialize() { return MH_OK; }
MH_STATUS WINAPI MH_CreateHook(LPVOID, LPVOID, LPVOID *) { return MH_OK; }
MH_STATUS WINAPI MH_EnableHook(LPVOID) { return MH_OK; }
MH_STATUS WINAPI MH_DisableHook(LPVOID) { return MH_OK; }

static int bad = 0;
#define CHECK(c, what) do { if (!(c)) { ++bad; printf("FAIL %s\n", what); } } while (0)

static uint8_t tod[0x5000], engine_obj[0x1000], fog_actor[0x400], fog_comp[0x400];
static uint8_t *engine_ptr = engine_obj, classic_flag, minute, hour;
static int16_t type_new, type_old, type_forced = -1, region_id;
static float blend_v;
static int dirty;

static void game_colours(uint8_t *t) {      // a green sky, as with Classic Lighting
    float *c = (float *)(t + TOD_LIVE);
    for (int i = 0; i < 0x194 / 4; i += 4) { c[i] = 0.1f; c[i + 1] = 0.6f; c[i + 2] = 0.1f; c[i + 3] = 1; }
}
static int refreshed;
static void game_set_classic(void *world, bool on) { if (classic_flag != on) { classic_flag = on; if (world == engine_obj) ++refreshed; } }
static void *game_world(void *engine) { return engine; }
// The console of the engine with the two variables for the clouds.
struct FakeVariable { void **table; int32_t whole; float real; int set; };
static FakeVariable detail_var, steps_var;
static void *find_variable(void *, const char16_t *name, bool) { return std::u16string(name) == CLOUD_STEPS ? &steps_var : std::u16string(name) == CLOUD_DETAIL ? &detail_var : nullptr; }
static void *as_int(void *v) { return &((FakeVariable *)v)->whole; }
static void *as_float(void *v) { return &((FakeVariable *)v)->real; }
static void set_variable(void *v, const char16_t *text, unsigned flags) {
    auto *var = (FakeVariable *)v;
    var->whole = 0;
    for (; *text; ++text) var->whole = var->whole * 10 + (*text - u'0');
    var->real = (float)var->whole;
    var->set += flags == 0x08000000u;
}
// The physical sky of the level, its sun and the painted dome.
static uint8_t cloud_actor[0x400], cloud_layer[0x400], cloud_copy[0x400], cloud_parent[0x400];
static Number cloud_numbers[24];
static int scalars;
static float last_scalar[24];
static void game_scalar(uint8_t *m, const uint8_t *info, float v) { if (m == cloud_copy) { ++scalars; last_scalar[info[0]] = v; } }
static uint8_t sky_actor[0x400], sky_air[0x400], sun_actor[0x400], sun_lamp[0x400], dome[0x200];
static int hidden_calls;
static float game_ground = 220, game_bright = 8, seen_ground, seen_bright;
static float &air_value(size_t o) { return *(float *)(sky_air + o); }
static void game_clouds(uint8_t *) { seen_ground = air_value(0x1FC); seen_bright = air_value(0x278); air_value(0x1FC) = game_ground; for (int n = 0; n < 3; ++n) air_value(0x278 + 4 * n) = game_bright; }
static void game_hide(uint8_t *c, bool hide, bool) { ++hidden_calls; c[COMPONENT_HIDDEN] = (uint8_t)((c[COMPONENT_HIDDEN] & ~4) | (hide ? 4 : 0)); }
static float game_fog = 0.02f;
static uintptr_t game_fog_update(uint8_t *a, float) { uint8_t *c = *(uint8_t **)(a + FOG_COMPONENT); *(float *)(c + FOG_DENSITY) = game_fog; *(float *)(c + FOG_SECOND) = game_fog; return 0; }
static void game_dirty(uint8_t *) { ++dirty; }
static uintptr_t game_weather(uintptr_t, uintptr_t, uintptr_t, uintptr_t) {     // one minute of the game's clock
    if (++minute >= 60) { minute = 0; hour = (hour + 1) % 24; type_old = type_new; type_new = type_forced >= 0 ? type_forced : 8; }
    blend_v = minute / 60.0f;
    return 0;
}

// ReShade with two variables per effect; its other functions stop the test. (Linux: a member function pointer holds the place in
// the table of virtual functions.)
using RT = reshade::api::effect_runtime;
using UV = reshade::api::effect_uniform_variable;
static float fx[3][4] = {{9}, {0.2f}, {0.7f, 0.8f, 0.9f}};
static const char *const fx_names[3] = {"MaxFogFactorOld", "MaxFogFactor", "FogColor"};
static void rt_enumerate(void *self, const char *effect, void (*cb)(RT *, UV, void *), void *user) {
    if (!strcmp(effect, "AdaptiveFog.fx")) for (uint64_t i = 0; i < 3; ++i) cb((RT *)self, UV{i + 1}, user);
}
static void rt_name(void *, UV v, char *name, size_t *size) { snprintf(name, *size, "%s", fx_names[v.handle - 1]); }
static void rt_get(void *, UV v, float *out, size_t n, size_t) { std::copy_n(fx[v.handle - 1], n, out); }
static void rt_set(void *, UV v, const float *in, size_t n, size_t) { std::copy_n(in, n, fx[v.handle - 1]); }
static void rt_none() { printf("FAIL unexpected call to ReShade\n"); exit(1); }
template <class F> static size_t slot(F f) { uintptr_t v; memcpy(&v, &f, sizeof v); return v / sizeof(void *); }

static void test_effects() {
    void *table[128];
    std::fill_n(table, 128, (void *)rt_none);
    table[slot(static_cast<void (RT::*)(const char *, void (*)(RT *, UV, void *), void *)>(&RT::enumerate_uniform_variables))] = (void *)rt_enumerate;
    table[slot(static_cast<void (RT::*)(UV, char *, size_t *) const>(&RT::get_uniform_variable_name))] = (void *)rt_name;
    table[slot(static_cast<void (RT::*)(UV, float *, size_t, size_t) const>(&RT::get_uniform_value_float))] = (void *)rt_get;
    table[slot(static_cast<void (RT::*)(UV, const float *, size_t, size_t)>(&RT::set_uniform_value_float))] = (void *)rt_set;
    void **object = table;
    RT *rt = (RT *)&object;
    CHECK(g_active, "active for the effects");
    follow_update(rt);
    CHECK(fx[1][0] < 0.2f && fx[0][0] == 9 && fx[2][2] >= fx[2][0], "the fog effect follows, a similar name does not");
    on_open_overlay(rt, true, {});
    CHECK(fx[1][0] == 0.2f && fx[2][1] == 0.8f, "the preset is back when its window opens");
    on_open_overlay(rt, false, {});
}

// The evening of the game as the log of 24 December has it, one row per hour from 18:00: sky low and high, ambient, clouds.
static const float kEvening[13][4] = {{0.708f, 0.160f, 0.523f, 5}, {0.354f, 0.055f, 0.312f, 6.7f}, {0.134f, 0.043f, 0.185f, 2.7f}, {0.210f, 0.022f, 0.102f, 0.5f}, {0.056f, 0.006f, 0.054f, 0.31f},
    {0.032f, 0.001f, 0.037f, 0.07f}, {0.003f, 0, 0.020f, 0.02f}, {0.003f, 0, 0.023f, 0.02f}, {0.004f, 0, 0.033f, 0.02f}, {0.004f, 0, 0.037f, 0.02f}, {0.005f, 0, 0.041f, 0.02f}, {0.048f, 0, 0.071f, 0.02f}, {0.291f, 0.007f, 0.126f, 0.5f}};
static float g_clock;
static void evening_colours(uint8_t *t) {
    float *c = (float *)(t + TOD_LIVE), at = clampf(g_clock - 18, 0, 11.999f), f = at - (int)at, v[4];
    for (int n = 0; n < 4; ++n) v[n] = kEvening[(int)at][n] * (1 - f) + kEvening[(int)at + 1][n] * f;
    for (int i = 0; i < 0x194 / 4; ++i) c[i] = 1;
    const struct { size_t o; float v; } set[] = {{C_LOWER, v[0]}, {C_UPPER, v[1]}, {C_SKYLIGHT, v[2]}, {C_CLOUD, v[3]}, {C_CLOUD_DENSITY, 1}, {C_CLOUD_GLOW, 0}, {C_STARS, g_clock > 23 && g_clock < 29 ? 1.6f : 0.02f}};
    for (const auto &s : set) for (int n = 0; n < 3; ++n) c[s.o / 4 + n] = s.v;
}
static float seen_cloud, picture[0x900 / 4];
static void test_night() {
    const auto theirs = o_tod_colours; const auto clouds = o_clouds_update;
    o_tod_colours = evening_colours;
    o_clouds_update = [](uint8_t *t) { seen_cloud = *(float *)(t + TOD_LIVE + C_CLOUD_DENSITY); };
    const float *live = (const float *)(tod + TOD_LIVE);
    *(uint8_t **)(tod + TOD_CLOUDS) = cloud_actor; *(uint8_t **)(cloud_actor + ACTOR_COMPONENT) = cloud_layer;
    *(float **)(tod + TOD_PICTURE) = picture;
    float &gain = picture[0x2CC / 4], &glow = picture[0x47C / 4];
    g_cfg.on = true; g_cfg.bare = true;
    for (const int kind : {0, 4, 8}) {          // clear, cloudy, rain
        type_old = type_new = (int16_t)kind; type_forced = -1; blend_v = 0; g_smooth = Smooth(); gain = 5; glow = 0.1f;
        cloud_layer[COMPONENT_HIDDEN] = 0; g_shape.gone = false;
        float last[5] = {}, worst[5] = {}, rise = 0, gone = 0, back = 0;
        for (int i = 0; i < 12 * 60 * 30; ++i) {        // one hour of the game is a minute, 30 pictures a second
            g_clock = 18 + i / 1800.0f; g_ticks += i % 3 ? 33 : 34;
            hour = (uint8_t)((int)g_clock % 24); minute = (uint8_t)((int)(g_clock * 60) % 60);
            g_old = g_new = kind; g_blend_now = 0; g_hours_now = std::fmod(g_clock, 24.0f);
            const float g0 = g_clock < 23 ? 5 : 4, w0 = g_clock < 23 || g_clock > 29 ? 0.1f : 1.6f;        // harder than the game does it
            gain = g0; glow = w0;
            hook_tod_colours(tod); hook_clouds_update(tod);
            if (cloud_layer[COMPONENT_HIDDEN] & 4) { if (!gone) gone = g_clock; } else if (gone && !back) back = g_clock;
            if (i % 30) continue;
            const float now[5] = {luma(live + C_LOWER / 4) * live[C_LOWER / 4 + 3], luma(live + C_SKYLIGHT / 4) * live[C_SKYLIGHT / 4 + 3], luma(live + C_CLOUD / 4), gain, glow};
            for (int n = 0; n < 5 && i; ++n) worst[n] = std::max(worst[n], std::fabs(std::log((now[n] + 0.02f) / (last[n] + 0.02f))));
            if (g_clock > 19 && g_clock < 24) rise = std::max(rise, now[0] - last[0]);
            if (i % 900 == 0 && kind == 0) printf("%05.2f sky %.4f ambient %.3f cloud %.3f density %.3f stars %.2f gain %.2f glow %.2f\n", std::fmod(g_clock, 24.0f), now[0], now[1], now[2], seen_cloud, live[C_STARS / 4], gain, glow);
            std::copy_n(now, 5, last);
        }
        printf("type %d: most in a second: sky %.1f%% ambient %.1f%% clouds %.1f%% gain %.1f%% glow %.1f%%; clouds gone %.2f back %.2f\n", kind, 100 * worst[0], 100 * worst[1], 100 * worst[2], 100 * worst[3], 100 * worst[4], gone, back);
        for (float w : worst) CHECK(w < 0.07f, "nothing jumps in the evening");
        CHECK(rise < 0.0005f, "the sky does not light up again after sunset");
        CHECK(kind == 8 ? !gone && live[C_STARS / 4] < 0.01f : gone > 20.3f && gone < 21.5f && back > 28.5f, "no clouds in a clear night, and they stay in rain");
    }
    *(void **)(tod + TOD_PICTURE) = nullptr; *(uint8_t **)(tod + TOD_CLOUDS) = nullptr;
    o_tod_colours = theirs; o_clouds_update = clouds; g_smooth = Smooth(); g_cfg.on = false; type_old = type_new = 1; hour = 12; minute = 0;
}

// The rest of the picture: a jump of the game, a bridge overhead, a hold by the game, and the line in the log.
static void test_picture() {
    const Title was_title = g.title; g.title = SAN_ANDREAS; g_cfg.on = true; g_smooth = Smooth();
    *(float **)(tod + TOD_PICTURE) = picture; *(uint8_t **)(tod + TOD_CLOUDS) = nullptr;
    float &open = *(float *)(tod + TOD_OPEN_SKY); uint8_t &held = ((uint8_t *)picture)[PICTURE_HELD];
    const size_t at[5] = {0x2CC, 0x47C, 0x31C, 0x2AC, 0x29C}; float want[5] = {5, 0.5f, 1.1f, 1, 1.25f};
    type_old = type_new = 1; hour = 4; minute = 35;
    float worst = 0;
    const auto run = [&](int frames) { for (int i = 0; i < frames; ++i) {
        float before[5]; for (int n = 0; n < 5; ++n) before[n] = picture[at[n] / 4];
        g_ticks += 33; hook_weather_update(0, 0, 0, 0);
        if (!held) for (int n = 0; n < 5; ++n) picture[at[n] / 4] = want[n];
        hook_tod_colours(tod); hook_clouds_update(tod); hook_lamps_update(tod, 0.033f);
        if (!held) for (int n = 0; n < 5; ++n) worst = std::max(worst, std::fabs(std::log((picture[at[n] / 4] + 0.05f) / (before[n] + 0.05f)))); } };
    held = 0; open = 1; run(300); worst = 0;
    want[0] = 2.5f; want[2] = 1.6f; want[4] = 0.9f; run(1);
    CHECK(picture[0x2CC / 4] > 4.9f && picture[0x31C / 4] < 1.12f, "a jump of the game is not on the screen"); run(400);
    printf("a jump of the game: most in one picture %.2f%%, after thirteen seconds %.2f of %.2f\n", worst * 100, picture[0x2CC / 4], want[0]);
    CHECK(worst < 0.004f && std::fabs(picture[0x2CC / 4] - 2.5f) < 0.3f, "it glides there");
    run(6000); want[0] = 5; for (int i = 0; i < 150; ++i) { open = 1 - i / 150.0f; want[0] = 5 - 3 * i / 150.0f; run(1); } run(60);
    printf("under a bridge after seven seconds: %.2f of 2\n", picture[0x2CC / 4]); CHECK(picture[0x2CC / 4] < 2.4f, "a tunnel follows the game");
    held = 1; picture[0x2CC / 4] = 3; run(30); CHECK(picture[0x2CC / 4] == 3, "held: left alone"); held = 0; want[0] = 5; worst = 0; run(1); CHECK(picture[0x2CC / 4] < 3.1f, "and no jump after it");
    *(void **)(tod + TOD_PICTURE) = nullptr; open = 0; g.title = was_title; g_smooth = Smooth(); g_cfg.on = false; type_old = type_new = 1; hour = 12; minute = 0;
}

// Contrast and saturation: less in a rainy night, those of the game in a starry one, in snow, by day and after switching off.
static void test_grey() {
    const Title was_title = g.title; g.title = SAN_ANDREAS; g_cfg.on = true; g_cfg.bare = true; g_smooth = Smooth(); g_snow = false;
    *(float **)(tod + TOD_PICTURE) = picture; *(uint8_t **)(tod + TOD_CLOUDS) = nullptr; *(float *)(tod + TOD_OPEN_SKY) = 1; ((uint8_t *)picture)[PICTURE_HELD] = 0;
    float &contrast = picture[0x2AC / 4], &colour = picture[0x29C / 4]; bool every = true; float worst = 0; uint8_t fixed = 2, past = 0;
    const auto run = [&](int frames) { for (int i = 0; i < frames; ++i) { const float was = colour; g_ticks += 33; hour = fixed; minute = past; hook_weather_update(0, 0, 0, 0); if (every) { contrast = 1.35f; colour = 1; }
        hook_tod_colours(tod); hook_clouds_update(tod); hook_lamps_update(tod, 0.033f); if (i) worst = std::max(worst, std::fabs(colour - was)); } };
    const auto game = [&] { return std::fabs(contrast - 1.35f) < 0.002f && std::fabs(colour - 1) < 0.002f; };
    contrast = 1.35f; colour = 1; type_forced = -1; g_cfg.plan = false;
    for (const bool often : {true, false}) {            // the game writes them every picture, or only once
        every = often; fixed = 2;
        type_old = type_new = 8; run(3000); printf("rainy night: contrast %.3f, saturation %.3f\n", contrast, colour); CHECK(std::fabs(colour - 0.62f) < 0.01f && std::fabs(contrast - 1.2285f) < 0.01f, "less colour in a rainy night");
        g_snow = true; run(3000); CHECK(game(), "not in snow"); g_snow = false;
        run(3000); type_old = type_new = 1; run(3000); CHECK(game(), "not in a starry night");
        type_old = type_new = 8; run(3000); fixed = 13; run(3000); CHECK(game(), "not by day");
        fixed = 2; run(3000); g_cfg.on = false; run(3); CHECK(contrast == 1.35f && colour == 1, "nothing stays behind"); g_cfg.on = true; run(3000);
        CHECK(std::fabs(colour - 0.62f) < 0.01f, "and it does not add up"); g_cfg.on = false; run(3); g_cfg.on = true;
    }
    g_cfg.on = true; type_old = type_new = 8; every = true; g_smooth = Smooth(); fixed = 12; run(3000); fixed = 2; run(30); printf("a second after a jump from noon: saturation %.3f\n", colour); CHECK(colour < 0.64f, "a film that jumps to the night has its colours at once");
    fixed = 22; run(1000); type_old = type_new = 1; run(1000); CHECK(game(), "a starry evening after it");
    type_old = type_new = 8;
    fixed = 17; run(3000); worst = 0; for (int m = 0; m < 360; ++m) { fixed = (uint8_t)(17 + m / 60); past = (uint8_t)(m % 60); run(30); } past = 0;
    printf("saturation from five till eleven: %.3f, most in one picture %.4f\n", colour, worst); CHECK(worst < 0.004f && std::fabs(colour - 0.62f) < 0.01f, "it glides in the evening");
    *(void **)(tod + TOD_PICTURE) = nullptr; g.title = was_title; g_smooth = Smooth(); g_cfg.on = false; g_cfg.plan = true; type_old = type_new = 1; hour = 12; minute = 0;
}

// Snow, the cities, mist, lightning and northern lights.
static float camera_plain[3] = {0, 0, 10}; static uint8_t *camera_matrix; static uint8_t burst_v, flash_v; static uint32_t thunder_v;
static void test_extra() {
    const auto theirs = o_tod_colours; const Title was_title = g.title; g.title = SAN_ANDREAS;
    o_tod_colours = evening_colours;
    const float *live = (const float *)(tod + TOD_LIVE);
    g.camera = &camera_matrix; g.camera_plain = (uint8_t *)camera_plain; g.burst = &burst_v; g.flash = &flash_v; g.thunder = &thunder_v;
    *(void **)(tod + TOD_PICTURE) = nullptr; *(uint8_t **)(tod + TOD_CLOUDS) = nullptr;
    g_cfg.on = true; g_cfg.plan = true; type_forced = -1; region_id = VEGAS; type_old = type_new = 11; hour = 12; minute = 0; g_smooth = Smooth(); g_snow = false;
    const auto run = [&](int frames, bool clock = false) { for (int i = 0; i < frames; ++i) { g_ticks += 33; if (clock || !i) hook_weather_update(0, 0, 0, 0); g_clock = g_hours_now; hook_tod_colours(tod); hook_fog_update(fog_actor, 0.033f); } };
    run(400);
    const auto bright = [&](size_t o) { return luma(live + o / 4) * live[o / 4 + 3]; };
    // the cities
    CHECK(city_at(2000, 0) == SAN_ANDREAS && city_at(5427, -1027) == VICE_CITY && city_at(5796, 1832) == GTA3 && city_at(NAN, 0) == SAN_ANDREAS, "where the cities are");
    const auto red = [&](Title c, float h) { float x[3]; place_colour(c, SUNNY, HORIZON, h, Tuning(), x); return x[0] / x[1]; };
    printf("red/green low in the sky at 19:30: San Andreas %.2f, Vice City %.2f, Liberty City %.2f\n", red(SAN_ANDREAS, 19.5f), red(VICE_CITY, 19.5f), red(GTA3, 19.5f));
    CHECK(red(VICE_CITY, 19.5f) > red(SAN_ANDREAS, 19.5f) + 0.1f && std::fabs(red(GTA3, 19.5f) - 1) < std::fabs(red(SAN_ANDREAS, 19.5f) - 1), "pink evenings, grey ones");
    camera_plain[0] = 5796; camera_plain[1] = 1832; float before = live[C_LOWER / 4], worst = 0;
    for (int i = 0; i < 600; ++i) { run(1); worst = std::max(worst, std::fabs(live[C_LOWER / 4] / before - 1)); before = live[C_LOWER / 4]; }
    CHECK(g_city == GTA3 && worst < 0.02f, "a city comes in slowly");
    g_cfg.cities = false; CHECK(mood() == SAN_ANDREAS, "city mood off"); g_cfg.cities = true;
    int seen[CLASSES] = {};
    for (int d = 0; d < 24 * 60 * 200; ++d) { hook_weather_update(0, 0, 0, 0); if (!minute) { CHECK(class_now(type_new) >= 0 || type_new == 8, "a known type"); ++seen[std::max(class_now(type_new), 0)]; } }
    printf("Liberty City, 200 days: rain %.0f%%, clouds %.0f%%\n", seen[RAIN] / 48.0, seen[CLOUDY] / 48.0);
    CHECK(seen[RAIN] > 0.12 * 4800, "it rains more there");
    // snow
    type_old = type_new = 11; hour = 12; minute = 10; run(300); const float dry = bright(C_LOWER);
    flash_v = burst_v = 1; thunder_v = 99; g_want = SNOW; run(2); CHECK(g_snow && class_now(type_new) == RAIN && !flash_v && !burst_v && !thunder_v && modlab_weather_snow() == 1, "it snows, without lightning");
    for (int i = 0; i < 60 * 30; ++i) hook_weather_update(0, 0, 0, 0);
    CHECK(g_snow && class_now(type_new) == RAIN && class_now(type_old) == RAIN, "and it goes on");
    region_id = COUNTRY; for (int i = 0; i < 180; ++i) hook_weather_update(0, 0, 0, 0); CHECK(g_snow && class_now(type_new) == RAIN, "also in another region");
    hour = 12; minute = 0; type_old = type_new = 16; run(2); run(900); const float snow = bright(C_LOWER);
    g_snow = false; run(900); printf("sky at noon: clear %.3f, snow %.3f, rain %.3f\n", dry, snow, bright(C_LOWER)); CHECK(snow > bright(C_LOWER) * 1.3f, "lighter than rain");
    g_want = SNOW; run(2); type_new = 11; run(2); CHECK(!g_snow, "over when something else changes the weather");
    g_want = SNOW; run(2); type_forced = 16; run(2); CHECK(!g_snow, "over when a mission asks for rain"); type_forced = -1;
    g_want = SNOW; run(2); CHECK(g_snow, "again"); g_want = SUNNY; run(2); CHECK(!g_snow && type_new == 13, "over when another is picked, and sunny is clear in the city");
    g_want = SNOW; run(2); option(23, -1); run(2); CHECK(g_snow, "reading does not stop it"); option(23, 0); run(2); CHECK(!g_snow && class_now(type_new) == CLOUDY, "Normal in the menu stops the snow"); option(23, 0); run(2); CHECK(class_now(type_new) == CLOUDY, "and does nothing without snow");
    CHECK(!(option(14, -1) >> 7 & 1), "not in the menu without the shelter that shows it");
    // lightning
    type_old = type_new = 16; hour = 1; minute = 0; run(2); run(1200); const float night = bright(C_SKYLIGHT); flash_v = 1; run(1); const float lit = bright(C_SKYLIGHT); flash_v = 0; run(20);
    printf("light at night: %.3f, in lightning %.3f, two thirds of a second later %.3f\n", night, lit, bright(C_SKYLIGHT)); CHECK(lit > night + 0.2f && std::fabs(bright(C_SKYLIGHT) - night) < 0.01f, "lightning lights the street and is gone");
    const float hole = bright(C_LOWER), deck = luma(live + C_CLOUD_GLOW / 4); flash_v = 1; run(1);
    printf("lightning at night: holes %.4f -> %.4f, clouds %.4f -> %.4f\n", hole, bright(C_LOWER), deck, luma(live + C_CLOUD_GLOW / 4));
    CHECK(bright(C_LOWER) < hole + 0.04f && luma(live + C_CLOUD_GLOW / 4) > deck + 0.05f, "the clouds light up, not only the holes in them"); flash_v = 0; run(30);
    hour = 13; run(2); run(1200); const float noon = bright(C_LOWER); flash_v = 1; run(1); CHECK(bright(C_LOWER) > noon + 0.2f, "by day as before"); flash_v = 0; run(30); hour = 1; run(2); run(1200);
    for (const Place &p : PLACES) if (p.light) { flash_v = 1; run(1); for (int n = 0; n < 3; ++n) CHECK(live[p.offset / 4 + n] <= 1.0001f, "lamp at most 1"); flash_v = 0; run(30); }
    g_cfg.flashes = false; flash_v = 1; run(1); CHECK(bright(C_SKYLIGHT) < night + 0.01f, "lightning off"); g_cfg.flashes = true; flash_v = 0;
    // mist
    float *fog = (float *)(fog_comp + FOG_DENSITY); fog[1] = 0.2f; fog[3] = 0; float *z = (float *)(fog_comp + COMPONENT_PLACE) + 2; *z = 5000;
    game_fog = 0.02f; type_old = type_new = 11; g_day = 4; hour = 3; minute = 0; run(2); run(900); CHECK(fog[3] == 0, "no mist at three");
    hour = 6; minute = 10; dirty = 0; run(2); run(900); printf("mist at six: second layer %.4f, fall %.2f, height %.0f, sent %d times in 900 pictures\n", fog[2], fog[3], fog[4], dirty);
    CHECK(fog[2] > 0.012f && fog[3] == MIST_FALL && fog[4] == -5000 && fog[1] == 0.2f && dirty < 400, "mist from the water up");
    hour = 11; minute = 0; run(2); run(900); CHECK(fog[3] == 0 && fog[4] == 0 && fog[2] < 0.02f, "and the layer of the game is back");
    hour = 6; run(2); run(900); g_cfg.on = false; run(2); CHECK(fog[3] == 0 && fog[4] == 0 && fog[2] == 0.02f, "off: all of the game"); g_cfg.on = true;
    // northern lights
    g_cfg.aurora = 2; hour = 0; minute = 5; type_old = type_new = 11; run(2); run(1500); const float code = live[C_STARS / 4 + 3]; printf("northern lights: %.2f\n", code); CHECK(code > 16 * 60 && std::fabs(std::fmod(code, 16.f) - 2.983f) < 0.01f, "northern lights beside the milky way");
    g_cfg.aurora = 0; run(1500); CHECK(std::fabs(live[C_STARS / 4 + 3] - 2.983f) < 0.01f, "and none"); g_cfg.aurora = 1;
    o_tod_colours = theirs; g.title = was_title; g.camera = nullptr; g_city = SAN_ANDREAS; g_smooth = Smooth(); g_cfg.on = false; type_old = type_new = 1; region_id = SF; hour = 12; minute = 0;
}

// Sunny weather in the cities by day looks like the clear type; everything else stays.
static void test_clear() {
    static uint8_t spot_bytes[0x40]; float *spot = (float *)spot_bytes; static uint8_t *no_camera = nullptr;
    uint8_t *const plain = g.camera_plain, **const cam = g.camera;
    g.camera = &no_camera; g.camera_plain = spot_bytes;
    g.title = SAN_ANDREAS; g.region = &region_id; region_id = LA; type_forced = -1; g_want = -1; g_snow = false;
    g_cfg.on = true; g_cfg.plan = false; g_cfg.clear_sunny = true; g_cfg.cities = true;
    const auto tick = [&](int n = 1) { for (int i = 0; i < n; ++i) { g_ticks += 33; hook_weather_update(0, 0, 0, 0); } };
    const auto go = [&](Title where) { spot[0] = where == SAN_ANDREAS ? 0 : 5000; spot[1] = where == VICE_CITY ? -2000 : where == GTA3 ? 3000 : 0; };
    const auto put = [&](int h, int m, int a, int b) { hour = h; minute = m; type_old = a; type_new = b; };
    for (const Title where : {VICE_CITY, GTA3}) {
        go(where); tick(); CHECK(g_city == where, "the city of the test");
        for (const int kind : {1, 5, 10, 14, 18}) {      // the menu holds a sunny weather at noon
            put(12, 5, 4, 4); tick(3); type_old = type_new = type_forced = kind; tick();
            CHECK(type_old == 13 && type_new == 13 && type_forced == kind, "sunny is clear at once, what is held stays");
            tick(180); CHECK(type_old == 13 && type_new == 13 && type_forced == kind, "and stays so for hours");
            while (hour != 21) tick();
            tick(5); CHECK(type_old == kind && type_new == kind, "at night the weather that was asked for");
            while (hour != 8) tick();
            tick(5); CHECK(type_old == 13 && type_new == 13, "clear again in the morning");
            type_forced = -1;
        }
        for (int kind = 0; kind < 20; ++kind) if (class_now(kind) != SUNNY) for (const int h : {3, 7, 12, 19, 23}) {
            put(h, 0, kind, kind); type_forced = kind; tick(130);
            CHECK(type_old == kind && type_new == kind, "every other weather stays");
            type_forced = -1;
        }
        for (const int h : {20, 23, 0, 3}) { put(h, 5, 1, 1); type_forced = 1; tick(100); CHECK(type_old == 1 && type_new == 1, "a night stays"); type_forced = -1; }
        // a jump of the clock into the night and back
        put(12, 5, 4, 4); tick(); type_old = type_new = 1; tick(); CHECK(type_new == 13, "clear by day");
        hour = 23; tick(); CHECK(type_old == 1 && type_new == 1, "a jump to the night brings the real one back");
        hour = 12; tick(); CHECK(type_old == 13 && type_new == 13, "and a jump to the day the clear one");
        // to San Andreas and back
        go(SAN_ANDREAS); tick(); CHECK(type_old == 1 && type_new == 1, "San Andreas after a teleport: its own weather");
        go(where); tick(); CHECK(type_old == 13 && type_new == 13, "back in the city");
        // asked for extra sunny: that is not ours to undo
        type_old = type_new = type_forced = 13; tick(); hour = 23; tick(); CHECK(type_new == 13, "extra sunny that was picked stays at night"); type_forced = -1;
        // the switch
        g_cfg.clear_sunny = false; put(12, 5, 1, 1); tick(); type_old = type_new = 1; tick(); CHECK(type_old == 1 && type_new == 1, "switched off");
        g_cfg.clear_sunny = true; tick(); CHECK(type_old == 13 && type_new == 13, "switched on"); g_cfg.on = false; tick(); CHECK(type_old == 1 && type_new == 1, "whole add-on off"); g_cfg.on = true;
        // unknown numbers: nothing is written
        for (const int odd : {-1, 20, 99}) { put(12, 5, odd, 1); tick(); CHECK(type_old == odd && type_new == 1, "nothing written when a type is unknown"); }
        put(12, 5, 1, 1); type_forced = 44; tick(); CHECK(type_old == 1 && type_new == 1, "nor when a held one is"); type_forced = -1;
        // snow
        put(12, 5, 4, 4); tick(); g_want = SNOW; tick(); CHECK(g_snow && class_now(type_new) == RAIN, "snow"); tick(200); CHECK(g_snow && class_now(type_new) == RAIN && class_now(type_old) == RAIN, "keeps snowing"); g_snow = false;
        // driving in without a jump: only at the full hour
        go(SAN_ANDREAS); tick(); put(12, 5, 1, 1); tick(2); CHECK(type_new == 1, "San Andreas");
        spot[1] = where == VICE_CITY ? -2000 : 3000; tick(); spot[0] = 3200; tick(); type_old = type_new = 1;
        for (int i = 0; i < 20; ++i) { spot[0] += 20; tick(); }
        CHECK(g_city == where && type_old == 1 && type_new == 1, "no change while driving in");
        type_forced = 1; while (minute) tick(); CHECK(type_old == 1 && type_new == 13, "from the full hour on it slowly clears"); type_forced = -1;
    }
    // the plan keeps walking: clouds and rain still come, and sunny by day never shows
    g_cfg.plan = true; g_cfg.rain = 1; go(VICE_CITY); put(12, 5, 1, 1); tick(70);
    int seen[CLASSES] = {}, hazy = 0, night = 0, jumps = 0, was = type_new;
    for (int i = 0; i < 60 * 24 * 100; ++i) {
        tick(); jumps += type_new != was && minute; was = type_new;
        if (minute == 30) { ++seen[class_now(type_new)]; if (class_now(type_new) == SUNNY) ++(hour >= 6 && hour <= 18 ? hazy : night); }
    }
    printf("plan in Vice City, 100 days: clear %d, sunny %d at night and %d by day, cloudy %d, rain %d, fog %d\n", seen[EXTRASUNNY], night, hazy, seen[CLOUDY], seen[RAIN], seen[FOG]);
    CHECK(!hazy && !jumps && night && seen[CLOUDY] > 100 && seen[RAIN] && seen[FOG], "the plan goes on");
    // San Andreas: nothing of ours
    go(SAN_ANDREAS); tick(); int sunny = 0;
    for (int i = 0; i < 60 * 24 * 40; ++i) { tick(); sunny += type_new == 1; CHECK(g_clear.real[0] < 0 && g_clear.real[1] < 0 && type_new != 13, "San Andreas as before"); }
    CHECK(sunny > 1000, "sunny in San Andreas");
    g.camera = cam; g.camera_plain = plain; g_cfg.on = false; type_old = type_new = 1; region_id = SF;
}

int main(int argc, char **argv) {
    static void *vtable[0x400 / 8];
    *(void ***)engine_obj = vtable;
    vtable[ENGINE_WORLD / 8] = (void *)game_world;
    static void *console_table[32], *variable_table[32], **console_obj = console_table, *console_ptr = &console_obj;
    console_table[0xB0 / 8] = (void *)find_variable;
    variable_table[0x58 / 8] = (void *)as_int; variable_table[0x60 / 8] = (void *)as_float; variable_table[0x80 / 8] = (void *)set_variable;
    detail_var = {variable_table, 0, 0, 0}; steps_var = {variable_table, 128, 128, 0};
    g.console = &console_ptr;
    *(uint8_t **)(engine_obj + ENGINE_TOD) = tod;
    *(uint8_t **)(fog_actor + FOG_COMPONENT) = fog_comp;
    g.engine = &engine_ptr; g.classic = &classic_flag; g.minutes = &minute; g.hours = &hour;
    g.new_type = &type_new; g.old_type = &type_old; g.forced = &type_forced; g.region = &region_id; g.blend = &blend_v;
    g.mark_dirty = (uint8_t *)game_dirty;
    o_tod_colours = game_colours; o_set_classic = game_set_classic; o_fog_update = game_fog_update; o_weather_update = game_weather;
    const float *live = (const float *)(tod + TOD_LIVE), *up = live + C_UPPER / 4, *sky = live + C_SKYLIGHT / 4;
    const auto frame = [&] { g_ticks += 16; hook_weather_update(0, 0, 0, 0); hook_tod_colours(tod); hook_fog_update(fog_actor, 0.016f); };
    hour = 12; region_id = SF; type_old = type_new = 6;
    frame();
    CHECK(g_active, "active");
    test_effects();
    CHECK(up[2] > up[1] && up[1] > up[0], "the green sky became blue");
    for (int i = 0; i < PLACE_COUNT; ++i) { const float *c = live + PLACES[i].offset / 4; CHECK(!(c[1] > c[0] * 1.03f && c[1] > c[2] * 1.03f), "no green left"); }
    CHECK(sky[0] <= 1.0001f && sky[1] <= 1.0001f && sky[2] <= 1.0001f, "lamp colours at most 1");
    CHECK(*(float *)(fog_comp + FOG_DENSITY) < game_fog * 0.5f && dirty == 1, "less haze");
    const int before = dirty;
    for (int i = 0; i < 5; ++i) hook_fog_update(fog_actor, 0.016f);
    CHECK(dirty == before, "haze is only sent again when it changes");
    // the plan
    int seen[CLASSES] = {}, jumps = 0;
    for (int i = 0; i < 60 * 24 * 40; ++i) {
        const int was = type_new;
        hook_weather_update(0, 0, 0, 0);
        if (type_new != was && minute) ++jumps;
        ++seen[class_now(type_new)];
    }
    CHECK(!jumps, "weather changes at the full hour only");
    CHECK(seen[EXTRASUNNY] && seen[SUNNY] && seen[CLOUDY] && seen[RAIN] && seen[FOG], "variety in 40 days");
    type_forced = 19;
    for (int i = 0; i < 180; ++i) hook_weather_update(0, 0, 0, 0);
    CHECK(type_new == 19 && type_old == 19 && g_script, "a mission or the F2 menu wins");
    g_want = SUNNY;
    hook_weather_update(0, 0, 0, 0);
    CHECK(type_forced == -1 && class_now(type_new) == SUNNY, "a pick in the overlay lets go of a held weather");
    // fog and cloud: the brightness of the game, our colour
    hour = 9; type_old = type_new = 9; g_old = g_new = 9; g_blend_now = 0; g_hours_now = 9;
    hook_tod_colours(tod);
    g_ticks += 60000;
    for (int i = 0; i < 400; ++i) { g_ticks += 250; hook_tod_colours(tod); }
    const float *low = live + C_LOWER / 4;
    CHECK(low[2] >= low[0] && low[1] < low[2] * 1.05f && std::fabs(luma(low) * low[3] - 0.4576f) < 0.01f && std::fabs(luma(live + C_CLOUD / 4) - 0.4576f) < 0.01f, "no glow of the game left in fog");
    type_forced = -1;
    for (int h = 0; h < 24; ++h) for (int k = 0; k < 23; ++k) {        // every weather and hour gives usable numbers
        hour = h; type_old = k; type_new = (k + 5) % 23; g_old = type_old; g_new = type_new; g_blend_now = 0.4f; g_hours_now = h;
        hook_tod_colours(tod);
        for (const Place &p : PLACES) for (int n = 0; n < 4; ++n) { const float v = live[p.offset / 4 + n]; CHECK(std::isfinite(v) && v >= 0 && v <= 64, "usable colour"); }
    }
    // the older games: no region in the game, their own weather types
    for (const Title title : {VICE_CITY, GTA3}) {
        g.title = title; g.region = nullptr; type_forced = -1; type_old = type_new = 0; minute = 0;
        int count[CLASSES] = {};
        for (int i = 0; i < 60 * 24 * 40; ++i) {
            hook_weather_update(0, 0, 0, 0);
            if (minute == 0) { CHECK(type_new >= 0 && type_new < (title == VICE_CITY ? 5 : 3), "a type of this game"); ++count[class_now(type_new)]; }
        }
        CHECK(count[SUNNY] && count[CLOUDY] && count[RAIN] && (title == VICE_CITY) == (count[EXTRASUNNY] > 0), "variety in the older games");
        g_want = SAND;
        const int was = type_new;
        while (minute > 50) hook_weather_update(0, 0, 0, 0);
        CHECK(type_new >= 0 && type_new < 5 && was >= 0, "a weather that this game does not have is not asked for");
        g_old = g_new = 1; g_blend_now = 0; g_hours_now = 12; g_ticks += 60000;
        for (int i = 0; i < 20; ++i) { g_ticks += 1000; hook_tod_colours(tod); }
        CHECK(up[2] > up[1] && up[1] > up[0], "blue between the clouds in the older games");
    }
    g.title = SAN_ANDREAS; g.region = &region_id;
    // off
    g_cfg.on = false;
    hook_tod_colours(tod); hook_fog_update(fog_actor, 0.016f);
    CHECK(up[1] == 0.6f && *(float *)(fog_comp + FOG_DENSITY) == game_fog, "off = as the game has it");
    // sharper clouds
    g_cfg.on = true; g_cfg.clouds = 1;
    follow_cloud_quality(); follow_cloud_quality();
    CHECK(detail_var.whole == 1 && steps_var.real == 192 && detail_var.set == 1 && steps_var.set == 1, "clouds sharper, set once");
    steps_var.real = 40;
    follow_cloud_quality();
    CHECK(steps_var.real == 192, "stays after the game applies its own setting");
    g_cfg.clouds = 2; follow_cloud_quality();
    CHECK(steps_var.real == 256 && detail_var.whole == 1, "sharpest");
    g_cfg.on = false; follow_cloud_quality(); follow_cloud_quality();
    CHECK(detail_var.whole == 0 && steps_var.real == 40, "off = as the game has it");
    // a jump in time shows the new hour at once
    g_cfg.on = true; g_cfg.clouds = 1; type_old = type_new = 1; hour = 12; minute = 0;
    for (int i = 0; i < 5; ++i) { g_ticks += 1000; hook_weather_update(0, 0, 0, 0); hook_tod_colours(tod); }
    hour = 4; g_ticks += 16;
    hook_weather_update(0, 0, 0, 0);
    CHECK((int32_t)(g_smooth.hurry - g_ticks) > 0, "no slow dusk after loading a game");
    hook_tod_colours(tod);
    g_cfg.on = false;
    // the sky of the engine by day, the dome of the game at night and when switched off
    *(uint8_t **)(tod + TOD_SKY) = sky_actor; *(uint8_t **)(sky_actor + ACTOR_COMPONENT) = sky_air;
    *(uint8_t **)(tod + TOD_SUN) = sun_actor; *(uint8_t **)(sun_actor + ACTOR_COMPONENT) = sun_lamp;
    *(uint8_t **)(tod + TOD_DOME) = dome; *(float *)(tod + TOD_GROUND) = 220;
    *(float *)(sun_lamp + LIGHT_INTENSITY) = 3; memset(sun_lamp + LIGHT_COLOUR, 255, 4); *(float *)(sun_lamp + COMPONENT_ROTATION) = -50;
    game_clouds(tod);
    g.set_hidden = (uint8_t *)game_hide; o_clouds_update = game_clouds;
    const auto scene = [&](int h) { hour = h; minute = 0; type_old = type_new = 1; g_ticks += 5000; hook_weather_update(0, 0, 0, 0); hook_tod_colours(tod); hook_clouds_update(tod); };
    o_lamps_update = [](uint8_t *t, float) {       // as the game: the lamp gets darker with the height it has for the sun
        memset(sun_lamp + LIGHT_COLOUR, (int)(255 * clampf(*(float *)(t + TOD_SUN_HEIGHT) * 2.5f + 0.25f, 0, 1)), 4);
    };
    const auto dome_hidden = [&] { return (dome[COMPONENT_HIDDEN] & 4) != 0; };
    g_cfg.on = true; type_forced = -1;
    scene(12);
    CHECK(g_real_sky && dome_hidden() && hidden_calls == 1, "the dome is gone by day");
    CHECK(air_value(0x1FC) == 6360 && air_value(0x204) == 60 && std::fabs(air_value(0x210) - 0.0331f) < 1e-6f && air_value(0x278) > 1 && air_value(0x278) < 30, "the air of the earth");
    const float *toward = (const float *)(sky_air + AIR_SUN_DIRECTION);
    CHECK(sky_air[AIR_OTHER_SUN] == 1 && std::fabs(toward[2] - std::sin(50 / 57.2958f)) < 0.001f && toward[0] < -0.6f && std::fabs(toward[1]) < 0.001f, "at noon the sun is where the lamp is");
    *(float *)(sun_lamp + COMPONENT_ROTATION) = -30;
    scene(20);
    CHECK(g_real_sky && toward[2] > 0 && toward[2] < 0.06f && std::fabs(std::hypot(toward[0], toward[1], toward[2]) - 1) < 0.001f && air_value(0x290) == 3, "a low sun at sunset, though the lamp stays high");
    *(float *)(tod + TOD_SUN_HEIGHT) = -0.3f;        // for the game the sun is long gone
    hook_lamps_update(tod, 0.016f); hook_clouds_update(tod);
    CHECK(sun_lamp[LIGHT_COLOUR] > 100 && *(float *)(tod + TOD_SUN_HEIGHT) == -0.3f, "the lamp burns until our sun is down");
    g_cfg.on = false; hook_tod_colours(tod); hook_clouds_update(tod); hook_lamps_update(tod, 0.016f);
    CHECK(sun_lamp[LIGHT_COLOUR] == 0, "the lamp of the game when switched off");
    g_cfg.on = true; *(float *)(tod + TOD_SUN_HEIGHT) = 1; hook_lamps_update(tod, 0.016f);
    hidden_calls = 0;
    *(float *)(sun_lamp + COMPONENT_ROTATION) = -50;
    scene(12);
    game_ground = 219.5f; dirty = 0;
    hook_clouds_update(tod);
    CHECK(seen_ground == 220 && seen_bright == 8, "the game finds its own values");
    CHECK(air_value(0x1FC) == 6359.5f && dirty == 1, "the horizon stays put while climbing");
    for (int i = 0; i < 5; ++i) hook_clouds_update(tod);
    CHECK(dirty == 1 && hidden_calls == 1, "the sky is only sent again when it changes");
    const float noon = air_value(0x278);
    *(float *)(sun_lamp + LIGHT_INTENSITY) = 6;
    hook_clouds_update(tod);
    CHECK(std::fabs(air_value(0x278) - noon / 2) < 0.01f, "as bright with a stronger lamp");
    scene(1);
    CHECK(!g_real_sky && !dome_hidden() && air_value(0x1FC) == 219.5f && air_value(0x210) == 0 && air_value(0x278) == 8, "the stars at night, everything as the game has it");
    CHECK(!sky_air[AIR_OTHER_SUN] && toward[0] == 0 && toward[2] == 0 && air_value(0x290) == 0, "and its own sun");
    scene(12);
    g_cfg.sky = false; hook_clouds_update(tod);
    CHECK(!dome_hidden() && air_value(0x204) == 0, "sky switched off");
    g_cfg.sky = true; hook_clouds_update(tod);
    CHECK(dome_hidden(), "and on");
    g_cfg.on = false; hook_tod_colours(tod); hook_clouds_update(tod);
    CHECK(!dome_hidden() && air_value(0x278) == 8, "F9 brings the sky of the game back");
    *(uint8_t **)(tod + TOD_SKY) = nullptr; g_cfg.on = true; hook_tod_colours(tod); hook_clouds_update(tod);
    CHECK(!g_real_sky, "a level without that sky keeps its dome");
    g_cfg.on = false;
    // the shape of the clouds: only for the material we know, and back when switched off
    *(uint8_t **)(tod + TOD_CLOUDS) = cloud_actor; *(uint8_t **)(cloud_actor + ACTOR_COMPONENT) = cloud_layer;
    *(uint8_t **)(cloud_layer + LAYER_MATERIAL) = cloud_copy; *(uint8_t **)(cloud_copy + MATERIAL_PARENT) = cloud_parent;
    *(uint8_t **)(tod + TOD_SKY) = sky_actor;
    float &tall = *(float *)(cloud_layer + LAYER_HEIGHT), &reach = *(float *)(cloud_layer + LAYER_REACH);
    tall = 4; reach = 70;
    g.set_scalar = (uint8_t *)game_scalar;
    g_cfg.cloud_size = 0.5f; g_cfg.cloud_height = 1.5f; g_cfg.cloud_detail = 1.3f; g_cfg.on = true;
    scene(12); scene(12);
    CHECK(tall == 6 && reach == 200 && !scalars, "taller clouds up to the horizon; an unknown material is left alone");
    for (int i = 0; i < 24; ++i) cloud_numbers[i].info[0] = (uint8_t)i;
    for (const auto &k : KNOWN) cloud_numbers[k.index].value = k.value;
    *(Numbers *)(cloud_parent + MATERIAL_NUMBERS) = {cloud_numbers, 24, 24};
    g_shape.material = nullptr; dirty = 0;
    hook_clouds_update(tod); hook_clouds_update(tod);
    CHECK(scalars == 3 && last_scalar[MASK_SIZE] == 100 && std::fabs(last_scalar[DETAIL] - 1.3f) < 1e-6f && last_scalar[NOISE_SIZE] < 9 && !dirty, "smaller, more ragged clouds, sent once");
    tall = 2;       // the script of the clouds: other weather
    hook_clouds_update(tod);
    CHECK(tall == 3 && dirty == 1, "follows the weather");
    g_cfg.on = false; hook_tod_colours(tod); hook_clouds_update(tod); hook_clouds_update(tod);
    CHECK(tall == 2 && reach == 70 && scalars == 6 && last_scalar[MASK_SIZE] == 200 && last_scalar[DETAIL] == 1 && last_scalar[NOISE_SIZE] == 12, "clouds as the game has them");
    *(uint8_t **)(tod + TOD_CLOUDS) = nullptr; *(uint8_t **)(tod + TOD_SKY) = nullptr;
    test_night();
    test_picture();
    test_grey();
    test_extra();
    // Classic Lighting: off while our weather is on, back to the setting of the player with the weather of the game
    refreshed = 0;
    hook_set_classic(engine_obj, true);
    CHECK(classic_flag == 1 && refreshed == 1, "the game has its setting while our weather is off");
    g_cfg.on = true;
    frame();
    CHECK(classic_flag == 0 && refreshed == 2 && g_active && up[2] > up[1], "Classic Lighting goes off for our weather");
    hook_set_classic(engine_obj, true);
    frame();
    CHECK(classic_flag == 0 && refreshed == 2, "and stays off when the game applies its settings again");
    g_cfg.on = false;
    frame(); frame();
    CHECK(classic_flag == 1 && refreshed == 3 && up[1] == 0.6f, "F9: the setting of the player is back, once");
    hook_set_classic(engine_obj, false);
    g_cfg.on = true; frame(); g_cfg.on = false; frame();
    CHECK(classic_flag == 0 && refreshed == 4, "a player without Classic Lighting never gets it");
    test_clear();
    for (int arg = 1; arg < argc; ++arg) {
        std::ifstream in(argv[arg], std::ios::binary);
        const std::vector<char> file((std::istreambuf_iterator<char>(in)), {});
        CHECK(file.size() > 4096, "file read");
        if (file.size() > 4096) {
            const auto *nt = (const IMAGE_NT_HEADERS64 *)(file.data() + ((const IMAGE_DOS_HEADER *)file.data())->e_lfanew);
            const auto *s = IMAGE_FIRST_SECTION(nt);
            std::vector<char> mapped(256 << 20);
            memcpy(mapped.data(), file.data(), 4096);
            for (int i = 0; i < nt->FileHeader.NumberOfSections; ++i)
                memcpy(mapped.data() + s[i].VirtualAddress, file.data() + s[i].PointerToRawData, std::min(s[i].SizeOfRawData, s[i].Misc.VirtualSize));
            const char *missing = modlab_weather_check(mapped.data());
            printf("%s: %s\n", argv[arg], missing ? missing : "every address found");
            CHECK(!missing, "game file");
        }
    }
    printf(bad ? "%d failed\n" : "ok\n", bad);
    return bad != 0;
}
