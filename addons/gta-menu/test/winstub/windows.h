// Minimale Windows-stub voor de Linux-test (test.sh): alleen wat de add-on en de ReShade-headers nodig hebben.
#pragma once
#include <cstddef>
#include <cstdint>
#include <cwchar>
#include <cstdio>
typedef int BOOL; typedef unsigned long DWORD; typedef unsigned short WORD; typedef unsigned char BYTE; typedef unsigned int UINT;
typedef long LONG; typedef short SHORT; typedef void* HANDLE; typedef void* HMODULE; typedef void* HINSTANCE; typedef void* LPVOID; typedef const void* LPCVOID;
typedef size_t SIZE_T; typedef wchar_t WCHAR; typedef const wchar_t* LPCWSTR; typedef wchar_t* LPWSTR; typedef uint64_t ULONGLONG; typedef int64_t LONGLONG;
typedef uintptr_t ULONG_PTR; typedef intptr_t LONG_PTR; typedef DWORD* LPDWORD; typedef void* HWND; typedef const char* LPCSTR; typedef long HRESULT;
#define WINAPI
#define APIENTRY
#define TRUE 1
#define FALSE 0
#define MAX_PATH 260
#define VK_F1 0x70
#define VK_F2 0x71
#define DLL_PROCESS_ATTACH 1
#define DLL_PROCESS_DETACH 0
#define MEM_COMMIT 0x1000
#define MEM_PRIVATE 0x20000
#define MEM_IMAGE 0x1000000
#define PAGE_GUARD 0x100
#define PAGE_NOACCESS 1
#define PAGE_READWRITE 4
#define PAGE_WRITECOPY 8
#define PAGE_EXECUTE_READWRITE 0x40
#define PAGE_EXECUTE_WRITECOPY 0x80
#define MOVEFILE_REPLACE_EXISTING 1
#define IMAGE_DOS_SIGNATURE 0x5A4D
#define IMAGE_NT_SIGNATURE 0x4550
struct SRWLOCK { void* p; };
#define SRWLOCK_INIT {0}
typedef SRWLOCK* PSRWLOCK;
void AcquireSRWLockExclusive(PSRWLOCK); void ReleaseSRWLockExclusive(PSRWLOCK);
struct MEMORY_BASIC_INFORMATION { void* BaseAddress; void* AllocationBase; DWORD AllocationProtect; SIZE_T RegionSize; DWORD State; DWORD Protect; DWORD Type; };
SIZE_T VirtualQuery(LPCVOID, MEMORY_BASIC_INFORMATION*, SIZE_T);
HANDLE GetCurrentProcess(); BOOL ReadProcessMemory(HANDLE, LPCVOID, LPVOID, SIZE_T, SIZE_T*); BOOL WriteProcessMemory(HANDLE, LPVOID, LPCVOID, SIZE_T, SIZE_T*);
HMODULE GetModuleHandleW(LPCWSTR); DWORD GetModuleFileNameW(HMODULE, LPWSTR, DWORD); BOOL GetModuleHandleExW(DWORD, LPCWSTR, HMODULE*);
void* GetProcAddress(HMODULE, LPCSTR); HMODULE LoadLibraryW(LPCWSTR);
typedef DWORD (WINAPI *LPTHREAD_START_ROUTINE)(LPVOID);
HANDLE CreateThread(void*, SIZE_T, LPTHREAD_START_ROUTINE, LPVOID, DWORD, LPDWORD);
void Sleep(DWORD); DWORD GetTickCount(); LONG InterlockedExchange(volatile LONG*, LONG);
BOOL MoveFileExW(LPCWSTR, LPCWSTR, DWORD);
FILE* _wfopen(const wchar_t*, const wchar_t*);
struct IMAGE_DOS_HEADER { WORD e_magic; WORD pad[29]; LONG e_lfanew; };
struct IMAGE_FILE_HEADER { WORD Machine; WORD NumberOfSections; DWORD TimeDateStamp; DWORD a,b; WORD c,d; };
struct IMAGE_OPTIONAL_HEADER64 { WORD Magic; BYTE x[54]; DWORD SizeOfImage; };
struct IMAGE_NT_HEADERS64 { DWORD Signature; IMAGE_FILE_HEADER FileHeader; IMAGE_OPTIONAL_HEADER64 OptionalHeader; };
#define GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS 4
#define GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT 2
extern "C" BOOL K32EnumProcessModules(HANDLE,HMODULE*,DWORD,LPDWORD);
// --- extra voor het GTA-menu
#define VK_BACK 0x08
#define VK_RETURN 0x0D
#define VK_PRIOR 0x21
#define VK_NEXT 0x22
#define VK_END 0x23
#define VK_HOME 0x24
#define VK_LEFT 0x25
#define VK_UP 0x26
#define VK_RIGHT 0x27
#define VK_DOWN 0x28
#define VK_DELETE 0x2E
#define VK_INSERT 0x2D
#define INPUT_KEYBOARD 1
#define KEYEVENTF_KEYUP 2
#define KEYEVENTF_SCANCODE 8
#define MAPVK_VK_TO_VSC 0
#define LOBYTE(w) ((BYTE)((w) & 0xff))
struct KEYBDINPUT { WORD wVk; WORD wScan; DWORD dwFlags; DWORD time; ULONG_PTR dwExtraInfo; };
struct INPUT { DWORD type; KEYBDINPUT ki; };
UINT SendInput(UINT, INPUT*, int); SHORT VkKeyScanA(char); UINT MapVirtualKeyA(UINT, UINT);
SHORT GetAsyncKeyState(int); HWND GetForegroundWindow(); DWORD GetWindowThreadProcessId(HWND, DWORD*);
DWORD GetCurrentProcessId(); BOOL CloseHandle(HANDLE); LONG InterlockedIncrement(volatile LONG*);
// --- satellietkaart
#define VK_ESCAPE 0x1B
BOOL CreateDirectoryW(LPCWSTR, void*);

#ifndef VK_F3
#define VK_F3 0x72
#define VK_F4 0x73
#define VK_MENU 0x12
#endif
