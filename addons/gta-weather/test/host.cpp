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
    for (int i = 0; i < 20; ++i) { g_ticks += 1000; hook_tod_colours(tod); }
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
    CHECK(!g_smooth.started, "no slow dusk after loading a game");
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
