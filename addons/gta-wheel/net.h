// UDP to the game and back, on Windows and on Linux.
#pragma once
#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
#else
#include <arpa/inet.h>
#include <cerrno>
#include <ctime>
#include <sys/socket.h>
#include <unistd.h>
#ifndef INVALID_SOCKET
using SOCKET = int;
#define INVALID_SOCKET (-1)
#endif
#endif
#include <algorithm>
#include <cmath>
#include <cstring>
#include <string>
#include "protocol.h"

inline double seconds()
{
#ifdef _WIN32
    LARGE_INTEGER t, f; QueryPerformanceCounter(&t); QueryPerformanceFrequency(&f);
    return (double)t.QuadPart / (double)f.QuadPart;
#else
    timespec t; clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec + (double)t.tv_nsec * 1e-9;
#endif
}
inline uint32_t micros() { return (uint32_t)(uint64_t)(seconds() * 1e6); }

class Net {
    SOCKET s_ = INVALID_SOCKET;
    std::string to_;
    uint32_t last_ = 0;
public:
    wheel::Feel feel{};
    double heard = -1e9;
    float trip = 0;                                         // ms there and back, smoothed
#ifdef _WIN32
    const HANDLE event = WSACreateEvent();
    ~Net() { shut(); WSACloseEvent(event); }
    void shut() { if (s_ != INVALID_SOCKET) closesocket(s_); s_ = INVALID_SOCKET; }
    static bool refused() { const int e = WSAGetLastError(); return e == WSAECONNRESET || e == WSAECONNREFUSED; }
    static bool full() { return WSAGetLastError() == WSAEWOULDBLOCK; }
#else
    ~Net() { shut(); }
    int fd() const { return s_; }
    void shut() { if (s_ != INVALID_SOCKET) ::close(s_); s_ = INVALID_SOCKET; }
    static bool refused() { return errno == ECONNREFUSED; }
    static bool full() { return errno == EAGAIN; }
#endif
    static bool address(const std::string &a) { in_addr x; return inet_pton(AF_INET, a.c_str(), &x) == 1 && x.s_addr != 0; }
    void aim(const std::string &to) { if (to != to_) { shut(); to_ = to; heard = -1e9; feel = {}; } }
    bool ready()                                            // no route yet is not an error: tried again at the next packet
    {
        if (s_ != INVALID_SOCKET) return true;
        sockaddr_in a{}; a.sin_family = AF_INET; a.sin_port = htons(wheel::PORT);
        if (inet_pton(AF_INET, to_.c_str(), &a.sin_addr) != 1) return false;
#ifdef _WIN32
        s_ = socket(AF_INET, SOCK_DGRAM, 0);
        if (s_ == INVALID_SOCKET) return false;
        BOOL no = FALSE; DWORD got = 0;                     // "nobody listens there" is not an error: the game is not running
        WSAIoctl(s_, _WSAIOW(IOC_VENDOR, 12), &no, sizeof no, nullptr, 0, &got, nullptr, nullptr);
        if (connect(s_, (sockaddr *)&a, sizeof a) || WSAEventSelect(s_, event, FD_READ)) { shut(); return false; }     // also makes it non-blocking
#else
        s_ = socket(AF_INET, SOCK_DGRAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
        if (s_ == INVALID_SOCKET) return false;
        if (connect(s_, (sockaddr *)&a, sizeof a)) { shut(); return false; }
#endif
        return true;
    }
    void send(const wheel::Controls &c)
    {
        if (!ready() || ::send(s_, (const char *)&c, sizeof c, 0) == (int)sizeof c) return;
        if (!full() && !refused()) shut();       // another address on this PC needs a new socket
    }
    void read(double t)
    {
#ifdef _WIN32
        WSAResetEvent(event);
#endif
        if (s_ == INVALID_SOCKET) return;
        for (int i = 0; i < 256; ++i) {
            char raw[96]; const int n = (int)recv(s_, raw, sizeof raw, 0);
            if (n < 0) { if (refused()) continue; break; }
            wheel::Feel f;
            if (n != (int)sizeof f) continue;
            memcpy(&f, raw, sizeof f);
            bool fine = f.magic == wheel::TO_WHEEL;
            for (float v : {f.torque, f.speed, f.front_slip, f.rear_slip, f.rough, f.hit, f.kick, f.rpm}) fine = fine && std::isfinite(v);
            if (!fine || (t - heard < .5 && (int32_t)(f.seq - last_) <= 0)) continue;
            const float ms = (float)(uint32_t)(micros() - f.echo_us) / 1000;
            if (ms < 1000) trip = t - heard > 1 ? ms : trip + (ms - trip) * .05f;
            // a blow lasts one picture of the game: do not lose it when two answers come at once
            if (t == heard) { f.hit = std::max(f.hit, feel.hit); if (std::fabs(feel.kick) > std::fabs(f.kick)) f.kick = feel.kick; }
            last_ = f.seq; feel = f; heard = t;
        }
    }
};
