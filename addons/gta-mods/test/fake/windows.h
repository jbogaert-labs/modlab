// The few Windows calls of modlab_gta_handling.cpp on Linux, so that its test needs no Windows. x86-64 only.
#pragma once
#include <sys/mman.h>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#define __declspec(x)
#define _wfopen fake_wfopen
#define MAX_PATH 260
typedef unsigned long long ULONGLONG;
typedef uint32_t DWORD;
typedef void *HMODULE;
typedef const wchar_t *LPCWSTR;
enum { PAGE_EXECUTE_READWRITE = 0x40, MEM_COMMIT = 0x1000, MEM_RESERVE = 0x2000, GET_MODULE_HANDLE_EX_FLAG_PIN = 1, GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS = 4 };
extern uint8_t *g_image;
extern ULONGLONG g_clock;
extern std::string g_folder;
inline ULONGLONG GetTickCount64() { return g_clock; }
struct LARGE_INTEGER { long long QuadPart; };
inline int QueryPerformanceCounter(LARGE_INTEGER *t) { t->QuadPart = (long long)g_clock; return 1; }
inline int QueryPerformanceFrequency(LARGE_INTEGER *f) { f->QuadPart = 1000; return 1; }
inline HMODULE GetModuleHandleW(LPCWSTR) { return g_image; }
inline int GetModuleHandleExW(DWORD, LPCWSTR, HMODULE *h) { *h = nullptr; return 1; }
inline DWORD GetModuleFileNameW(HMODULE, wchar_t *to, DWORD n) { return swprintf(to, n, L"%s\\x.dll", g_folder.c_str()); }
inline FILE *fake_wfopen(const wchar_t *p, const wchar_t *how)
{
    std::string path, mode;
    for (; *p; ++p) path += *p == L'\\' ? '/' : (char)*p;
    for (; *how; ++how) mode += (char)*how;
    return fopen(path.c_str(), mode.c_str());
}
inline int VirtualProtect(void *, size_t, DWORD, DWORD *old) { *old = 0; return 1; }
inline void *GetCurrentProcess() { return nullptr; }
inline void FlushInstructionCache(void *, void *at, size_t n) { __builtin___clear_cache((char *)at, (char *)at + n); }
inline void *VirtualAlloc(void *at, size_t n, DWORD, DWORD)
{
    void *p = mmap(at, n, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0);
    return p == MAP_FAILED ? nullptr : p;
}
