#include "../impact/klap_core.h"
#include <chrono>
#include <cstdio>
#include <vector>
#include <string>
using namespace klap;
static int bad = 0;
#define CHECK(x) do { if (!(x)) { ++bad; printf("FAIL line %d: %s\n", __LINE__, #x); } } while (0)
static int g_kind = 165; static bool g_hit = true; static int g_looks = 0; static V g_wall{0, 10, 0}, g_n{0, -1, 0};
static bool look(V a, V b, Surface &s) { ++g_looks; if (!g_hit) return false; float d0 = dot(a - g_wall, g_n), d1 = dot(b - g_wall, g_n); if (d0 < 0 || d1 > 0) return false; s.place = a + (b - a) * (d0 / (d0 - d1)); s.normal = g_n; s.kind = g_kind; return true; }
constexpr size_t CAR = 0xDB8;
struct World {
    std::vector<uint8_t> mem; std::vector<float> mat; uint8_t wall[256] = {}, car[256] = {}, object[256] = {}; int size;
    World(int n) : mem(n * CAR), mat(n * 16), size(n) { wall[KIND] = 1; car[KIND] = 2; object[KIND] = 4; for (int i = 0; i < n; ++i) { put<float *>(i, MATRIX, &mat[i * 16]); put<float>(i, MASS, 1500); mat[i * 16 + 13] = 8; } }
    template <class T> void put(int i, size_t o, T v) { std::memcpy(&mem[i * CAR + o], &v, sizeof v); }
    void hit(int i, float ms, V p, V n = {0, -1, 0}, uint8_t *what = nullptr) { put<float>(i, FORCE, ms / 50 * 1500); put<uint8_t *>(i, OTHER, what ? what : wall); put<V>(i, NORMAL, n * .3f); put<V>(i, WHERE, p); mat[i * 16 + 12] = p.x; mat[i * 16 + 13] = p.y - 2; mat[i * 16 + 14] = p.z; }
    void calm(int i) { put<float>(i, FORCE, 0); }
};
static V g_view{0, 1, 0};
static void frame(Klap &k, World *w, V eye, uint64_t now, bool quiet, Look l) { k.tick(eye, g_view, now); for (int i = 0; i < w->size; ++i) k.car(&w->mem[i * CAR], now, quiet, l); }
static int n(const Klap &k, int what) { int c = 0; for (int i = 0; i < k.count; ++i) c += k.events[i].what == what; return c; }
int main()
{
    { World w(4); Klap k; V p{0, 10, 1};
      frame(k, &w, p, 1000, false, look); CHECK(k.count == 0 && g_looks == 0);
      w.hit(0, 3, p); frame(k, &w, p, 1033, false, look); CHECK(k.count == 0);                                  // a light touch
      w.hit(0, 7, p); frame(k, &w, p, 1066, false, look); CHECK(n(k, Event::NEW) == 1 && n(k, Event::DUST) == 1 && k.events[0].crack.level == 0);
      float small = k.events[0].crack.size;
      frame(k, &w, p, 1100, false, look); CHECK(k.count == 0);                                                   // one blow counts once
      w.calm(0); frame(k, &w, p, 1600, false, look);
      w.hit(0,7.1f, p); frame(k, &w, p, 3000, false, look); CHECK(n(k, Event::HEAVIER) == 1 && k.events[0].crack.level == 1 && k.alive() == 1 && k.events[0].crack.size > small);
      w.hit(1, 25, {6, 10, 1}); frame(k, &w, p, 5000, false, look); CHECK(n(k, Event::NEW) == 1 && k.events[0].crack.level == 2 && k.alive() == 2);
      CHECK(k.events[0].crack.normal.y < -.99f && std::fabs(k.events[0].crack.place.y - 10) < 1e-3f);
      V far{0, -80, 1}; w.calm(0); w.calm(1); frame(k, &w, p, 5000 + k.set.life, false, look); CHECK(k.alive() == 2);        // in view: stays
      frame(k, &w, far, 3000 + k.set.life, false, look); CHECK(n(k, Event::GONE) == 1 && k.alive() == 1);
      g_view = {0, -1, 0}; frame(k, &w, {0, 3, 1}, 5000 + k.set.life, false, look); CHECK(k.alive() == 0); g_view = {0, 1, 0};      // behind the camera
      w.hit(0, 9, p); frame(k, &w, p, 200000, false, look); w.calm(0); frame(k, &w, p, 200000 + k.set.longest, false, look); CHECK(!k.alive()); }
    { World w(1); Klap k; V p{0, 10, 1}; w.hit(0, 12, p); int all = 0;                                              // a car that stands still keeps its last blow
      for (int t = 1000; t < 60000; t += 33) { frame(k, &w, p, t, false, look); all += k.count; } CHECK(all == 2 && k.alive() == 1); }
    { World w(2); Klap k; V p{0, 10, 1};                                                                            // where nothing may appear
      w.hit(0, 20, p, {0, 0, 1}); frame(k, &w, p, 1000, false, look); CHECK(!k.count);                           // landing
      w.hit(0, 20, p, {0, -1, 0}, w.car); frame(k, &w, p, 2000, false, look); CHECK(!k.count);                   // another car
      w.hit(0, 20, p); frame(k, &w, p, 3000, true, look); CHECK(!k.count); frame(k, &w, p, 3100, false, look); CHECK(!k.count);   // a scene, and not after it either
      w.hit(0, 20.1f, p); frame(k, &w, {500, 0, 0}, 4000, false, look); CHECK(!k.count);                                             // too far
      g_hit = false; w.hit(0, 21, p); frame(k, &w, p, 5000, false, look); CHECK(!k.count); g_hit = true;
      g_kind = 10; w.hit(0, 22, p); frame(k, &w, p, 6000, false, look); CHECK(!k.count);                                          // grass
      g_kind = 51; w.hit(0, 23, p); frame(k, &w, p, 7000, false, look); CHECK(k.count == 1 && k.events[0].what == Event::DUST && k.events[0].stuff == METAL);
      g_kind = 165; w.hit(0, 20, p, {0, -1, 0}, w.object); frame(k, &w, p, 8000, false, look); CHECK(k.count == 1 && k.alive() == 0);
      w.hit(0, 20, {NAN, 10, 1}); frame(k, &w, p, 9000, false, look); CHECK(!k.count);
      w.hit(0, 20, p); w.put<uint8_t *>(0, OTHER, nullptr); frame(k, &w, p, 10000, false, look); CHECK(!k.count);
      w.hit(0, 20, p, {0, 0, 0}); frame(k, &w, p, 11000, false, look); CHECK(!k.count);
      }
    { World w(1); Klap k; int gone = 0, made = 0; bool same = true;                                                 // 200 blows: never more than 30
      for (int i = 0; i < 200; ++i) { V p{i * 5.f, 10, 1}; w.hit(0, 12, p); frame(k, &w, p, 1000 + i * 500, false, look); made += n(k, Event::NEW); gone += n(k, Event::GONE); same &= k.alive() <= 30; }
      CHECK(made == 200 && gone == 170 && same && k.alive() == 30); }
    { World w(110); Klap k; V p{0, 10, 1}; using C = std::chrono::steady_clock; const int R = 200000;               // 110 cars
      uint64_t t = 1000; volatile int keep = 0;
      auto a = C::now(); for (int i = 0; i < R; ++i) { frame(k, &w, p, ++t, false, look); keep = keep + k.count; } auto b = C::now();
      printf("110 cars at rest: %.2f microseconds per frame\n", std::chrono::duration<double, std::micro>(b - a).count() / R);
      k.set.reach = 1e4f;
      a = C::now(); for (int i = 0; i < R; ++i) { for (int j = 0; j < 110; ++j) w.hit(j, 12 + i % 7, {j * 5.f - 100, 10, 1}); frame(k, &w, p, t += 33, false, look); keep = keep + k.count; } b = C::now();
      printf("110 cars crash at once: %.2f microseconds per frame\n", std::chrono::duration<double, std::micro>(b - a).count() / R); }
    puts(bad ? "FAILED" : "OK   cracks in walls: core"); return bad != 0;
}
