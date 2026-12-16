#!/bin/bash
# first-start.sh ENGINE
#
# The first thing every player's Mac asks of the engine: make a Windows folder, then run one Windows
# program in it. Run it on the oldest macOS the engine supports. An engine built with a newer SDK can
# call a system function an older macOS lacks, and then it crashes here and nowhere on the build Mac.
# The Mac display driver is off, so nothing needs a screen. ENGINE is an unpacked engine archive.
set -uo pipefail

ENGINE="$(cd "$1" && pwd -P)"
WORK="$(mktemp -d)"
PREFIX="$WORK/prefix"
LIMIT=300
mkdir -p "$PREFIX"
trap 'run "$ENGINE/bin/wineserver" -k >/dev/null 2>&1' EXIT

run() {
    env -i HOME="$HOME" PATH=/usr/bin:/bin:/usr/sbin:/sbin TMPDIR="$WORK" LANG=en_US.UTF-8 USER=player \
        WINEPREFIX="$PREFIX" WINEARCH=wow64 WINEMSYNC=1 WINEDEBUG=-all WINEDLLOVERRIDES=winemac.drv=d "$@"
}

step() {  # step NAME COMMAND...: runs it under LIMIT seconds and stops the script if it fails
    local name="$1" pid rc; shift
    run "$@" > "$WORK/out.txt" 2>&1 &
    pid=$!
    for _ in $(seq 1 "$LIMIT"); do kill -0 "$pid" 2>/dev/null || break; sleep 1; done
    if kill -0 "$pid" 2>/dev/null; then kill "$pid"; echo "FAIL $name: still running after $LIMIT s"; exit 1; fi
    wait "$pid"; rc=$?
    if [ "$rc" -ne 0 ]; then echo "FAIL $name: exit $rc"; tail -20 "$WORK/out.txt"; exit 1; fi
    echo "ok   $name"
}

echo "macOS $(sw_vers -productVersion), $(uname -m)"
step "make a Windows folder" "$ENGINE/bin/wine" wineboot --init --update
step "wait for it to settle" "$ENGINE/bin/wineserver" -w
[ -f "$PREFIX/system.reg" ] || { echo "FAIL no system.reg in the Windows folder"; exit 1; }
step "run a Windows program" "$ENGINE/bin/wine" cmd /c ver
tr -d '\r' < "$WORK/out.txt" | grep -q "Microsoft Windows" || { echo "FAIL cmd did not answer"; exit 1; }
echo "PASS"
