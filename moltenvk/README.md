# MoltenVK

Mavrik Engine builds [MoltenVK](https://github.com/KhronosGroup/MoltenVK) from source, with these patches applied in order:

| Patch | Change | Origin |
|---|---|---|
| [0001](patches/0001-pipeline-cache-data-without-asking-its-size-first.patch) | Fix pipeline cache data retrieval and tolerate invalid initial data | Aarav Rai, [pull request 2904](https://github.com/KhronosGroup/MoltenVK/pull/2904) |
| [0002](patches/0002-descriptor-set-layouts-within-the-update-after-bind-limits.patch) | Support descriptor set layouts within the update-after-bind limits | Mavrik |
| [0003](patches/0003-pipelines-whose-shaders-do-not-match-their-state.patch) | Create pipelines whose shaders do not match their state | Mavrik, after [alexdremov/MoltenVK](https://github.com/alexdremov/MoltenVK) |
| [0004](patches/0004-compress-the-shader-sources-kept-for-the-pipeline-cache.patch) | Compress the shader sources kept for the pipeline cache by default | Mavrik |

and this one to [SPIRV-Cross](https://github.com/KhronosGroup/SPIRV-Cross), its shader converter:

| Patch | Change | Origin |
|---|---|---|
| [0001](patches/spirv-cross/0001-outputs-that-only-the-next-stage-declares.patch) | MSL: Add the outputs that only the next stage declares | Mavrik, after [pull request 2639](https://github.com/KhronosGroup/SPIRV-Cross/pull/2639) |

[build-moltenvk.sh](../scripts/build-moltenvk.sh) follows MoltenVK's own release build, for x86_64 only. The commit and
the libraries it is built from are pinned in [inputs.json](../inputs.json).

## Source archive

[make-source.sh](make-source.sh) packs MoltenVK with cereal, Vulkan-Headers, SPIRV-Cross, SPIRV-Tools and SPIRV-Headers,
which GitHub's own archives leave out.
