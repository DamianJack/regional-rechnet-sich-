/* WoodMiles.exe: starts the bundled Python (runtime\pythonw.exe) with app\woodmiles_desktop.py.
   Built on macOS with zig (see scripts/build_windows.sh). No console window. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <wchar.h>

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR args, int show) {
    (void)inst; (void)prev; (void)show;
    wchar_t dir[4096], py[4200], script[4200], cmd[9000];
    DWORD n = GetModuleFileNameW(NULL, dir, 4096);
    if (n == 0 || n >= 4096) return 1;
    wchar_t *slash = wcsrchr(dir, L'\\');
    if (slash) *slash = 0;
    swprintf(py, 4200, L"%ls\\runtime\\pythonw.exe", dir);
    swprintf(script, 4200, L"%ls\\app\\woodmiles_desktop.py", dir);
    swprintf(cmd, 9000, L"\"%ls\" \"%ls\" %ls", py, script, args ? args : L"");
    STARTUPINFOW si; PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof si); si.cb = sizeof si;
    ZeroMemory(&pi, sizeof pi);
    if (!CreateProcessW(py, cmd, NULL, NULL, FALSE, 0, NULL, dir, &si, &pi)) {
        MessageBoxW(NULL,
            L"WoodMiles could not start.\n\nKeep WoodMiles.exe together with the 'runtime' and 'app' folders "
            L"(unzip the whole folder first, do not run it from inside the zip).",
            L"WoodMiles", MB_ICONERROR | MB_OK);
        return 1;
    }
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return 0;
}
