#!/bin/bash
# build-moltenvk.sh WORK
#
# Builds libMoltenVK.dylib (x86_64) from the pinned source with this repository's patches, into
# WORK/moltenvk-install, as MoltenVK's own fetchDependencies and "make macos" do, without the network:
#   1. The source unpacked (moltenvk/make-source.sh packs it with its libraries), moltenvk/patches applied
#      to MoltenVK and moltenvk/patches/spirv-cross to SPIRV-Cross (no fuzz, no offset; any other result
#      stops the build).
#   2. MoltenVK compiles its git revision in, and saves it with every pipeline cache: a cache from another
#      revision is not used. The archive has no .git (git would answer for the repository around WORK), so
#      its script gets a hash of the commit and every patch instead, and a changed patch never meets an
#      older build's cache.
#   3. SPIRV-Cross and SPIRV-Tools, then MoltenVK, with the pinned Xcode, for the engine's macOS target.
# Called by build.sh after the toolchain step (DEVELOPER_DIR already set). A finished WORK/moltenvk-install
# holds the build's key in .stamp and is skipped by the next build with the same key.
# WORK/moltenvk-install/.build holds the record (moltenvk.json) and the Vulkan headers the vulkan gate uses.
# This script deletes nothing: each build has a new folder WORK/moltenvk-build.*, about 500 MB, which stays,
# and an install with another key is moved into it.
set -euo pipefail

[ $# -eq 1 ] || { sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
REPO="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(cd "$1" && pwd)"
S="$REPO/scripts"
INPUTS="$(cat "$WORK/inputs.path")"
pin() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["inputs"]["moltenvk-source"][sys.argv[2]])' "$INPUTS" "$1"; }
key="$(python3 "$S/buildinfo.py" keys "$INPUTS" | sed -n 's/^moltenvk=//p')"
[ -n "$key" ] || { echo "::error::buildinfo.py gave no key for MoltenVK"; exit 1; }
I="$WORK/moltenvk-install"
if [ -z "${FRESH:-}" ] && [ -f "$I/.stamp" ] && [ "$(cat "$I/.stamp")" = "$key" ]; then
    echo "MoltenVK: already built for $key"
    exit 0
fi

echo "::group::MoltenVK $(pin version)"
B="$(mktemp -d "$WORK/moltenvk-build.XXXXXX")"
NEW="$B/install"
mkdir -p "$B/src" "$NEW/.build"
tar -xzf "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["moltenvk-source"])' "$WORK/downloads/paths.json")" -C "$B/src"
D="$B/src/$(pin root)"
[ -d "$D/MoltenVKPackaging.xcodeproj" ] || { echo "::error::no MoltenVKPackaging.xcodeproj in the MoltenVK source at $D"; exit 1; }

apply() {  # apply FOLDER TREE: every patch of FOLDER, in order
    local p log
    for p in "$1"/*.patch; do
        [ -e "$p" ] || continue
        echo "applying $(basename "$p")"
        if ! log="$(patch -d "$2" -p1 --forward --batch --fuzz=0 --no-backup-if-mismatch < "$p")"; then
            echo "$log"; echo "::error::$(basename "$p") does not apply cleanly"; exit 1
        fi
        echo "$log"
        if echo "$log" | grep -qi 'offset'; then
            echo "::error::$(basename "$p") applies only at an offset; regenerate it against $(pin commit)"; exit 1
        fi
    done
}
apply "$REPO/moltenvk/patches" "$D"
apply "$REPO/moltenvk/patches/spirv-cross" "$D/External/SPIRV-Cross"

revision="$( { pin commit; cat "$REPO"/moltenvk/patches/*.patch "$REPO"/moltenvk/patches/spirv-cross/*.patch; } | shasum -a 256 | cut -c1-40)"
gen="$D/Scripts/gen_moltenvk_rev_hdr.sh"
[ "$(grep -c '^MVK_GIT_REV=$(git rev-parse HEAD)$' "$gen")" = 1 ] || { echo "::error::$gen does not ask git for the revision as expected"; exit 1; }
sed -i '' "s/^MVK_GIT_REV=.*/MVK_GIT_REV=$revision/" "$gen"
cat > "$B/engine.xcconfig" <<EOF
ARCHS = x86_64
ONLY_ACTIVE_ARCH = NO
MACOSX_DEPLOYMENT_TARGET = $MACOSX_DEPLOYMENT_TARGET
EOF

(
    cd "$D"
    export XCODE_XCCONFIG_FILE="$B/engine.xcconfig"
    # The headers SPIRV-Tools generates, as MoltenVK ships them for its own builds.
    unzip -o -q -d External/SPIRV-Tools Templates/spirv-tools/build.zip
    SKIP_PACKAGING=Y xcodebuild build -quiet -project ExternalDependencies.xcodeproj -scheme ExternalDependencies-macOS \
        -destination generic/platform=macOS -configuration Release -derivedDataPath External/build/Intermediates/macOS
    # The packaging steps fetchDependencies ends with; they read these three variables.
    PROJECT_DIR=. CONFIGURATION=Release SKIP_PACKAGING="" \
        bash -c '. ./Scripts/create_ext_lib_xcframeworks.sh; . ./Scripts/package_ext_libs_finish.sh'
    xcodebuild build -quiet -project MoltenVKPackaging.xcodeproj -scheme "MoltenVK Package (macOS only)" \
        -destination generic/platform=macOS -configuration Release -derivedDataPath "$B/DerivedData"
)
cp "$D/Package/Release/MoltenVK/dynamic/dylib/macOS/libMoltenVK.dylib" "$NEW/libMoltenVK.dylib"
cp "$D/LICENSE" "$NEW/.build/LICENSE"
cp -R "$D/External/Vulkan-Headers/include" "$NEW/.build/include"
grep -q "\"$revision\"" "$B/DerivedData/Build/Products/Release/mvkGitRevDerived.h" || { echo "::error::MoltenVK was not built as revision $revision"; exit 1; }
python3 - "$INPUTS" "$REPO" "$NEW" "$revision" "$MACOSX_DEPLOYMENT_TARGET" <<'EOF'
import hashlib, json, os, subprocess, sys
inputs, repo, inst, revision, target = sys.argv[1:]
sys.path.insert(0, os.path.join(repo, "scripts"))
from buildinfo import moltenvk_patches
pin = json.load(open(inputs))["inputs"]["moltenvk-source"]
record = {
    "commit": pin["commit"],
    "revision": revision,
    "source": {"url": pin["url"], "sha256": pin["sha256"]},
    "patches": moltenvk_patches(),
    "file": hashlib.sha256(open(os.path.join(inst, "libMoltenVK.dylib"), "rb").read()).hexdigest(),
    "deployment_target": target,
    "xcode": " ".join(subprocess.run(["xcodebuild", "-version"], capture_output=True, text=True).stdout.split()),
}
json.dump(record, open(os.path.join(inst, ".build", "moltenvk.json"), "w"), indent=2)
print(json.dumps(record, indent=2))
EOF
echo "$key" > "$NEW/.stamp"
[ ! -e "$I" ] || mv "$I" "$B/install-before"
mv "$NEW" "$I"
echo "the build folder stays: $B ($(du -sh "$B" | cut -f1))"
echo "::endgroup::"
