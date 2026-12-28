// Just enough of Windows to compile the add-on on Linux for test/host.cpp. Nothing here reaches the real build.
#pragma once
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cwchar>
typedef int BOOL; typedef uint32_t DWORD, UINT; typedef uint16_t WORD; typedef uint8_t BYTE; typedef int32_t LONG;
typedef void *HANDLE, *HMODULE, *HINSTANCE, *HWND, *LPVOID; typedef const wchar_t *LPCWSTR; typedef const char *LPCSTR;
typedef wchar_t WCHAR, *LPWSTR; typedef DWORD *LPDWORD; typedef uintptr_t ULONG_PTR; typedef size_t SIZE_T;
#define WINAPI
#define VOID void
#define APIENTRY
#define TRUE 1
#define FALSE 0
#define MAX_PATH 260
#define VK_F9 0x78
#define VK_SHIFT 0x10
#define DLL_PROCESS_ATTACH 1
#define DLL_PROCESS_DETACH 0
#define GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS 4
#define GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT 2
struct IMAGE_DOS_HEADER { WORD pad[30]; LONG e_lfanew; };
struct IMAGE_FILE_HEADER { WORD Machine, NumberOfSections; DWORD a, b, c; WORD SizeOfOptionalHeader, d; };
struct IMAGE_NT_HEADERS64 { DWORD Signature; IMAGE_FILE_HEADER FileHeader; };
struct IMAGE_SECTION_HEADER { char Name[8]; struct { DWORD VirtualSize; } Misc; DWORD VirtualAddress, SizeOfRawData, PointerToRawData, x[3]; DWORD Characteristics; };
#define IMAGE_FIRST_SECTION(nt) ((IMAGE_SECTION_HEADER *)((BYTE *)(nt) + 24 + (nt)->FileHeader.SizeOfOptionalHeader))
inline HMODULE GetModuleHandleW(LPCWSTR) { return nullptr; }
inline BOOL GetModuleHandleExW(DWORD, LPCWSTR, HMODULE *) { return 0; }
inline DWORD GetModuleFileNameW(HMODULE, LPWSTR, DWORD) { return 0; }
inline void *GetProcAddress(HMODULE, LPCSTR) { return nullptr; }
inline HANDLE GetCurrentProcess() { return nullptr; }
extern "C" inline BOOL K32EnumProcessModules(HANDLE, HMODULE *, DWORD, LPDWORD) { return 0; }
extern DWORD g_ticks;       // the test moves the clock
inline DWORD GetTickCount() { return g_ticks; }
inline FILE *_wfopen(const wchar_t *, const wchar_t *) { return nullptr; }
inline BOOL DeleteFileW(LPCWSTR) { return 0; }
inline DWORD GetPrivateProfileStringW(LPCWSTR, LPCWSTR, LPCWSTR, LPWSTR out, DWORD, LPCWSTR) { *out = 0; return 0; }
inline UINT GetPrivateProfileIntW(LPCWSTR, LPCWSTR, int def, LPCWSTR) { return def; }
inline BOOL WritePrivateProfileStringW(LPCWSTR, LPCWSTR, LPCWSTR, LPCWSTR) { return 1; }
#define INVALID_FILE_ATTRIBUTES 0xffffffffu
inline DWORD GetFileAttributesW(LPCWSTR) { return 0x20; }      // every file exists, so the sky pack is there too
