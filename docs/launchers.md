# Integrating the engine

This page is for programs that start the engine themselves. Mavrik uses the same interface.

## Archive layout

| Path | Contents |
|---|---|
| `bin/` | `wine` and `wineserver` |
| `lib/wine/` | Windows and Unix libraries |
| `lib/` | MoltenVK, GnuTLS, FreeType, SDL and media libraries |
| `lib/gstreamer-1.0/` | GStreamer plugins |
| `share/wine/` | Wine data, Wine Mono, Wine Gecko and fonts |
| `share/mavrik/` | Epic Games Launcher replacement |
| `licences/` | License texts, and the component each file belongs to |
| `build-info.json` | Sources, patches and tools used for the build |

The folder is relocatable and loads no libraries from outside itself and macOS.

## Environment variables

Set these for the first Wine process in a prefix. Its child processes inherit them.

| Variable | Effect |
|---|---|
| `WINEARCH=wow64` | Runs 32-bit programs directly, without going through `start.exe` |
| `WINEMSYNC=1` | Enables MSync |
| `WINEPRELOADERAPPNAME` | Name shown in the Dock, the menu bar and the app switcher, up to 31 bytes |
| `WINEDLLPATH_PREPEND` | Directories searched before the built-in DLLs |
| `MAVRIK_PREPEND_SKIP` | Programs that ignore `WINEDLLPATH_PREPEND`, separated by `;`. Entries are file names or the end of a Windows path |
| `MAVRIK_GAME_MODE=0` | Turns off Game Mode |
| `MAVRIK_X86_CPU=1` | Under Rosetta, shows a program the processor flags for CLFLUSHOPT, CLWB and RDPID, and makes the breakpoints a thread sets on itself (Dr0 to Dr3) work. Some copy protection needs them. Leave it off for other programs: code on the same page as a breakpoint runs very slowly. The log says whether the flags are on, and names a program that sets such a breakpoint while this is off |
| `MAVRIK_PAD_HIDRAW=1` | Uses raw HID for PlayStation controllers |
| `MAVRIK_PAD_SYSTEM_GESTURES=1` | Leaves the Home and Share buttons to macOS |
| `GST_REGISTRY_1_0` | GStreamer plugin cache. Set it to a file of your own to avoid sharing the user's |
| `PROTON_DISABLE_LSTEAMCLIENT=1` | Turns off the Steam bridge. Required to run the Windows Steam client |

## Registry values

In `HKCU\Software\Wine\Mac Driver`:

| Value | Default | Effect |
|---|---|---|
| `FitBelowNotch` | `n` | Keeps full-screen windows below the camera housing |
| `RawMouseInput` | `y` | Delivers unaccelerated mouse movement while a game captures the pointer |

Elsewhere:

| Key | Value | Effect |
|---|---|---|
| `HKCU\Software\Wine\AppDefaults\<program>.exe` | `CommandLineAppend` | Options added to the program's command line when another process starts it |
| `HKCU\Software\Wine\WineDbg` | `ShowCrashDialog` | Set to 0 to hide Wine's crash dialog |

## D3DMetal

Add the directory that holds D3DMetal's Windows libraries to `WINEDLLPATH_PREPEND`. D3DMetal has no Direct2D support,
so list any launcher that draws with Direct2D in `MAVRIK_PREPEND_SKIP`.

## Steam

Games that use the Steam API need the Steam bridge, which is a [separate archive](../bridge/README.md). Copy its
`lib/wine` into the engine's. The Steam app for Mac must be running and signed in.

## Epic Games

Some games only start when their parent process is `EpicGamesLauncher.exe`. Start them through the replacement in
`share/mavrik`:

```sh
wine share/mavrik/EpicGamesLauncher.exe game.exe [arguments]
```

It passes the arguments on unchanged, waits for the game, and returns its exit code.
