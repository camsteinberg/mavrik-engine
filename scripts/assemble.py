#!/usr/bin/env python3
"""Turn the Wine install into the engine: one relocatable folder that carries everything.

  assemble.py WORK ENGINE

WORK holds wine-install/ (make install-lib output), deps/ (our Unix libraries), the
GStreamer expansion (gstreamer/), downloads/paths.json, media-notices/ and inputs.json's path in
WORK/inputs.path. ENGINE is created (it must not exist).

What it does, in order:
  1. copies Wine's install into ENGINE (an APFS clone, so it costs no space and the install stays
     as the build left it, ready for the next assembly) and makes sure bin/wine and bin/wineserver exist;
  2. strips the PE half (mingw strip --strip-debug) and the Unix side (strip -x -S);
  3. unpacks Wine Mono and Wine Gecko into share/wine/mono and share/wine/gecko, each link in them
     replaced by a copy of the file it points to;
  4. copies the Unix libraries Wine opens by name (config.h's SONAME_* values) and everything they
     link into lib/, flat, stripped (strip -x -S) like Wine's own Unix side, plus MoltenVK (thinned
     to x86_64) and what a carried library opens at run time (OPENED_BY: sdl2-compat's SDL3, under
     the name sdl2-compat looks for first);
  5. adds the media component (scripts/make-media-component.sh) to lib/ and lib/gstreamer-1.0/;
  6. puts DXMT's 64-bit files in place, in the layout Mavrik has tested
     (lib/wine/x86_64-windows/{d3d11,dxgi,d3d10core,winemetal,nvapi64,nvngx}.dll and
     lib/wine/x86_64-unix/winemetal.so, over Wine's own where they exist), from build-dxmt.sh's
     install (WORK/dxmt-install), each the file whose sha256 its record (.build/dxmt.json) holds;
  6b. puts the Liberation fonts patch 0017's wine.inf copies into each prefix in share/wine/fonts,
     unchanged from their pinned archive (inputs.json's liberation-fonts "files", checked by size);
  6c. builds the Epic stand-in, share/mavrik/EpicGamesLauncher.exe (EPIC_STANDIN), from tools/epicstandin.c
     with mingw-w64 gcc, with no C runtime and no time stamp, so the same source and compiler make the same file;
  7. rewrites every load path that points outside the engine to @loader_path or @rpath, removes
     absolute run paths, gives Wine's Unix modules the run path @loader_path/../../ (lib/), and
     signs each changed file ad hoc;
  8. lays the loader bundle lib/wine/x86_64-unix/mavrik.app (LOADER_BUNDLE): Contents/Info.plist
     (loader_bundle_plist: the games category, Game Mode support, no Dock icon until a window, no
     document types, the Local Network usage text) and Contents/MacOS/wine, a copy of the stripped
     loader, then signs it ad hoc as a bundle, so the Info.plist is sealed. Patch 0037 makes Wine start
     every Windows program from that copy, and macOS reads this Info.plist for it (Game Mode). Beside it,
     lib/wine/x86_64-unix/without-game-mode/mavrik.app (LOADER_BUNDLE_NO_GAME_MODE) is the same bundle
     without the three Game Mode keys and with its own identifier; patch 0037 starts programs from it
     when MAVRIK_GAME_MODE is "0" (a player's Game Mode off for a game);
  9. records which component every file came from (WORK/contributions.json) for licences.py.
"""
import hashlib
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tarfile
import tempfile

SYSTEM_PREFIXES = ("/usr/lib/", "/System/")
# Names configure defines whether or not it found the library, for libraries the engine does not
# carry. Wine's odbc32 opens unixODBC only when the Mac has it, and works without it.
NOT_CARRIED = {"SONAME_LIBODBC"}
# Libraries a carried library opens at run time rather than links: name in deps/lib -> (the name the
# engine carries it under, beside the opener). sdl2-compat opens SDL3 as @loader_path/libSDL3.dylib first
# (src/sdl2_compat.c, LoadSDL3Library), so SDL3's own libSDL3.0.dylib is carried under that name.
OPENED_BY = {"libSDL2-2.0.0.dylib": [("libSDL3.0.dylib", "libSDL3.dylib")]}
MACHO_MAGICS = {b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca",
                b"\xfe\xed\xfa\xcf", b"\xfe\xed\xfa\xce"}
# The loader bundle (step 8). Its folder name is the name macOS shows in the Local Network prompt.
LOADER_BUNDLE = "lib/wine/x86_64-unix/mavrik.app"
LOADER_BUNDLE_EXE = LOADER_BUNDLE + "/Contents/MacOS/wine"
LOADER_BUNDLE_ID = "org.mavrik.engine.wine"
# The same bundle without Game Mode (patch 0037 version 3, MAVRIK_GAME_MODE=0). The same folder name, so macOS's
# Local Network prompt reads "mavrik" for it too; its own identifier, so nothing macOS keeps per identifier (the
# game label, the player's own Game Mode choice in macOS) is shared with the Game Mode bundle.
LOADER_BUNDLE_NO_GAME_MODE = "lib/wine/x86_64-unix/without-game-mode/mavrik.app"
LOADER_BUNDLE_NO_GAME_MODE_EXE = LOADER_BUNDLE_NO_GAME_MODE + "/Contents/MacOS/wine"
LOADER_BUNDLE_NO_GAME_MODE_ID = "org.mavrik.engine.wine.without-game-mode"
# The keys that make macOS treat the program as a game that supports Game Mode.
GAME_MODE_KEYS = ("LSApplicationCategoryType", "LSSupportsGameMode", "GCSupportsGameMode")
LOCAL_NETWORK_TEXT = "Games use the local network for multiplayer and to find devices."
# The Epic stand-in (step 6c): a 64-bit Windows program a launcher starts in front of a game that refuses to start
# unless EpicGamesLauncher.exe started it. Its source is this repository's; it links nothing but kernel32.
EPIC_STANDIN = "share/mavrik/EpicGamesLauncher.exe"
EPIC_STANDIN_SOURCE = "tools/epicstandin.c"
EPIC_STANDIN_BUILD = ["x86_64-w64-mingw32-gcc", "-Os", "-s", "-nostdlib", "-ffreestanding", "-fno-stack-protector",
                      "-Wl,--entry=standin_main", "-Wl,--subsystem,console", "-Wl,--no-insert-timestamp"]
EPIC_STANDIN_LIBS = ["-lkernel32"]


def loader_bundle_plist(version, game_mode=True):
    """The loader bundle's Info.plist: the loader's own built-in keys (loader/wine_info.plist.in), its
    own identifier and name, and what macOS needs to give a full-screen game Game Mode. With game_mode
    False, the bundle without Game Mode: no GAME_MODE_KEYS and its own identifier, every other key the same."""
    info = {
        "CFBundleAllowMixedLocalizations": True,
        "CFBundleDevelopmentRegion": "English",
        "CFBundleExecutable": "wine",
        "CFBundleIdentifier": LOADER_BUNDLE_ID,
        "CFBundleInfoDictionaryVersion": "6.0",
        "CFBundleName": "mavrik",
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": version,
        "CFBundleVersion": version,
        "NSPrincipalClass": "WineApplication",
        # No Dock icon until the program shows a window (the Mac driver makes it a Dock app then).
        "LSUIElement": True,
        "LSApplicationCategoryType": "public.app-category.games",
        "LSSupportsGameMode": True,   # macOS 26 and later
        "GCSupportsGameMode": True,   # macOS 14 to 25
        "NSLocalNetworkUsageDescription": LOCAL_NETWORK_TEXT,
    }
    if not game_mode:
        info["CFBundleIdentifier"] = LOADER_BUNDLE_NO_GAME_MODE_ID
        for key in GAME_MODE_KEYS:
            del info[key]
    return info


def run(cmd, **kw):
    print("+ " + " ".join(cmd), flush=True)
    return subprocess.run(cmd, check=True, **kw)


def out(cmd):
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def is_macho(path):
    if os.path.islink(path) or not os.path.isfile(path):
        return False
    with open(path, "rb") as f:
        return f.read(4) in MACHO_MAGICS


def load_commands(path):
    """Returns (id, [loads], [rpaths]) for an x86_64 Mach-O file."""
    text = out(["otool", "-l", path])
    ident, loads, rpaths = None, [], []
    cmd = None
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("cmd "):
            cmd = s.split()[1]
        elif s.startswith("name ") and cmd in ("LC_LOAD_DYLIB", "LC_LOAD_WEAK_DYLIB", "LC_REEXPORT_DYLIB",
                                                "LC_LAZY_LOAD_DYLIB", "LC_LOAD_UPWARD_DYLIB", "LC_ID_DYLIB"):
            name = s[5:].rsplit(" (offset", 1)[0]
            if cmd == "LC_ID_DYLIB":
                ident = name
            else:
                loads.append(name)
        elif s.startswith("path ") and cmd == "LC_RPATH":
            rpaths.append(s[5:].rsplit(" (offset", 1)[0])
    return ident, loads, rpaths


def walk_files(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in sorted(filenames):
            yield os.path.join(dirpath, name)
        for name in dirnames:
            p = os.path.join(dirpath, name)
            if os.path.islink(p):
                yield p


class Assembler:
    def __init__(self, work, engine):
        self.work = os.path.abspath(work)
        self.engine = os.path.abspath(engine)
        self.paths = json.load(open(os.path.join(self.work, "downloads", "paths.json")))
        self.inputs = json.load(open(open(os.path.join(self.work, "inputs.path")).read().strip()))
        self.deps = os.path.join(self.work, "deps")
        self.gst = open(os.path.join(self.work, "gst-root.path")).read().strip()
        self.contrib = {}
        self.untouched = set()  # files shipped exactly as their pinned archive has them

    def rel(self, path):
        return os.path.relpath(path, self.engine)

    def mark(self, path, component):
        self.contrib[self.rel(path)] = component

    # 1
    def move_install(self):
        src = os.path.join(self.work, "wine-install", "opt", "mavrik-engine")
        if os.path.exists(self.engine):
            sys.exit(f"{self.engine} already exists")
        if subprocess.run(["cp", "-c", "-R", "-p", src, self.engine], capture_output=True).returncode:
            shutil.rmtree(self.engine, ignore_errors=True)
            shutil.copytree(src, self.engine, symlinks=True)
        for p in walk_files(self.engine):
            self.mark(p, "wine")
        bindir = os.path.join(self.engine, "bin")
        os.makedirs(bindir, exist_ok=True)
        loader = os.path.join(self.engine, "lib", "wine", "x86_64-unix", "wine")
        wine = os.path.join(bindir, "wine")
        if not os.path.lexists(wine):
            if not os.path.isfile(loader):
                sys.exit("no Wine loader in bin/ or lib/wine/x86_64-unix/")
            os.symlink("../lib/wine/x86_64-unix/wine", wine)
            self.mark(wine, "wine")
        if not os.path.exists(os.path.join(bindir, "wineserver")):
            sys.exit("no bin/wineserver")
        print("bin/:", sorted(os.listdir(bindir)))

    # 2
    def strip(self):
        def total():  # file sizes, not disk blocks: a clone and a rewritten file use blocks differently
            return sum(os.path.getsize(p) for p in walk_files(self.engine) if os.path.isfile(p) and not os.path.islink(p))
        before = total()
        for arch, tool in (("i386-windows", "i686-w64-mingw32-strip"), ("x86_64-windows", "x86_64-w64-mingw32-strip")):
            d = os.path.join(self.engine, "lib", "wine", arch)
            for a in [p for p in walk_files(d) if p.endswith(".a")]:
                os.remove(a)
                self.contrib.pop(self.rel(a), None)
            files = [p for p in walk_files(d) if os.path.isfile(p) and not os.path.islink(p)]
            for i in range(0, len(files), 200):
                subprocess.run([tool, "--strip-debug"] + files[i:i + 200], capture_output=True)
        unix = [p for p in walk_files(os.path.join(self.engine, "lib", "wine", "x86_64-unix")) if is_macho(p)]
        unix += [p for p in walk_files(os.path.join(self.engine, "bin")) if is_macho(p)]
        for p in unix:
            run(["strip", "-x", "-S", p], capture_output=True)
        after = total()
        print(f"stripped: {before / 1e6:.1f} MB -> {after / 1e6:.1f} MB")

    # 3
    def addons(self):
        mono_v = self.inputs["inputs"]["wine-mono"]["version"]
        gecko_v = self.inputs["inputs"]["wine-gecko-x86"]["version"]
        share = os.path.join(self.engine, "share", "wine")
        for key, sub, want in (("wine-mono", "mono", f"wine-mono-{mono_v}"),
                               ("wine-gecko-x86", "gecko", f"wine-gecko-{gecko_v}-x86"),
                               ("wine-gecko-x86_64", "gecko", f"wine-gecko-{gecko_v}-x86_64")):
            dest = os.path.join(share, sub)
            os.makedirs(dest, exist_ok=True)
            with tarfile.open(self.paths[key]) as t:
                for m in t.getmembers():
                    if m.name.startswith("/") or ".." in m.name.split("/"):
                        sys.exit(f"{key}: unsafe entry {m.name}")
                t.extractall(dest, filter="tar")
            top = os.path.join(dest, want)
            if not os.path.isdir(top):
                sys.exit(f"{key}: expected {want} in {dest}, found {os.listdir(dest)}")
            self.resolve_links(key, top)
            for p in walk_files(top):
                self.mark(p, key.replace("-x86_64", "").replace("-x86", ""))
            print(f"{key}: {want}")

    @staticmethod
    def resolve_links(key, top):
        """Replaces each symbolic link in an addon's tree with a copy of the file it points to: the engine
        archive holds plain files and folders only (tarcheck.py). Wine Mono 11 links assemblies from its GAC
        into lib/mono/4.5 and other folders. A link that leaves the tree or names no file stops the build."""
        root = os.path.realpath(top)
        links = [p for p in walk_files(top) if os.path.islink(p)]
        for p in links:
            target = os.path.realpath(p)
            if not target.startswith(root + os.sep) or not os.path.isfile(target):
                sys.exit(f"{key}: {os.path.relpath(p, top)} links to {os.readlink(p)}, which is no file inside {os.path.basename(top)}")
            os.remove(p)
            shutil.copyfile(target, p)
            shutil.copymode(target, p)
        if links:
            print(f"{key}: {len(links)} links replaced by copies of their files")

    # 4
    def unix_libraries(self):
        config = open(os.path.join(self.work, "wine-install", ".build", "config.h")).read()
        sonames = {}
        for line in config.splitlines():
            if line.startswith("#define SONAME_"):
                parts = line.split(None, 2)
                sonames[parts[1]] = parts[2].strip().strip('"')
        print("Wine opens these by name:", sonames)
        libdir = os.path.join(self.engine, "lib")
        os.makedirs(libdir, exist_ok=True)
        # MoltenVK, thinned to the engine's architecture.
        member = "MoltenVK/MoltenVK/dynamic/dylib/macOS/libMoltenVK.dylib"
        dest = os.path.join(libdir, "libMoltenVK.dylib")
        with tempfile.TemporaryDirectory(prefix="moltenvk-") as mvk:
            run(["tar", "-xf", self.paths["moltenvk"], "-C", mvk, member, "MoltenVK/LICENSE"])
            run(["lipo", "-thin", "x86_64", os.path.join(mvk, member), "-output", dest])
            os.makedirs(os.path.join(self.work, "notices"), exist_ok=True)
            shutil.copy(os.path.join(mvk, "MoltenVK", "LICENSE"), os.path.join(self.work, "notices", "MoltenVK-LICENSE"))
        os.chmod(dest, 0o644)
        self.mark(dest, "moltenvk")
        for define, name in sorted(sonames.items()):
            if name == "libMoltenVK.dylib":
                continue
            if define in NOT_CARRIED:
                print(f"{define} ({name}): not carried; Wine opens it only if the Mac has it")
                continue
            if "/" in name:
                sys.exit(f"{define} is a path ({name}); Wine must open its libraries by name")
            if not os.path.exists(os.path.join(self.deps, "lib", name)):
                sys.exit(f"{define} names {name}, which none of our own builds provides")
            self.bundle(name)
            for opened, carried_as in OPENED_BY.get(name, []):
                self.bundle(opened, carried_as)

    def bundle(self, name, carried_as=None):
        libdir = os.path.join(self.engine, "lib")
        dest = os.path.join(libdir, carried_as or name)
        if os.path.exists(dest):
            return
        src = os.path.realpath(os.path.join(self.deps, "lib", name))
        shutil.copyfile(src, dest)
        os.chmod(dest, 0o644)
        # Our own builds keep a debug map naming every object file's build path; it goes.
        run(["strip", "-x", "-S", dest], capture_output=True)
        if carried_as:
            run(["install_name_tool", "-id", "@rpath/" + carried_as, dest], capture_output=True)
        run(["codesign", "-f", "-s", "-", dest], capture_output=True)
        self.mark(dest, self.component_of(name))
        _, loads, _ = load_commands(dest)
        for load in loads:
            base = os.path.basename(load)
            if load.startswith(SYSTEM_PREFIXES):
                continue
            if load.startswith(self.deps) or (load.startswith("@rpath/") and os.path.exists(os.path.join(self.deps, "lib", base))):
                if base != name:
                    self.bundle(base)
                continue
            if load.startswith("@"):
                continue
            sys.exit(f"{name} links {load}, which is outside the engine and outside macOS")

    @staticmethod
    def component_of(name):
        for prefix, comp in (("libgmp", "gmp"), ("libnettle", "nettle"), ("libhogweed", "nettle"),
                             ("libgnutls", "gnutls"), ("libfreetype", "freetype"), ("libSDL2", "sdl2-compat"),
                             ("libSDL3", "sdl3")):
            if name.startswith(prefix):
                return comp
        sys.exit(f"no component is known for {name}; add it to assemble.py and NOTICE.md")

    # 5
    def media(self):
        listing = os.path.join(self.work, "media.tsv")
        run(["bash", os.path.join(os.path.dirname(__file__), "make-media-component.sh"),
             "--from", os.path.join(self.gst, "lib"),
             "--version", self.inputs["inputs"]["gstreamer-runtime"]["version"],
             "--notices", os.path.join(self.work, "media-notices"),
             "--dest", self.engine, "--list", listing])
        for line in open(listing):
            path, licence, project, _ = line.rstrip("\n").split("\t")
            self.contrib[path] = "media:" + project

    # 6
    def dxmt(self):
        pin = self.inputs["inputs"]["dxmt-source"]
        root = os.path.join(self.work, "dxmt-install")
        record = json.load(open(os.path.join(root, ".build", "dxmt.json")))
        if record["commit"] != pin["commit"] or sorted(record["files"]) != sorted(pin["files"]):
            sys.exit(f"WORK/dxmt-install was built from DXMT {record['commit']}, not the pinned {pin['commit']}")
        for entry in pin["files"]:
            src = os.path.join(root, entry)
            size = os.path.getsize(src)
            if sha256(src) != record["files"][entry]:
                sys.exit(f"DXMT {entry} is not the file build-dxmt.sh recorded")
            dest = os.path.join(self.engine, "lib", "wine", entry)
            mode = (os.stat(dest).st_mode & 0o777) if os.path.exists(dest) else 0o644
            if os.path.lexists(dest):
                os.remove(dest)
            shutil.copyfile(src, dest)
            os.chmod(dest, mode)
            self.mark(dest, "dxmt")
            self.untouched.add(self.rel(dest))
            print(f"DXMT {entry}: {size} bytes, {record['version_string']}")

    # 6b
    def fonts(self):
        pin = self.inputs["inputs"]["liberation-fonts"]
        dest = os.path.join(self.engine, "share", "wine", "fonts")
        with tempfile.TemporaryDirectory(prefix="fonts-") as tmp:
            with tarfile.open(self.paths["liberation-fonts"]) as t:
                t.extractall(tmp, filter="tar")
            for name, size in pin["files"].items():
                src = os.path.join(tmp, pin["root"], name)
                if os.path.getsize(src) != size:
                    sys.exit(f"Liberation {name}: {os.path.getsize(src)} bytes, pinned {size}")
                target = os.path.join(dest, name)
                if os.path.lexists(target):
                    sys.exit(f"share/wine/fonts/{name} is already there; Wine's own fonts must not be replaced")
                shutil.copyfile(src, target)
                os.chmod(target, 0o644)
                self.mark(target, "liberation-fonts")
                self.untouched.add(self.rel(target))
                print(f"Liberation {name}: {size} bytes")

    # 6c
    def epic_standin(self):
        repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        dest = os.path.join(self.engine, EPIC_STANDIN)
        if os.path.lexists(dest):
            sys.exit(f"{EPIC_STANDIN} is already there")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        run(EPIC_STANDIN_BUILD + ["-o", dest, os.path.join(repo, EPIC_STANDIN_SOURCE)] + EPIC_STANDIN_LIBS)
        os.chmod(dest, 0o644)
        self.mark(dest, "mavrik-engine")
        print(f"{EPIC_STANDIN}: {os.path.getsize(dest)} bytes, sha256 {sha256(dest)}")

    # 7
    def fix_load_paths(self):
        libdir = os.path.join(self.engine, "lib")
        unixdir = os.path.join(self.engine, "lib", "wine", "x86_64-unix")
        changed = 0
        for path in walk_files(self.engine):
            if not is_macho(path) or self.rel(path) in self.untouched:
                continue
            archs = out(["lipo", "-archs", path]).split()
            if archs != ["x86_64"]:
                sys.exit(f"{self.rel(path)} is {archs}, not x86_64 only")
            ident, loads, rpaths = load_commands(path)
            args = []
            if ident and ident.startswith("/") and not ident.startswith(SYSTEM_PREFIXES):
                args += ["-id", "@rpath/" + os.path.basename(ident)]
            here = os.path.dirname(path)
            for load in loads:
                if not load.startswith("/") or load.startswith(SYSTEM_PREFIXES):
                    continue
                base = os.path.basename(load)
                if not os.path.exists(os.path.join(libdir, base)):
                    sys.exit(f"{self.rel(path)} links {load}, which the engine does not carry")
                rel = os.path.relpath(libdir, here)
                args += ["-change", load, "@loader_path/" + base if rel == "." else f"@loader_path/{rel}/{base}"]
            for rp in rpaths:
                if rp.startswith("/"):
                    args += ["-delete_rpath", rp]
            if os.path.dirname(path) == unixdir and path.endswith(".so") and "@loader_path/../../" not in rpaths:
                args += ["-add_rpath", "@loader_path/../../"]
            if args:
                os.chmod(path, os.stat(path).st_mode | 0o200)
                run(["install_name_tool"] + args + [path], capture_output=True)
                run(["codesign", "-f", "-s", "-", path], capture_output=True)
                changed += 1
        print(f"load paths rewritten in {changed} files")

    # 8
    def loader_bundle(self):
        loader = os.path.join(self.engine, "lib", "wine", "x86_64-unix", "wine")
        version = open(os.path.join(self.work, "wine-src", "VERSION")).read().strip().replace("Wine version ", "")
        for rel, rel_exe, game_mode in ((LOADER_BUNDLE, LOADER_BUNDLE_EXE, True),
                                        (LOADER_BUNDLE_NO_GAME_MODE, LOADER_BUNDLE_NO_GAME_MODE_EXE, False)):
            bundle = os.path.join(self.engine, rel)
            exe = os.path.join(self.engine, rel_exe)
            if os.path.lexists(bundle):
                sys.exit(f"{rel} is already there")
            os.makedirs(os.path.dirname(exe))
            shutil.copyfile(loader, exe)
            shutil.copymode(loader, exe)
            info = loader_bundle_plist(version, game_mode)
            with open(os.path.join(bundle, "Contents", "Info.plist"), "wb") as f:
                plistlib.dump(info, f)
            run(["codesign", "-f", "-s", "-", bundle], capture_output=True)
            run(["codesign", "--verify", "--strict", bundle], capture_output=True)
            for p in walk_files(bundle):
                self.mark(p, "wine" if p == exe else "mavrik-engine")
            print(f"{rel}: {info['CFBundleIdentifier']}, the loader signed in it")

    def write(self):
        json.dump(self.contrib, open(os.path.join(self.work, "contributions.json"), "w"), indent=1, sort_keys=True)
        print(f"{len(self.contrib)} files recorded")


def main(argv):
    if len(argv) != 3:
        sys.exit(__doc__)
    a = Assembler(argv[1], argv[2])
    a.move_install()
    a.strip()
    a.addons()
    a.unix_libraries()
    a.media()
    a.dxmt()
    a.fonts()
    a.epic_standin()
    a.fix_load_paths()
    a.loader_bundle()
    a.write()


if __name__ == "__main__":
    main(sys.argv)
