// What the worker needs from Linux.
#pragma once
#include <poll.h>
#include "net.h"
using Window = void *;
namespace os {
struct Begin {};
struct Clock {
    bool wait(double s, Net &net)                   // true: something came in from the game
    {
        const timespec w{(time_t)s, (long)((s - (double)(time_t)s) * 1e9)};
        pollfd p{net.fd(), POLLIN, 0};
        return ppoll(&p, 1, &w, nullptr) > 0;
    }
};
}
