#!/bin/bash
# make-shaders.sh: writes shaders.h from this folder's shaders (glslc, from brew install shaderc). Only needed when one changes.
set -euo pipefail
cd "$(dirname "$0")"
{
    echo "// Written by make-shaders.sh from the .vert and .frag files beside it."
    for f in *.vert *.frag; do
        echo "static const uint32_t ${f//./_}[] = {"; glslc -O0 -mfmt=num -o - "$f"; echo "};"
    done
} > shaders.h
