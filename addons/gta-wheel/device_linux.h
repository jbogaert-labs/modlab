// Wheels and pedals through the event devices of Linux. Without force they are opened for reading only: nothing can be sent to them.
#pragma once
#include <algorithm>
#include <cerrno>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <dirent.h>
#include <fcntl.h>
#include <linux/input.h>
#include <linux/uinput.h>
#include <memory>
#include <sys/ioctl.h>
#include <unistd.h>
#include "setup.h"
#ifdef WHEEL_TEST
#include "test/fake_evdev.h"        // a wheel in shared memory, so that a test never touches a real one
#else
namespace sys {
inline int open(const char *p, int how) { return ::open(p, how); }
inline int ioctl(int fd, unsigned long what, void *p) { return ::ioctl(fd, what, p); }
inline ssize_t read(int fd, void *p, size_t n) { return ::read(fd, p, n); }
inline ssize_t write(int fd, const void *p, size_t n) { return ::write(fd, p, n); }
inline void close(int fd) { ::close(fd); }
inline std::string line(const std::string &path)
{
    char b[512] = "";
    if (FILE *f = fopen(path.c_str(), "r")) { if (!fgets(b, sizeof b, f)) b[0] = 0; fclose(f); }
    b[strcspn(b, "\n")] = 0;
    return b;
}
inline bool bit(const std::string &words, int n)     // "ff 0 3": 64 bits a word, the lowest word last
{
    std::vector<unsigned long> w; const char *p = words.c_str(); char *end;
    for (;; p = end) { const unsigned long v = strtoul(p, &end, 16); if (end == p) break; w.push_back(v); }
    const size_t at = (size_t)n / (8 * sizeof(long));
    return at < w.size() && w[w.size() - 1 - at] >> n % (8 * sizeof(long)) & 1;
}
// Asked in /sys, so that keyboards, mice and touch screens are not even opened.
inline std::vector<std::string> list()
{
    std::vector<std::string> out;
    if (DIR *d = opendir("/sys/class/input")) {
        while (dirent *e = readdir(d)) {
            if (strncmp(e->d_name, "event", 5)) continue;
            const std::string at = std::string("/sys/class/input/") + e->d_name + "/device/", abs = line(at + "capabilities/abs"), key = line(at + "capabilities/key");
            bool axis = false; for (int i = 0; i < setup::AXES; ++i) axis |= bit(abs, i);
            const bool pen = bit(key, BTN_TOUCH) || bit(key, BTN_TOOL_PEN) || bit(key, BTN_TOOL_FINGER) || bit(key, BTN_LEFT) || bit(abs, ABS_MT_SLOT);
            if (line(at + "phys") == "modlab-wheel") continue;          // our own controller, see pad.h
            if (axis && !pen && !bit(line(at + "properties"), INPUT_PROP_ACCELEROMETER)) out.push_back(std::string("/dev/input/") + e->d_name);
        }
        closedir(d);
    }
    std::sort(out.begin(), out.end());
    return out;
}
}
#endif

class Device {
    static constexpr int LASTS = 100;                   // ms
    int fd_ = -1, effect_ = -1;
    bool dropped_ = false, writing_ = false;            // dropped: skip until the next report, then ask for everything
    float low_[setup::AXES] = {}, high_[setup::AXES] = {};
    std::vector<int> buttons_;                          // in the order that joystick testers number them
    float level_ = 0; double written_ = 0, played_ = 0; int zeros_ = 0;
    static bool bit(const uint8_t *b, int i) { return b[i / 8] >> (i % 8) & 1; }
    bool open(bool force)
    {
        if (fd_ >= 0) sys::close(fd_);
        writing_ = force; dropped_ = false;
        fd_ = sys::open(path.c_str(), (force ? O_RDWR : O_RDONLY) | O_NONBLOCK | O_CLOEXEC);
        return fd_ >= 0 && refresh();
    }
    bool refresh()
    {
        for (int i = 0; i < setup::AXES; ++i) {
            if (!state.has[i]) continue;
            input_absinfo a{};
            if (sys::ioctl(fd_, EVIOCGABS(i), &a) < 0) return false;
            low_[i] = (float)a.minimum; high_[i] = (float)a.maximum; put_axis(i, a.value);
        }
        uint8_t key[KEY_CNT / 8 + 1] = {};
        if (sys::ioctl(fd_, EVIOCGKEY(sizeof key), key) < 0) return false;
        for (size_t i = 0; i < buttons_.size(); ++i) state.down[i] = bit(key, buttons_[i]);
        return true;
    }
    void put_axis(int i, int v) { state.axis[i] = high_[i] > low_[i] ? feedback::clamp(((float)v - low_[i]) / (high_[i] - low_[i]), 0, 1) : 0; }
    bool write(float v)
    {
        ff_effect e{};
        e.type = FF_CONSTANT; e.id = (int16_t)effect_; e.direction = 0x4000; e.replay.length = LASTS; e.u.constant.level = (int16_t)(v * 32767);
        if (sys::ioctl(fd_, EVIOCSFF, &e) < 0) return false;
        effect_ = e.id; level_ = v;
        return true;
    }
    bool play(int on)
    {
        input_event e{}; e.type = EV_FF; e.code = (uint16_t)effect_; e.value = on;
        return sys::write(fd_, &e, sizeof e) == (ssize_t)sizeof e;
    }
    // The driver only passes on what changes, so saying 0 twice would be said once. A 1 out of 32767 in between makes it a change.
    bool nothing() { return write(1.5f / 32767) && write(0) && play(0); }
public:
    setup::State state;
    std::string name, path;
    bool can_push = false, moza = false;

    explicit Device(const std::string &p) : path(p)
    {
        fd_ = sys::open(p.c_str(), O_RDONLY | O_NONBLOCK | O_CLOEXEC);
        if (fd_ < 0) return;
        input_id id{}; char n[128] = "?"; uint8_t ff[FF_CNT / 8 + 1] = {}, abs[ABS_CNT / 8 + 1] = {}, key[KEY_CNT / 8 + 1] = {};
        sys::ioctl(fd_, EVIOCGID, &id); sys::ioctl(fd_, EVIOCGNAME(sizeof n - 1), n); sys::ioctl(fd_, EVIOCGBIT(EV_FF, sizeof ff), ff);
        sys::ioctl(fd_, EVIOCGBIT(EV_ABS, sizeof abs), abs); sys::ioctl(fd_, EVIOCGBIT(EV_KEY, sizeof key), key);
        name = n; moza = id.vendor == 0x346e; can_push = bit(ff, FF_CONSTANT);
        char b[32]; snprintf(b, sizeof b, "%04x:%04x", id.vendor, id.product); state.id = b;
        for (int i = 0; i < setup::AXES; ++i) state.has[i] = bit(abs, i);
        for (int i = BTN_JOYSTICK; i < KEY_CNT; ++i) if (bit(key, i)) buttons_.push_back(i);
        for (int i = BTN_MISC; i < BTN_JOYSTICK; ++i) if (bit(key, i)) buttons_.push_back(i);
        if (buttons_.size() > setup::BUTTONS) buttons_.resize(setup::BUTTONS);
        if (!refresh()) { sys::close(fd_); fd_ = -1; }
    }
    ~Device() { force_off(); if (fd_ >= 0) sys::close(fd_); }
    Device(const Device &) = delete;
    bool good() const { return fd_ >= 0; }
    bool pushing() const { return effect_ >= 0; }
    float level() const { return level_; }
    // False: it was pulled out.
    bool read()
    {
        if (fd_ < 0) return false;
        input_event e[64];
        for (int round = 0; round < 64; ++round) {
            const ssize_t n = sys::read(fd_, e, sizeof e);
            if (n < 0) return errno == EAGAIN || errno == EINTR;
            if (n == 0) return false;
            for (size_t i = 0; i < (size_t)n / sizeof *e; ++i) {
                if (e[i].type == EV_SYN && e[i].code == SYN_DROPPED) { dropped_ = true; continue; }
                if (e[i].type == EV_SYN && e[i].code == SYN_REPORT) { if (dropped_) { dropped_ = false; if (!refresh()) return false; } continue; }
                if (dropped_) continue;
                if (e[i].type == EV_ABS && e[i].code < setup::AXES) put_axis(e[i].code, e[i].value);
                if (e[i].type == EV_KEY) for (size_t k = 0; k < buttons_.size(); ++k) if (buttons_[k] == e[i].code) state.down[k] = e[i].value != 0;
            }
        }
        return true;
    }
    bool force_on(int)
    {
        force_off();
        if (!can_push || !open(true)) { if (fd_ < 0 || writing_) open(false); return false; }
        if (!write(0)) { effect_ = -1; open(false); return false; }
        played_ = 0; zeros_ = 0;
        return true;
    }
    // Every push lasts a tenth of a second and has to be renewed, so that the motor lets go by itself when this program, the cable
    // or the driver fails. No force is not a weak push but a stop, said a few times in case one gets lost.
    // A changed force goes out 125 times a second at most: every update goes over USB.
    bool push(float v, double t)
    {
        if (effect_ < 0) return true;
        bool ok = true;
        if (std::fabs(v) < .001f) {
            if (played_ > 0) { played_ = 0; zeros_ = 4; written_ = 0; }
            if (zeros_ > 0 && t - written_ >= .02) { --zeros_; written_ = t; ok = nothing(); }
        } else {
            zeros_ = 0;
            if (std::fabs(v - level_) >= .002f && t - written_ >= .0075) { written_ = t; ok = write(v); }
            if (ok && t - played_ >= .04) { played_ = t; ok = play(1); }
        }
        if (!ok) force_off();
        return ok;
    }
    void force_off()
    {
        if (fd_ >= 0 && effect_ >= 0) {
            // Stop, give the motor time to do it, and only then take the effect away.
            for (int i = 0; i < 2; ++i) { nothing(); const timespec w{0, 100000000}; nanosleep(&w, nullptr); }
            sys::ioctl(fd_, EVIOCRMFF, (void *)(long)effect_);
        }
        effect_ = -1; level_ = 0; played_ = 0; zeros_ = 0;
        if (writing_) open(false);
    }
};

class Devices {
public:
    std::vector<std::unique_ptr<Device>> all;
    int denied = 0;                                     // devices that this user may not read
    explicit Devices(void *) {}
    void look()
    {
        denied = 0;
        for (const std::string &p : sys::list()) {
            if (std::any_of(all.begin(), all.end(), [&](auto &d) { return d->path == p; }) || all.size() >= 16) continue;
            errno = 0;
            auto d = std::make_unique<Device>(p);
            if (!d->good()) { denied += errno == EACCES; continue; }
            const std::string base = d->state.id;       // two of the same kind: the second is /2
            for (int n = 2; find(d->state.id); ++n) d->state.id = base + "/" + std::to_string(n);
            all.push_back(std::move(d));
        }
    }
    Device *find(const std::string &id) { for (auto &d : all) if (d->state.id == id) return d.get(); return nullptr; }
};
