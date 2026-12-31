// Which axis is what, and finding that out: the driver turns the wheel and presses the pedals one after another.
// Works for a wheel with its own pedals, for pedals on a USB plug of their own, and for two pedals that share one axis.
// No Windows in here, so it can be tested on its own. Axes run from 0 to 1 as the device gives them.
#pragma once
#include <cmath>
#include <string>
#include <vector>
#include "feedback.h"
namespace setup {
constexpr int AXES = 16, BUTTONS = 128;             // DirectInput gives 8 axes, Linux more
struct State {                                      // one device, now
    std::string id;                                 // stays the same as long as it is in this PC
    bool has[AXES] = {}, down[BUTTONS] = {};
    float axis[AXES] = {};
};
using States = std::vector<State>;
inline const State *find(const States &all, const std::string &id)
{
    if (!id.empty()) for (const State &s : all) if (s.id == id) return &s;
    return nullptr;
}

struct Axis { std::string id; int n = -1; float rest = 0, full = 1; };        // for the wheel: rest = all the way left, full = right
struct Button { std::string id; int n = -1; };
struct Setup { Axis steer, gas, brake; Button hand, up, down; };        // up and down: gears, not for San Andreas

constexpr float DEAD = .03f;                        // a bit dead at both ends: full is full, and a foot that rests is nothing
inline bool usable(const Axis &a) { return !a.id.empty() && a.n >= 0 && a.n < AXES && std::fabs(a.full - a.rest) > .05f; }
inline bool complete(const Setup &s) { return usable(s.steer) && usable(s.gas) && usable(s.brake); }
inline float part(const State *s, const Axis &a) { return s && usable(a) && s->has[a.n] ? (s->axis[a.n] - a.rest) / (a.full - a.rest) : NAN; }
// False: something that is needed is not plugged in, so there is nothing to send.
inline bool read(const Setup &s, const States &all, float wheel_degrees, float game_degrees, wheel::Controls &c)
{
    const float steer = part(find(all, s.steer.id), s.steer), gas = part(find(all, s.gas.id), s.gas), brake = part(find(all, s.brake.id), s.brake);
    if (std::isnan(steer) || std::isnan(gas) || std::isnan(brake)) return false;
    const auto pedal = [](float v) { return feedback::clamp((v - DEAD) / (1 - 2 * DEAD), 0, 1); };
    c.steer = feedback::clamp((steer * 2 - 1) * wheel_degrees / game_degrees, -1, 1);
    c.gas = pedal(gas); c.brake = pedal(brake);
    const auto held = [&](const Button &b, uint32_t is) { const State *d = find(all, b.id); return d && b.n >= 0 && b.n < BUTTONS && d->down[b.n] ? is : 0u; };
    c.buttons = held(s.hand, wheel::HANDBRAKE) | held(s.up, wheel::GEAR_UP) | held(s.down, wheel::GEAR_DOWN);
    return true;
}

enum Step { REST, STEER, GAS, BRAKE, HAND, UP, DOWN, DONE };
class Finder {
    States rest_;
    Step step_ = REST;
    Setup out_;
    bool found_ = false, gears_;
    Button *button() { return step_ == HAND ? &out_.hand : step_ == UP ? &out_.up : step_ == DOWN ? &out_.down : nullptr; }
    bool taken(const std::string &id, int n) const { for (const Button *b : {&out_.hand, &out_.up, &out_.down}) if (b->id == id && b->n == n) return true; return false; }
    static bool same(const Axis &a, const std::string &id, int n) { return a.id == id && a.n == n; }
    // The axis that went furthest from where it lay. Two pedals may share an axis: then each has its own side of the middle.
    void axis(const States &now, float least, Axis &to, bool pedal)
    {
        float most = least;
        for (const State &s : now) {
            const State *was = find(rest_, s.id);
            if (!was) continue;
            for (int i = 0; i < AXES; ++i) {
                if (!s.has[i] || !was->has[i] || (pedal && same(out_.steer, s.id, i))) continue;
                const float d = s.axis[i] - was->axis[i];
                if (step_ == BRAKE && same(out_.gas, s.id, i) && d * (out_.gas.full - out_.gas.rest) > 0) continue;      // the gas again
                if (found_ && (!same(to, s.id, i) || d * (to.full - to.rest) <= 0)) continue;          // settled: only look how far it goes
                if (std::fabs(d) <= (found_ ? std::fabs(to.full - to.rest) : most)) continue;
                most = std::fabs(d);
                to = {s.id, i, was->axis[i], s.axis[i]};
            }
        }
        found_ = most > least || found_;
    }
public:
    explicit Finder(bool gears = false) : gears_(gears) {}
    Step step() const { return step_; }
    bool found() const { return found_ || step_ == REST || step_ >= HAND; }      // the next step may come
    const Setup &result() const { return out_; }
    void look(const States &now)
    {
        if (step_ == STEER && !found_) {
            Axis a; axis(now, .05f, a, false);
            if (found_) { const bool up = a.full > a.rest; out_.steer = {a.id, a.n, up ? 0.f : 1.f, up ? 1.f : 0.f}; }
        }
        if (step_ == GAS) axis(now, .25f, out_.gas, true);
        if (step_ == BRAKE) axis(now, .25f, out_.brake, true);
        if (Button *b = button(); b && !found_) for (const State &s : now) if (const State *was = find(rest_, s.id))
            for (int i = 0; i < BUTTONS && !found_; ++i) if (s.down[i] && !was->down[i] && !taken(s.id, i)) { *b = {s.id, i}; found_ = true; }
    }
    void next(const States &now)
    {
        if (step_ == DONE || !found()) return;
        if (step_ == REST || step_ == BRAKE) {          // the buttons as they are now: some wheels have switches that stay on
            if (step_ == REST) rest_ = now;
            else for (State &r : rest_) if (const State *s = find(now, r.id)) std::copy(s->down, s->down + BUTTONS, r.down);
        }
        step_ = step_ == HAND && !gears_ ? DONE : (Step)(step_ + 1); found_ = false;
    }
};

// The motor's plus side is not the same on every wheel. A short soft push tells: which way does the rim go?
// The force grows slowly and stops as soon as the rim moves. A good base has hardly any friction, so then the rim is caught:
// without that it could roll on for a whole turn. At last a moment without any force: a rim that still turns must not get more.
class Push {
    float from_ = 0, start_ = 0, last_ = 0, was_ = 0, speed_ = 0, used_ = 0, side_ = 0, calm_ = 0;
    enum { BEFORE, PUSHING, CATCHING, WATCHING } now_ = BEFORE;
public:
    static constexpr float TIME = 1.2f, MOVED = 4, CATCH = 1, WATCH = .7f, ROLLED = 30;      // s, degrees, s, s, degrees
    enum Result { BUSY, NORMAL, FLIPPED, STILL, ROLLS } result = BUSY;
    // degrees: how far the wheel stands turned to the right. Returns the force to give the motor.
    float step(float t, float degrees, float strength)
    {
        if (result != BUSY) return 0;
        if (now_ == BEFORE) { now_ = PUSHING; from_ = was_ = degrees; start_ = last_ = t; }
        const float dt = t - last_, at = t - start_;
        if (dt > 0) { speed_ += ((degrees - was_) / dt - speed_) * std::fmin(1.f, dt * 60); was_ = degrees; last_ = t; }
        if (now_ == PUSHING) {
            if (std::fabs(degrees - from_) > MOVED) { side_ = degrees > from_ ? 1.f : -1.f; now_ = CATCHING; start_ = t; }
            else if (at > TIME) result = STILL;
            else return used_ = strength * at / TIME;
            return 0;
        }
        if (now_ == CATCHING) {
            calm_ = std::fabs(speed_) < 12 ? calm_ + dt : 0;
            if (calm_ < .05f && at < CATCH) return -side_ * std::fmin(strength, used_ * 1.5f) * feedback::clamp(speed_ / 60, -1, 1);
            now_ = WATCHING; start_ = t; from_ = degrees;
            return 0;
        }
        if (std::fabs(degrees - from_) > ROLLED) result = ROLLS;
        else if (at > WATCH) result = side_ > 0 ? NORMAL : FLIPPED;
        return 0;
    }
};
}  // namespace setup
