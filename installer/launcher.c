/*
 * AzizDM.exe — native launcher for Aziz Download Manager.
 *
 * Loads the bundled python313.dll from its own folder and runs app\main.py
 * inside this process, so Windows shows "AzizDM.exe" with the Aziz icon in
 * Task Manager and the taskbar. Command-line arguments (a magnet link or a
 * .torrent file path from Explorer) are passed through to the app.
 *
 * Build (MinGW):  see installer/build_windows.sh
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>
#include <stdlib.h>
#include <wchar.h>

typedef int(__cdecl *Py_Main_t)(int, wchar_t **);

static void fail(const wchar_t *msg) {
    MessageBoxW(NULL, msg, L"Aziz Download Manager", MB_OK | MB_ICONERROR);
}

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR cmdline, int show) {
    (void)inst; (void)prev; (void)cmdline; (void)show;

    wchar_t exe[32768];
    DWORD n = GetModuleFileNameW(NULL, exe, 32768);
    if (n == 0 || n >= 32768) {
        fail(L"Could not find the program folder.");
        return 1;
    }
    wchar_t dir[32768];
    wcscpy(dir, exe);
    wchar_t *slash = wcsrchr(dir, L'\\');
    if (slash) *slash = 0;

    /* Look for the bundled DLLs (Python, OpenSSL, ...) in our own folder first. */
    SetDllDirectoryW(dir);

    wchar_t path[32768];
    _snwprintf(path, 32768, L"%ls\\python313.dll", dir);
    HMODULE py = LoadLibraryExW(path, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
    if (!py) {
        fail(L"Aziz Download Manager is damaged (python313.dll could not be loaded).\n\n"
             L"Please run the installer again.");
        return 1;
    }
    Py_Main_t py_main = (Py_Main_t)GetProcAddress(py, "Py_Main");
    if (!py_main) {
        fail(L"Aziz Download Manager is damaged (Py_Main not found). Please run the installer again.");
        return 1;
    }

    wchar_t script[32768];
    _snwprintf(script, 32768, L"%ls\\app\\main.py", dir);
    if (GetFileAttributesW(script) == INVALID_FILE_ATTRIBUTES) {
        fail(L"Aziz Download Manager is damaged (app\\main.py is missing). Please run the installer again.");
        return 1;
    }

    int argc = 0;
    wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    if (!argv) argc = 1;

    /* python argv:  AzizDM.exe -E -s <app\main.py> [user args...]
     *   -E  ignore PYTHON* environment variables (an installed Python can't interfere)
     *   -s  ignore the user's own site-packages                                     */
    int pargc = 4 + (argc > 1 ? argc - 1 : 0);
    wchar_t **pargv = (wchar_t **)calloc((size_t)pargc + 1, sizeof(wchar_t *));
    if (!pargv) return 1;
    int i = 0;
    pargv[i++] = exe;
    pargv[i++] = L"-E";
    pargv[i++] = L"-s";
    pargv[i++] = script;
    for (int a = 1; a < argc; a++) pargv[i++] = argv[a];
    pargv[i] = NULL;

    int rc = py_main(i, pargv);
    if (argv) LocalFree(argv);
    free(pargv);
    return rc;
}
