<img src="docs/images/banner.png" alt="Mavrik" width="100%">

# Mavrik Engine

Mavrik Engine is the Wine-based compatibility layer that [Mavrik](https://getmavrik.app) uses to run Windows
games on macOS. It extends Wine's macOS driver, audio and input code for full-screen games, and integrates Metal
implementations of Direct3D.

The current version is based on Wine 11.0, from the CrossOver 26.3 sources.

## Graphics

| API | Implementation |
|---|---|
| Direct3D 12 | D3DMetal (not included) |
| Direct3D 10 and 11, 64-bit | [DXMT](https://github.com/3Shain/dxmt) |
| Direct3D 9 and earlier, and 32-bit Direct3D 10 and 11 | WineD3D on OpenGL |
| Vulkan | [MoltenVK](https://github.com/KhronosGroup/MoltenVK) |

## Requirements

- macOS 26 or later
- Rosetta 2 on Apple silicon

## Usage

Mavrik installs and updates the engine automatically. To use it on its own, download the archive from
[Releases](https://github.com/camsteinberg/mavrik-engine/releases/latest) and run:

```sh
tar -xf mavrik-engine-*.tar.xz && cd mavrik-engine-*/
export WINEPREFIX="$HOME/prefix" WINEARCH=wow64 WINEMSYNC=1
./bin/wine game.exe
```

## Configuration

| Environment variable | Effect |
|---|---|
| `WINEMSYNC=1` | Enables MSync, Mach-based thread synchronization |
| `WINEDLLPATH_PREPEND` | Directories searched before the built-in DLLs, for example to load D3DMetal |
| `WINEPRELOADERAPPNAME` | Name shown in the Dock and the menu bar |
| `MAVRIK_GAME_MODE=0` | Turns off macOS Game Mode |

See [docs/launchers.md](docs/launchers.md) for all options, and for Steam and Epic Games support.

## Building

Install the tools listed in [docs/building.md](docs/building.md), then run:

```sh
make
make check
```

The engine is written to `work/out`. The changes to each component are in [patches](patches/README.md),
[dxmt](dxmt/README.md), [moltenvk](moltenvk/README.md) and [bridge](bridge/README.md).

## Reporting issues

Use the [issue tracker](https://github.com/camsteinberg/mavrik-engine/issues) for games that fail or misbehave.
Do not report problems with this build to WineHQ, CodeWeavers or DXMT. Security issues are covered in
[SECURITY.md](SECURITY.md).

## License

Mavrik Engine is licensed under the [LGPL 2.1 or later](LICENSE). The Steam bridge includes code under
[Valve's licenses](bridge/README.md#license). Third-party components are listed in [NOTICE.md](NOTICE.md), and
contributors in [CREDITS.md](CREDITS.md).

CrossOver is a trademark of CodeWeavers. D3DMetal is distributed separately under Apple's license. This project
is not affiliated with either company.
