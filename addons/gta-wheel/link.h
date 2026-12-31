// The game's end of the steering wheel: takes the newest packet and sends one back, once per frame, on the game's own
// thread. No driver, no thread, no waiting: without a wheel it costs one empty read. Off unless the ini names the PC.
#pragma once
#include <cmath>
#include <cstring>
#include "protocol.h"
#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
#else
#include <arpa/inet.h>
#include <fcntl.h>
#include <sys/socket.h>
#include <unistd.h>
#ifndef INVALID_SOCKET
using SOCKET = int;
#define INVALID_SOCKET (-1)
#endif
#endif

namespace wheel {
class Link {
    SOCKET s_ = INVALID_SOCKET;
    sockaddr_in peer_{};
    uint32_t allowed_ = 0, seq_ = 0, last_ = 0;
    bool any_ = false;
    double heard_ = -1e9;
public:
    Controls now{};
    bool open(const char *from, uint16_t port) {            // only this address may steer
        close();
        in_addr a{};
        if (!from || inet_pton(AF_INET, from, &a) != 1) return false;
        allowed_ = a.s_addr;
#ifdef _WIN32
        WSADATA d;
        if (WSAStartup(MAKEWORD(2, 2), &d)) return false;
#endif
        s_ = socket(AF_INET, SOCK_DGRAM, 0);
        if (s_ == INVALID_SOCKET) return false;
#ifdef _WIN32
        u_long on = 1; ioctlsocket(s_, FIONBIO, &on);
        BOOL no = FALSE; DWORD got = 0;                     // a PC that went away must not make the next read fail
        WSAIoctl(s_, _WSAIOW(IOC_VENDOR, 12), &no, sizeof no, nullptr, 0, &got, nullptr, nullptr);
#else
        fcntl(s_, F_SETFL, O_NONBLOCK);
#endif
        sockaddr_in me{};
        me.sin_family = AF_INET; me.sin_port = htons(port);
        if (bind(s_, reinterpret_cast<sockaddr *>(&me), sizeof me)) { close(); return false; }
        return true;
    }
    void close() {
        if (s_ == INVALID_SOCKET) return;
#ifdef _WIN32
        closesocket(s_); WSACleanup();
#else
        ::close(s_);
#endif
        s_ = INVALID_SOCKET; any_ = false; heard_ = -1e9;
    }
    bool is_open() const { return s_ != INVALID_SOCKET; }
    void poll(double t) {
        if (!is_open()) return;
        for (int i = 0; i < 64; ++i) {
            Controls c; sockaddr_in who{}; socklen_t n = sizeof who;
            char raw[64];
            const int got = (int)recvfrom(s_, raw, sizeof raw, 0, reinterpret_cast<sockaddr *>(&who), &n);
            if (got < 0) break;
            if (got != sizeof c || who.sin_addr.s_addr != allowed_) continue;
            memcpy(&c, raw, sizeof c);
            if (c.magic != TO_GAME || !std::isfinite(c.steer) || !std::isfinite(c.gas) || !std::isfinite(c.brake)) continue;
            // out of order: drop it; after half a second of silence the program was started again
            if (any_ && t - heard_ < .5 && (int32_t)(c.seq - last_) <= 0) continue;
            auto in = [](float v, float lo) { return v < lo ? lo : v > 1 ? 1.f : v; };
            c.steer = in(c.steer, -1); c.gas = in(c.gas, 0); c.brake = in(c.brake, 0);
            now = c; last_ = c.seq; any_ = true; heard_ = t; peer_ = who;
        }
    }
    bool alive(double t) const { return any_ && t - heard_ < .25; }
    void send(Feel f, double t) {
        if (!is_open() || !alive(t)) return;
        f.magic = TO_WHEEL; f.seq = ++seq_; f.echo_us = now.sent_us;
        sendto(s_, reinterpret_cast<const char *>(&f), sizeof f, 0, reinterpret_cast<sockaddr *>(&peer_), sizeof peer_);
    }
};

// Wheel or keyboard: whichever was used last. And the pedals: the brake pedal also reverses, but only when it is pressed
// again after the car stands still, so waiting with a foot on the brake does not roll the car back.
struct Driver {
    bool wheel = false, reverse = false, armed = false, there = false;
    float rest = 0;                                         // where the wheel stood when the keys took over
    struct Out { bool analog; float steer, gas, brake; bool handbrake; };
    Out take(const Controls &c, bool alive, float key_steer, float key_gas, float key_brake, float vx) {
        if (alive && !there) rest = c.steer;
        there = alive;
        if (!alive) wheel = false;
        else if (c.gas > .05f || c.brake > .05f) wheel = true;
        else if (key_steer != 0) { rest = c.steer; wheel = false; }
        else if (!wheel && std::fabs(c.steer - rest) > .04f) wheel = true;      // turned, not just lying there while no key is pressed
        if (!wheel) { reverse = armed = false; return {false, key_steer, key_gas, key_brake, false}; }
        Out o{true, c.steer, c.gas, c.brake, (c.buttons & HANDBRAKE) != 0};
        if (c.gas < .05f && c.brake < .05f) { o.gas = key_gas; o.brake = key_brake; }      // steer with the wheel, keys for the pedals
        if (c.brake < .04f) { armed = std::fabs(vx) < .6f || reverse; if (c.gas > .05f || vx > .6f) armed = reverse = false; }
        else if (c.gas > .05f) reverse = false;
        else if (armed && vx < .6f) reverse = true;
        if (reverse && c.brake >= .04f) { o.gas = -c.brake; o.brake = 0; }
        else if (vx < -1 && c.gas > .05f) { o.gas = 0; o.brake = c.gas; }                  // first stop, then forward
        return o;
    }
};
}
