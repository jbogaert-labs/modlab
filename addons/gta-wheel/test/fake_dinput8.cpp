// dinput8.dll for the test: one wheel with four axes (X, Z, Rz, Y), eight buttons and a motor. See fake.h.
#define DIRECTINPUT_VERSION 0x0800
#include "fake.h"
#include <dinput.h>
#include <cstring>
#define M(name, ...) HRESULT STDMETHODCALLTYPE name(__VA_ARGS__) override
#define NO { return E_NOTIMPL; }
#define COUNTED LONG n_ = 1; ULONG STDMETHODCALLTYPE AddRef() override { return ++n_; } ULONG STDMETHODCALLTYPE Release() override { const LONG n = --n_; if (!n) delete this; return n; } M(QueryInterface, REFIID, void **) NO
static const GUID WHEEL = {0x11112222, 1, 2, {1, 2, 3, 4, 5, 6, 7, 8}};
struct Effect : IDirectInputEffect {
    COUNTED
    virtual ~Effect() { if (fake()->playing) ++fake()->rude; --fake()->effects; fake()->level = 0; }
    M(Initialize, HINSTANCE, DWORD, REFGUID) NO
    M(GetEffectGuid, LPGUID) NO
    M(GetParameters, LPDIEFFECT, DWORD) NO
    M(SetParameters, LPCDIEFFECT e, DWORD what)
    {
        if (!fake()->here || fake()->refuse) return DIERR_NOTEXCLUSIVEACQUIRED;
        if (what != DIEP_TYPESPECIFICPARAMS || e->dwSize != sizeof *e || e->cbTypeSpecificParams != sizeof(DICONSTANTFORCE)) return DIERR_INVALIDPARAM;
        fake()->level = ((const DICONSTANTFORCE *)e->lpvTypeSpecificParams)->lMagnitude; ++fake()->updates; return DI_OK;
    }
    M(Start, DWORD, DWORD) { fake()->started = (LONG)GetTickCount(); fake()->playing = 1; return DI_OK; }
    M(Stop) { fake()->playing = 0; return DI_OK; }
    M(GetEffectStatus, LPDWORD) NO
    M(Download) NO
    M(Unload) { return DI_OK; }
    M(Escape, LPDIEFFESCAPE) NO
};
struct Joystick : IDirectInputDevice8W {
    COUNTED
    bool on = false, shared = true;
    virtual ~Joystick() {}
    M(GetCapabilities, LPDIDEVCAPS c) { c->dwFlags = DIDC_ATTACHED | DIDC_FORCEFEEDBACK; c->dwAxes = 4; c->dwButtons = 8; return DI_OK; }
    M(EnumObjects, LPDIENUMDEVICEOBJECTSCALLBACKW, LPVOID, DWORD) NO
    M(GetProperty, REFGUID, LPDIPROPHEADER) NO
    M(SetProperty, REFGUID what, LPCDIPROPHEADER h)
    {
        if (on && &what == &DIPROP_RANGE) return DIERR_ACQUIRED;
        if (h->dwHow == DIPH_BYOFFSET) return h->dwObj == DIJOFS_X || h->dwObj == DIJOFS_Y || h->dwObj == DIJOFS_Z || h->dwObj == DIJOFS_RZ ? DI_OK : DIERR_OBJECTNOTFOUND;
        if (&what == &DIPROP_AUTOCENTER) ++fake()->sent;
        return DI_OK;
    }
    M(Acquire) { if (!fake()->here) return DIERR_UNPLUGGED; on = true; return DI_OK; }
    M(Unacquire) { on = false; return DI_OK; }
    M(GetDeviceState, DWORD n, LPVOID to)
    {
        if (!fake()->here) return DIERR_INPUTLOST;
        if (!on) return DIERR_NOTACQUIRED;
        if (n != sizeof(DIJOYSTATE2)) return DIERR_INVALIDPARAM;
        DIJOYSTATE2 &j = *(DIJOYSTATE2 *)to; memset(&j, 0, sizeof j);
        j.lX = fake()->axis[0]; j.lY = fake()->axis[1]; j.lZ = fake()->axis[2]; j.lRz = fake()->axis[5];
        for (int i = 0; i < 8; ++i) j.rgbButtons[i] = fake()->button[i] ? 0x80 : 0;
        return DI_OK;
    }
    M(GetDeviceData, DWORD, LPDIDEVICEOBJECTDATA, LPDWORD, DWORD) NO
    M(SetDataFormat, LPCDIDATAFORMAT f) { return f->dwDataSize == sizeof(DIJOYSTATE2) ? DI_OK : DIERR_INVALIDPARAM; }
    M(SetEventNotification, HANDLE) NO
    M(SetCooperativeLevel, HWND w, DWORD how) { if (!IsWindow(w) || !(how & DISCL_BACKGROUND)) return E_HANDLE; shared = how & DISCL_NONEXCLUSIVE; fake()->exclusive = !shared; return DI_OK; }
    M(GetObjectInfo, LPDIDEVICEOBJECTINSTANCEW, DWORD, DWORD) NO
    M(GetDeviceInfo, LPDIDEVICEINSTANCEW) NO
    M(RunControlPanel, HWND, DWORD) NO
    M(Initialize, HINSTANCE, DWORD, REFGUID) NO
    M(CreateEffect, REFGUID g, LPCDIEFFECT e, LPDIRECTINPUTEFFECT *to, LPUNKNOWN)
    {
        if (!on || shared || fake()->refuse) return DIERR_NOTEXCLUSIVEACQUIRED;
        if (memcmp(&g, &GUID_ConstantForce, sizeof g) || e->cAxes != 1 || e->rgdwAxes[0] != DIJOFS_X || e->dwDuration != DI_SECONDS / 10) return DIERR_INVALIDPARAM;
        ++fake()->effects; *to = new Effect; return DI_OK;
    }
    M(EnumEffects, LPDIENUMEFFECTSCALLBACKW, LPVOID, DWORD) NO
    M(GetEffectInfo, LPDIEFFECTINFOW, REFGUID) NO
    M(GetForceFeedbackState, LPDWORD) NO
    M(SendForceFeedbackCommand, DWORD) { ++fake()->sent; return DI_OK; }
    M(EnumCreatedEffectObjects, LPDIENUMCREATEDEFFECTOBJECTSCALLBACK, LPVOID, DWORD) NO
    M(Escape, LPDIEFFESCAPE) NO
    M(Poll) { return DI_NOEFFECT; }
    M(SendDeviceData, DWORD, LPCDIDEVICEOBJECTDATA, LPDWORD, DWORD) NO
    M(EnumEffectsInFile, LPCWSTR, LPDIENUMEFFECTSINFILECALLBACK, LPVOID, DWORD) NO
    M(WriteEffectToFile, LPCWSTR, DWORD, LPDIFILEEFFECT, DWORD) NO
    M(BuildActionMap, LPDIACTIONFORMATW, LPCWSTR, DWORD) NO
    M(SetActionMap, LPDIACTIONFORMATW, LPCWSTR, DWORD) NO
    M(GetImageInfo, LPDIDEVICEIMAGEINFOHEADERW) NO
};
struct Input : IDirectInput8W {
    COUNTED
    virtual ~Input() {}
    M(CreateDevice, REFGUID, LPDIRECTINPUTDEVICE8W *to, LPUNKNOWN) { ++fake()->opened; *to = new Joystick; return DI_OK; }
    M(EnumDevices, DWORD, LPDIENUMDEVICESCALLBACKW f, LPVOID p, DWORD)
    {
        if (!fake()->here) return DI_OK;
        DIDEVICEINSTANCEW i{}; i.dwSize = sizeof i; i.guidInstance = WHEEL; i.guidProduct.Data1 = MAKELONG(fake()->vendor, 5); lstrcpyW(i.tszProductName, L"Test wheel");
        f(&i, p); return DI_OK;
    }
    M(GetDeviceStatus, REFGUID) NO
    M(RunControlPanel, HWND, DWORD) NO
    M(Initialize, HINSTANCE, DWORD) NO
    M(FindDevice, REFGUID, LPCWSTR, LPGUID) NO
    M(EnumDevicesBySemantics, LPCWSTR, LPDIACTIONFORMATW, LPDIENUMDEVICESBYSEMANTICSCBW, LPVOID, DWORD) NO
    M(ConfigureDevices, LPDICONFIGUREDEVICESCALLBACK, LPDICONFIGUREDEVICESPARAMSW, DWORD, LPVOID) NO
};
extern "C" __declspec(dllexport) HRESULT WINAPI DirectInput8Create(HINSTANCE, DWORD, REFIID, LPVOID *to, LPUNKNOWN) { *to = new Input; return DI_OK; }
