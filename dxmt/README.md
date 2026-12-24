# DXMT

Mavrik Engine builds [DXMT](https://github.com/3Shain/dxmt) from source, with these patches applied in order:

| Patch | Change |
|---|---|
| [0001](patches/0001-set-maximum-frame-latency-follows-dxgi.patch) | d3d11: Follow DXGI's rules for SetMaximumFrameLatency() |
| [0002](patches/0002-frame-latency-to-presentation.patch) | d3d11: Count the frame latency limit to presentation |
| [0003](patches/0003-sync-interval-in-refreshes-under-a-limit.patch) | d3d11: Count SyncInterval in display refreshes |
| [0004](patches/0004-nvapi-driver-version-names-the-full-adapter.patch) | nvapi: Report the full adapter name with the driver version |
| [0005](patches/0005-give-back-idle-copies-of-dynamic-resources.patch) | dxmt: Give back idle copies of dynamic buffers and textures |

[build-dxmt.sh](../scripts/build-dxmt.sh) follows DXMT's own release build. The commit and every build dependency are
pinned in [inputs.json](../inputs.json). Only the 64-bit libraries are built.

Games load DLSS through `nvngx.dll`, and NVIDIA's loader requires that file to have an embedded signature. The build
signs it with a temporary self-signed certificate, which is not a statement of trust.

## Source archives

Releases include the complete source of DXMT and of the Wine code it links:

- [make-source.sh](make-source.sh) packs DXMT with its submodules, which GitHub's own archives leave out.
- [make-winecrt0-source.sh](make-winecrt0-source.sh) packs the parts of Wine's `winecrt0` linked into `winemetal.dll`.
  [winecrt0-closure.py](winecrt0-closure.py) generates the file list.
