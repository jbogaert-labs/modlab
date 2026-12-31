// The parts of ModLab Wheel without Windows: finding the axes, reading them, the push that finds the direction, who drives, and the forces.
#include <cstdio>
#include "../in_use.h"
#include "../device_linux.h"      // only for the names that pad.h needs: nothing is opened
#include "../pad.h"
#include "../setup.h"
using namespace setup;
static int bad = 0;
#define OK(c, ...) do { const bool y_ = (c); if (!y_) ++bad; printf("%s ", y_ ? "OK  " : "FAIL"); printf(__VA_ARGS__); printf("\n"); } while (0)

static State device(const char *id, std::initializer_list<std::pair<int, float>> axes)
{
    State s; s.id = id; for (auto &a : axes) { s.has[a.first] = true; s.axis[a.first] = a.second; } return s;
}
static Setup walk(States all, void (*turn)(States &), void (*gas)(States &), void (*brake)(States &), void (*hand)(States &), bool *stuck = nullptr)
{
    Finder f; const States rest = all;
    if (stuck) *stuck = false;
    f.look(all); f.next(all);
    for (auto move : {turn, gas, brake, hand}) {
        all = rest; for (State &s : all) for (int i = 0; i < AXES; ++i) if (s.has[i]) s.axis[i] += .004f;       // noise
        f.look(all); if (stuck && f.step() != HAND) *stuck |= f.found();
        if (move) move(all);
        f.look(all); f.look(rest); f.next(rest);
    }
    return f.result();
}
int main()
{
    bool early;
    // a wheel with pedals that run backwards, like many do
    Setup s = walk({device("w", {{0, .5f}, {1, 1}, {5, 1}, {6, 0}})}, [](States &a) { a[0].axis[0] = .58f; }, [](States &a) { a[0].axis[1] = .02f; a[0].axis[0] = .3f; },
                   [](States &a) { a[0].axis[5] = .2f; }, [](States &a) { a[0].down[7] = true; }, &early);
    OK(complete(s) && !early && s.steer.n == 0 && s.steer.full == 1 && s.gas.n == 1 && s.brake.n == 5 && s.hand.n == 7, "one device: wheel, gas, brake and button");
    States now{device("w", {{0, .5f}, {1, 1}, {5, 1}, {6, 0}})}; wheel::Controls c{};
    OK(read(s, now, 900, 900, c) && c.steer == 0 && c.gas == 0 && c.brake == 0 && !c.buttons, "at rest: nothing");
    now[0].axis[0] = .75f; now[0].axis[1] = .02f; now[0].axis[5] = .6f; now[0].down[7] = true;
    OK(read(s, now, 900, 900, c) && std::fabs(c.steer - .5f) < 1e-4f && c.gas == 1 && std::fabs(c.brake - .5f) < .02f && c.buttons == wheel::HANDBRAKE, "half to the right, full gas, half brake");
    OK(read(s, now, 900, 450, c) && c.steer == 1, "quicker steering: full lock at half the turn");
    // everything apart, and a wheel whose axis runs the other way
    s = walk({device("w", {{0, .5f}}), device("p", {{0, 0}, {1, 0}})}, [](States &a) { a[0].axis[0] = .4f; }, [](States &a) { a[1].axis[1] = 1; }, [](States &a) { a[1].axis[0] = .7f; }, nullptr);
    OK(complete(s) && s.steer.id == "w" && s.steer.rest == 1 && s.gas.id == "p" && s.gas.n == 1 && s.brake.n == 0 && s.hand.n < 0, "pedals on their own plug, no button");
    now = {device("w", {{0, .25f}})}; OK(!read(s, now, 900, 900, c), "pedals pulled out: nothing is sent");
    now.push_back(device("p", {{0, 0}, {1, 0}})); OK(read(s, now, 900, 900, c) && std::fabs(c.steer - .5f) < 1e-4f, "back again: turned right is right");
    // gas and brake on one axis
    s = walk({device("w", {{0, .5f}, {1, .5f}})}, [](States &a) { a[0].axis[0] = .7f; }, [](States &a) { a[0].axis[1] = 0; }, [](States &a) { a[0].axis[1] = 1; }, nullptr);
    now = {device("w", {{0, .5f}, {1, .1f}})}; OK(complete(s) && read(s, now, 900, 900, c) && c.gas > .75f && c.brake == 0, "two pedals on one axis: gas"); now[0].axis[1] = .9f; OK(read(s, now, 900, 900, c) && c.gas == 0 && c.brake > .75f, "and brake");
    {   // the gas pressed again when the brake is asked for
        const States rest{device("w", {{0, .5f}, {1, .5f}})}; States a = rest; Finder f; f.next(a); a[0].axis[0] = .7f; f.look(a); f.next(a); a = rest; a[0].axis[1] = 0; f.look(a); f.next(a); f.look(a);
        OK(f.step() == BRAKE && !f.found(), "pressing the gas again is not the brake");
    }
    OK(!complete(Setup()), "nothing set up");
    // which way the motor pushes
    for (int kind : {1, -1, 0}) for (float drag : {30.f, 2000.f}) {        // degrees/s2: almost no friction, and a lot; the motor is late by one step
        Push p; float at = 0, v = 0, most = 0, t = 5, f = 0;
        for (int i = 0; i < 1500 && p.result == Push::BUSY; ++i, t += .004f) {
            v += f * kind * 15000 * .004f; v -= std::copysign(std::min(std::fabs(v), drag * .004f), v); at += v * .004f;
            f = p.step(t, at, .2f); most = std::max(most, std::fabs(f));
        }
        OK(p.result == (kind > 0 ? Push::NORMAL : kind < 0 ? Push::FLIPPED : Push::STILL) && most <= .2f && std::fabs(at) < 25 && std::fabs(v) < 25 && p.step(t, at, .2f) == 0, "push, motor %+d, friction %4.0f: result %d, rim went %.1f degrees and is let go at %.0f a second", kind, drag, p.result, at, v);
    }
    {   // something else turns the wheel
        Push p; float t = 5, at = 0, f = 0; for (int i = 0; i < 1500 && p.result == Push::BUSY; ++i, t += .004f) { at += .4f; f = p.step(t, at, .2f); }
        OK(p.result == Push::ROLLS && f == 0, "a wheel that goes on turning by itself gets no force");
    }
    {   // the motor works the wrong way round and throws the rim: the guard lets go
        feedback::Guard g; float at = 0, v = 0, most = 0; int off = 0, trips = 0;
        for (int i = 0; i < 1000; ++i) { const float o = g.step(.5f, at, .004f); trips += g.tripped; off += o == 0; v += o * 15000 * .004f; v *= .999f; at += v * .004f; most = std::max(most, std::fabs(v)); }
        OK(trips >= 1 && off > 400 && most < 2500, "a rim that is thrown round: let go %d times, never above %.0f degrees/s", trips, most);
    }
    {   // forces
        feedback::Set f; f.strength = .2f; f.limit = .2f; f.damper = 6; feedback::Rim r; wheel::Feel g{}; g.flags = wheel::DRIVING; g.speed = 30; g.torque = 1.2f; g.front_slip = 3; g.hit = 1; g.kick = 1;
        float most = 0, last = 0; for (int i = 0; i < 1000; ++i) most = std::max(most, std::fabs(last = r.next(f, g, 0, i % 50 / 50.f, .004f)));
        OK(most > .1f && most <= .2f, "never above the strength: %.3f", most);
        for (int i = 0; i < 30; ++i) last = r.next(f, g, .3f, 0, .004f);
        OK(last == 0, "game silent: no force within 0.12 s");
        f.strength = 0; for (int i = 0; i < 500; ++i) last = r.next(f, g, 0, .5f, .004f);
        OK(last == 0, "strength 0: no force");
    }
    {   // who drives
        InUse u; wheel::Controls o{}; wheel::Feel g{}; bool any = false; double t = 1;
        for (int i = 0; i < 200; ++i, t += .004) { o.steer = .9f + (i & 1) * .01f; any |= u.step(t, o, g, -1e9); }
        OK(!any, "a wheel that lies there turned sends nothing"); o.steer = .8f; OK(u.step(t, o, g, -1e9), "a wheel that turns does");
    }
    {   // gears are asked for the Xbox controller only; the same button does not count twice
        States a{device("w", {{0, .5f}, {1, 0}, {2, 0}})}; Finder f(true); f.next(a); a[0].axis[0] = .7f; f.look(a); f.next(a); a[0].axis[1] = 1; f.look(a); a[0].axis[1] = 0; f.next(a); a[0].axis[2] = 1; f.look(a); a[0].axis[2] = 0; f.next(a);
        a[0].down[4] = true; f.look(a); f.next(a); f.look(a); const bool twice = f.result().up.n >= 0; a[0].down[5] = true; f.look(a); f.next(a); const bool on = f.step() == DOWN && f.found(); f.next(a);
        OK(!twice && on && f.step() == DONE && f.result().hand.n == 4 && f.result().up.n == 5 && f.result().down.n < 0, "gear buttons: found, or skipped");
        now = a; a[0].down[4] = false; OK(read(f.result(), a, 900, 900, c) && c.buttons == wheel::GEAR_UP, "gear up is read");
    }
    {   // the Xbox controller
        wheel::Controls o{}; o.steer = 1; o.gas = 1; o.brake = .5f; o.buttons = wheel::HANDBRAKE | wheel::GEAR_DOWN; pad::Report r = pad::report(o, 0);
        OK(r.stick == 32767 && r.gas == 255 && r.brake == 128 && r.buttons == (pad::A | pad::X), "full right, full gas, half brake");
        o.steer = -1; OK(pad::report(o, .2f).stick == -32767, "full left is full left with a dead zone too"); o.steer = .01f; OK(std::abs(pad::report(o, .2f).stick - 6816) < 3, "a little right starts past the dead zone"); o.steer = 0; OK(pad::report(o, .2f).stick == 0, "straight is straight");
        int last = -40000; bool up = true; for (int i = -1000; i <= 1000; ++i) { o.steer = (float)i / 1000; const int v = pad::report(o, .2f).stick; up &= v >= last; last = v; } OK(up, "never jumps back");
        pad::Touched u; double t = 1; bool any = false; for (int i = 0; i < 500; ++i, t += .004) { o = {}; o.steer = .9f + (i & 1) * .01f; u.step(t, o); any |= o.steer != 0; } OK(!any, "a wheel that lies there turned: stick at rest");
        o.steer = .8f; u.step(t, o); OK(o.steer == .8f, "turned: steers"); for (int i = 0; i < 2000; ++i, t += .004) { o.steer = .8f; u.step(t, o); } OK(o.steer == .8f, "held for 8 s: still steers");
        for (int i = 0; i < 800; ++i, t += .004) { o.steer = .8f; u.step(t, o); } OK(o.steer == 0, "left alone for longer: at rest"); o.steer = .8f; o.gas = .5f; u.step(t, o); OK(o.steer == .8f && o.gas == .5f, "gas: steers again");
        for (int i = 0; i < 5000; ++i, t += .004) { o.steer = .8f; o.gas = .5f; u.step(t, o); } OK(o.steer == .8f, "a long bend with the foot on the gas goes on");
    }
    printf(bad ? "%d FAILED\n" : "all passed\n", bad);
    return bad != 0;
}
