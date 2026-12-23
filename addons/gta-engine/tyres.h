// ModLab tyre sound: rubber that bites, squeals and growls as far as the car slips.
//
// San Andreas plays one loop of a second at one pitch for every slide, on or off. Here the level follows the slip and the
// pitch follows the speed. Slip comes from what a game can tell: how hard the car loses speed, how fast it moves sideways
// and how hard it leaves from a standstill. One sound serves every car. Plain C++17, like engine_core.h.
//
// A slide is built from: a short bite when the rubber lets go, a squeal left and right that differ a little, the same squeal
// an octave lower for body, the judder of the car in the low tones, and scrub. A long slide heats the tyres: it gets fuller.
// The squeal is a recording of 8 s (vendor/gta-engine/tyres.pcm: 16-bit mono, 12 kHz, level 6000), played in long
// overlapping pieces from random places, so no pattern repeats. The rest is filtered noise.
#pragma once
#include "engine_core.h"

namespace mle {
class Tyres {
public:
    static constexpr int SAMPLE_RATE = 12000;
    static constexpr float SAMPLE_LEVEL = 6000;
    Tyres(const int16_t *x, int samples) : x(x), samples(samples)
    {
        scrub_[0].set(0, 1100, .8f); scrub_[1].set(2, 50, .7f);
        rumble_[0].set(0, 130, 1.2f); rumble_[1].set(2, 45, .7f);
        for (auto &f : tone) f.set(0, 4200, .6f);
        for (int c = 0; c < 2; ++c) { cabin[c][0].set(0, 900, .6f); cabin[c][1].set(0, 1800, .7f); }
    }

    void reset() { fresh = true; slip = 0; }
    float amount() const { return slip; }       // 0..1, how loud the tyres are

    // Adds `frames` stereo frames to `out`. slide: speed sideways in m/s.
    void render(const Input &in, float slide, float *out, int frames)
    {
        const int BLOCK = 32;
        for (int at = 0; at < frames; at += BLOCK) block(in, slide, out + at * 2, std::min(BLOCK, frames - at));
    }

private:
    static constexpr int GRAIN = RATE * 11 / 10, FADE = GRAIN / 5;
    struct Voice { double at = 0; int left = 0; };
    struct Stream { Voice voice[2]; int next = 0, turn = 0; };      // one endless squeal
    const int16_t *x;
    int samples;
    Stream left, right, deep;
    Rng rng;
    Biquad scrub_[2], rumble_[2], tone[2], cabin[2][2];
    bool fresh = true;
    float v = 0, acc = 0, slip = 0, crash = 0, bite = 0, heat = 0, wob = 0, drift = 0, drift_to = 0, judder = 0;
    float amp = 0, pan = 0, inside = 0, scrub = 0, squeal = 0, body = 0, rumble = 0;

    float sample(double p) const
    {
        int i = (int)p;
        if (i < 0 || i + 1 >= samples) return 0;
        return mixf(x[i], x[i + 1], (float)(p - i)) / SAMPLE_LEVEL;
    }

    float run(Stream &s, float rate)
    {
        if (s.next-- <= 0) {
            s.voice[s.turn] = {rng.uni() * std::max(0.f, samples - 2 - GRAIN * .36f), GRAIN};
            s.turn ^= 1; s.next = GRAIN - FADE - 1;
        }
        float y = 0;
        for (auto &g : s.voice) {
            if (g.left <= 0) continue;
            float w = std::min({1.f, (float)(GRAIN - g.left) / FADE, (float)g.left / FADE});
            y += sample(g.at) * std::sin(w * PI / 2);
            g.at += rate; --g.left;
        }
        return y;
    }

    void block(const Input &in, float slide, float *out, int n)
    {
        float dt = (float)n / RATE, speed = std::fabs(in.speed);
        if (!in.in_car) fresh = true;
        if (fresh) { v = speed; acc = 0; fresh = !in.in_car; }
        float before = v;
        v += (speed - v) * (1 - std::exp(-dt / .05f));          // frames arrive 30 to 60 times a second
        acc += ((v - before) / dt - acc) * (1 - std::exp(-dt / .10f));
        // Losing speed faster than any tyre can do is a crash, not braking.
        crash = acc < -32 ? .4f : std::max(0.f, crash - dt);
        float brake = crash > 0 ? 0 : ramp(-acc, 9, 18) * clamp01(v / 6);
        float side = ramp(std::fabs(slide), 1.5f + .03f * v, 6.5f + .03f * v);     // a fast bend always slides a little
        float spin = .6f * ramp(acc, 5, 8) * (1 - ramp(v, 4, 9));                  // wheels that spin when it leaves
        float want = in.in_car && !in.air ? std::max({brake, side, spin}) : 0;
        if (want > .35f && slip < .2f) bite = 1;
        bite *= std::exp(-dt / .13f);
        slip += (want - slip) * (1 - std::exp(-dt / (want > slip ? .06f : .20f)));
        if (slip < 1e-3f && want <= 0) slip = 0;
        heat = slip > .5f ? std::min(1.f, heat + dt / 1.3f) : std::max(0.f, heat - dt / .8f);
        if (slip <= 0 && scrub < 1e-4f && squeal < 1e-4f && body < 1e-4f && rumble < 1e-4f) { left = right = deep = Stream{}; return; }

        float hard = clamp01((slip - .2f) / .8f), fast = clamp01(v / 40);
        if (rng.uni() < dt * 5) drift_to = rng.bi();
        drift += (drift_to - drift) * (1 - std::exp(-dt / .2f));
        // Falls as the car slows down, starts high when the rubber lets go, and sags a little under a full slide.
        float rate = (.58f + .34f * fast) * (1 + .22f * bite - .05f * heat + .04f * drift) * SAMPLE_RATE / RATE;
        float squeal_to = hard * (.70f + .25f * fast + .35f * bite), body_to = hard * (.40f + .30f * heat);
        float scrub_to = .45f * std::pow(slip, .8f), rumble_to = slip * (.25f + .45f * hard) * clamp01(v / 8);
        float drive = 1 + 1.3f * hard + .5f * heat;
        float dist = 6.f / (6.f + std::max(0.f, in.distance - 6.f)), vol = .080f * (1 + .25f * heat) * std::max(0.f, std::min(2.f, in.volume)) * dist;
        float k = 1 - std::exp(-1.f / (RATE * .01f)), slow = 1 - std::exp(-1.f / (RATE * .03f));
        float hop = (11 + .35f * v) / RATE;                     // the tyre hops: slower as the car slows down
        for (int s = 0; s < n; ++s) {
            scrub += (scrub_to - scrub) * k; squeal += (squeal_to - squeal) * k;
            body += (body_to - body) * k; rumble += (rumble_to - rumble) * k;
            amp += (vol - amp) * slow; pan += (in.pan - pan) * slow; inside += ((in.interior ? 1.f : 0.f) - inside) * slow;
            wob += (rng.bi() - wob) * .0018f;                   // the rubber grips and lets go irregularly
            judder += hop; if (judder >= 1) judder -= 1;
            float beat = .5f + .5f * std::sin(2 * PI * judder), grip = (1 + 9 * wob) * (1 - .22f * beat);
            float mid = scrub_[1].run(scrub_[0].run(rng.bi())) * 7.f * scrub * grip + run(deep, rate * .5f) * body * grip;
            float low = rumble_[1].run(rumble_[0].run(rng.bi())) * 15.f * rumble * (.35f + .65f * beat);
            float side_[2] = {run(left, rate * .97f), run(right, rate * 1.045f)};
            for (int c = 0; c < 2; ++c) {
                float y = mid + (side_[c] * .8f + side_[1 - c] * .15f) * squeal * grip;
                y = tone[c].run(std::tanh(y * drive * .5f) * 2 / std::sqrt(drive)) + low;
                y = mixf(y, cabin[c][1].run(cabin[c][0].run(y)) * .8f, inside) * amp;
                out[s * 2 + c] += y * std::min(1.f, c ? 1 + .7f * pan : 1 - .7f * pan);
            }
        }
    }
};
}  // namespace mle
