// Wheels and pedals through DirectInput 8. Without force they are opened shared and only read: nothing is ever sent to them.
#pragma once
#define DIRECTINPUT_VERSION 0x0800
#include <windows.h>
#include <dinput.h>
#include <algorithm>
#include <memory>
#include "setup.h"

inline std::string utf8(const wchar_t *w)
{
    char out[1024] = "";
    WideCharToMultiByte(CP_UTF8, 0, w, -1, out, sizeof out, nullptr, nullptr);
    return out;
}
inline std::string text_of(const GUID &g)
{
    char b[40];
    snprintf(b, sizeof b, "%08lx-%04x-%04x-%02x%02x%02x%02x%02x%02x%02x%02x", (unsigned long)g.Data1, g.Data2, g.Data3, g.Data4[0], g.Data4[1], g.Data4[2], g.Data4[3], g.Data4[4], g.Data4[5], g.Data4[6], g.Data4[7]);
    return b;
}

class Device {
    static constexpr LONG FULL = 65535;
    IDirectInputDevice8W *d_ = nullptr;
    IDirectInputEffect *e_ = nullptr;
    HWND window_;
    bool exclusive_ = false;
    float level_ = 0; double written_ = 0, played_ = 0; int zeros_ = 0;
    static constexpr int COUNT = 8;
    static constexpr DWORD OFFSET[COUNT] = {DIJOFS_X, DIJOFS_Y, DIJOFS_Z, DIJOFS_RX, DIJOFS_RY, DIJOFS_RZ, DIJOFS_SLIDER(0), DIJOFS_SLIDER(1)};
    static constexpr DWORD LASTS = DI_SECONDS / 10;
    template <class P> HRESULT set(const GUID &what, P &p, DWORD obj, DWORD how)
    {
        p.diph.dwSize = sizeof p; p.diph.dwHeaderSize = sizeof p.diph; p.diph.dwObj = obj; p.diph.dwHow = how;
        return d_->SetProperty(what, &p.diph);
    }
    bool share(bool exclusive)
    {
        d_->Unacquire();
        exclusive_ = exclusive;
        return SUCCEEDED(d_->SetCooperativeLevel(window_, DISCL_BACKGROUND | (exclusive ? DISCL_EXCLUSIVE : DISCL_NONEXCLUSIVE)));
    }
    bool write(float v)
    {
        DICONSTANTFORCE c{(LONG)std::lround(v * DI_FFNOMINALMAX)};
        DIEFFECT f{}; f.dwSize = sizeof f; f.cbTypeSpecificParams = sizeof c; f.lpvTypeSpecificParams = &c;
        const HRESULT r = e_->SetParameters(&f, DIEP_TYPESPECIFICPARAMS);
        if (SUCCEEDED(r)) { level_ = v; return true; }
        return false;
    }
    bool nothing() { const bool a = write(0), b = SUCCEEDED(e_->Stop()); return a && b; }
public:
    setup::State state;
    std::string name;
    bool can_push = false, moza = false;

    Device(IDirectInput8W *di, HWND window, const DIDEVICEINSTANCEW &i) : window_(window)
    {
        state.id = text_of(i.guidInstance); name = utf8(i.tszProductName); moza = LOWORD(i.guidProduct.Data1) == 0x346e;
        if (FAILED(di->CreateDevice(i.guidInstance, &d_, nullptr))) { d_ = nullptr; return; }
        DIDEVCAPS caps{}; caps.dwSize = sizeof caps;
        bool ok = SUCCEEDED(d_->SetDataFormat(&c_dfDIJoystick2)) && share(false) && SUCCEEDED(d_->GetCapabilities(&caps));
        can_push = caps.dwFlags & DIDC_FORCEFEEDBACK;
        for (int k = 0; ok && k < COUNT; ++k) {
            DIPROPRANGE r{}; r.lMin = 0; r.lMax = FULL;
            state.has[k] = SUCCEEDED(set(DIPROP_RANGE, r, OFFSET[k], DIPH_BYOFFSET));
            DIPROPDWORD z{}; if (state.has[k]) set(DIPROP_DEADZONE, z, OFFSET[k], DIPH_BYOFFSET);
        }
        if (!ok) { d_->Release(); d_ = nullptr; }
    }
    ~Device() { if (d_) { force_off(); d_->Unacquire(); d_->Release(); } }
    Device(const Device &) = delete;
    bool good() const { return d_; }
    bool pushing() const { return e_; }
    float level() const { return level_; }
    // False: it was pulled out.
    bool read()
    {
        DIJOYSTATE2 j;
        for (int attempt = 0; attempt < 2; ++attempt) {
            d_->Poll();
            const HRESULT r = d_->GetDeviceState(sizeof j, &j);
            if (SUCCEEDED(r)) {
                const LONG v[COUNT] = {j.lX, j.lY, j.lZ, j.lRx, j.lRy, j.lRz, j.rglSlider[0], j.rglSlider[1]};
                for (int k = 0; k < COUNT; ++k) state.axis[k] = (float)v[k] / FULL;
                for (int k = 0; k < setup::BUTTONS; ++k) state.down[k] = j.rgbButtons[k] & 0x80;
                return true;
            }
            if (r != DIERR_INPUTLOST && r != DIERR_NOTACQUIRED) return false;
            if (FAILED(d_->Acquire())) return false;
        }
        return false;
    }
    bool force_on(int axis)
    {
        force_off();
        if (!can_push || axis < 0 || axis >= COUNT || !share(true)) return false;
        DIPROPDWORD p{};
        set(DIPROP_AUTOCENTER, p, 0, DIPH_DEVICE);                  // the spring of the wheel itself; not every driver knows it
        if (FAILED(d_->Acquire())) { share(false); return false; }
        d_->SendForceFeedbackCommand(DISFFC_RESET); d_->SendForceFeedbackCommand(DISFFC_SETACTUATORSON);
        DWORD axes[1] = {OFFSET[axis]}; LONG way[1] = {0}; DICONSTANTFORCE c{0};
        DIEFFECT f{}; f.dwSize = sizeof f; f.dwFlags = DIEFF_CARTESIAN | DIEFF_OBJECTOFFSETS; f.dwDuration = LASTS; f.dwGain = DI_FFNOMINALMAX;
        f.dwTriggerButton = DIEB_NOTRIGGER; f.cAxes = 1; f.rgdwAxes = axes; f.rglDirection = way; f.cbTypeSpecificParams = sizeof c; f.lpvTypeSpecificParams = &c;
        if (FAILED(d_->CreateEffect(GUID_ConstantForce, &f, &e_, nullptr))) { force_off(); return false; }
        level_ = 0; played_ = 0; zeros_ = 0;
        return true;
    }
    // Every push lasts a tenth of a second and has to be renewed, so that the motor lets go by itself when this program, the cable
    // or the driver fails. No force is not a weak push but a stop, said a few times in case one gets lost.
    // A changed force goes out 125 times a second at most: every update goes over USB.
    bool push(float v, double t)
    {
        if (!e_) return true;
        bool ok = true;
        if (std::fabs(v) < .001f) {
            if (played_ > 0) { played_ = 0; zeros_ = 4; written_ = 0; }
            if (zeros_ > 0 && t - written_ >= .02) { --zeros_; written_ = t; ok = nothing(); }
        } else {
            zeros_ = 0;
            if (std::fabs(v - level_) >= .002f && t - written_ >= .0075) { written_ = t; ok = write(v); }
            if (ok && t - played_ >= .04) { played_ = t; ok = SUCCEEDED(e_->Start(1, 0)); }
        }
        if (!ok) force_off();
        return ok;
    }
    void force_off()
    {
        // Stop, give the motor time to do it, and only then take the effect away.
        if (e_) { for (int i = 0; i < 2; ++i) { nothing(); Sleep(100); } e_->Unload(); e_->Release(); e_ = nullptr; }
        level_ = 0; played_ = 0; zeros_ = 0;
        if (exclusive_) share(false);
    }
};

class Devices {
    IDirectInput8W *di_ = nullptr;
    HWND window_;
public:
    std::vector<std::unique_ptr<Device>> all;
    explicit Devices(HWND w) : window_(w) { if (FAILED(DirectInput8Create(GetModuleHandleW(nullptr), DIRECTINPUT_VERSION, IID_IDirectInput8W, (void **)&di_, nullptr))) di_ = nullptr; }
    ~Devices() { all.clear(); if (di_) di_->Release(); }
    // Opens what is new. Slow (tens of milliseconds), so only when something is missing.
    void look()
    {
        if (!di_) return;
        std::vector<DIDEVICEINSTANCEW> found;
        di_->EnumDevices(DI8DEVCLASS_GAMECTRL, [](const DIDEVICEINSTANCEW *i, void *to) -> BOOL { ((std::vector<DIDEVICEINSTANCEW> *)to)->push_back(*i); return DIENUM_CONTINUE; }, &found, DIEDFL_ATTACHEDONLY);
        for (const auto &i : found) {
            if (i.guidProduct.Data1 == MAKELONG(0x045e, 0x028e)) continue;      // an Xbox 360 controller: most likely our own, see pad.h
            const std::string id = text_of(i.guidInstance);
            if (std::any_of(all.begin(), all.end(), [&](auto &d) { return d->state.id == id; }) || all.size() >= 16) continue;
            auto d = std::make_unique<Device>(di_, window_, i);
            if (d->good() && d->read()) all.push_back(std::move(d));
        }
    }
    Device *find(const std::string &id) { for (auto &d : all) if (d->state.id == id) return d.get(); return nullptr; }
};
