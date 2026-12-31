// ModLab driving model for GTA San Andreas DE: suspension, tyres, engine and gearbox of one four-wheeled car.
//
// The game works out a car once per picture (50 ms at 20 fps) and that is far too coarse for tyres. Here one picture is cut
// in steps of about 2 ms. The game gives where the wheels touch the ground; between two pictures the ground under a wheel
// is taken as flat. Everything is per second and in metres, world axes z up, car axes x right, y forward, z up.
// Plain C++17 without Windows, so the tests run the same code.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>

namespace physics {
constexpr float G = 9.81f, PI = 3.14159265f;
struct V { float x = 0, y = 0, z = 0; };
inline V operator+(V a, V b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
inline V operator-(V a, V b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline V operator*(V a, float k) { return {a.x * k, a.y * k, a.z * k}; }
inline float dot(V a, V b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline V cross(V a, V b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
inline float len(V a) { return std::sqrt(dot(a, a)); }
inline V unit(V a) { float l = len(a); return l > 1e-6f ? a * (1 / l) : V{0, 0, 1}; }
inline float clamp(float v, float a, float b) { return v < a ? a : v > b ? b : v; }
inline float ramp(float v, float a, float b) { return clamp((v - a) / (b - a), 0, 1); }
inline float smooth(float v, float a, float b) { float t = ramp(v, a, b); return t * t * (3 - 2 * t); }
inline float mix(float a, float b, float t) { return a + (b - a) * t; }

enum Wheel { FL, RL, FR, RR };                  // the order of the game
inline bool rear(int i) { return i & 1; }
inline bool right(int i) { return i & 2; }
enum State { ROLLS = 0, SPINS = 1, SLIDES = 2, LOCKED = 3 };    // the game makes marks, smoke and noise from these

// What a car is like. The numbers per kilo and per g, so a heavier or lighter car in the game keeps its character.
struct Car {
    char drive = 'R';           // R, F or 4
    int gears = 5;
    float top = 55;             // m/s
    float power = 110;          // W per kg at the wheels
    float mu_x = 1.0f, mu_y = 1.0f;     // grip along and across
    float hz = 1.5f;            // how often the body goes up and down per second: low = soft
    float roll = .8f;           // anti-roll bars, times the springs
    float peak = .14f;          // slip angle with most grip
    float slide = .84f;         // what is left of the grip in a slide
    float shift = .2f;          // seconds without pull per gear
    float brake_front = .64f;
    float key = 1;              // how fast the steering builds up
    float stall = .34f;         // engine speed (part of the maximum) when pulling away
    float help = .55f;          // how much the wheels look for the direction of travel by themselves
    float lock = .56f;          // how far the wheels turn, in radians
    float brakes = 1;           // how hard the brakes bite
    float ask = 1;              // how far a full key turns the wheels at speed
    float firm = 1;             // springs firmer than made: the wheels come off with less lean, so the help against tipping starts sooner and is stronger
    float loose = 0;            // -1 = the back stays behind the front, 1 = it steps out easily
};

// The sliders on ModLab's page: the same change for every car, each from -5 to 5, 0 = the car as it was made. The limits are what the
// tests allow: with every slider at an end no car tips over or spins more easily than a player can handle.
enum Knob { GRIP, STEER, BRAKES, SPRINGS, DRIFT, POWER, KNOBS };
constexpr int KNOB_MOST = 5;
inline Car tuned(Car c, const int *v)
{
    const auto f = [&](int k, float low, float high) { const float t = clamp((float)v[k] / KNOB_MOST, -1, 1); return t < 0 ? 1 + (1 - low) * t : 1 + (high - 1) * t; };
    c.mu_x *= f(GRIP, .78f, 1.15f); c.mu_y *= f(GRIP, .78f, 1.15f);
    c.key *= f(STEER, .6f, 1.3f); c.ask *= f(STEER, .8f, 1.08f);
    c.brakes *= f(BRAKES, .55f, 1.25f);
    c.hz *= f(SPRINGS, .78f, 1.15f); c.roll *= f(SPRINGS, .8f, 1.35f); c.firm = f(SPRINGS, 1, 3);
    c.loose += f(DRIFT, 0, 2) - 1;
    c.power *= f(POWER, .7f, 1.3f);
    return c;
}

struct Body {                   // from the game, each picture
    float mass = 1500;
    V com;                      // centre of mass in the car
    V right{1, 0, 0}, fwd{0, 1, 0}, up{0, 0, 1};
    V vel, spin;                // m/s and rad/s, of the centre of mass
    float spring[4] = {.3f, .3f, .3f, .3f};     // length of travel
    float radius = .35f, level = 1.2f, bias = .5f;      // suspension force and part of it for the front, from the car's data in the game
    float gravity = G;
};
struct Touch {                  // a wheel
    bool on = false;
    float ratio = 1;            // 1 = hangs free, 0 = pressed in fully
    V at, normal{0, 0, 1}, ground;      // place from the car's origin (world axes), and the speed of the ground there
    float grip = 1;
};
struct Input { float steer = 0, gas = 0, brake = 0; bool hand = false, burnout = false, engine = true; float boost = 1; bool analog = false; };       // analog: steer comes from a real steering wheel

struct Model {
    Car car;
    // kept from picture to picture
    float key = 0, steer = 0;           // steering: the smoothed key, and the angle of the wheels (right positive)
    float w[4] = {}, slip_x[4] = {}, slip_y[4] = {};    // wheel speed (rad/s) and how far the rubber is bent
    float rev = .13f, load = 0, pedal = 0, since = 9, shifting = 0, lift = 9;
    int gear = 1;                       // -1 = reverse
    float px[4] = {}, py[4] = {}, pz = -.5f;    // where the wheels are, in the car
    bool known = false;
    // for the game and the log
    int state[4] = {};
    float force[4] = {}, used[4] = {};  // load on the wheel in N, slip (1 = most grip)
    float drift = 0, lateral = 0;
    float rim = 0;                      // what the front tyres do to a real steering wheel, about -1 to 1, right positive
    float keen = 1;                     // 1 = grips: turns in sharper; 0 = handbrake or a slide: then nothing of that is left

    void reset() { *this = Model(); }
    // Takes over a car that may already be moving.
    void begin(const Car &c, float vf, float radius)
    {
        *this = Model(); car = c; wheel_radius = radius;
        for (float &x : w) x = vf / radius;
        if (vf < -.5f) gear = -1;
        else while (gear < c.gears && vf / redline(gear) > .7f) ++gear;
        rev = clamp(std::fabs(vf) / redline(gear), IDLE, 1);
    }

    static constexpr float IDLE = .13f;
    // Sharper turning in. Only while the car follows its nose, so a drift stays what it is.
    static constexpr float KEY = .8f;       // a key that stays down builds up faster
    static constexpr float SHAPE = .06f;    // and so that a tap stays small, the first bit of the key does less
    static constexpr float FRONT = .02f, BOTH = .07f, MORE = .1f;       // more grip across: in front, on all four, and in front with the key held while the back still has grip to spare
    static constexpr float TURN = .3f, CALM = .7f;          // the body follows the wheels quicker, until the car hangs in the bend
    static constexpr float PULL = .5f;      // front wheels that pull and steer give up some of their pull
    // From some 90 km/h up the tyres are pressed on harder and the steering is held back less, so a sharp bend at speed can be taken.
    static constexpr float AIR = .25f, REAR = .03f;     // more grip across at speed, and a bit extra behind for calm
    static constexpr float FROM = 1.05f, HOLD = .8f;   // where the steering starts to ease off (part of the grip in use), and how much
    static constexpr float ABS = .75f, ABS_REAR = .3f;                    // braking with the wheel turned: how much the front brakes leave for steering
    static constexpr float LOW = .08f, CATCH = 16.f, LIFT = .7f, UP = 6.f, LEAN = .06f, BACK = 9.f;     // at speed: less lean, no jerk past the bend that was asked for, and no tipping over a kerb
    static float fast(float speed) { return smooth(speed, 22, 34); }
    // speed at the red line of a gear, as part of that of the last one
    static float ratio(int gears, int g)
    {
        static const float first[7] = {1, 1, .52f, .36f, .29f, .245f, .21f};
        const int n = std::max(1, std::min(6, gears));
        if (n == 1) return 1;
        const float t = (float)(g - 1) / (n - 1), a = first[n];
        return a * std::pow(1 / a, std::pow(t, .92f));
    }
    float redline(int g) const { return car.top * 1.06f * ratio(car.gears, std::max(1, g)); }
    static float torque(float r)        // part of the maximum, over engine speed
    {
        return r < .5f ? mix(.62f, 1.f, smooth(r, .08f, .5f)) : r < 1 ? mix(1.f, .84f, smooth(r, .58f, 1.f)) : clamp(1 - (r - 1) * 16, 0, 1) * .84f;
    }

    // One picture. b.vel and b.spin are changed; the caller has taken out the pull of gravity of the game itself.
    // False: something is out of bounds, use the game's own model.
    bool step(Body &b, const Touch *t, const Input &in, float dt)
    {
        if (!(dt > 0) || dt > .25f || !(b.mass > 100)) return false;
        const float m = b.mass;
        // ---- where the wheels are
        int on = 0;
        V r0[4];
        for (int i = 0; i < 4; ++i) {
            if (!t[i].on) continue;
            ++on;
            r0[i] = {dot(t[i].at, b.right), dot(t[i].at, b.fwd), dot(t[i].at, b.up)};
        }
        if (!known) {
            const float x[4] = {-.78f, -.78f, .78f, .78f}, y[4] = {1.4f, -1.4f, 1.4f, -1.4f};
            for (int i = 0; i < 4; ++i) { px[i] = x[i]; py[i] = y[i]; }
            pz = b.com.z - .55f;
        }
        for (int i = 0; i < 4; ++i) if (t[i].on) {
            const bool fits = std::fabs(r0[i].x) > .2f && std::fabs(r0[i].x) < 3 && std::fabs(r0[i].y) < 9 && (r0[i].x > 0) == right(i);
            if (fits) { const float k = known ? .1f : 1; px[i] += (r0[i].x - px[i]) * k; py[i] += (r0[i].y - py[i]) * k; }
        }
        if (on == 4) { const float z = (r0[0].z + r0[1].z + r0[2].z + r0[3].z) / 4; pz = known ? pz + (z - pz) * .1f : z; known = true; }
        const float front = (py[FL] + py[FR]) / 2, back = (py[RL] + py[RR]) / 2, base = clamp(front - back, 1.2f, 9);
        const float track = clamp((px[FR] + px[RR] - px[FL] - px[RL]) / 2, .8f, 4);
        const float wf = clamp((b.com.y - back) / base, .3f, .7f), a = (1 - wf) * base, c = wf * base;
        const float height = clamp(b.com.z - pz, .25f, 2.2f);
        // the side forces grab a bit above the ground (as a real suspension does), and never so high that grip alone tips the car
        const float arm = std::min(height * (.92f - LOW * fast(std::fabs(dot(b.vel, b.fwd)))), (.43f - LOW * fast(std::fabs(dot(b.vel, b.fwd)))) * track / std::max(.5f, car.mu_y * (1 + .2f) * (1 + AIR * fast(std::fabs(dot(b.vel, b.fwd))))));
        const float lift_by = height - arm;
        const float iz = m * std::max(.8f, a * c) * 1.2f, ix = m * std::max(.35f, a * c) * .95f, iy = m * (.12f * track * track + .08f);

        // ---- springs
        const float q = (2 * PI * car.hz) * (2 * PI * car.hz) / G;      // per metre
        float x[4], rest[4], w0[4], stop[4];
        for (int i = 0; i < 4; ++i) {
            const float share = rear(i) ? 1 - wf : wf, part = clamp(rear(i) ? 1 - b.bias : b.bias, .2f, .8f);
            stop[i] = clamp(b.spring[i], .08f, 1.2f);
            w0[i] = m * G * share / 2;
            rest[i] = clamp(share * .25f / (std::max(.2f, b.level) * part), .12f, .7f) * stop[i];
            x[i] = t[i].on ? clamp(1 - t[i].ratio, 0, 1.1f) * stop[i] : 0;
        }

        if (on) { float sum = 0; for (int i = 0; i < 4; ++i) if (t[i].on) sum += t[i].grip; ground_grip = sum / on; }
        // ---- steps
        const int n = std::max(4, (int)std::ceil(dt / .002f));
        const float h = dt / n;
        V R = b.right, F = b.fwd, U = b.up, vel = b.vel, spin = b.spin;
        const V gravity{0, 0, -b.gravity * (on ? 1.f : 1.25f)};         // a jump that hangs in the air looks like a toy
        float gas = clamp(in.gas, -1, 1), brake = clamp(in.brake, 0, 1);
        if (!in.engine) gas = 0;
        const float along0 = dot(vel, F);
        const bool hold = std::fabs(along0) < .7f && std::fabs(gas) < .05f;     // stands still: keep it there
        float sum_state[4][3] = {}, sum_force[4] = {}, sum_used[4] = {}, sum_lat = 0, sum_rim = 0;
        for (int s = 0; s < n; ++s) {
            const float vf = dot(vel, F), vr = dot(vel, R), speed = std::fabs(vf), yaw = -dot(spin, U);     // yaw: right positive
            const float grips = in.hand ? 0 : 1 - smooth(vf > 1 ? std::fabs(std::atan2(vr, std::max(vf, 3.f))) : 0, .10f, .20f);
            keen = grips < keen ? grips : std::min(grips, keen + h * 1.5f);     // goes at once, comes back slowly
            if (in.analog) wheel_steering(in.steer, vf, vr, yaw, a, h); else steering(in.steer, vf, vr, yaw, a, h);
            const float drive = engine(gas, in.boost, vf, m, h, in.burnout);
            const float sd = std::sin(steer), cd = std::cos(steer);

            V force = gravity * m - vel * (m * aero() * len(vel));
            float tx = 0, ty = 0, tz = 0;       // torque around right, forward and up
            float fz[4], rate[4], arb[2];
            V contact[4], point_v[4], nrm[4];
            for (int i = 0; i < 4; ++i) {
                fz[i] = 0; rate[i] = 0;
                if (!t[i].on) continue;
                nrm[i] = t[i].normal;
                contact[i] = R * (r0[i].x - b.com.x) + F * (r0[i].y - b.com.y) + U * (r0[i].z - b.com.z);
                point_v[i] = vel + cross(spin, contact[i]) - t[i].ground;
                rate[i] = -dot(point_v[i], nrm[i]) / std::max(.4f, dot(U, nrm[i]));
                x[i] = clamp(x[i] + rate[i] * h, 0, stop[i] * 1.15f);
            }
            for (int k = 0; k < 2; ++k) arb[k] = car.roll * q * (w0[k] + w0[k + 2]) / 2 * (x[k] - x[k + 2]);
            for (int i = 0; i < 4; ++i) {
                if (!t[i].on || x[i] <= 0) continue;
                const float soft = smooth(x[i], 0, rest[i] * .55f);
                float f = w0[i] * std::max(0.f, 1 + q * (x[i] - rest[i])) * soft;
                const float end = std::max(rest[i] * 1.25f, stop[i] * .72f);
                if (x[i] > end) { const float o = (x[i] - end) / (stop[i] * .3f); f += w0[i] * 9 * o * o; }
                const float crit = 2 * std::sqrt(w0[i] * q * w0[i] / G);
                f += crit * (rate[i] > 0 ? .34f : .52f) * clamp(rate[i], -1.6f, 2.2f) * soft;
                f += right(i) ? -arb[i & 1] * soft : arb[i & 1] * soft;
                fz[i] = clamp(f, 0, w0[i] * (6 - 2 * fast(speed)));
            }
            // ---- tyres
            // a side that comes off the ground at speed: let the tyres slip instead of tipping over
            const float left = fz[FL] + fz[RL], rest_ = fz[FR] + fz[RR], both = left + rest_, light = both > 0 ? std::min(left, rest_) / both : .5f;
            // at any speed: once the body really leans out over the ground on one side (rails, a verge), stop pushing it over
            V flat{}; for (int i = 0; i < 4; ++i) if (fz[i] > 0) flat = flat + nrm[i] * fz[i];
            const float out = both > 0 ? dot(R, unit(flat)) * (left < rest_ ? -1 : 1) : 0;         // leaning towards the side that carries
            const float over = both > 0 ? (1 - smooth(light, .02f, .2f)) * smooth(out, LEAN / car.firm, (LEAN + .08f) / car.firm) : 0;
            const float tip = std::max(over, both > 0 ? (1 - smooth(light, .0f, .11f)) * fast(speed) : 0);
            float pull[4] = {}, stopper[4] = {};
            share_out(drive, in, brake, hold, m, b.radius, fz, pull, stopper, speed);
            for (int i = 0; i < 4; ++i) {
                float along = 0, across = 0;
                if (fz[i] <= 0) { spin_wheel(i, pull[i], stopper[i], 0, b.radius, m, h); slip_x[i] = slip_y[i] = 0; count(i, sum_state, ROLLS); continue; }
                const V head = rear(i) ? F : F * cd + R * sd, nn = nrm[i];
                const V ax = unit(head - nn * dot(head, nn)), ay = cross(ax, nn);        // forward and right on the ground
                const float vx = dot(point_v[i], ax), vy = dot(point_v[i], ay), av = std::fabs(vx);
                // the rubber bends over some distance before it holds: this also keeps a parked car in place
                const float bend = .22f + .10f * b.radius / .35f;
                const float full = av + 1.2f;
                slip_y[i] = (slip_y[i] + h * vy / bend) / (1 + h * av / bend);
                const float wheel_v = w[i] * b.radius;
                const float px_ = car.peak * .85f, py_ = car.peak * (rear(i) ? .94f : 1);
                const float load = clamp(fz[i] / w0[i], 0, 4), grip = t[i].grip * clamp(1.09f - .09f * load, .72f, 1.09f);
                float gx = car.mu_x * grip, gy = car.mu_y * grip * (rear(i) ? 1.05f : 1 + (FRONT + MORE * std::fabs(key) * (1 - smooth(back_slip, .8f, 1.4f))) * keen) * (1 + BOTH * keen) * (1 + (rear(i) ? AIR + REAR : AIR) * fast(speed)) * (1 - LIFT * tip) * (1 - .2f * over);
                if (rear(i)) gy *= 1 - (car.loose > 0 ? .11f : .05f) * car.loose;
                if (in.hand && rear(i)) gy *= .55f - .1f * car.loose;
                if (stopper[i] > 0 && brake > 0 && pull[i] <= 0) gx *= std::max(1.f, car.brakes);
                if (pull[i] > 0 && vx >= -1) gx *= 1.14f;            // tyres under power bite a little better than under the brakes
                slip_x[i] = (slip_x[i] + h * (wheel_v - vx) / bend) / (1 + h * std::max(av, std::fabs(wheel_v)) / bend);
                float sx = slip_x[i] / px_, sy = -slip_y[i] / py_, l = std::sqrt(sx * sx + sy * sy);
                const float most = 4;
                if (l > most) { slip_x[i] *= most / l; slip_y[i] *= most / l; sx *= most / l; sy *= most / l; l = most; }
                const float shape = l < 1 ? 1.5f - .5f * l * l : (car.slide + (1 - car.slide) * 1 / (1 + .8f * (l - 1) * (l - 1))) / l;
                along = gx * fz[i] * shape * sx;
                across = gy * fz[i] * shape * sy;
                // a little damping so a car that stands still does not tremble on its tyres
                const float calm = 1 - ramp(full, 1.2f, 5);
                if (calm > 0) {
                    const float dv = m * .25f * 14 * calm, lim = .5f * fz[i] * t[i].grip;
                    across -= clamp(vy * dv, -lim, lim);
                    if (hold || brake > .3f) along -= clamp(vx * dv, -lim, lim);
                }
                spin_wheel(i, pull[i], stopper[i], along, b.radius, m, h);
                const V push = ax * along + ay * across;
                force = force + push + nn * fz[i];
                const V low = contact[i], high = contact[i] + U * (lift_by + arm * .8f * over);
                const V tq = cross(low, nn * fz[i]) + cross(high, ay * across) + cross(low + U * (lift_by * .45f), ax * along);
                tx += dot(tq, R); ty += dot(tq, F); tz += dot(tq, U);
                if (rear(i)) back_slip += (l - back_slip) * std::min(1.f, h / .03f);
                sum_force[i] += fz[i]; sum_used[i] += l; sum_lat += across;
                // the tyre pulls the wheel straight with a lever that shrinks as it slides: the rim goes light before the front lets go
                if (!rear(i)) sum_rim -= shape * sy * (.35f + .65f * clamp(1.15f - .75f * std::fabs(sy), 0, 1)) * t[i].grip * fz[i] / (w0[FL] + w0[FR]);
                const bool stands = av < 1.5f && std::fabs(wheel_v) < 1.5f;
                count(i, sum_state, stands ? ROLLS : std::fabs(wheel_v) < .25f * av && av > 2 ? LOCKED : l > 2.2f && sx > .7f * l ? SPINS : l > 1.7f ? SLIDES : ROLLS);
            }
            // ---- the body
            const float grounded = on ? 1.f : 0.f;
            vel = vel + force * (h / m);
            const float held = keen * key * key * (1 - smooth(bend_in, .4f, .85f));     // a key that stays down, not a tap, until the car hangs in the bend
            float wx = dot(spin, R), wy = dot(spin, F), wz = dot(spin, U);
            wx += h * tx / ix; wy += h * ty / iy; wz += h * (tz / (iz * (1 - TURN * held)) - grounded * (in.hand ? .2f : .7f - CALM * held) * wz);
            // turning faster than the road under it bends: that is the jerk, so only that part is held
            const float bends = -dot(force, R) / m / std::max(speed, 5.f), extra = wz * bends > 0 ? std::max(0.f, std::fabs(wz) - std::fabs(bends)) : std::fabs(wz);
            wz -= std::copysign(std::min(1.f, CATCH * fast(speed) * grounded * smooth(bend_in, .8f, 1.1f) * h) * extra, wz);
            wy -= wy * std::min(1.f, (UP * tip + (wy * (left < rest_ ? 1 : -1) > 0 ? BACK * car.firm * over : 0)) * h);
            wz += h * hold_slide(dot(vel, F), dot(vel, R), wz, in, on);
            if (!on) { wx *= 1 - h * .5f; wy *= 1 - h * .9f; }
            spin = R * wx + F * wy + U * wz;
            R = unit(R + cross(spin, R) * h); F = F + cross(spin, F) * h; F = unit(F - R * dot(F, R)); U = cross(R, F);
        }
        const float v2 = dot(vel, vel), w2 = dot(spin, spin);
        if (!(v2 < 300.f * 300) || !(w2 < 60.f * 60)) return false;     // also when not a number
        b.vel = vel; b.spin = spin;
        for (int i = 0; i < 4; ++i) {
            force[i] = sum_force[i] / n; used[i] = sum_used[i] / n;
            state[i] = ROLLS;
            for (int k = 0; k < 3; ++k) if (sum_state[i][k] * 2 > n) state[i] = k + 1;
        }
        lateral = sum_lat / n / m;
        rim = sum_rim / n;
        const float vf = dot(vel, F), vr = dot(vel, R);
        drift = std::fabs(vf) + std::fabs(vr) > 1 ? std::atan2(vr, std::fabs(vf)) : 0;
        return true;
    }

    float road() const { return ground_grip; }      // grip of the ground under the wheels, 1 = dry asphalt
private:
    float aero() const                          // drag per kilo: just what the engine can do at the top speed
    {
        const float pull = car.power / (redline(car.gears) * .86f) * torque(car.top / redline(car.gears));
        return std::max(.0001f, (pull - .012f * G) / (car.top * car.top));
    }
    static void count(int i, float (*sum)[3], int s) { if (s) sum[i][s - 1] += 1; }

    // The key becomes an angle in two steps. First it builds up and dies away smoothly. Then a full key asks for the slip
    // angle with the most grip, measured from where the front of the car really goes: the front never ploughs on with
    // its wheels turned too far, and in a slide the wheels turn into it by themselves.
    void steering(float want, float vf, float vr, float yaw, float a, float h)
    {
        want = clamp(want, -1, 1);
        const float speed = std::max(0.f, vf);
        const bool back = want * key < 0, off = std::fabs(want) < std::fabs(key);
        float per = mix(5.2f, 3.0f, ramp(speed, 6, 45)) * car.key * (1 + KEY * keen * ramp(std::fabs(key), .2f, .6f));                      // full in about 0.2 to 0.35 s
        if (back) per *= 2.0f; else if (off) per *= 1.5f;
        key += clamp(want - key, -per * h, per * h);
        const float shaped = key * (.72f - SHAPE * keen + (.28f + SHAPE * keen) * std::fabs(key));                      // a short tap is a small correction
        const float grown = ramp(speed, 3, 9);
        const float path = vf > 1 ? clamp(std::atan2(vr + yaw * a, std::max(vf, 3.f)), -.75f, .75f) : 0;      // where the front goes
        const float side = vf > 1 ? std::atan2(vr, std::max(vf, 3.f)) : 0;
        const float follow = std::max(std::fabs(shaped), mix(car.help * .5f, car.help + .3f, ramp(std::fabs(side), .06f, .25f)));
        float ask = car.ask * car.peak * mix(1.12f, .92f, ramp(speed, 20, 55));
        // the car turns in before the back has taken its share of the force; ease off so that it does not dart
        const float turns = yaw * (want > 0 ? 1 : -1) * speed / (G * car.mu_y * (1 + AIR * fast(speed)) * std::max(.3f, ground_grip));
        bend_in = turns;
        ask *= 1 - mix(.95f, HOLD, fast(speed)) * smooth(turns, mix(.85f, FROM, fast(speed)), mix(1.3f, FROM + .45f, fast(speed))) * ramp(speed, 14, 28);
        const float fast = clamp(path * follow + shaped * ask, -car.lock - .12f, car.lock + .12f);
        const float to = mix(shaped * car.lock, fast, grown);
        const float turn = mix(5.f, 3.2f, ramp(speed, 10, 50));                         // rad/s, what arms and rack can do
        steer += clamp(to - steer, -turn * h, turn * h);
    }

    // A real steering wheel: the front wheels stand where the driver puts them. In a real slide they still look a little for the
    // direction of travel. `key` becomes how much of what the tyres can do is asked for, as a held key means everywhere else.
    static constexpr float WHEEL_HELP = .5f, WHEEL_TURN = 5;       // rad/s: quicker than hands; more only tips cars over in a verge
    void wheel_steering(float want, float vf, float vr, float yaw, float a, float h)
    {
        want = clamp(want, -1, 1);
        const float speed = std::max(0.f, vf), grown = ramp(speed, 3, 9);
        const float path = vf > 1 ? clamp(std::atan2(vr + yaw * a, std::max(vf, 3.f)), -.75f, .75f) : 0;
        const float side = vf > 1 ? std::fabs(std::atan2(vr, std::max(vf, 3.f))) : 0;
        const float most = G * car.mu_y * (1 + AIR * fast(speed)) * std::max(.3f, ground_grip);         // m/s2 across
        bend_in = yaw * (want > 0 ? 1 : -1) * speed / most;
        const float useful = mix(car.lock, std::min(car.lock, car.ask * car.peak * 1.12f + 2 * a * most / std::max(speed * speed, 9.f)), grown);
        key = clamp(want * car.lock / useful, -1, 1);
        const float to = clamp(want * car.lock + path * car.help * WHEEL_HELP * ramp(side, .08f, .25f) * grown, -car.lock - .12f, car.lock + .12f);
        steer += clamp(to - steer, -WHEEL_TURN * h, WHEEL_TURN * h);
    }

    // A slide on a keyboard: past some 30 degrees the car resists turning further, so key and throttle hold a drift instead of
    // ending in a spin. With the handbrake it lets go later, for a turn on the spot.
    float hold_slide(float vf, float vr, float wz, const Input &in, int on) const
    {
        const float v = std::sqrt(vf * vf + vr * vr);
        if (on < 3 || v < 4 || vf < 0) return 0;
        const float side = std::atan2(vr, vf), from = (in.hand ? 1.0f : .42f) + .12f * car.loose;       // turning right slides to the left: side < 0, wz < 0
        const float over = clamp(std::fabs(side) - from, 0, .5f);
        if (over <= 0) return 0;
        const float s = side > 0 ? 1.f : -1.f;
        const float out = std::max(0.f, wz * s + .12f);                             // still turning further out of line
        return -s * (over * 9 * ramp(v, 4, 9) + out * 5.5f * ramp(over, 0, .25f));
    }

    // Engine and gearbox: force at the wheels in N, negative when it slows the car.
    float engine(float gas, float boost, float vf, float m, float h, bool burnout)
    {
        const bool reverse = gas < -.02f || (gear < 0 && gas < .02f && vf < .5f);
        const float want = std::fabs(gas);
        since += h;
        lift = want > .3f ? 0 : lift + h;
        pedal = want > pedal ? want : std::max(want, pedal - h * (lift > 1.2f ? .5f : .05f));     // the box remembers the foot
        const float dw = driven();
        if (reverse) { gear = -1; shifting = 0; }
        else if (gear < 0) { gear = 1; since = 0; }
        else if (shifting > 0) shifting -= h;
        else if (since > .35f) {
            const float v = std::max(vf, 0.f), r = v / redline(gear);
            const float up = mix(.42f, .965f, pedal * pedal);
            const float down = mix(.36f, .74f, pedal * pedal);
            const bool bend = std::fabs(lateral) > .35f * G;         // no change of gear by itself half way a bend
            if (gear < car.gears && (r > up || (dw / redline(gear) > 1.0f && r > down + .04f)) && (((lift < .05f || lift > 1.2f) && (!bend || want > .3f)) || r > .97f)) change(gear + 1);
            else if (gear > 1) {
                const float lower = v / redline(gear - 1);
                if (lower < down || r < .24f) change(gear - 1);
            }
        }
        const float wheel = std::fabs(dw) / redline(gear);
        const float stall = mix(IDLE, car.stall, want);
        float aim = std::max(stall, wheel);
        if (burnout) aim = std::max(aim, .8f * want);
        rev += (clamp(aim, IDLE * .9f, 1.04f) - rev) * (1 - std::exp(-h / (shifting > 0 ? .07f : .035f)));
        load += ((shifting > 0 ? 0 : want) - load) * (1 - std::exp(-h / .04f));
        if (shifting > 0) return 0;
        const float most = m * car.power / (redline(gear) * .86f) * boost;       // torque x gear
        if (want > .02f) {
            float f = most * torque(std::max(stall, wheel)) * want * (1 + .7f * (1 - ramp(wheel, 0, stall)));     // a torque converter pulls harder from a standstill
            if (reverse) f = -std::min(f, m * 3.6f) * (1 - ramp(-vf, 9, 13));
            return f;
        }
        const float slow = m * (.25f + .55f * wheel / std::sqrt(ratio(car.gears, std::max(1, gear)) * 4));       // engine braking
        return -std::copysign(std::min(slow, m * std::fabs(dw) * 2), dw);
    }
    void change(int g) { if (g != gear) { shifting = car.shift; since = 0; gear = g; } }
    float driven() const
    {
        const float f = (w[FL] + w[FR]) / 2, r = (w[RL] + w[RR]) / 2;
        return (car.drive == 'F' ? f : car.drive == '4' ? (f + r) / 2 : r) * wheel_radius;
    }

    // Splits pull and brakes over the wheels, with the helps that a keyboard needs: a wheel that spins or locks gets less.
    void share_out(float drive, const Input &in, float brake, bool hold, float m, float radius, const float *fz, float *pull, float *stopper, float speed)
    {
        wheel_radius = radius;
        const float front = car.drive == 'F' ? 1.f : car.drive == '4' ? .42f : 0.f;
        for (int i = 0; i < 4; ++i) {
            const float part = rear(i) ? 1 - front : front;
            float p = drive * part / 2;
            if (part > 0 && drive != 0) {
                // the wheel with the most grip gets more (a limited-slip differential)
                const int other = i ^ 2;
                const float d = (w[other] - w[i]) * radius;
                p += clamp(d * m * .6f, -std::fabs(p) * .45f - m * .25f, std::fabs(p) * .45f + m * .25f) * (speed > 1 ? 1 : .3f);
                if (!in.burnout) {
                    const float over = std::fabs(slip_x[i]) / (car.peak * .85f);
                    const float loose = rear(i) ? 1.5f * std::fabs(key) : 0;      // with the wheel turned, the back may step out
                    if (!rear(i)) p *= 1 - PULL * keen * std::fabs(key) * smooth(over, .5f, 1.5f);      // front wheels that pull and steer: steering goes first
                    p *= 1 - .8f * smooth(over, 1.0f + loose, (rear(i) ? 2.8f : 2.0f) + loose);
                }
            }
            pull[i] = p;
            float s = 0;
            if (brake > 0 && !(in.burnout && rear(i))) {
                const float bf = car.brake_front;
                s = m * G * car.mu_x * 1.25f * car.brakes * brake * (rear(i) ? 1 - bf : bf) / 2;
                const float over = -slip_x[i] * (w[i] >= 0 ? 1 : -1) / (car.peak * .85f);
                if (speed > 3) {
                    const float room = (rear(i) ? ABS_REAR : ABS) * std::fabs(key) * keen * smooth(speed, 5, 12);
                    s *= 1 - .92f * smooth(over, .85f - .6f * room, 1.5f - .8f * room);
                }         // anti-lock
            }
            if (in.hand && rear(i)) s = std::max(s, m * G * .9f);
            if (hold) s = std::max(s, m * G * .35f);
            s += fz[i] * .012f;         // rolling
            stopper[i] = s;
        }
    }
    void spin_wheel(int i, float pull, float stopper, float along, float radius, float m, float h)
    {
        const float im = m * .012f;     // a wheel weighs about 1% of the car, seen at its edge
        float v = w[i] * radius + h * (pull - along) / im;
        const float d = h * stopper / im;
        v = std::fabs(v) <= d ? 0 : v - std::copysign(d, v);
        w[i] = clamp(v, -120, 160) / radius;
    }
    float wheel_radius = .35f, ground_grip = 1, bend_in = 0, back_slip = 0;      // bend_in: part of the grip across that is in use
};
}  // namespace physics
