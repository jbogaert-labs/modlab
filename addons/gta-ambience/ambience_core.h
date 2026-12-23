// Surroundings for GTA San Andreas: which sounds belong to the place and the hour, and the mixer that plays them.
// No Windows and no game in here, so it can be tested and rendered anywhere (test/core_test.cpp, test/render.cpp).
//
// The sounds are Ogg Vorbis files listed in scene.txt, one per line (# starts a comment):
//   loop <signal> <gain dB> <file>                     plays all the time, as loud as its signal
//   shot <signal> <gain dB> <min s> <max s> <file>...  one of the files now and then, left or right; more often with a strong signal
//   hit  <gain dB> <from> <to> <file>...               one of the files when strike() reports a strength from..to (0 far, 1 very near)
// Signals run from 0 to 1 and follow each other smoothly: see enum Signal and signals().
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <memory>
#include <sstream>
#include <string>
#include <vector>

namespace amb {
constexpr int RATE = 48000;
constexpr float PI = 3.14159265f;
inline float clamp01(float v) { return v < 0 ? 0.f : v > 1 ? 1.f : v; }       // NaN gives NaN: inputs are checked in signals()
inline float ramp(float v, float a, float b) { float u = clamp01((v - a) / (b - a)); return u * u * (3 - 2 * u); }
inline float gain_db(float db) { return std::pow(10.f, db / 20.f); }

enum Signal { CITY_DAY, CITY_NIGHT, SEA, DESERT_DAY, DESERT_NIGHT, COUNTRY_DAY, COUNTRY_NIGHT, DAWN, WIND, RAIN, RAIN_HEAVY, RAIN_ROOF, SIGNALS };
constexpr const char *NAMES[SIGNALS] = {"city_day", "city_night", "sea", "desert_day", "desert_night", "country_day", "country_night",
                                        "dawn", "wind", "rain", "rain_heavy", "rain_roof"};

struct Input {
    float x = 0, y = 0, z = 0;          // camera, metres
    float hour = 12;                    // 0..24
    float city = 0;                     // share of the points around the camera that lie in a city
    float water = 0;                    // share of the points around the camera that are open water
    float water_distance = 1000;        // metres to the nearest water
    float water_pan = 0;                // -1 left .. 1 right
    float rain = 0;                     // 0..1
    float speed = 0;                    // of the player's car, m/s
    bool indoors = false, in_car = false;
};

// How far a point is inside a box, in metres; negative outside.
inline float inside(float x, float y, float x0, float y0, float x1, float y1)
{
    float dx = std::min(x - x0, x1 - x), dy = std::min(y - y0, y1 - y);
    if (dx >= 0 && dy >= 0) return std::min(dx, dy);
    return -std::hypot(std::min(dx, 0.f), std::min(dy, 0.f));
}

// Bone County and Tierra Robada, the two dry regions of the map.
inline float desert(float x, float y)
{
    float d = std::max({inside(x, y, -480.5f, 596.3f, 869.5f, 2993.9f), inside(x, y, -2997.5f, 1659.7f, -480.5f, 2993.9f),
                        inside(x, y, -1213.9f, 596.3f, -480.5f, 1659.7f)});
    return ramp(d, -150, 150);
}

inline void signals(Input in, float (&s)[SIGNALS])
{
    for (float *v : {&in.x, &in.y, &in.z, &in.hour, &in.city, &in.water, &in.water_distance, &in.rain, &in.speed}) if (!std::isfinite(*v)) *v = 0;
    float day = ramp(in.hour, 5.5f, 7.5f) * (1 - ramp(in.hour, 19.5f, 21.5f)), night = 1 - day;
    float low = 1 - ramp(in.z, 60, 260);        // the street fades out above the roofs
    float high = ramp(in.z, 80, 400);           // and the wind takes over
    float city = clamp01(in.city), dry = desert(in.x, in.y) * (1 - city), country = (1 - city) * (1 - dry);
    float sea = ramp(in.water, .12f, .4f) * (1 - ramp(in.water_distance, 8, 140)) * low;
    float rain = clamp01(in.rain), calm = 1 - .8f * rain;     // birds and insects hide from the rain
    float shore = 1 - .5f * sea;
    s[CITY_DAY] = city * day * (.25f + .75f * low) * shore;
    s[CITY_NIGHT] = city * night * (.25f + .75f * low) * shore;
    s[SEA] = sea;
    s[DESERT_DAY] = dry * day * low * calm;
    s[DESERT_NIGHT] = dry * night * low * calm;
    s[COUNTRY_DAY] = country * day * low * calm * shore;
    s[COUNTRY_NIGHT] = country * night * low * calm * shore;
    s[DAWN] = ramp(in.hour, 4.5f, 5.8f) * (1 - ramp(in.hour, 7.5f, 9.5f)) * low * calm * (1 - .6f * dry) * (1 - .4f * city);
    s[WIND] = std::max({dry * .8f, high, country * .3f, sea * .4f, city * .12f});
    s[RAIN] = ramp(rain, .02f, .4f);
    s[RAIN_HEAVY] = ramp(rain, .4f, .95f);
    s[RAIN_ROOF] = in.in_car && !in.indoors ? ramp(rain, .05f, .7f) : 0;   // heard inside the car, so not muffled by it
}

inline bool weather(int signal) { return signal == RAIN || signal == RAIN_HEAVY || signal == RAIN_ROOF; }

struct Sound {
    int channels = 1;
    std::vector<int16_t> pcm;
    int frames() const { return channels ? (int)(pcm.size() / channels) : 0; }
    float at(int i, int c) const { return pcm[(size_t)i * channels + (channels > 1 ? c : 0)] * (1.f / 32768); }
};
using SoundPtr = std::shared_ptr<const Sound>;

struct Layer {
    enum Kind { LOOP, SHOT, HIT } kind = LOOP;
    int signal = 0;
    float gain = 1, min = 0, max = 0;           // seconds between two shots; for HIT the strengths it is for
    std::vector<std::string> files;
    std::vector<SoundPtr> sounds;               // those that could be read
    bool sky() const { return kind == HIT || weather(signal); }     // rain and thunder; the rest is the surroundings
};

// Reads scene.txt. File names stay inside the folder: no paths.
inline bool parse_scene(const std::string &text, std::vector<Layer> &out, std::string &err)
{
    std::istringstream all(text);
    std::string line;
    for (int no = 1; std::getline(all, line); ++no) {
        line = line.substr(0, line.find('#'));
        std::istringstream in(line);
        std::string kind, name;
        if (!(in >> kind)) continue;
        Layer l;
        float db = 0;
        bool ok = true;
        if (kind == "loop" || kind == "shot") {
            l.kind = kind == "loop" ? Layer::LOOP : Layer::SHOT;
            ok = (bool)(in >> name);
            l.signal = (int)(std::find(NAMES, NAMES + SIGNALS, name) - NAMES);
            ok = ok && l.signal < SIGNALS && in >> db;
            if (l.kind == Layer::SHOT) ok = ok && in >> l.min >> l.max && l.min >= .5f && l.max >= l.min && l.max <= 3600;
        } else {
            l.kind = Layer::HIT;
            ok = kind == "hit" && in >> db >> l.min >> l.max && l.min >= 0 && l.max >= l.min && l.max <= 1;
        }
        ok = ok && db >= -80 && db <= 12;
        l.gain = gain_db(db);
        while (in >> name) {
            ok = ok && name.find_first_of("/\\:") == std::string::npos && name[0] != '.';
            l.files.push_back(name);
        }
        if (!ok || l.files.empty() || l.files.size() > 32 || (l.kind == Layer::LOOP && l.files.size() != 1) || out.size() >= 64) {
            err = "scene.txt line " + std::to_string(no) + " is not understood";
            return false;
        }
        out.push_back(std::move(l));
    }
    if (out.empty()) err = "scene.txt is empty";
    return !out.empty();
}

// Second-order low-pass, for sound through walls and windows.
struct Muffle {
    float z[2][2] = {}, b0 = 1, b1 = 0, b2 = 0, a1 = 0, a2 = 0;
    void set(float hz)
    {
        float w = 2 * PI * std::min(hz, 20000.f) / RATE, c = std::cos(w), al = std::sin(w) / 1.4142f, a0 = 1 + al;
        b1 = (1 - c) / a0; b0 = b2 = b1 / 2; a1 = -2 * c / a0; a2 = (1 - al) / a0;
    }
    float run(float x, int c)
    {
        float y = b0 * x + z[c][0];
        z[c][0] = b1 * x - a1 * y + z[c][1];
        z[c][1] = b2 * x - a2 * y + 1e-20f;
        return y;
    }
};

struct Mixer {
    std::vector<Layer> layers;
    float volume = 1, car = 1;          // car: extra level in a vehicle
    bool place = true, sky = true;      // switches: the surroundings, and rain with thunder
    explicit Mixer(std::vector<Layer> l, uint32_t seed = 1) : layers(std::move(l)), rng(seed ? seed : 1)
    {
        for (auto &la : layers) {
            state.push_back({});
            State &s = state.back();
            if (la.kind == Layer::LOOP && !la.sounds.empty() && la.sounds[0]->frames()) s.pos = (int)(random() * la.sounds[0]->frames()) % la.sounds[0]->frames();
            if (la.kind == Layer::SHOT) s.wait = la.min + random() * (la.max - la.min) * .5f;
        }
        muffle.set(20000);
    }

    // Thunder is heard now; strength 0..1, 1 is very near. Layers whose range holds it join in.
    void strike(float strength)
    {
        strength = clamp01(strength);
        if (!sky) return;
        for (size_t i = 0; i < layers.size(); ++i)
            if (layers[i].kind == Layer::HIT && strength >= layers[i].min && strength <= layers[i].max) start(layers[i], state[i], .6f + .4f * strength);
    }

    // Writes n stereo frames; live = false lets everything fade out.
    void render(const Input &in, bool live, float *out, int n)
    {
        std::memset(out, 0, sizeof(float) * 2 * n);
        float want[SIGNALS], dt = (float)n / RATE;
        signals(in, want);
        // Indoors the coordinates belong to a room elsewhere on the map: keep the last sounds of the street, behind a wall.
        if (!in.indoors || first) for (int i = 0; i < SIGNALS; ++i) sig[i] = first ? want[i] : sig[i] + (want[i] - sig[i]) * (1 - std::exp(-dt / 2.5f));
        first = false;
        float level = volume, hz = 20000;
        if (in.indoors) { level *= .12f; hz = 450; }
        else if (in.in_car) { level *= car * gain_db(-7 - 5 * ramp(in.speed, 5, 35)); hz = 2200; }
        ease(master, live ? level : 0, dt, .25f); ease(cutoff, hz, dt, .15f);
        ease(pan, std::isfinite(in.water_pan) ? std::max(-1.f, std::min(1.f, in.water_pan)) : 0, dt, .8f);
        if (master < 1e-5f && !live) { before = 0; return; }
        muffle.set(cutoff);
        cabin.assign((size_t)n * 2, 0);
        ease(open, live ? volume : 0, dt, .25f);
        for (int i = 0; i < 2; ++i) { from[i] = part[i]; ease(part[i], (i ? sky : place) ? 1 : 0, dt, .25f); if (part[i] < 1e-5f) part[i] = 0; }
        for (size_t i = 0; i < layers.size(); ++i) {
            if (layers[i].sounds.empty()) continue;
            if (layers[i].kind == Layer::LOOP) loop(layers[i], state[i], layers[i].signal == RAIN_ROOF ? cabin.data() : out, n);
            else if (layers[i].kind == Layer::SHOT && live && !in.indoors && (layers[i].sky() ? sky : place)) shots(layers[i], state[i], dt);
        }
        for (auto &v : voices) play(v, out, n, from[v.sky], part[v.sky]);
        voices.erase(std::remove_if(voices.begin(), voices.end(), [](const Voice &v) { return v.pos >= v.sound->frames() - 1; }), voices.end());
        for (int i = 0; i < n; ++i) {
            float g = before + (master - before) * (i + 1) / n;
            for (int c = 0; c < 2; ++c) {
                float y = muffle.run(out[i * 2 + c], c) * g + cabin[i * 2 + c] * open;
                out[i * 2 + c] = std::fabs(y) < .5f ? y : std::copysign(.5f + .4f * std::tanh((std::fabs(y) - .5f) / .4f), y);    // never above .9
            }
        }
        before = master;
    }
    float signal(int i) const { return sig[i]; }
    size_t playing() const { return voices.size(); }

private:
    struct State { int pos = 0, last = -1; float now = 0, wait = 0; };
    struct Voice { SoundPtr sound; double pos = 0; float step = 1, left = 1, right = 1; bool sky = false; };
    std::vector<State> state;
    std::vector<Voice> voices;
    std::vector<float> cabin;           // sound inside the car
    float open = 0;                     // its level
    float part[2] = {1, 1}, from[2] = {1, 1};       // level of the surroundings and of the rain with thunder, now and one block ago
    float sig[SIGNALS] = {}, master = 0, before = 0, cutoff = 20000, pan = 0;
    bool first = true;
    Muffle muffle;
    uint32_t rng;

    float random() { rng ^= rng << 13; rng ^= rng >> 17; rng ^= rng << 5; return (rng >> 8) * (1.f / 16777216); }
    static void ease(float &v, float to, float dt, float t) { v += (to - v) * (1 - std::exp(-dt / t)); }

    void loop(const Layer &l, State &s, float *out, int n)
    {
        const Sound &w = *l.sounds[0];
        int len = w.frames();
        float to = sig[l.signal] * l.gain * part[l.sky()], from = s.now;
        s.now = to;
        if (from < 1e-5f && to < 1e-5f) return;
        float p = l.signal == SEA ? pan * .6f : 0, gl = std::min(1.f, 1 - p), gr = std::min(1.f, 1 + p);
        for (int i = 0; i < n; ++i) {
            float g = from + (to - from) * (i + 1) / n;
            out[i * 2] += w.at(s.pos, 0) * g * gl;
            out[i * 2 + 1] += w.at(s.pos, 1) * g * gr;
            if (++s.pos >= len) s.pos = 0;
        }
    }
    void shots(const Layer &l, State &s, float dt)
    {
        float v = sig[l.signal];
        if (v < .1f) return;
        s.wait -= dt * v;
        if (s.wait > 0) return;
        s.wait = l.min + random() * (l.max - l.min);
        start(l, s, v * (.5f + .5f * random()));
    }
    void start(const Layer &l, State &s, float level)
    {
        if (l.sounds.empty() || voices.size() >= 12) return;
        int k = (int)(random() * l.sounds.size()) % (int)l.sounds.size();
        if (k == s.last) k = (k + 1) % (int)l.sounds.size();        // not twice the same, when there is a choice
        s.last = k;
        Voice v;
        v.sound = l.sounds[k];
        v.sky = l.sky();
        v.step = .95f + .1f * random();
        float p = (random() * 2 - 1) * .8f, a = (p + 1) * PI / 4, g = level * l.gain * 1.4142f;
        v.left = g * std::cos(a); v.right = g * std::sin(a);
        voices.push_back(std::move(v));
    }
    static void play(Voice &v, float *out, int n, float was, float now)
    {
        const Sound &w = *v.sound;
        for (int i = 0, end = w.frames() - 1; i < n; ++i) {
            int k = (int)v.pos;
            if (k >= end) break;
            float f = (float)(v.pos - k), g = was + (now - was) * (i + 1) / n;
            for (int c = 0; c < 2; ++c) {
                float x = w.at(k, c) + (w.at(k + 1, c) - w.at(k, c)) * f;
                out[i * 2 + c] += x * g * (c ? v.right : v.left);
            }
            v.pos += v.step;
        }
    }
};
}  // namespace amb
