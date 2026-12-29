"""Self-test for the gates: each gate is fed a bad input and must fail on it.

Called by `gates.py selftest ENGINE WORK` after the real gates passed. The bad inputs are small
made-up files, or an APFS clone of the engine with one thing broken, in a scratch folder. Each bad
input breaks only the property its gate checks, and every problem the gate reports must be about
that property (the case's `expect` pattern): a gate that failed for another reason would prove
nothing about the check the case names.
"""
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
import time

import gates as G
import pesign

# When the self-test started: it stops at the first syspolicyd crash report written since (gates.py,
# syspolicyd_stop), so it starts no more programs that would wait on syspolicyd.
START = None

LIB_C = "int mavrik_selftest_value(void) { return 1; }\n"
# CrossOver's loader Info.plist (CrossOver Hack 10913), as the CrossOver tree has it.
CX_PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleExecutable</key>
    <string>wineloader</string><!-- CrossOver Hack 10913 -->
    <key>CFBundleIdentifier</key>
    <string>com.codeweavers.CrossOver.wineloader</string><!-- CrossOver Hack 10913 -->
    <key>CFBundleName</key>
    <string>CrossOver-Hosted Application</string><!-- CrossOver Hack 10913 -->
    <key>CFBundlePackageType</key>
    <string>APPL</string>
</dict>
</plist>
"""
# The CrossOver tree's crash-dialog link (programs/winedbg/winedbg.rc).
CX_CRASH_LINK = 'then <a href="https://www.codeweavers.com/support/tickets/enter/">file a bug report</a>'
USER_C = "int mavrik_selftest_value(void);\nint mavrik_selftest_user(void) { return mavrik_selftest_value(); }\n"
# An ntdll with CrossOver's CW HACK 22144 as CodeWeavers ship it (the link only with WINEDLLPATH set, and
# a hard link first): this revision's lib/wine/x86_64-unix/ntdll.so built from the same patched tree with
# patch 0007 reversed, the same configure line, stripped (strip -x -S). Name it in SELFTEST_OLD_NTDLL;
# without it the dockname rows that need it are not run. Up to revision 6 this was revision 4's ntdll.so
# (00a4da2f...), but patches 0018 to 0032 change ntdll's Unix side, and a revision 7 prefix boot with
# revision 4's hangs. From revision 11 it is that revision's own, since 0037 changes ntdll's Unix side, and so do
# 0051, 0053 and 0055 in revision 14, 0062 in revision 16, leaving pipe2 out in revision 17,
# and 0071 and 0072 in revision 18.
OLD_NTDLL_SHA256 = "6c216d5be23c79205749ec71776c381e6227f6223a8e4ffd591dd382f840d685"
# Engine revision 11's own ntdll.so, from the published 11.0-cx26.3.0-r11: it has neither patch 0037 version 3's
# Game Mode switch (MAVRIK_GAME_MODE) nor patch 0007's link name for a first program with no title (revision 12).
# Revision 12 changes only ntdll.so and the loader in Wine's tree, and revision 13 changes winecoreaudio, win32u and
# winemac, so it runs in a clone of either. Name it in
# SELFTEST_R11_NTDLL; without it the rows that need it are not run.
R11_NTDLL_SHA256 = "6212ed6a34a66af7454be7c566643b7f690b62611edca08eed894d8daa66d5aa"


def cc(src_text, out_path, *args):
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    src = out_path + ".c"
    open(src, "w").write(src_text)
    subprocess.run(["clang", "-arch", "x86_64", "-dynamiclib", "-o", out_path, src] + list(args), check=True)
    os.remove(src)


def clone(src, dest):
    subprocess.run(["cp", "-c", "-R", src, dest], check=True)


def case(results, gate, bad_input, problems, expect, every=()):
    """The gate must fail on the bad input, and only for the reason the case names (expect, a regex
    every problem must match), and for each regex in every."""
    stop, why = G.syspolicyd_stop(START) if START else (False, "")
    if stop:
        raise SystemExit(f"selftest stopped at {gate} ({bad_input}): {why}")
    problems = [str(p) for p in problems]
    other = [p for p in problems if not re.search(expect, p)]
    missing = [e for e in every if not any(re.search(e, p) for p in problems)]
    if not problems:
        verdict, why = "DID NOT FAIL", ["the gate passed a bad input"]
    elif other:
        verdict, why = "FAILED FOR ANOTHER REASON", [f"not about /{expect}/: {p}" for p in other[:5]]
    elif missing:
        verdict, why = "DID NOT FAIL EVERYWHERE", [f"no problem about /{e}/" for e in missing]
    else:
        verdict, why = "failed as it must", []
    results.append({"gate": gate, "result": "PASS" if not why else "FAIL", "detail": f"{bad_input}: {verdict}",
                    "problems": why, "evidence": problems[:3]})
    print(f"selftest {gate}: {bad_input} -> {verdict}")
    for p in (problems[:3] + why)[:6]:
        print("   " + p)


def skipped(results, gate, bad_input, reason):
    results.append({"gate": gate, "result": "SKIP", "detail": f"{bad_input}: not run ({reason})", "problems": [],
                    "evidence": []})
    print(f"selftest {gate}: {bad_input} -> not run ({reason})")


def launcher_rows(results, engine, ctx):
    """The rows of the gates for what a launcher sets: cmdline, d2d and prependskip, each on the real engine."""
    # cmdline: no CommandLineAppend value, so the named program sees nothing appended, however it is started (patch 0045).
    case(results, "cmdline", "no CommandLineAppend value for the named program", G.cmdline_check(engine, ctx, append=False)[0],
         r"^gate-cmd-named-\w+\.exe \((the named program|its child|started with no program name)\): its command line carries the appended switch 0 times, not 1")

    # d2d: the prependskip gate's stand-in d3d11.dll in front through WINEDLLPATH_PREPEND, as a launcher puts D3DMetal's,
    # so the probe loads a d3d11.dll without D3D11CoreCreateDevice: Direct2D's device aborts, or never draws.
    if G.metal_device(ctx["work"]):
        case(results, "d2d", "a stand-in d3d11.dll without D3D11CoreCreateDevice in front through WINEDLLPATH_PREPEND",
             G.d2d_check(engine, ctx, extra_env={"WINEDLLPATH_PREPEND": G.prependskip_standin(ctx["work"])})[0],
             r"^d2dprobe64\.exe( did not run to the end|: (stack|d3d10-1|dxgi|hwnd) failed)")
    else:
        skipped(results, "d2d", "a stand-in d3d11.dll in front through WINEDLLPATH_PREPEND", "this machine has no Metal device")

    # prependskip: a skip list that names another program, so the probe keeps the stand-in in front (patch 0055).
    other = "a skip list naming only another program"
    case(results, "prependskip", other,
         G.prependskip_check(engine, ctx, cases=lambda tag: [(other, "gate-other.exe", [f"gate-skip-{tag}.exe"], "engine")])[0],
         "^" + re.escape(other) + r": d3d11\.dll is standin \(it exports d2dprobe_standin\), engine wanted")


def cpu_rows(results, engine, ctx, tmp):
    """The rows of the cpu gate. Each check a row names must fail by itself."""
    if not G.translated():
        skipped(results, "cpu", "the switch left out, the switch on, and an ntdll.so that does not know Rosetta",
                "this Mac has an Intel processor")
        return

    def row(bad_input, bad_engine, mode, env, checks, lines):
        every = [rf"cpuprobe64\.exe: {c} failed" for c in checks] + lines
        case(results, "cpu", bad_input, G.cpu_check(bad_engine, ctx, mode, env)[0], "|".join(every), every)

    row("MAVRIK_X86_CPU left out where it is wanted", engine, "x86", {},
        ["leaf7", "clwb", "rdpid", "leaf7-grandchild", "break-self", "break-fault", "break-flags", "break-border",
         "break-pass", "break-read", "break-protect", "break-exit", "break-kill", "watch"],
        ['no output line says "processor flags on for"', 'no output line says "its page is guarded"'])
    row("MAVRIK_X86_CPU on where it is not wanted", engine, "plain", G.CPU_SWITCH,
        ["leaf7", "clwb", "rdpid", "break-off", "watch"],
        ["processor flags on for", 'no output line says "ignored without'])
    # An ntdll.so that asks for a sysctl macOS does not have, so it takes the process for one on an Intel processor
    # and patches 0071 and 0072 do nothing; no-exec stays on by its own variable (patch 0023), as under Rosetta.
    bad = os.path.join(tmp, "no-rosetta-engine")
    clone(engine, bad)
    ntdll = os.path.join(bad, "lib", "wine", "x86_64-unix", "ntdll.so")
    data = open(ntdll, "rb").read()
    if data.count(b"sysctl.proc_translated\0") != 1:
        raise SystemExit("selftest setup: ntdll.so does not name sysctl.proc_translated once")
    os.remove(ntdll)
    open(ntdll, "wb").write(data.replace(b"sysctl.proc_translated\0", b"sysctl.proc_xranslated\0"))
    os.chmod(ntdll, 0o755)
    subprocess.run(["codesign", "-f", "-s", "-", ntdll], check=True, capture_output=True)
    row("an engine clone whose ntdll.so does not know Rosetta", bad, "plain", {"WINE_DISABLE_NX_COMPAT": "1"},
        ["bad-address", "rewritten-cpuid", "rewritten-cpuid2"], ['no output line says "ignored without'])


# A stand-in that splits its command line into arguments and joins them again, quoting the ones with a space, as a
# stand-in written in the usual way does. Everything else is as the real one: the caller's folder and environment,
# the exit code back, and the same messages when it cannot start a program or has none.
REJOINING_STANDIN_C = r"""#include <windows.h>
#include <stdio.h>
#include <string.h>
#include <wchar.h>
int wmain(int argc, wchar_t **argv)
{
    static wchar_t cmd[32768];
    STARTUPINFOW si = {sizeof(si)};
    PROCESS_INFORMATION pi;
    DWORD code = 1;
    int i, program = 0;
    if (argc < 2) { fwprintf(stderr, L"EpicGamesLauncher stand-in: no program to start\n"); return 1; }
    for (i = 1; i < argc; i++)
    {
        int quote = wcschr(argv[i], L' ') != NULL;
        if (i > 1) wcscat(cmd, L" ");
        if (quote) wcscat(cmd, L"\"");
        wcscat(cmd, argv[i]);
        if (quote) wcscat(cmd, L"\"");
        if (i == 1) program = (int)wcslen(cmd);
    }
    if (!CreateProcessW(NULL, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi))
    {
        fwprintf(stderr, L"EpicGamesLauncher stand-in: cannot start %.*ls: (error %lu)\n", program, cmd, GetLastError());
        return 1;
    }
    WaitForSingleObject(pi.hProcess, INFINITE);
    GetExitCodeProcess(pi.hProcess, &code);
    return (int)code;
}
"""

# A stand-in that passes its command line on exactly, as the real one does, but when it cannot start the program
# prints the whole command line after its own name, arguments and all.
LEAKING_STANDIN_C = r"""#include <windows.h>
#include <stdio.h>
#include <wchar.h>
int wmain(int argc, wchar_t **argv)
{
    wchar_t *p = GetCommandLineW(), *cmd;
    STARTUPINFOW si = {sizeof(si)};
    PROCESS_INFORMATION pi;
    DWORD code = 1;
    (void)argc; (void)argv;
    if (*p == L'"') { for (p++; *p && *p != L'"'; p++); if (*p) p++; }
    else while (*p && *p != L' ' && *p != L'\t') p++;
    while (*p == L' ' || *p == L'\t') p++;
    if (!*p) { fwprintf(stderr, L"EpicGamesLauncher stand-in: no program to start\n"); return 1; }
    cmd = _wcsdup(p);
    if (!CreateProcessW(NULL, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi))
    {
        fwprintf(stderr, L"EpicGamesLauncher stand-in: cannot start %ls: (error %lu)\n", p, GetLastError());
        return 1;
    }
    WaitForSingleObject(pi.hProcess, INFINITE);
    GetExitCodeProcess(pi.hProcess, &code);
    return (int)code;
}
"""


def standin_from_source(folder, name, source):
    """Builds a stand-in from C source into folder/name/EpicGamesLauncher.exe and returns its path."""
    exe = os.path.join(folder, name, "EpicGamesLauncher.exe")
    os.makedirs(os.path.dirname(exe))
    src = os.path.join(folder, name + ".c")
    open(src, "w").write(source)
    subprocess.run([G.PE_COMPILERS["64"], "-O1", "-s", "-municode", "-o", exe, src], check=True)
    return exe


def epicstandin_rows(results, engine, ctx, tmp):
    """The epicstandin gate's rows, each with a stand-in of its own in front of the engine's probe."""
    # A stand-in that rebuilds its command line from its arguments: the program gets other arguments and another
    # command line than the stand-in was given.
    folder = os.path.join(tmp, "epicstandin")
    os.makedirs(folder, exist_ok=True)
    rejoining = standin_from_source(folder, "rejoining", REJOINING_STANDIN_C)
    case(results, "epicstandin", "a stand-in that splits its command line and joins the arguments again",
         G.epicstandin_check(engine, ctx, standin=rejoining)[0],
         r"^started by (Wine|a Windows program): the program( got the arguments|'s command line is) ")
    # The engine's own stand-in under another file name: the program's parent is not EpicGamesLauncher.exe.
    renamed = os.path.join(folder, "EpicGamesLauncher2.exe")
    shutil.copyfile(os.path.join(engine, G.EPIC_STANDIN), renamed)
    case(results, "epicstandin", "the engine's stand-in copied as EpicGamesLauncher2.exe",
         G.epicstandin_check(engine, ctx, standin=renamed)[0],
         r"^started by (Wine|a Windows program): the program's parent is EpicGamesLauncher2\.exe, not EpicGamesLauncher\.exe$")
    # A stand-in that prints its whole command line when it cannot start the program: the line does not name the
    # program alone, and it carries the sign-in arguments.
    leaking = standin_from_source(folder, "leaking", LEAKING_STANDIN_C)
    case(results, "epicstandin", "a stand-in that prints its whole command line when it cannot start the program",
         G.epicstandin_check(engine, ctx, standin=leaking)[0],
         r"^a program that does not exist, its (path quoted|name bare): the stand-in (ended with exit code 1 and did not "
         r"say 'EpicGamesLauncher stand-in: cannot start |printed 'gate(code|user|id)[0-9a-f]{4}', an argument after)")


def run(engine, work):
    global START
    START = time.time()
    G.syspolicyd_watch()
    engine = os.path.abspath(engine)
    ctx = G.context(work)
    tmp = tempfile.mkdtemp(prefix="gate-selftest-")
    results = []

    # relocatable: a library with an absolute run path into Homebrew.
    fake = os.path.join(tmp, "reloc", "lib", "libfake.dylib")
    cc(LIB_C, fake, "-install_name", "@rpath/libfake.dylib")
    ok, _, problems = G.gate_relocatable(os.path.join(tmp, "reloc"), ctx)
    if not ok:
        raise SystemExit(f"selftest setup: the clean fake library should pass, got {problems}")
    subprocess.run(["install_name_tool", "-add_rpath", "/usr/local/opt/fake/lib", fake], check=True)
    subprocess.run(["codesign", "-f", "-s", "-", fake], check=True, capture_output=True)
    case(results, "relocatable", "a library with the run path /usr/local/opt/fake/lib",
         G.gate_relocatable(os.path.join(tmp, "reloc"), ctx)[2], r"LC_RPATH /usr/local/opt/fake/lib")

    # weakimports: a library that imports pipe2 (macOS 27) weakly, as revision 16's ntdll.so did. Beside it, a library
    # with a weak import from a library inside the engine, which the gate leaves out.
    weak = os.path.join(tmp, "weak")
    inside = os.path.join(weak, "lib", "libinside.dylib")
    cc(LIB_C, inside, "-install_name", "@rpath/libinside.dylib")
    weak_user = os.path.join(weak, "lib", "libweakuser.dylib")
    cc("int mavrik_selftest_value(void) __attribute__((weak_import));\n"
       "int mavrik_selftest_user(void) { return mavrik_selftest_value ? mavrik_selftest_value() : 0; }\n",
       weak_user, "-install_name", "@rpath/libweakuser.dylib", inside)
    if ("_mavrik_selftest_value", "@rpath/libinside.dylib") not in G.weak_imports(weak_user):
        raise SystemExit("selftest setup: the library made to import from inside the engine weakly does not")
    ok, _, problems = G.gate_weakimports(weak, ctx)
    if not ok:
        raise SystemExit(f"selftest setup: a weak import from inside the engine should pass, got {problems}")
    cc("int pipe2(int fd[2], int flags) __attribute__((weak_import));\n"
       "int mavrik_selftest_pipe(int *fd) { return pipe2 ? pipe2(fd, 0) : -1; }\n",
       os.path.join(weak, "lib", "libpipe2.dylib"), "-install_name", "@rpath/libpipe2.dylib")
    case(results, "weakimports", "a library importing pipe2 (macOS 27) weakly, as revision 16's ntdll.so did",
         G.gate_weakimports(weak, ctx)[2], r"^lib/libpipe2\.dylib: _pipe2 from /usr/lib/libSystem\.B\.dylib ")

    # dlopen: a bundled library that needs one left behind in a build folder, which is masked.
    build_only = os.path.join(tmp, "build-only")
    dep = os.path.join(build_only, "libdep.dylib")
    cc(LIB_C, dep, "-install_name", dep)
    user = os.path.join(tmp, "dl", "lib", "libuser.dylib")
    cc(USER_C, user, "-install_name", "@rpath/libuser.dylib", dep)
    case(results, "dlopen", "a library linking one that only exists in a masked build folder",
         G.gate_dlopen(os.path.join(tmp, "dl"), dict(ctx, mask=[build_only]))[2], r"libuser\.dylib|libdep\.dylib")

    # pe32: the engine's whole i386-windows folder, with the 64-bit ntdll.dll where the 32-bit one belongs.
    d32 = os.path.join(tmp, "pe", "lib", "wine", "i386-windows")
    os.makedirs(os.path.dirname(d32))
    clone(os.path.join(engine, "lib", "wine", "i386-windows"), d32)
    os.remove(os.path.join(d32, "ntdll.dll"))
    shutil.copy(os.path.join(engine, "lib", "wine", "x86_64-windows", "ntdll.dll"), os.path.join(d32, "ntdll.dll"))
    case(results, "pe32", "the full i386-windows folder with a 64-bit ntdll.dll", G.gate_pe32(os.path.join(tmp, "pe"), ctx)[2],
         r"ntdll\.dll is machine 0x8664")

    # winemac: a winemac.so without macdrv_functions; and the engine's own with a changed layout.
    cx = os.path.join(ctx["work"], "wine-src", "dlls", "winemac.drv", "d3dmetal.c")
    dxmt = G.dxmt_winemetal_source(ctx)
    bare = os.path.join(tmp, "winemac", "winemac.so")
    cc(LIB_C, bare)
    case(results, "winemac", "a winemac.so that exports no macdrv_functions", G.winemac_check(bare, cx, dxmt)[0],
         r"does not export _macdrv_functions")
    swapped = os.path.join(tmp, "winemac", "d3dmetal.c")
    text = open(cx).read()
    a = "    struct d3dmetal_macdrv_win_data* (*get_win_data)(HWND hwnd);\n"
    b = "    void (*release_win_data)(struct d3dmetal_macdrv_win_data *data);\n"
    if a + b not in text:
        raise SystemExit("selftest setup: d3dmetal.c no longer has the expected macdrv_functions lines")
    open(swapped, "w").write(text.replace(a + b, b + a))
    case(results, "winemac", "the engine's winemac.so with get_win_data and release_win_data swapped in the source",
         G.winemac_check(os.path.join(engine, "lib", "wine", "x86_64-unix", "winemac.so"), swapped, dxmt)[0],
         r"macdrv_functions layout differs")

    # addons: addons.c naming an unpinned Mono; an engine with no Gecko.
    bad_addons = os.path.join(tmp, "addons.c")
    real = open(os.path.join(ctx["work"], "wine-src", "dlls", "appwiz.cpl", "addons.c")).read()
    open(bad_addons, "w").write(real.replace('#define MONO_VERSION "', '#define MONO_VERSION "0.0.1-not-'))
    case(results, "addons", "addons.c naming Wine Mono 0.0.1-not-...", G.addons_source_problems(bad_addons, ctx["inputs"])[0],
         r"asks for Wine Mono 0\.0\.1-not-")
    no_gecko = os.path.join(tmp, "addons-engine")
    os.makedirs(os.path.join(no_gecko, "share", "wine"))
    clone(os.path.join(engine, "share", "wine", "mono"), os.path.join(no_gecko, "share", "wine", "mono"))
    case(results, "addons", "an engine with Mono but no Gecko", G.gate_addons(no_gecko, ctx)[2], r"wine-gecko-[\d.]+-x86(_64)?: 0 files")

    # fonts: an engine clone whose wine.inf has no FontFiles section; and one whose FontFiles lines lost
    # COPYFLG_NO_OVERWRITE, so wineboot --update must replace the file put in place of a font. (Never an engine without
    # the font files: setupapi then asks for the missing files in a window and Wine waits for an answer.)
    bad = os.path.join(tmp, "no-fontfiles-engine")
    clone(engine, bad)
    inf = os.path.join(bad, "share", "wine", "wine.inf")
    text = open(inf, encoding="utf-8").read()
    os.remove(inf)
    open(inf, "w", encoding="utf-8").write(text.replace("[FontFiles]", "[NoFontFiles]"))
    case(results, "fonts", "an engine clone whose wine.inf has no FontFiles section", G.fonts_check(bad)[0],
         r"wine\.inf has no FontFiles section")
    bad = os.path.join(tmp, "overwriting-fonts-engine")
    clone(engine, bad)
    inf = os.path.join(bad, "share", "wine", "wine.inf")
    text = open(inf, encoding="utf-8").read()
    os.remove(inf)
    open(inf, "w", encoding="utf-8").write(re.sub(r"(?m)^(\w+\.ttf,[\w-]+\.ttf),,0x10$", r"\1,,0", text))
    case(results, "fonts", "an engine clone whose FontFiles lines lost COPYFLG_NO_OVERWRITE", G.fonts_check(bad, timeout=600)[0],
         r"wineboot --update replaced the \S+ that was already in C:\\windows\\Fonts")

    # wine: a wrong expected version; an engine clone without Mono and Gecko, which must prompt at
    # wineboot; one with Mono but no Gecko, which must prompt when mshtml loads Gecko; and one
    # without its GnuTLS, which Wine's own code must then fail to load from the engine.
    gecko = ctx["inputs"]["inputs"]["wine-gecko-x86"]["version"]
    case(results, "wine", "expecting wine-0.0", G.version_check(engine, "wine-0.0")[0], r"expected 'wine-0\.0'")
    bad = os.path.join(tmp, "no-addons-engine")
    clone(engine, bad)
    shutil.rmtree(os.path.join(bad, "share", "wine", "mono"))
    shutil.rmtree(os.path.join(bad, "share", "wine", "gecko"))
    case(results, "wine", "wineboot on an engine clone without Mono and Gecko", G.wineboot_check(bad, gecko, timeout=600)[0],
         r"Mono or Gecko install prompt")
    bad = os.path.join(tmp, "no-gecko-engine")
    clone(engine, bad)
    shutil.rmtree(os.path.join(bad, "share", "wine", "gecko"))
    case(results, "wine", "an engine clone with Mono but no Gecko", G.wineboot_check(bad, gecko, timeout=600)[0],
         r"Wine Gecko \(x86_64\) started a download prompt")
    # Without its GnuTLS, Wine finds none on a Mac that has none, or, on a Mac with one in dyld's
    # fallback folders (Homebrew in /usr/local, as on GitHub's Intel runner), loads that one.
    # Either way the gate must fail.
    probes, required = G.winelibs_inputs(ctx)
    gnutls = next(r for r in required if os.path.basename(r).startswith("libgnutls"))
    bad = os.path.join(tmp, "no-gnutls-engine")
    clone(engine, bad)
    os.remove(os.path.join(bad, gnutls))
    case(results, "wine", f"an engine clone without {gnutls}",
         G.wineboot_check(bad, gecko, timeout=600, probes=probes, required=required)[0],
         r"bcrypt-aes|schannel|gnutls|loaded /(usr/local|opt/homebrew)/")

    # media: a plugin with a run path into the Mac's own GStreamer.framework, in a clone of the engine's
    # lib folder, where every library it links is found.
    os.makedirs(os.path.join(tmp, "media"))
    clone(os.path.join(engine, "lib"), os.path.join(tmp, "media", "lib"))
    plug = os.path.join(tmp, "media", "lib", "gstreamer-1.0", "libgstapp.dylib")
    os.chmod(plug, 0o644)
    subprocess.run(["install_name_tool", "-add_rpath", G.GST_FRAMEWORK + "/Versions/1.0/lib", plug], check=True,
                   capture_output=True)
    case(results, "media", "a plugin with a run path into /Library/Frameworks/GStreamer.framework",
         G.media_static(os.path.join(tmp, "media"), [plug]), r"LC_RPATH /Library/Frameworks/GStreamer\.framework")
    # media and dlopen: the dyld check behind "nothing loads from outside the engine" (and so from
    # GStreamer.framework). The media gate's own run, judged as if the engine were somewhere else,
    # must be reported; if dyld's output stopped parsing, this would find nothing and fail here.
    gst_run = open(os.path.join(ctx["work"], "gates", "mediacheck-gst.txt")).read().split("\n--- stderr ---\n")[-1]
    case(results, "media", "the media gate's GStreamer loads, judged as if the engine were elsewhere",
         G.outside(G.dyld_images(gst_run), os.path.join(tmp, "elsewhere"), [os.path.join(ctx["work"], "tools", "mediacheck")]),
         re.escape(os.path.realpath(engine)))

    # licences: an engine clone with one stray file.
    lic = os.path.join(tmp, "licence-engine")
    clone(engine, lic)
    open(os.path.join(lic, "lib", "libstray.dylib"), "w").write("stray")
    case(results, "licences", "an engine clone with lib/libstray.dylib added", G.licence_problems(lic)[0],
         r"not covered by licences/FILES\.tsv: lib/libstray\.dylib")
    shutil.rmtree(lic, ignore_errors=True)

    # nogpl: a GPL plugin in the registry; an FFmpeg built with --enable-gpl; an x264 library.
    gst = "plugin\tx264\tGPL\t/somewhere/libgstx264.dylib\n"
    ff_ok = open(os.path.join(ctx["work"], "gates", "mediacheck-ffmpeg.txt")).read()
    case(results, "nogpl", "a plugin declaring GPL", G.nogpl_problems(engine, gst, ff_ok)[0], r"plugin x264 declares licence GPL")
    case(results, "nogpl", "FFmpeg configured with --enable-gpl",
         G.nogpl_problems(engine, "", "license\tGPL version 2 or later\nconfiguration\t--enable-gpl\n")[0],
         r"FFmpeg (says license\tGPL|was configured with --enable-gpl)")
    gpl_engine = os.path.join(tmp, "gpl-engine")
    os.makedirs(os.path.join(gpl_engine, "lib", "gstreamer-1.0"))
    shutil.copytree(os.path.join(engine, "licences"), os.path.join(gpl_engine, "licences"))
    open(os.path.join(gpl_engine, "lib", "gstreamer-1.0", "libgstx264.dylib"), "w").write("x")
    case(results, "nogpl", "lib/gstreamer-1.0/libgstx264.dylib present", G.nogpl_problems(gpl_engine, "", ff_ok)[0],
         r"libgstx264\.dylib")

    # identity: a loader carrying CrossOver's Info.plist; a crash dialog sending people to CodeWeavers.
    ident = os.path.join(tmp, "identity")
    loader = os.path.join(ident, G.LOADER)
    os.makedirs(os.path.dirname(loader))
    open(loader + ".plist", "w").write(CX_PLIST)
    open(loader + ".c", "w").write("int main(void) { return 0; }\n")
    subprocess.run(["clang", "-arch", "x86_64", "-o", loader, loader + ".c",
                    "-Wl,-sectcreate,__TEXT,__info_plist," + loader + ".plist"], check=True)
    os.remove(loader + ".c")
    os.remove(loader + ".plist")
    case(results, "identity", "a loader with CrossOver's Info.plist", G.identity_problems(ident, [G.LOADER])[0],
         r"CrossOver|codeweavers")
    winedbg = "lib/wine/x86_64-windows/winedbg.exe"
    bad_dbg = os.path.join(tmp, "identity-dbg")
    os.makedirs(os.path.join(bad_dbg, os.path.dirname(winedbg)))
    os.makedirs(os.path.dirname(os.path.join(bad_dbg, G.LOADER)))
    clone(os.path.join(engine, G.LOADER), os.path.join(bad_dbg, G.LOADER))
    data = open(os.path.join(engine, winedbg), "rb").read() + CX_CRASH_LINK.encode("utf-16-le")
    open(os.path.join(bad_dbg, winedbg), "wb").write(data)
    case(results, "identity", "winedbg.exe with CrossOver's crash-dialog link",
         G.identity_problems(bad_dbg, [G.LOADER, winedbg])[0], r"codeweavers\.com/support")

    # gamemode: the loader and its bundle in a scratch folder, with one thing broken in each: no bundle; an
    # Info.plist without LSSupportsGameMode (signed again, so only the key is wrong); the same keys written
    # again as a binary plist after signing (the seal is broken, the keys are right); and the engine's
    # wineserver signed into the bundle in place of the loader.
    def gamemode_engine(name):
        root = os.path.join(tmp, name)
        os.makedirs(os.path.dirname(os.path.join(root, G.LOADER)))
        clone(os.path.join(engine, G.LOADER), os.path.join(root, G.LOADER))
        clone(os.path.join(engine, G.LOADER_BUNDLE), os.path.join(root, G.LOADER_BUNDLE))
        os.makedirs(os.path.dirname(os.path.join(root, G.LOADER_BUNDLE_NO_GAME_MODE)), exist_ok=True)
        clone(os.path.join(engine, G.LOADER_BUNDLE_NO_GAME_MODE), os.path.join(root, G.LOADER_BUNDLE_NO_GAME_MODE))
        return root, os.path.join(root, G.LOADER_BUNDLE), os.path.join(root, G.LOADER_BUNDLE, "Contents", "Info.plist")

    root, bundle, _ = gamemode_engine("gamemode-none")
    shutil.rmtree(bundle)
    case(results, "gamemode", "no mavrik.app beside the loader", G.loader_bundle_problems(root),
         r"mavrik\.app: no Contents/MacOS/wine")
    root, bundle, plist = gamemode_engine("gamemode-key")
    info = G.plistlib.load(open(plist, "rb"))
    del info["LSSupportsGameMode"]
    os.remove(plist)
    G.plistlib.dump(info, open(plist, "wb"))
    subprocess.run(["codesign", "-f", "-s", "-", bundle], check=True, capture_output=True)
    case(results, "gamemode", "an Info.plist without LSSupportsGameMode, signed again", G.loader_bundle_problems(root),
         r"mavrik\.app: LSSupportsGameMode is None, not True")
    root, bundle, plist = gamemode_engine("gamemode-seal")
    info = G.plistlib.load(open(plist, "rb"))
    os.remove(plist)
    G.plistlib.dump(info, open(plist, "wb"), fmt=G.plistlib.FMT_BINARY)
    case(results, "gamemode", "the Info.plist's keys written again after signing", G.loader_bundle_problems(root),
         r"mavrik\.app: the signature does not verify")
    root, bundle, _ = gamemode_engine("gamemode-exe")
    exe = os.path.join(root, G.LOADER_BUNDLE_EXE)
    os.remove(exe)
    shutil.copy2(os.path.join(engine, "bin", "wineserver"), exe)
    subprocess.run(["codesign", "-f", "-s", "-", bundle], check=True, capture_output=True)
    case(results, "gamemode", "the engine's wineserver signed into the bundle", G.loader_bundle_problems(root),
         r"Contents/MacOS/wine: not the engine's loader")

    # gamemode, the bundle without Game Mode (patch 0037 version 3): one that declares LSSupportsGameMode after
    # all (signed again, so only the key is wrong); and none at all.
    root, _, _ = gamemode_engine("gamemode-twin-key")
    twin = os.path.join(root, G.LOADER_BUNDLE_NO_GAME_MODE)
    twin_plist = os.path.join(twin, "Contents", "Info.plist")
    info = G.plistlib.load(open(twin_plist, "rb"))
    info["LSSupportsGameMode"] = True
    os.remove(twin_plist)
    G.plistlib.dump(info, open(twin_plist, "wb"))
    subprocess.run(["codesign", "-f", "-s", "-", twin], check=True, capture_output=True)
    case(results, "gamemode", "the bundle without Game Mode declaring LSSupportsGameMode, signed again",
         G.loader_bundle_problems(root, G.LOADER_BUNDLE_NO_GAME_MODE, G.LOADER_BUNDLE_NO_GAME_MODE_EXE, False),
         r"without-game-mode/mavrik\.app: LSSupportsGameMode is True, not None")
    root, _, _ = gamemode_engine("gamemode-twin-none")
    shutil.rmtree(os.path.join(root, G.LOADER_BUNDLE_NO_GAME_MODE))
    case(results, "gamemode", "no without-game-mode/mavrik.app", G.loader_bundles_problems(root),
         r"without-game-mode/mavrik\.app: no Contents/MacOS/wine")

    # gamemode, the switch: an engine clone without the bundle without Game Mode, so with MAVRIK_GAME_MODE=0 Wine
    # starts the programs from the loader beside ntdll.so (no Game Mode either, but not the bundle the gate wants).
    bad_twin = bad = os.path.join(tmp, "no-twin-engine")
    clone(engine, bad)
    shutil.rmtree(os.path.join(bad, G.LOADER_BUNDLE_NO_GAME_MODE))
    case(results, "gamemode", "an engine clone without without-game-mode/mavrik.app, with MAVRIK_GAME_MODE=0",
         G.gamemode_switch_check(bad, ctx, states=[G.GAME_MODE_STATES[1]])[0],
         r"Game Mode off: gate-gm-off-\d-[0-9a-f]+: started through the link folder of lib/wine/x86_64-unix/wine, "
         r"not only of lib/wine/x86_64-unix/without-game-mode/")

    # gamemode, the switch ignored: an engine clone with revision 11's ntdll.so (R11_NTDLL_SHA256), which reads no
    # MAVRIK_GAME_MODE, so with it every program still starts from the loader in mavrik.app. That ntdll also names
    # the first program's link after argv[0] ("wine"), so the first program has no link of its own name; both
    # are what revision 12 changed.
    r11 = os.environ.get("SELFTEST_R11_NTDLL")
    if r11:
        if G.out(["shasum", "-a", "256", r11]).stdout.split()[:1] != [R11_NTDLL_SHA256]:
            raise SystemExit(f"selftest setup: SELFTEST_R11_NTDLL {r11} is not revision 11's ntdll.so")
        r11_engine = os.path.join(tmp, "r11-ntdll-engine")
        clone(engine, r11_engine)
        ntdll = os.path.join(r11_engine, "lib", "wine", "x86_64-unix", "ntdll.so")
        os.remove(ntdll)
        shutil.copy2(r11, ntdll)
        case(results, "gamemode", "an engine clone with revision 11's ntdll.so (no switch), with MAVRIK_GAME_MODE=0",
             G.gamemode_switch_check(r11_engine, ctx, states=[G.GAME_MODE_STATES[1]])[0],
             r"Game Mode off: gate-gm-off-\d-[0-9a-f]+: (started through the link folder of "
             r"lib/wine/x86_64-unix/mavrik\.app/Contents/MacOS/wine, not only of \S+without-game-mode\S+|"
             r"no link in any loader's link folder .*)")
    else:
        r11_engine = None
        skipped(results, "gamemode", "an engine clone with revision 11's ntdll.so (no switch)",
                "SELFTEST_R11_NTDLL is not set")

    # buildpaths: a library with the work folder's path compiled in.
    bp = os.path.join(tmp, "buildpaths", "lib", "libpath.dylib")
    needles = G.build_paths(ctx)
    cc(f'const char *mavrik_selftest_path = "{needles[-1]}/deps/etc/gnutls/config";\n' + LIB_C, bp)
    case(results, "buildpaths", "a library naming the work folder",
         G.buildpath_problems(os.path.join(tmp, "buildpaths"), needles)[0],
         r"libpath\.dylib contains .*" + re.escape(needles[-1]))

    # dxmt: the engine's DXMT files and build record in a scratch engine, then one thing changed in each copy:
    # winemetal.dll without patch 0002's export (nvngx.dll in its place), winemetal.so naming the work folder,
    # a build record listing another patch, and nvngx.dll without its signature, with one byte of its code changed
    # after signing, or with one byte of the signer's RSA signature changed (each changed file with its PE checksum
    # made again, so only the signature check can fail it; the record then holds the changed file's sha256, as a
    # build that made it would).
    def dxmt_engine(name):
        root = os.path.join(tmp, name)
        for f in ctx["inputs"]["inputs"]["dxmt-source"]["files"]:
            os.makedirs(os.path.dirname(os.path.join(root, "lib", "wine", f)), exist_ok=True)
            clone(os.path.join(engine, "lib", "wine", f), os.path.join(root, "lib", "wine", f))
        shutil.copy(os.path.join(engine, "build-info.json"), os.path.join(root, "build-info.json"))
        return root
    bad = dxmt_engine("dxmt-no-export")
    win = os.path.join(bad, "lib", "wine", "x86_64-windows")
    os.remove(os.path.join(win, "winemetal.dll"))
    shutil.copy(os.path.join(win, "nvngx.dll"), os.path.join(win, "winemetal.dll"))
    case(results, "dxmt", "DXMT's files with another DLL as winemetal.dll (no MetalDrawable_signalEventWhenPresented)",
         G.dxmt_check(bad, ctx)[0], r"winemetal\.dll")
    bad = dxmt_engine("dxmt-buildpath")
    so = os.path.join(bad, "lib", "wine", "x86_64-unix", "winemetal.so")
    data = open(so, "rb").read()
    os.remove(so)
    open(so, "wb").write(data + ctx["work"].encode() + b"/dxmt-src/src/winemetal/unix/winemetal_unix.c\0")
    case(results, "dxmt", "DXMT's files with the work folder's path added to winemetal.so", G.dxmt_check(bad, ctx)[0],
         r"winemetal\.so")
    bad = dxmt_engine("dxmt-patches")
    info = json.load(open(os.path.join(bad, "build-info.json")))
    info["dxmt"]["patches"].append({"file": "0099-not-in-the-recipe.patch", "sha256": "0" * 64})
    json.dump(info, open(os.path.join(bad, "build-info.json"), "w"))
    case(results, "dxmt", "a build record naming a patch the recipe does not have", G.dxmt_check(bad, ctx)[0],
         r"built with patches")

    # moltenvk: the engine's MoltenVK and build record in a scratch engine, with the file changed by one byte at its end,
    # and a build record listing another patch.
    def moltenvk_engine(name):
        root = os.path.join(tmp, name)
        os.makedirs(os.path.join(root, "lib"), exist_ok=True)
        shutil.copy(os.path.join(engine, G.MOLTENVK), os.path.join(root, G.MOLTENVK))
        shutil.copy(os.path.join(engine, "build-info.json"), os.path.join(root, "build-info.json"))
        return root
    bad = moltenvk_engine("moltenvk-changed")
    with open(os.path.join(bad, G.MOLTENVK), "ab") as f:
        f.write(b"\0")
    case(results, "moltenvk", "MoltenVK's file with one byte added", G.moltenvk_check(bad, ctx)[0],
         r"libMoltenVK\.dylib is not the file build-moltenvk\.sh made")
    bad = moltenvk_engine("moltenvk-patches")
    info = json.load(open(os.path.join(bad, "build-info.json")))
    info["moltenvk"]["patches"].pop()
    json.dump(info, open(os.path.join(bad, "build-info.json"), "w"))
    case(results, "moltenvk", "a build record without one of the recipe's patches", G.moltenvk_check(bad, ctx)[0],
         r"built with patches")

    # vulkan: an engine clone whose MoltenVK is Khronos' own release (SELFTEST_STOCK_MOLTENVK), as revision 18 had it.
    stock = os.environ.get("SELFTEST_STOCK_MOLTENVK")
    if stock and G.metal_device(ctx["work"]):
        bad = os.path.join(tmp, "vulkan-stock")
        clone(engine, bad)
        os.remove(os.path.join(bad, G.MOLTENVK))
        shutil.copy(stock, os.path.join(bad, G.MOLTENVK))
        patched = ["layouts", "attributes", "inputs", "inputs: components", "integers: R32_UINT", "integers: not blended",
                   "integers: R32G32B32A32_SINT", "cache: data without asking its size"]
        case(results, "vulkan", "MoltenVK without moltenvk/patches", G.vulkan_check(bad, ctx)[0],
             r"^vulkanprobe64\.exe: (layouts|attributes|inputs|integers|cache)\b.* failed",
             [rf"^vulkanprobe64\.exe: {re.escape(p)} failed" for p in patched])
    else:
        skipped(results, "vulkan", "MoltenVK without moltenvk/patches",
                "SELFTEST_STOCK_MOLTENVK is not set, or this machine has no Metal device")

    def dxmt_nvngx(name, change):
        root = dxmt_engine(name)
        path = os.path.join(root, "lib", "wine", G.DXMT_SIGNED)
        data = change(bytearray(open(path, "rb").read()))
        os.remove(path)
        open(path, "wb").write(data)
        info = json.load(open(os.path.join(root, "build-info.json")))
        info["dxmt"]["files"][G.DXMT_SIGNED] = G.sha256_file(path)
        json.dump(info, open(os.path.join(root, "build-info.json"), "w"))
        return root

    def unsigned(data):
        _, security_at = pesign.pe_fields(data)
        table = struct.unpack_from("<I", data, security_at)[0]
        struct.pack_into("<II", data, security_at, 0, 0)
        return data[:table]

    def with_checksum(data):
        checksum_at, _ = pesign.pe_fields(data)
        struct.pack_into("<I", data, checksum_at, pesign.pe_checksum(bytes(data), checksum_at))
        return data

    def changed_code(data):
        data[len(data) // 2] ^= 0xFF
        return with_checksum(data)

    def changed_rsa(data):
        signature = pesign.read_signature(bytes(data))["signature"]
        at = bytes(data).index(signature)
        data[at + len(signature) // 2] ^= 0xFF
        return with_checksum(data)

    case(results, "dxmt", "nvngx.dll without its embedded signature", G.dxmt_check(dxmt_nvngx("dxmt-unsigned", unsigned), ctx)[0],
         r"nvngx\.dll: has no embedded signature")
    case(results, "dxmt", "nvngx.dll with one byte of its code changed after signing",
         G.dxmt_check(dxmt_nvngx("dxmt-changed", changed_code), ctx)[0],
         r"nvngx\.dll: the image digest in the signature is not the file's$")
    case(results, "dxmt", "nvngx.dll with one byte of the signer's RSA signature changed",
         G.dxmt_check(dxmt_nvngx("dxmt-rsa", changed_rsa), ctx)[0],
         r"nvngx\.dll: the signer's RSA signature does not verify with its certificate$")

    # d3d11's log checks, through the gate's own probe runner on the real engine (no window, display driver off): a
    # stand-in probe whose checks pass but whose output carries DXMT's presentation timeout line; and one whose output
    # lacks DXMT's ordinary device line, as when DXMT's log goes somewhere the gate does not read.
    for name, lines, expect in (
            ("d3d11-timeout", [G.DXMT_LOG_LINE + " 0xb100", "warn:  Frame 7 " + G.PRESENT_TIMEOUT + " 100ms"],
             re.escape(G.PRESENT_TIMEOUT)),
            ("d3d11-nolog", ["info:  nothing from DXMT here"], re.escape(G.DXMT_LOG_LINE))):
        exe = os.path.join(tmp, name, name + ".exe")
        os.makedirs(os.path.dirname(exe), exist_ok=True)
        body = "".join('    puts("%s"); fflush(stdout);\n' % l.replace('"', '\\"') for l in lines)
        open(exe + ".c", "w").write("#include <stdio.h>\nint main(void)\n{\n" + body
                                    + '    puts("check\\tstand-in\\tok\\tran"); puts("done\\t0"); return 0;\n}\n')
        subprocess.run([G.PE_COMPILERS["64"], "-O1", "-s", "-o", exe, exe + ".c"], check=True)
        problems = G.probe_check(engine, [(exe, [])], forbid=[G.PRESENT_TIMEOUT], require=[G.DXMT_LOG_LINE])[0]
        case(results, "d3d11", f"a stand-in probe printing {lines[-1]!r}", problems, expect)

    # d3d11: an engine clone without DXMT's Unix side (winemetal.so), where Direct3D 11 cannot reach Metal.
    if G.metal_device(ctx["work"]):
        bad = os.path.join(tmp, "no-winemetal-engine")
        clone(engine, bad)
        os.remove(os.path.join(bad, "lib", "wine", "x86_64-unix", "winemetal.so"))
        case(results, "d3d11", "an engine clone without lib/wine/x86_64-unix/winemetal.so", G.d3d11_check(bad, ctx)[0],
             r"d3d11probe64\.exe: (device|present|vsync|readback) failed|d3d11probe64\.exe did not run to the end|winemetal\.so"
             r"|d3d11probe64\.exe: no output line says")
    else:
        skipped(results, "d3d11", "an engine clone without winemetal.so", "this machine has no Metal device")

    # playback: an engine clone without GStreamer's FFmpeg plugin, so no H.264 or AAC decoder.
    bad = os.path.join(tmp, "no-libav-engine")
    clone(engine, bad)
    os.remove(os.path.join(bad, "lib", "gstreamer-1.0", "libgstlibav.dylib"))
    case(results, "playback", "an engine clone without lib/gstreamer-1.0/libgstlibav.dylib", G.playback_check(bad, ctx)[0],
         r"mediaprobe(32|64)\.exe: (mf|wm)-(video|audio) failed|libgstlibav\.dylib")

    # steamredirect: the bridge turned off with Valve's own switch, so the steamclient DLL's export stays its own.
    case(results, "steamredirect", "the bridge turned off with PROTON_DISABLE_LSTEAMCLIENT=1",
         G.steamredirect_check(engine, ctx, {"PROTON_DISABLE_LSTEAMCLIENT": "1"})[0],
         r"steamprobe(32|64)\.exe: redirect failed")

    # controllers: three sessions on the real engine whose environment breaks one property each. A DualShock 4 with
    # MAVRIK_PAD_HIDRAW=1 in the full selftest (raw HID only, so no XInput pad); the same id in "selftest absent"
    # without it (an XInput pad where none may be); a Switch Pro Controller with SDL's label mapping turned back on
    # (the bottom button reads as B, so the scripted A press is never seen).
    for bad_input, extra, args, expect in (
            ("a DualShock 4 with MAVRIK_PAD_HIDRAW=1 in the full selftest",
             {"MAVRIK_PAD_VIRTUAL": "054c:09cc", "MAVRIK_PAD_HIDRAW": "1"}, [],
             r"^054c:09cc 64-bit: (xinput_connected: no XInput pad|the probe did not run to the end)"),
            ("a DualShock 4 without MAVRIK_PAD_HIDRAW in selftest absent", {"MAVRIK_PAD_VIRTUAL": "054c:09cc"}, ["absent"],
             r"^054c:09cc 64-bit: (xinput_absent|dinput_absent|\d+ of 2 checks passed)"),
            ("a Switch Pro Controller with SDL_GAMECONTROLLER_USE_BUTTON_LABELS=1",
             {"MAVRIK_PAD_VIRTUAL": "057e:2009", "SDL_GAMECONTROLLER_USE_BUTTON_LABELS": "1"}, [],
             r"^057e:2009 64-bit: (xinput_button_\w+|hotplug_input|wgi_button_a|dinput_button|\d+ of 18 checks passed)")):
        name = f"{extra['MAVRIK_PAD_VIRTUAL']} 64-bit"
        case(results, "controllers", bad_input, G.controllers_check(engine, ctx, cases=[(name, "64", extra, args)])[0],
             expect)

    # dockname: an engine clone whose Mac driver cannot find LaunchServices' naming call (the name it looks
    # up is changed in winemac.so, which is then signed again), with a title whose link name differs from
    # it ('/' is U+2215 in a file name), so the Dock shows the link's name. (With no link the call does
    # not matter since patch 0037: the bundle names the process.) The probe's windows must still
    # appear: the driver goes on quietly without the call.
    if G.login_session() == "Aqua":
        bad = os.path.join(tmp, "no-naming-call-engine")
        clone(engine, bad)
        winemac = os.path.join(bad, "lib", "wine", "x86_64-unix", "winemac.so")
        data = open(winemac, "rb").read()
        name = b"_LSSetApplicationInformationItem"
        assert data.count(name) == 1, f"winemac.so names {name.decode()} {data.count(name)} times"
        os.remove(winemac)  # a new file, not the clone's shared blocks
        open(winemac, "wb").write(data.replace(name, b"_LSSetApplicationInformationXxxx"))
        subprocess.run(["codesign", "-s", "-", "-f", winemac], check=True, capture_output=True)
        case(results, "dockname", "an engine clone whose winemac.so cannot find _LSSetApplicationInformationItem",
             G.dockname_check(bad, ctx, cases=[("AC/DC Gate", "AC/DC Gate", G.window_server_name("AC/DC Gate"))])[0],
             r"dockprobe(32|64)\.exe: the Dock shows " + re.escape("'AC\u2215DC Gate', not 'AC/DC Gate'"))

        # dockname, the executable: an engine clone without mavrik.app, so Wine starts every program from the
        # loader beside ntdll.so, as before patch 0037: inside the engine, but not from the bundle.
        no_bundle = bad = os.path.join(tmp, "no-bundle-engine")
        clone(engine, bad)
        shutil.rmtree(os.path.join(bad, G.LOADER_BUNDLE))
        case(results, "dockname", "an engine clone without lib/wine/x86_64-unix/mavrik.app",
             G.dockname_check(bad, ctx, cases=["Gate Dock Name"])[0],
             r"dockprobe(32|64)\.exe: started from \S*/x86_64-unix/wine, not from the loader in")

        # dockname, Game Mode off: the same engine clone without the bundle without Game Mode, so with
        # MAVRIK_GAME_MODE=0 the probes start from the loader beside ntdll.so (the title still shows, through the link).
        case(results, "dockname", "an engine clone without without-game-mode/mavrik.app, with MAVRIK_GAME_MODE=0",
             G.dockname_check(bad_twin, ctx, cases=[G.DOCK_NO_GAME_MODE])[0],
             r"dockprobe(32|64)\.exe: started from \S*/x86_64-unix/wine, not from the loader in \S*without-game-mode/mavrik\.app")

        # dockname, no link at all: the clone without mavrik.app (above) under dockname_no_link_check, so its
        # programs start from the bare loader with no link, and the window server shows "wine".
        case(results, "dockname", "an engine clone without mavrik.app, where no link can be made",
             G.dockname_no_link_check(no_bundle, ctx)[0],
             r"dockprobe(32|64)\.exe: (the (Dock|window server) shows '[^']*', not 'mavrik'|started from "
             r"\S*/x86_64-unix/wine, not from the loader in \S*mavrik\.app)")

        # dockname, no title: revision 11's ntdll names the first program's link after argv[0] (here not UTF-8,
        # so no link, and the bundle's name; normally "wine"), not after the program.
        if r11_engine:
            case(results, "dockname", "an engine clone with revision 11's ntdll.so, no title",
                 G.dockname_check(r11_engine, ctx, cases=[G.DOCK_NO_TITLE])[0],
                 r"dockprobe64\.exe: the (Dock|window server) shows '(wine|mavrik)', not 'dockprobe64'")
        else:
            skipped(results, "dockname", "an engine clone with revision 11's ntdll.so, no title", "SELFTEST_R11_NTDLL is not set")

        # dockname: titles past the loader's 32-byte name slot once escaped, one of '&' (5 bytes each
        # escaped) and one of CJK characters (3 bytes each). The Dock must show each cut between whole
        # escapes or whole characters; a cut inside one makes Core Foundation reject the loader's
        # Info.plist, and the Dock then shows "wine", which these rows do not accept.
        # The window server shows the CJK one cut too (patch 0007's 31 bytes), to the same characters.
        long_titles = {"&&&&&&&": "&&&&&&", "名前" * 5 + "名": "名前" * 5}
        problems = G.dockname_check(engine, ctx, cases=list(long_titles))[0]
        for title, shown in long_titles.items():
            case(results, "dockname", f"the title '{title}', past the 32-byte name slot once escaped",
                 [p for p in problems if p.startswith(f"'{title}': ") or not p.startswith("'")],
                 r"dockprobe(32|64)\.exe: the (Dock|window server) shows " + re.escape(f"'{shown}', not '{title}'"))

        # dockname, the window server and the executable: an engine clone with the ntdll.so without patch 0007
        # (CW HACK 22144 as shipped, see OLD_NTDLL_SHA256). Without WINEDLLPATH no link is made, so the
        # program starts from the loader in mavrik.app and the Dock and the window server show the bundle's
        # name instead of the title (this ntdll keeps patch 0037; before revision 11 the window server
        # showed "wine" and LaunchServices the title, through patch 0006). With
        # WINEDLLPATH set, the hack starts each program through a hard link in the user's temp folder,
        # so the executable must be reported outside the engine: only those problems are kept, because
        # the hack also names each program after its file there.
        old = os.environ.get("SELFTEST_OLD_NTDLL")
        if old:
            if G.out(["shasum", "-a", "256", old]).stdout.split()[:1] != [OLD_NTDLL_SHA256]:
                raise SystemExit(f"selftest setup: SELFTEST_OLD_NTDLL {old} is not this revision's ntdll.so without patch 0007")
            bad = os.path.join(tmp, "old-ntdll-engine")
            clone(engine, bad)
            ntdll = os.path.join(bad, "lib", "wine", "x86_64-unix", "ntdll.so")
            os.remove(ntdll)
            shutil.copy2(old, ntdll)
            # Problems about the loader's place are dropped: an ntdll built without patch 0037 (as before
            # revision 11) starts the programs from the loader beside it, which the no-bundle row checks.
            case(results, "dockname", "an engine clone with an ntdll that makes the link only with WINEDLLPATH set",
                 [p for p in G.dockname_check(bad, ctx, cases=["Gate Dock Name"])[0]
                  if not p.endswith(f"not from the loader in {G.LOADER_BUNDLE}")],
                 r"dockprobe(32|64)\.exe: the (Dock|window server) shows " + re.escape(f"'{G.BUNDLE_NAME}', not 'Gate Dock Name'"))
            problems = G.dockname_check(bad, ctx, cases=["Gate Dock Name"],
                                        extra_env={"WINEDLLPATH": os.path.join(bad, "lib", "wine")})[0]
            case(results, "dockname", "the same clone with WINEDLLPATH set, so each program starts through a hard link",
                 [p for p in problems if p.endswith(", outside the engine")],
                 r"dockprobe(32|64)\.exe: started from \S*/winetemp-[^/]+/[^/]+, outside the engine")
        else:
            skipped(results, "dockname", "an ntdll with CrossOver's link condition, and one with its hard link",
                    "SELFTEST_OLD_NTDLL is not set")
    else:
        skipped(results, "dockname", "an engine clone without the naming call, titles past the name slot, an ntdll "
                "with CrossOver's link condition, and one with its hard link", "not in a login (Aqua) session")

    launcher_rows(results, engine, ctx)
    epicstandin_rows(results, engine, ctx, tmp)
    cpu_rows(results, engine, ctx, tmp)

    # The engine clones Wine ran from go only now: macOS's syspolicyd checks each new program while it
    # runs, and crashes when the file is gone before it gets to it (it crashed on such files from
    # Mavrik's own tests 17 times in a row, and the Mac hung while launchd held it back).
    shutil.rmtree(tmp, ignore_errors=True)
    G.remove_deferred()
    covered = {r["gate"] for r in results}
    missing = [name for name, _ in G.GATES if name not in covered]
    if missing:
        results.append({"gate": "selftest", "result": "FAIL", "detail": "gates with no bad-input case: " + ", ".join(missing),
                        "problems": missing})
    G.report(results, "Gate self-test (each gate must fail on a bad input, for that gate's reason)")
    json.dump(results, open(os.path.join(ctx["work"], "gates", "selftest.json"), "w"), indent=2)
    return all(r["result"] in ("PASS", "SKIP") for r in results)
