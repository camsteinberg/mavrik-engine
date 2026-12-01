/* The epicstandin gate's Windows program: what a game started by the Epic stand-in sees.
 *
 *   epicprobe.exe start      starts the command line in GATE_EPIC_LINE exactly as it is, in the folder GATE_EPIC_CWD
 *                            names (when set), waits, adds "start\texit\t<code>" to the report and ends with that code
 *   epicprobe.exe [CODE ...] adds to the report its command line, each argument as CommandLineToArgvW splits it, the
 *                            file name of the program that started it, its working folder and GATE_EPIC_ENV, then
 *                            ends with exit code CODE (0 when the first argument is not a number)
 *
 * The report is the file GATE_EPIC_OUT names, one tab-separated line each, in UTF-8; each run adds to its end.
 */
#include <windows.h>
#include <shellapi.h>
#include <tlhelp32.h>
#include <stdlib.h>
#include <wchar.h>

static HANDLE report;

static void put(const WCHAR *a, const WCHAR *b, const WCHAR *c)
{
    const WCHAR *parts[] = {a, L"\t", b, c ? L"\t" : NULL, c, L"\n"};
    DWORD done;
    int i;

    for (i = 0; i < 6; i++)
    {
        char buf[8192];
        int n;
        if (!parts[i]) { i++; continue; }
        n = WideCharToMultiByte(CP_UTF8, 0, parts[i], -1, buf, sizeof(buf), NULL, NULL);
        if (n > 1) WriteFile(report, buf, n - 1, &done, NULL);
    }
}

static const WCHAR *env(const WCHAR *name)
{
    static WCHAR value[4][4096];
    static int next;
    WCHAR *v = value[next++ % 4];
    DWORD n = GetEnvironmentVariableW(name, v, 4096);
    return n && n < 4096 ? v : NULL;
}

/* The file name of the process that started this one, or "?" */
static void parent_name(WCHAR *name, DWORD size)
{
    PROCESSENTRY32W e = {sizeof(e)};
    DWORD self = GetCurrentProcessId(), parent = 0;
    HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);

    lstrcpynW(name, L"?", size);
    if (snap == INVALID_HANDLE_VALUE) return;
    for (BOOL ok = Process32FirstW(snap, &e); ok; ok = Process32NextW(snap, &e))
        if (e.th32ProcessID == self) parent = e.th32ParentProcessID;
    e.dwSize = sizeof(e);
    for (BOOL ok = Process32FirstW(snap, &e); ok && parent; ok = Process32NextW(snap, &e))
        if (e.th32ProcessID == parent) lstrcpynW(name, e.szExeFile, size);
    CloseHandle(snap);
}

int wmain(int argc, WCHAR **argv)
{
    const WCHAR *out = env(L"GATE_EPIC_OUT");
    WCHAR text[4096], number[16];
    WCHAR **args;
    int count, i;

    if (!out) return 90;
    report = CreateFileW(out, FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_ALWAYS, 0, NULL);
    if (report == INVALID_HANDLE_VALUE) return 91;

    if (argc == 2 && !wcscmp(argv[1], L"start"))
    {
        const WCHAR *line = env(L"GATE_EPIC_LINE");
        STARTUPINFOW si = {sizeof(si)};
        PROCESS_INFORMATION pi;
        DWORD code = 0;
        WCHAR *copy;

        if (!line) { put(L"start", L"fail", L"no GATE_EPIC_LINE"); return 92; }
        copy = _wcsdup(line);
        if (!CreateProcessW(NULL, copy, NULL, NULL, FALSE, 0, NULL, env(L"GATE_EPIC_CWD"), &si, &pi))
        {
            swprintf(number, 16, L"%lu", GetLastError());
            put(L"start", L"fail", number);
            return 93;
        }
        WaitForSingleObject(pi.hProcess, 120000);
        GetExitCodeProcess(pi.hProcess, &code);
        swprintf(number, 16, L"%lu", code);
        put(L"start", L"exit", number);
        CloseHandle(pi.hThread);
        CloseHandle(pi.hProcess);
        CloseHandle(report);
        return (int)code;
    }

    put(L"cmdline", GetCommandLineW(), NULL);
    args = CommandLineToArgvW(GetCommandLineW(), &count);
    for (i = 1; args && i < count; i++)
    {
        swprintf(number, 16, L"%d", i);
        put(L"arg", number, args[i]);
    }
    parent_name(text, 4096);
    put(L"parent", text, NULL);
    GetCurrentDirectoryW(4096, text);
    put(L"cwd", text, NULL);
    put(L"env", env(L"GATE_EPIC_ENV") ? env(L"GATE_EPIC_ENV") : L"(not set)", NULL);
    put(L"done", L"", NULL);
    CloseHandle(report);
    return argc > 1 ? (int)wcstoul(argv[1], NULL, 10) : 0;
}
