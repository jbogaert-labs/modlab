// What goes over the network between the PC with the wheel and the game. UDP, both little-endian x86.
#pragma once
#include <cstdint>
namespace wheel {
constexpr uint32_t TO_GAME = 0x31575a4d, TO_WHEEL = 0x31465a4d;     // "MZW1", "MZF1"
constexpr uint16_t PORT = 47790;
enum : uint32_t { HANDBRAKE = 1, GEAR_UP = 2, GEAR_DOWN = 4 };   // buttons; San Andreas only gets the first
enum : uint32_t { DRIVING = 1, AIRBORNE = 2, KEYBOARD = 4 };  // flags
struct Controls { uint32_t magic, seq, sent_us; float steer, gas, brake; uint32_t buttons; };   // steer -1..1, right is +
struct Feel {
    uint32_t magic, seq, echo_us, flags;
    float torque;                                           // of the front tyres on the rim, about -1..1, right is +
    float speed, front_slip, rear_slip;                     // m/s; slip: 1 = most grip
    float rough, hit, kick, rpm;                            // road 0..1, crash 0..1, one-sided bump -1..1, engine 0..1
};
static_assert(sizeof(Controls) == 28 && sizeof(Feel) == 48, "both sides must agree");
}
