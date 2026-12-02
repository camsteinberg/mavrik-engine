/* The cmdline and prependskip gates' Windows program: a link in a chain of programs.
 *
 *   cmdprobe.exe [NEXT [ARGS...]]   prints "cmdline\t<its own file name>\t<its command line>", then starts NEXT
 *                                   with ARGS as its arguments, its own standard handles passed on, waits for it
 *                                   and ends with its exit code; with no NEXT, ends at once
 *
 * Arguments that start with "--" are switches given to this program (patch 0045 appends them to a named program's
 * command line), so they are not passed on: each program in the chain shows only what its own start gave it.
 * A copy whose file name contains "-noapp-" starts NEXT with no program name (lpApplicationName NULL), so that
 * CreateProcess takes the program from the command line, as Chromium-style launchers start their helpers.
 * The gates copy the build under names of their own, so a named program, its child and another name can be told
 * apart; the prependskip gate puts d2dprobe at the end of a chain.
 */
#include <windows.h>
#include <stdio.h>
#include <string.h>

int main(int argc, char **argv)
{
    STARTUPINFOA si = {sizeof(si)};
    PROCESS_INFORMATION pi;
    char self[MAX_PATH], cmdline[4096];
    const char *name = self, *app;
    size_t used = 0;
    DWORD code = 0;
    int i;

    GetModuleFileNameA(NULL, self, sizeof(self));
    if (strrchr(self, '\\')) name = strrchr(self, '\\') + 1;
    printf("cmdline\t%s\t%s\n", name, GetCommandLineA());
    fflush(stdout);
    if (argc < 2) return 0;
    for (i = 1; i < argc; i++)
    {
        int n;
        if (!strncmp(argv[i], "--", 2)) continue;
        n = snprintf(cmdline + used, sizeof(cmdline) - used, "%s\"%s\"", used ? " " : "", argv[i]);
        if (n < 0 || (size_t)n >= sizeof(cmdline) - used)
        {
            printf("chain\tstart\tfail\tcommand line too long\n");
            return 2;
        }
        used += n;
    }
    app = strstr(name, "-noapp-") ? NULL : argv[1];
    si.dwFlags = STARTF_USESTDHANDLES;
    si.hStdInput = GetStdHandle(STD_INPUT_HANDLE);
    si.hStdOutput = GetStdHandle(STD_OUTPUT_HANDLE);
    si.hStdError = GetStdHandle(STD_ERROR_HANDLE);
    if (!CreateProcessA(app, cmdline, NULL, NULL, TRUE, 0, NULL, NULL, &si, &pi))
    {
        printf("chain\tstart\tfail\tCreateProcess %s failed, error %lu\n", argv[1], GetLastError());
        return 3;
    }
    WaitForSingleObject(pi.hProcess, 60000);
    GetExitCodeProcess(pi.hProcess, &code);
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    fflush(stdout);
    return (int)code;
}
