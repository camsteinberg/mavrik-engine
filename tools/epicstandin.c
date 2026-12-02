/* EpicGamesLauncher.exe: a stand-in for the Epic Games Launcher, for games that start only from it.
 *
 *   EpicGamesLauncher.exe PROGRAM [ARGUMENTS...]
 *
 * Some games bought on the Epic Games Store refuse to start unless the program that started them is named
 * EpicGamesLauncher.exe (Rockstar's games say "Relaunch from third party platform required"). A launcher starts
 * this program, under that name, in front of such a game. It starts PROGRAM with the rest of its own command line,
 * exactly as it was given: everything after its own name and the spaces after it, quotes and spacing kept, never
 * split into arguments and joined again. PROGRAM runs in the caller's working folder, with the caller's
 * environment. The stand-in waits for it and ends with its exit code. If it cannot start PROGRAM, it says why on
 * standard error and ends with exit code 1; with no PROGRAM, it prints its usage and ends with exit code 1. It never
 * prints the ARGUMENTS: Epic's own launcher passes a game its sign-in code and account name in them.
 *
 * The idea is heroic-epic-integration's (Etaash Mathamsetty, MIT) and Highball's; this file is written from
 * scratch. It links no C runtime: its only import is kernel32, so the program is this source and nothing else.
 * It is a console program, so its messages reach a launcher that reads Wine's output; started from a Windows
 * program that has no console, it gets a console window, as any console program does.
 *
 * scripts/assemble.py builds it into the engine as share/mavrik/EpicGamesLauncher.exe; the epicstandin gate
 * checks it.
 */
#include <windows.h>

static void zero(void *p, SIZE_T n)
{
    volatile BYTE *b = p;
    while (n--) *b++ = 0;
}

/* Writes the first len characters of text to standard error: as UTF-16 to a console, as UTF-8 to a file or a
 * pipe. */
static void say_part(const WCHAR *text, int len)
{
    HANDLE err = GetStdHandle(STD_ERROR_HANDLE);
    DWORD mode, done;
    int size;
    char *utf8;

    if (!err || err == INVALID_HANDLE_VALUE || !len) return;
    if (GetConsoleMode(err, &mode))
    {
        WriteConsoleW(err, text, len, &done, NULL);
        return;
    }
    size = WideCharToMultiByte(CP_UTF8, 0, text, len, NULL, 0, NULL, NULL);
    if (size <= 0 || !(utf8 = HeapAlloc(GetProcessHeap(), 0, size))) return;
    WideCharToMultiByte(CP_UTF8, 0, text, len, utf8, size, NULL, NULL);
    WriteFile(err, utf8, size, &done, NULL);
    HeapFree(GetProcessHeap(), 0, utf8);
}

static void say(const WCHAR *text)
{
    say_part(text, lstrlenW(text));
}

static void say_number(DWORD n)
{
    WCHAR digits[12];
    int i = 11;

    digits[i] = 0;
    do digits[--i] = L'0' + n % 10; while ((n /= 10) && i);
    say(digits + i);
}

/* The command line after this program's own name and the spaces and tabs that follow it. The name ends as
 * CommandLineToArgvW ends a command line's first word: at its closing quote when it starts with one, otherwise
 * at the first space or tab. */
static const WCHAR *after_own_name(const WCHAR *p)
{
    if (*p == L'"')
    {
        for (p++; *p; p++)
            if (*p == L'"') { p++; break; }
    }
    else
        while (*p && *p != L' ' && *p != L'\t') p++;
    while (*p == L' ' || *p == L'\t') p++;
    return p;
}

/* The end of the program's name at the start of a command line, found as CreateProcess finds it when it has no
 * application name: a name that starts with a quote runs to the closing quote; any other, and one whose quote is
 * never closed, ends at the first space or tab. */
static const WCHAR *program_end(const WCHAR *p)
{
    const WCHAR *q;

    if (*p == L'"')
        for (q = p + 1; *q; q++)
            if (*q == L'"') return q + 1;
    while (*p && *p != L' ' && *p != L'\t') p++;
    return p;
}

DWORD WINAPI standin_main(void *peb)
{
    const WCHAR *rest = after_own_name(GetCommandLineW());
    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    WCHAR *cmdline, why[512];
    DWORD code, error;
    int len = lstrlenW(rest), i;

    (void)peb;
    if (!len)
    {
        say(L"EpicGamesLauncher stand-in: no program to start\r\n"
            L"usage: EpicGamesLauncher.exe PROGRAM [ARGUMENTS...]\r\n");
        ExitProcess(1);
    }
    /* CreateProcessW may write into its command line, so it gets a copy. */
    if (!(cmdline = HeapAlloc(GetProcessHeap(), 0, (len + 1) * sizeof(WCHAR))))
    {
        say(L"EpicGamesLauncher stand-in: out of memory\r\n");
        ExitProcess(1);
    }
    for (i = 0; i <= len; i++) cmdline[i] = rest[i];

    zero(&si, sizeof(si));
    si.cb = sizeof(si);
    zero(&pi, sizeof(pi));
    /* No application name: Windows takes the program from the command line's first word, as when a launcher
     * starts the game itself. No working folder and no environment: the child gets the caller's. */
    if (!CreateProcessW(NULL, cmdline, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi))
    {
        error = GetLastError();
        /* The program's name alone: the arguments after it can carry a sign-in code and an account name. */
        say(L"EpicGamesLauncher stand-in: cannot start ");
        say_part(rest, (int)(program_end(rest) - rest));
        say(L": ");
        if (FormatMessageW(FORMAT_MESSAGE_FROM_SYSTEM | FORMAT_MESSAGE_IGNORE_INSERTS | FORMAT_MESSAGE_MAX_WIDTH_MASK,
                           NULL, error, 0, why, sizeof(why) / sizeof(why[0]), NULL))
        {
            for (i = lstrlenW(why); i > 0 && (why[i - 1] == L' ' || why[i - 1] == L'\r' || why[i - 1] == L'\n'); i--)
                why[i - 1] = 0;
            say(why);
            say(L" ");
        }
        say(L"(error ");
        say_number(error);
        say(L")\r\n");
        ExitProcess(1);
    }
    CloseHandle(pi.hThread);
    WaitForSingleObject(pi.hProcess, INFINITE);
    if (!GetExitCodeProcess(pi.hProcess, &code))
    {
        say(L"EpicGamesLauncher stand-in: cannot read the program's exit code\r\n");
        code = 1;
    }
    CloseHandle(pi.hProcess);
    ExitProcess(code);
    return code;
}
