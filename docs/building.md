# Building

## Requirements

- Xcode 27.2 with the Metal Toolchain (`xcodebuild -downloadComponent MetalToolchain`)
- `brew install bison mingw-w64 cmake pkg-config`
- Rosetta 2 on Apple silicon

## Build

```sh
make          # build the engine into work/out
make check    # run the tests
make dist     # create the release archive
```

| Variable | Effect |
|---|---|
| `WORK` | Build directory. The default is `work` |
| `JOBS` | Number of parallel jobs |
| `FRESH=1` | Rebuilds everything instead of reusing finished steps |

The Steam bridge is built afterwards from the same directory. See [bridge](../bridge/README.md).

## Sources

[inputs.json](../inputs.json) lists every download with its size and SHA-256. The build stops if a file doesn't match.
[NOTICE.md](../NOTICE.md) lists the version and license of each component.

## Tests

`make check` verifies the finished engine and runs small Windows programs in it. They cover graphics, Vulkan, video, fonts,
controllers, TLS and the Steam loader. Some open windows, so run it in a logged-in session. Results are written to
`work/gates`.

It then repeats the tests against deliberately broken copies of the engine, to confirm that each one can fail.

## Build notes

- The Unix libraries are x86_64 only. CrossOver's Metal support in the Mac driver isn't available on arm64.
- Use mingw-w64 GCC for the Windows libraries. llvm-mingw builds break Steam sign-in.
- Don't pass `--with-opengl`. Configure then requires EGL, which macOS doesn't have.
- `pipe2` is disabled because it is only available from macOS 27.

## Releases

Engine releases are tagged `<Wine version>-cx<CrossOver version>-r<revision>`. Each one includes the source archives
of its LGPL and MPL components, and the patches and scripts from this repository.
