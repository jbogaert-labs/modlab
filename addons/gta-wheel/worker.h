// The thread that reads the wheel, talks to the game and moves the motor. The window only sees Settings and Status.
#pragma once
#include "net.h"
#ifdef _WIN32
#include "device.h"
#include "os_windows.h"
#else
#include "device_linux.h"
#include "os_linux.h"
#endif
#include "in_use.h"
#include "pad.h"
#include "version.h"
#include <atomic>
#include <functional>
#include <mutex>
#include <thread>

struct Settings {
    setup::Setup axes;
    std::string address;            // of the PC with the game, when that is another one
    bool elsewhere = false;
    bool pad = false;               // for every other game: be an Xbox controller, and leave San Andreas alone
    int dead = 0;                   // percent of the stick that the game ignores around the middle
    int wheel_degrees = 900, game_degrees = 540;
    bool force = false;             // only true after the question and the push that finds the direction
    bool flipped = false;           // the motor's plus side is left
    int strength = 20, shake = 50, damper = 60;         // percent
    std::string to() const { return elsewhere ? address : "127.0.0.1"; }
    // No force of any kind goes above the strength itself, so that a first try at 20% really is a weak one.
    feedback::Set feel() const
    {
        feedback::Set s; s.strength = strength / 100.f; s.limit = std::min(.7f, s.strength); s.shake = shake / 100.f;
        s.damper = (float)damper * 3.2f / 60;
        return s;
    }
};
enum class Force { OFF, BUSY, ON, STILL, ROLLS, NONE, FAILED };
struct Status {
    std::string wheel;              // name; empty = none
    bool any = false, set_up = false, plugged = false, address = true, waiting = true, answers = false, keys = false;
    wheel::Controls now{};
    float force_now = 0, trip = 0;
    pad::State pad = pad::OFF;
    Force force = Force::OFF;
    bool flipped = false;           // what the push found
    setup::Step step = setup::REST; bool found = false;
};

class Worker {
    std::mutex lock_;
    Settings set_; Status status_;
    bool finding_ = false, next_ = false, test_ = false;
    setup::Setup result_;
    std::atomic<bool> stop_{false};
    Window window_;
    std::thread thread_;

    // A Moza has the same axes on every base, so it drives without setting up.
    static bool known(Devices &d, setup::Setup &s)
    {
        for (auto &x : d.all) if (x->moza && x->state.has[0] && x->state.has[2] && x->state.has[5]) {
            const std::string &id = x->state.id;
            s.steer = {id, 0, 0, 1}; s.gas = {id, 2, 0, 1}; s.brake = {id, 5, 0, 1}; s.hand = {};
            return true;
        }
        return false;
    }
    void run()
    {
        [[maybe_unused]] os::Begin begin;
        {
            Devices devices(window_); Net net; feedback::Rim rim; InUse use; pad::Controller xbox; pad::Touched touched; pad::State xbox_is = pad::OFF; double xbox_look = 0; setup::Finder finder; setup::Push push;
            os::Clock clock; feedback::Guard guard;
            bool finding = false, testing = false; Force force = Force::OFF; bool was_force = false, flipped = false; float test_strength = 0;
            uint32_t seq = 0; double next = seconds(), last = next, look = 0, was_answer = -1e9; std::string wheel_id;
            while (!stop_) {
                Settings set; bool want_finding, want_next, want_test;
                { std::lock_guard<std::mutex> l(lock_); set = set_; want_finding = finding_; want_next = next_; want_test = test_; next_ = test_ = false; }
                if (!FORCE_FEEDBACK || set.pad) want_test = set.force = false;  // the only way to the motor; other games do not tell what the tyres do
                double t = seconds();
                // ---- the devices
                bool missing = devices.all.empty();
                for (const std::string *id : {&set.axes.steer.id, &set.axes.gas.id, &set.axes.brake.id}) missing |= id->empty() || !devices.find(*id);
                if (t >= look && (missing || (want_finding && !finding))) { devices.look(); look = seconds() + 2; t = seconds(); }
                if (set.axes.steer.id.empty() && !want_finding && known(devices, set.axes)) { std::lock_guard<std::mutex> l(lock_); if (set_.axes.steer.id.empty()) set_.axes = set.axes; }
                setup::States states;
                for (size_t i = 0; i < devices.all.size();) {
                    Device &d = *devices.all[i];
                    const std::string &id = d.state.id;
                    const bool needed = want_finding || id == set.axes.steer.id || id == set.axes.gas.id || id == set.axes.brake.id || id == set.axes.hand.id || id == set.axes.up.id || id == set.axes.down.id;
                    if (needed && !d.read()) { devices.all.erase(devices.all.begin() + (long)i); look = t + 1; continue; }
                    if (needed) states.push_back(d.state);
                    ++i;
                }
                // ---- setting up
                if (want_finding && !finding) finder = setup::Finder(set.pad);
                finding = want_finding;
                if (finding) { finder.look(states); if (want_next) finder.next(states); }
                // ---- reading, sending, listening
                wheel::Controls c{};
                const bool plugged = setup::read(set.axes, states, (float)set.wheel_degrees, (float)set.game_degrees, c), address = !set.elsewhere || Net::address(set.address);
                net.aim(address && !set.pad ? set.to() : ""); net.read(t);
                Device *w = devices.find(set.axes.steer.id);
                if (!w || set.axes.steer.id != wheel_id) { rim = {}; guard = {}; use = {}; touched = {}; wheel_id = w ? w->state.id : ""; }
                const float stand = c.steer;
                bool out = false;
                if (set.pad) {
                    use = {};
                    if (!xbox.there() && t >= xbox_look) { xbox_is = xbox.open(); xbox_look = seconds() + 3; }
                    wheel::Controls x = c;
                    if (plugged && !finding) { touched.step(t, x); out = touched.active; } else { x = {}; touched = {}; }
                    if (xbox.there() && !xbox.send(pad::report(x, (float)set.dead / 100))) xbox_is = pad::FAILED;
                } else if (xbox_is != pad::OFF) { xbox.close(); xbox_is = pad::OFF; xbox_look = 0; touched = {}; }
                if (!set.pad && plugged && !finding && !testing) {
                    c.buttons &= wheel::HANDBRAKE;
                    c.magic = wheel::TO_GAME; c.sent_us = micros();
                    out = use.step(t, c, net.feel, net.heard);
                    if (out && address) { c.seq = ++seq; net.send(c); }
                } else use = {};
                if (t - net.heard < .5) was_answer = t;
                // ---- the motor
                const float dt = feedback::clamp((float)(t - last), .0005f, .1f); last = t;
                if (want_test) {
                    testing = false;
                    if (!w || finding || !w->force_on(set.axes.steer.n)) force = Force::NONE;
                    else { testing = true; push = {}; force = Force::BUSY; test_strength = std::max(.05f, set.strength / 100.f); }
                }
                if (testing) {
                    const float part = w ? setup::part(&w->state, set.axes.steer) : NAN;
                    if (std::isnan(part) || finding) { testing = false; force = Force::NONE; if (w) w->force_off(); }
                    else {
                        const bool ok = w->push(push.step((float)t, (part - .5f) * (float)set.wheel_degrees, test_strength), t);
                        if (!ok || push.result != setup::Push::BUSY) {
                            testing = false; w->force_off();
                            force = !ok ? Force::FAILED : push.result == setup::Push::STILL ? Force::STILL : push.result == setup::Push::ROLLS ? Force::ROLLS : Force::ON;
                            rim = {}; guard = {};
                            flipped = push.result == setup::Push::FLIPPED;
                            if (force == Force::ON) { std::lock_guard<std::mutex> l(lock_); set_.force = set.force = true; set_.flipped = set.flipped = flipped; }
                        }
                    }
                } else if (set.force && !finding && w && force != Force::FAILED) {
                    if (!w->pushing()) force = w->force_on(set.axes.steer.n) ? Force::ON : Force::NONE;
                    if (!w->pushing()) { std::lock_guard<std::mutex> l(lock_); set_.force = false; }
                    float v = rim.next(set.feel(), net.feel, use.active ? (float)std::min(t - net.heard, 1e6) : 1e6f, stand, dt);
                    const float part = setup::part(&w->state, set.axes.steer);
                    v = guard.step(v, std::isnan(part) ? 0 : (part - .5f) * (float)set.wheel_degrees, dt);      // nobody holds the rim: let go
                    if (!w->push(set.flipped ? -v : v, t)) { force = Force::FAILED; std::lock_guard<std::mutex> l(lock_); set_.force = false; }
                } else {
                    if (w && w->pushing()) w->force_off();
                    if (was_force && !set.force && force == Force::ON) force = Force::OFF;
                }
                was_force = set.force;
                // ---- for the window
                {
                    std::lock_guard<std::mutex> l(lock_);
                    Status &s = status_;
                    s.wheel = w ? w->name : set.axes.steer.id.empty() && !devices.all.empty() ? devices.all[0]->name : ""; s.any = !devices.all.empty(); s.set_up = setup::complete(set.axes); s.plugged = plugged; s.address = address;
                    s.waiting = set.pad ? !out : !use.active; s.pad = xbox_is; s.answers = t - was_answer < .7; s.keys = net.feel.flags & wheel::KEYBOARD;
                    c.steer = stand; s.now = c; s.force_now = w ? w->level() * (set.flipped ? -1 : 1) : 0; s.trip = net.trip; s.force = force; s.flipped = flipped;
                    s.step = finder.step(); s.found = finder.found(); if (finding) { result_ = finder.result(); if (!set.pad) { result_.up = set.axes.up; result_.down = set.axes.down; } }
                }
                // ---- 250 times a second while there is something to do, otherwise 50
                next += use.active || out || testing ? .004 : .02;
                if (next < seconds()) next = seconds() + .002;              // fell behind: do not catch up in a burst
                while (!stop_ && next > seconds() && clock.wait(next - seconds(), net)) net.read(seconds());     // an answer is read at once, so that its time counts
            }
        }                                                                   // force 0, effects gone, devices let go
    }
public:
    Worker(Window w, const Settings &s) : set_(s), window_(w) { thread_ = std::thread([this] { run(); }); }
    ~Worker() { stop_ = true; thread_.join(); }
    void apply(const std::function<void(Settings &)> &change) { std::lock_guard<std::mutex> l(lock_); change(set_); }
    Settings settings() { std::lock_guard<std::mutex> l(lock_); return set_; }
    Status status() { std::lock_guard<std::mutex> l(lock_); return status_; }
    void find(bool on) { std::lock_guard<std::mutex> l(lock_); finding_ = on; next_ = false; status_.step = setup::REST; status_.found = false; }
    void next() { std::lock_guard<std::mutex> l(lock_); next_ = true; }
    setup::Setup result() { std::lock_guard<std::mutex> l(lock_); return result_; }
    void test() { std::lock_guard<std::mutex> l(lock_); test_ = true; status_.force = Force::BUSY; }
};
