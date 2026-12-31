// ViGEmBus in shared memory: what the driver would answer. Included by pad.h, inside its namespace. No real driver is touched.
#pragma once
inline HANDLE open(DWORD &error) { error = ERROR_FILE_NOT_FOUND; return fake()->driver ? (HANDLE)77 : INVALID_HANDLE_VALUE; }
inline void close(HANDLE) { fake()->pads = 0; }                 // the real one also takes away what a closed program left
inline DWORD ask(HANDLE h, DWORD what, void *data, DWORD size, DWORD)
{
    static ULONG mine = 0;
    Fake &f = *fake();
    if (h != (HANDLE)77 || !f.driver) return ERROR_DEVICE_NOT_CONNECTED;
    if (*(ULONG *)data != size) return ERROR_INVALID_PARAMETER;
    const ULONG v = ((Two *)data)->value;
    if (what == 0x2AA00C) return v == 1 ? 0 : ERROR_NOT_SUPPORTED;
    if (what == 0x2AA004) { const Plug &p = *(Plug *)data; if (size != 16 || p.type || p.vendor != 0x45e || p.product != 0x28e) return ERROR_INVALID_DATA; if (v <= (ULONG)f.taken) return ERROR_ALREADY_EXISTS; mine = v; ++f.pads; ++f.plugs; f.stick = f.gas = f.brake = f.keys = 0; return 0; }
    if (v != mine || !f.pads) return ERROR_ACCESS_DENIED;
    if (what == 0x2AA008) { --f.pads; return 0; }
    if (what == 0x2AA010) return 0;
    if (what == 0x2AA808 && size == 20) { const Submit &s = *(Submit *)data; f.stick = s.lx; f.gas = s.right; f.brake = s.left; f.keys = s.buttons; ++f.reports; return 0; }
    return ERROR_INVALID_FUNCTION;
}
