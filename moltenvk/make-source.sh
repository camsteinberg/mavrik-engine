#!/bin/bash
# make-source.sh SRC COMMIT OUT.tar.gz: MoltenVK at COMMIT with the libraries it is built from in External/, each at the
# commit COMMIT's ExternalRevisions/ records, from git objects only (no working tree, no .git), one top folder named
# moltenvk-<full commit>; gzip -n, so the same commits give the same bytes. SRC is a clone whose External/ holds the
# clones MoltenVK's own fetchDependencies makes. Vulkan-Tools and Volk are left out: only MoltenVK's demos use them.
set -euo pipefail
src=$1 commit=$2 out=$3
C=$(git -C "$src" rev-parse --verify "$commit^{commit}") N=moltenvk-$C
t=$(mktemp -d)  # about 60 MB, left in the temporary folder, which macOS clears
git -C "$src" archive --format=tar --prefix="$N/" "$C" > "$t/0.tar"
i=0 what="MoltenVK $C"
for lib in cereal Vulkan-Headers SPIRV-Cross SPIRV-Tools SPIRV-Headers; do
    rev=$(git -C "$src" show "$C:ExternalRevisions/${lib}_repo_revision" | tr -d '[:space:]')
    dir=External/$lib; [ $lib = SPIRV-Headers ] && dir=External/SPIRV-Tools/external/spirv-headers
    i=$((i + 1)) what="$what, $lib $rev"
    git -C "$src/$dir" archive --format=tar --prefix="$N/$dir/" "$rev" > "$t/$i.tar"
done
( cd "$t" && /usr/bin/tar -cf all.tar --format pax @0.tar @1.tar @2.tar @3.tar @4.tar @5.tar )
gzip -n -9 < "$t/all.tar" > "$out"
echo "$out: $what"
