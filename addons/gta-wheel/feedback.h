// From what the car does to the force on the rim. No device and no network in here, so it can be tested on its own.
#pragma once
#include <algorithm>
#include <cmath>
#include "protocol.h"
namespace feedback {
struct Set {
    float strength = 0;                                     // 0 = no force at all; the user turns it on
    float limit = .5f;                                      // never more than this part of the motor
    float shake = .5f;
    float damper = 3.2f;                                    // at full strength; see next()
};
inline float clamp(float v, float lo, float hi) { return v < lo ? lo : v > hi ? hi : v; }
struct Rim {
    float torque = 0, shake = 0, hit = 0, ramp = 0, speed = 0, last = 0;
    double phase = 0;
    bool first = true;
    // rim: -1..1 as the game gets it; age: seconds since the game's last message. Returns -1..1, right is +.
    float next(const Set &s, const wheel::Feel &f, float age, float rim, float dt) {
        if (first) { last = rim; first = false; }
        speed += ((rim - last) / dt - speed) * std::min(1.f, dt * 90);
        last = rim;
        // No force without a fresh answer (menu, film, game closed) and none while the keyboard drives.
        const bool live = age < .15f && (f.flags & wheel::DRIVING) && !(f.flags & wheel::KEYBOARD);
        ramp = live ? std::min(1.f, ramp + dt) : 0;                     // comes in slowly, goes away at once
        const bool air = f.flags & wheel::AIRBORNE;
        const float v = std::fabs(f.speed), rolling = clamp(v / 6, 0, 1);
        const float want = live && !air ? clamp(f.torque, -1.2f, 1.2f) * rolling : 0;
        torque += (want - torque) * std::min(1.f, dt / .012f);          // the game talks 60 times a second, the motor listens more often
        float out = .75f * torque;
        // what shakes: sliding front tyres, a rough road, a crash
        const float slide = clamp((f.front_slip - 1.05f) * .5f, 0, .35f) + clamp((f.rear_slip - 1.6f) * .2f, 0, .2f);
        const float amount = live && !air ? std::max(slide * clamp(v / 8, 0, 1), f.rough * .5f) : 0;
        shake += (amount - shake) * std::min(1.f, dt * 30);
        phase = std::fmod(phase + dt * 2 * 3.14159265 * (22 + std::min(v, 40.f) * .5f), 20 * 3.14159265);
        out += s.shake * shake * (float)std::sin(phase);
        hit = std::max(hit * std::exp(-dt / .12f), live ? f.hit : 0.f);
        out += s.shake * hit * (float)std::sin(phase * .7);
        if (live) out += s.shake * .8f * f.kick;
        if (std::fabs(rim) > .985f) out -= .6f * (rim > 0 ? 1 : -1);    // the end of the rack
        // A weaker pull to the middle swings slower. To die out just as well its damper must go down with the root of the strength, not with the strength.
        const float top = clamp(s.limit, 0, 1), strength = clamp(s.strength, 0, 1);
        const float damp = s.damper * std::sqrt(strength) * (.35f + .65f * (1 - rolling)) * clamp(speed * .55f, -1, 1);
        out = clamp((out * strength - clamp(damp, -top, top)) * ramp, -top, top);
        return std::isfinite(out) ? out : 0;
    }
};
// Nobody holds the rim and the motor throws it round: let go, wait, and come back softly.
struct Guard {
    static constexpr float FAST = 700, LONG = .1f, WAIT = 2, BACK = 2;       // degrees/s, s, s, s
    static constexpr float WILD = 1500;                     // this fast twice as soon, and whatever way the motor pushes: it may work the wrong way round
    float last = 0, speed = 0, busy = 0, wait = 0, back = 1;
    bool first = true, tripped = false;                     // tripped: only in the step in which it happens
    // out: -1..1 of the motor, degrees: the real stand of the rim, right is + for both
    float step(float out, float degrees, float dt) {
        if (first) { last = degrees; first = false; }
        speed += ((degrees - last) / dt - speed) * std::min(1.f, dt * 90);
        last = degrees; tripped = false;
        if (wait > 0) { wait -= dt; back = 0; return 0; }
        back = std::min(1.f, back + dt / BACK);
        out *= back;
        const bool wild = std::fabs(speed) > WILD && out != 0;
        busy = wild ? busy + dt * 2 : std::fabs(speed) > FAST && out * speed > 0 ? busy + dt : 0;
        if (busy > LONG) { tripped = true; busy = 0; wait = WAIT; back = 0; return 0; }
        return out;
    }
};
}
