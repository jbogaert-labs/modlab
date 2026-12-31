// A wheel that only exists in a file in shared memory: what the kernel of Linux would answer. No input device is made and no real one is touched.
#pragma once
#include <atomic>
#include <cstdint>
#include <sys/mman.h>
struct Evdev {
    std::atomic<int> gone, refuse, vendor;                                          // set by the test
    std::atomic<int> value[16], down[8], changes;
    std::atomic<int> level, playing, effects, updates, writes, writable, rude;      // what the program did
    std::atomic<double> started;                                                    // the last push: each lasts a tenth of a second
    static double now() { timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (double)t.tv_sec + (double)t.tv_nsec * 1e-9; }
    int motor() const { return playing && now() - started <= .1 ? level.load() : 0; }
    static Evdev *map(const char *path)
    {
        const int f = ::open(path, O_RDWR | O_CREAT, 0600);
        if (f < 0 || ftruncate(f, sizeof(Evdev))) return nullptr;
        void *p = mmap(nullptr, sizeof(Evdev), PROT_READ | PROT_WRITE, MAP_SHARED, f, 0); ::close(f);
        return p == MAP_FAILED ? nullptr : (Evdev *)p;
    }
};
namespace sys {
inline Evdev *e() { static Evdev *f = Evdev::map(getenv("WHEEL_FAKE")); return f; }
inline int mode = 0, seen[24];
inline std::vector<std::string> list() { return e()->gone ? std::vector<std::string>() : std::vector<std::string>{"fake"}; }
inline bool lost() { if (e()->gone) errno = ENODEV; return e()->gone; }
inline int open(const char *, int how) { if (lost()) return -1; mode = how & O_ACCMODE; e()->writable = mode != O_RDONLY; for (int &s : seen) s = -1; return 900; }
inline void close(int) { e()->writable = 0; if (e()->effects) { e()->effects = 0; e()->playing = 0; ++e()->rude; } }
inline int ioctl(int, unsigned long what, void *p)
{
    if (lost()) return -1;
    const unsigned nr = _IOC_NR(what); const auto set = [&](int n) { ((uint8_t *)p)[n / 8] |= (uint8_t)(1 << n % 8); };
    if (what == EVIOCSFF) {
        auto *f = (ff_effect *)p; if (mode == O_RDONLY) { errno = EBADF; return -1; } if (e()->refuse) { errno = EIO; return -1; }
        if (f->type != FF_CONSTANT || f->replay.length != 100) { errno = EINVAL; return -1; }
        if (f->id < 0) { f->id = 0; ++e()->effects; } e()->level = f->u.constant.level; ++e()->updates; return 0;
    }
    if (what == EVIOCRMFF) { if (e()->playing) ++e()->rude; --e()->effects; e()->level = 0; return 0; }
    if (what == EVIOCGID) { ((input_id *)p)->vendor = (uint16_t)e()->vendor.load(); ((input_id *)p)->product = 5; return 0; }
    if (nr == _IOC_NR(EVIOCGNAME(0))) { strcpy((char *)p, "Test wheel"); return 0; }
    if (nr == _IOC_NR(EVIOCGKEY(0))) { for (int i = 0; i < 8; ++i) if (e()->down[i]) set(BTN_JOYSTICK + i); return 0; }
    if (nr == 0x20 + EV_FF) { set(FF_CONSTANT); return 0; }
    if (nr == 0x20 + EV_ABS) { for (int i : {ABS_X, ABS_Z, ABS_RZ, ABS_GAS}) set(i); return 0; }
    if (nr == 0x20 + EV_KEY) { for (int i = 0; i < 8; ++i) set(BTN_JOYSTICK + i); return 0; }
    if (nr >= 0x40 && nr < 0x50) { auto *a = (input_absinfo *)p; *a = {}; a->maximum = 65535; a->value = e()->value[nr - 0x40]; return 0; }
    errno = EINVAL; return -1;
}
inline ssize_t read(int, void *p, size_t n)
{
    if (lost()) return -1;
    auto *out = (input_event *)p; size_t k = 0;
    for (int i = 0; i < 24; ++i) { const int v = i < 16 ? e()->value[i] : e()->down[i - 16]; if (v != seen[i] && k + 2 < n / sizeof *out) { seen[i] = v; out[k] = {}; out[k].type = i < 16 ? EV_ABS : EV_KEY; out[k].code = (uint16_t)(i < 16 ? i : BTN_JOYSTICK + i - 16); out[k++].value = v; } }
    if (!k) { errno = EAGAIN; return -1; }
    out[k] = {}; out[k].type = EV_SYN; out[k++].code = SYN_REPORT;
    return (ssize_t)(k * sizeof *out);
}
inline ssize_t write(int, const void *p, size_t n)
{
    if (lost() || mode == O_RDONLY) return -1;
    const auto *v = (const input_event *)p; if (v->type != EV_FF) return -1;
    ++e()->writes; e()->playing = v->value; if (v->value) e()->started = Evdev::now(); return (ssize_t)n;
}
}
