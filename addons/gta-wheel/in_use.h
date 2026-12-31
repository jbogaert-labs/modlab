// Is the driver using the wheel, or is it only lying there? Only a wheel in use sends packets: without packets the game is on its keyboard.
// No device and no network in here, so it can be tested on its own.
#pragma once
#include <cmath>
#include "protocol.h"
struct InUse {
    static constexpr float TURN = .04f, PEDAL = .05f;
    bool active = false;
    // t in seconds; c as read from the wheel with sent_us filled in; feel and heard: the newest answer of the game and when it came.
    // True: send c, which may have been changed.
    bool step(double t, wheel::Controls &c, const wheel::Feel &feel, double heard)
    {
        if (first_) { rest_ = c.steer; first_ = false; }
        const bool pedal = c.gas > PEDAL || c.brake > PEDAL;
        const float steer = c.steer;
        if (!active && (pedal || std::fabs(steer - rest_) > TURN)) { active = true; real_ = false; since_ = t; from_us_ = c.sent_us; bye_ = 0; }
        else if (active && !pedal) {
            // The game went to the keys, and it knew where the wheel is now.
            const bool keys = real_ && heard > since_ && (feel.flags & wheel::KEYBOARD) && (int32_t)(feel.echo_us - from_us_) >= 0;
            // No game, or a menu or a film: a wheel that was left turned must not steer when the game comes back.
            const bool silent = t - std::fmax(heard, since_) > .5;
            if (keys || silent) { active = false; rest_ = steer; bye_ = 3; }
        }
        if (active) {
            // The game counts from the first stand it gets. So first the old one, until the game has answered to it, then the real one:
            // then the wheel also takes over while a key for the gas is held.
            if (!real_ && (pedal || t - since_ > .1 || (heard > since_ && (int32_t)(feel.echo_us - from_us_) >= 0))) { real_ = true; from_us_ = c.sent_us; }
            if (!real_) c.steer = rest_;
            return true;
        }
        // The game keeps the last packet for a quarter of a second. Leave it a straight wheel, or a key let go in that time would pull the car aside.
        if (bye_ > 0) { --bye_; c.steer = c.gas = c.brake = 0; c.buttons = 0; return true; }
        return false;
    }
private:
    bool first_ = true, real_ = false;
    float rest_ = 0;
    double since_ = 0;
    uint32_t from_us_ = 0;
    int bye_ = 0;
};
