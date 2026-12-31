// What the worker needs from Windows: to keep its pace, and to wait without wasting the processor.
#pragma once
#include "net.h"
using Window = HWND;
namespace os {
struct Begin {
    Begin()
    {
        CoInitializeEx(nullptr, COINIT_MULTITHREADED);
        SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_HIGHEST);
        // a small program behind a game must keep its pace: Windows 11 slows such programs down
        struct { ULONG version, control, state; } p{1, 1 | 4, 0};          // PROCESS_POWER_THROTTLING_STATE: speed, timer
        using Set = BOOL(WINAPI *)(HANDLE, int, void *, DWORD);
        if (auto f = (Set)(void *)GetProcAddress(GetModuleHandleW(L"kernel32"), "SetProcessInformation")) f(GetCurrentProcess(), 4, &p, sizeof p);
    }
    ~Begin() { CoUninitialize(); }
};
class Clock {
    HANDLE h_ = nullptr;
public:
    Clock()
    {
        using Make = HANDLE(WINAPI *)(void *, LPCWSTR, DWORD, DWORD);
        if (auto f = (Make)(void *)GetProcAddress(GetModuleHandleW(L"kernel32"), "CreateWaitableTimerExW")) h_ = f(nullptr, nullptr, 2 /* high resolution, Windows 10 1803 */, TIMER_ALL_ACCESS);
        if (!h_) h_ = CreateWaitableTimerW(nullptr, FALSE, nullptr);
    }
    ~Clock() { CloseHandle(h_); }
    bool wait(double s, Net &net)                   // true: something came in from the game
    {
        LARGE_INTEGER due; due.QuadPart = -std::max(1LL, (long long)(s * 1e7));
        SetWaitableTimer(h_, &due, 0, nullptr, nullptr, FALSE);
        const HANDLE both[2] = {h_, net.event};
        return WaitForMultipleObjects(2, both, FALSE, 100) == WAIT_OBJECT_0 + 1;
    }
};
}
