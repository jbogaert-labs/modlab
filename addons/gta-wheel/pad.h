// Every other game: the wheel becomes an Xbox 360 controller that does not exist. The left stick steers, the triggers are gas and brake.
// Linux makes one itself (uinput). Windows needs the free, signed driver ViGEmBus, which the user installs; this only talks to it.
// Moonlight passes the controller on to the PC that runs the game, so nothing has to be added there.
#pragma once
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include "feedback.h"
#include "protocol.h"
#ifdef _WIN32
#include <windows.h>
#include <setupapi.h>
#ifdef WHEEL_TEST
#include "test/fake.h"
#endif
#endif

namespace pad {
enum State { OFF, READY, NO_DRIVER, DENIED, FAILED };
constexpr uint16_t VENDOR = 0x045e, PRODUCT = 0x028e;
constexpr const char *MARK = "modlab-wheel";         // so that this program does not take its own controller for a wheel
// The buttons as Forza has them, and most other racing games: A handbrake, B a gear up, X a gear down.
enum Button : uint16_t { A = 0x1000, B = 0x2000, X = 0x4000 };
struct Report {
    int16_t stick = 0; uint8_t gas = 0, brake = 0; uint16_t buttons = 0;
    bool operator==(const Report &o) const { return stick == o.stick && gas == o.gas && brake == o.brake && buttons == o.buttons; }
};
// dead: the part around the middle in which the game ignores a stick. Skipping it lets the wheel steer from the first degree.
inline Report report(const wheel::Controls &c, float dead)
{
    const float v = feedback::clamp(c.steer, -1, 1), a = std::fabs(v);
    Report r;
    r.stick = a < .002f ? (int16_t)0 : (int16_t)std::lround(std::copysign(dead + (1 - dead) * a, v) * 32767);
    r.gas = (uint8_t)std::lround(feedback::clamp(c.gas, 0, 1) * 255); r.brake = (uint8_t)std::lround(feedback::clamp(c.brake, 0, 1) * 255);
    r.buttons = (uint16_t)((c.buttons & wheel::HANDBRAKE ? A : 0) | (c.buttons & wheel::GEAR_UP ? B : 0) | (c.buttons & wheel::GEAR_DOWN ? X : 0));
    return r;
}

// A game does not say whether it listens. A wheel that was left turned would keep a menu scrolling, so one that nobody has touched
// for a while becomes a controller at rest.
struct Touched {
    static constexpr float TURN = .04f, HAND = .004f, PEDAL = .05f, WAIT = 10;
    bool active = false;
    void step(double t, wheel::Controls &c)
    {
        if (first_) { rest_ = was_ = c.steer; first_ = false; }
        const bool foot = c.gas > PEDAL || c.brake > PEDAL || c.buttons;
        if (foot || std::fabs(c.steer - was_) > HAND) { was_ = c.steer; last_ = t; }
        if (!active) active = foot || std::fabs(c.steer - rest_) > TURN;
        else if (t - last_ > WAIT) { active = false; rest_ = c.steer; }
        if (!active) { c.steer = c.gas = c.brake = 0; c.buttons = 0; }
    }
private:
    bool first_ = true;
    float rest_ = 0, was_ = 0;
    double last_ = 0;
};

#ifdef _WIN32
// What ViGEmBus understands: github.com/nefarius/ViGEmClient (MIT), include/ViGEm/km/BusShared.h.
namespace bus {
constexpr DWORD code(DWORD n) { return CTL_CODE(FILE_DEVICE_BUS_EXTENDER, 0x801 + n, METHOD_BUFFERED, FILE_WRITE_DATA); }
constexpr DWORD PLUG = code(0), UNPLUG = code(1), VERSION_IS = code(2), WAIT_READY = code(3), REPORT = code(0x201);
struct Two { ULONG size, value; };                              // version, or the number of a controller
struct Plug { ULONG size, number, type; USHORT vendor, product; };
struct Submit { ULONG size, number; USHORT buttons; BYTE left, right; SHORT lx, ly, rx, ry; };
static_assert(sizeof(Two) == 8 && sizeof(Plug) == 16 && sizeof(Submit) == 20, "as the driver has them");
#ifdef WHEEL_TEST
#include "test/fake_vigem.h"        // a driver in shared memory
#else
inline HANDLE open(DWORD &error)
{
    static const GUID BUS = {0x96E42B22, 0xF5E9, 0x42F8, {0xB0, 0x43, 0xED, 0x0F, 0x93, 0x2F, 0x01, 0x4F}};
    HANDLE h = INVALID_HANDLE_VALUE; error = ERROR_FILE_NOT_FOUND;
    const HDEVINFO all = SetupDiGetClassDevsW(&BUS, nullptr, nullptr, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE);
    if (all == INVALID_HANDLE_VALUE) return h;
    SP_DEVICE_INTERFACE_DATA at{}; at.cbSize = sizeof at;
    for (DWORD i = 0; h == INVALID_HANDLE_VALUE && SetupDiEnumDeviceInterfaces(all, nullptr, &BUS, i, &at); ++i) {
        alignas(8) BYTE raw[1024]; auto *path = (SP_DEVICE_INTERFACE_DETAIL_DATA_W *)raw; path->cbSize = sizeof *path;
        if (!SetupDiGetDeviceInterfaceDetailW(all, &at, path, sizeof raw, nullptr, nullptr)) continue;
        h = CreateFileW(path->DevicePath, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr, OPEN_EXISTING, FILE_FLAG_OVERLAPPED, nullptr);
        if (h == INVALID_HANDLE_VALUE) error = GetLastError();
    }
    SetupDiDestroyDeviceInfoList(all);
    return h;
}
inline void close(HANDLE h) { CloseHandle(h); }
// Waits for the answer, but never for ever: the wheel is read on this same thread.
inline DWORD ask(HANDLE h, DWORD what, void *data, DWORD size, DWORD ms)
{
    OVERLAPPED o{}; o.hEvent = CreateEventW(nullptr, TRUE, FALSE, nullptr); DWORD n = 0, error = 0;
    if (!DeviceIoControl(h, what, data, size, nullptr, 0, nullptr, &o) && GetLastError() != ERROR_IO_PENDING) error = GetLastError();
    else {
        const bool late = WaitForSingleObject(o.hEvent, ms) != WAIT_OBJECT_0;
        if (late) CancelIoEx(h, &o);
        if (!GetOverlappedResult(h, &o, &n, TRUE)) error = late ? ERROR_TIMEOUT : GetLastError();
    }
    CloseHandle(o.hEvent);
    return error;
}
#endif
}
class Controller {
    HANDLE h_ = INVALID_HANDLE_VALUE; ULONG number_ = 0; Report was_{};
public:
    ~Controller() { close(); }
    bool there() const { return number_; }
    void close()
    {
        if (number_) { bus::Two u{sizeof u, number_}; bus::ask(h_, bus::UNPLUG, &u, sizeof u, 1000); number_ = 0; }
        if (h_ != INVALID_HANDLE_VALUE) bus::close(h_);
        h_ = INVALID_HANDLE_VALUE;
    }
    State open()
    {
        close();
        DWORD error; h_ = bus::open(error);
        if (h_ == INVALID_HANDLE_VALUE) return error == ERROR_FILE_NOT_FOUND ? NO_DRIVER : error == ERROR_ACCESS_DENIED ? DENIED : FAILED;
        bus::Two v{sizeof v, 1};
        if (bus::ask(h_, bus::VERSION_IS, &v, sizeof v, 1000)) { close(); return FAILED; }
        for (ULONG n = 1; n <= 16 && !number_; ++n) {                       // other programs may have the first numbers
            bus::Plug p{sizeof p, n, 0, VENDOR, PRODUCT};
            const DWORD e = bus::ask(h_, bus::PLUG, &p, sizeof p, 2000);
            if (!e) number_ = n; else if (e == ERROR_TIMEOUT) break;
        }
        if (!number_) { close(); return FAILED; }
        bus::Two w{sizeof w, number_};
        const DWORD e = bus::ask(h_, bus::WAIT_READY, &w, sizeof w, 5000);
        if (e && e != ERROR_INVALID_PARAMETER) { close(); return FAILED; }  // before 1.17 the driver does not know the question
        was_ = {};
        return READY;
    }
    // Only what changed goes out. False: the driver is gone.
    bool send(const Report &r)
    {
        if (r == was_) return true;
        bus::Submit s{sizeof s, number_, r.buttons, r.brake, r.gas, r.stick, 0, 0, 0};
        const DWORD e = bus::ask(h_, bus::REPORT, &s, sizeof s, 200);
        if (!e) { was_ = r; return true; }
        close();
        return false;
    }
};
#else
class Controller {
    int fd_ = -1; Report was_{};
    bool put(const input_event *e, size_t n) { return sys::write(fd_, e, n * sizeof *e) == (ssize_t)(n * sizeof *e); }
public:
    ~Controller() { close(); }
    bool there() const { return fd_ >= 0; }
    void close() { if (fd_ >= 0) { sys::ioctl(fd_, UI_DEV_DESTROY, nullptr); sys::close(fd_); } fd_ = -1; }
    State open()
    {
        close();
        errno = 0;
        const int f = sys::open("/dev/uinput", O_WRONLY | O_NONBLOCK | O_CLOEXEC);
        if (f < 0) return errno == EACCES || errno == EPERM ? DENIED : NO_DRIVER;
        const auto set = [&](unsigned long what, long v) { return sys::ioctl(f, what, (void *)v) >= 0; };
        bool ok = set(UI_SET_EVBIT, EV_KEY) && set(UI_SET_EVBIT, EV_ABS) && set(UI_SET_PHYS, (long)MARK);
        // All of them, in the layout of the real one: games and Moonlight know it by that.
        for (int k : {BTN_A, BTN_B, BTN_X, BTN_Y, BTN_TL, BTN_TR, BTN_SELECT, BTN_START, BTN_MODE, BTN_THUMBL, BTN_THUMBR}) ok = ok && set(UI_SET_KEYBIT, k);
        for (int a : {ABS_X, ABS_Y, ABS_RX, ABS_RY, ABS_Z, ABS_RZ, ABS_HAT0X, ABS_HAT0Y}) {
            uinput_abs_setup s{}; s.code = (uint16_t)a;
            const bool trigger = a == ABS_Z || a == ABS_RZ, hat = a == ABS_HAT0X || a == ABS_HAT0Y;
            s.absinfo.minimum = trigger ? 0 : hat ? -1 : -32768; s.absinfo.maximum = trigger ? 255 : hat ? 1 : 32767;
            ok = ok && set(UI_SET_ABSBIT, a) && sys::ioctl(f, UI_ABS_SETUP, &s) >= 0;
        }
        uinput_setup u{}; u.id.bustype = BUS_USB; u.id.vendor = VENDOR; u.id.product = PRODUCT; u.id.version = 0x0110; snprintf(u.name, sizeof u.name, "Microsoft X-Box 360 pad");
        ok = ok && sys::ioctl(f, UI_DEV_SETUP, &u) >= 0 && sys::ioctl(f, UI_DEV_CREATE, nullptr) >= 0;
        if (!ok) { sys::close(f); return FAILED; }
        fd_ = f; was_ = {};
        return READY;
    }
    // Only what changed goes out. False: it is gone.
    bool send(const Report &r)
    {
        if (r == was_) return true;
        input_event e[7] = {}; size_t n = 0;
        const auto add = [&](int type, int code, int v) { e[n].type = (uint16_t)type; e[n].code = (uint16_t)code; e[n++].value = v; };
        if (r.stick != was_.stick) add(EV_ABS, ABS_X, r.stick);
        if (r.brake != was_.brake) add(EV_ABS, ABS_Z, r.brake);
        if (r.gas != was_.gas) add(EV_ABS, ABS_RZ, r.gas);
        const struct { Button b; int key; } keys[] = {{A, BTN_A}, {B, BTN_B}, {X, BTN_X}};
        for (auto &k : keys) if ((r.buttons ^ was_.buttons) & k.b) add(EV_KEY, k.key, (r.buttons & k.b) != 0);
        add(EV_SYN, SYN_REPORT, 0);
        if (put(e, n)) { was_ = r; return true; }
        close();
        return false;
    }
};
#endif
}  // namespace pad
