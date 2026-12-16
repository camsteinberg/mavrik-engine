# Steam bridge

The Steam bridge connects Windows games bought on Steam to the Steam app for Mac. It contains Valve's `lsteamclient` and
`steam.exe` from [Proton](https://github.com/ValveSoftware/Proton), built for macOS. It is distributed separately from
the engine because of its license.

When a game loads `steamclient.dll`, the engine forwards its calls to `lsteamclient`, which passes them to the Steam app.

## Installation

Each archive works with one engine revision, which is part of its name. Copy its `lib/wine` into the engine's `lib/wine`.

## Patches

| Patch | Change |
|---|---|
| [0001](patches/0001-register-components.patch) | Add lsteamclient and steam.exe to Wine's build |
| [0002](patches/0002-lsteamclient-macos.patch) | Build lsteamclient on macOS, and support the Mac client's smaller set of exports |
| [0003](patches/0003-steam-helper-macos.patch) | Don't forward commands to a native `steam` executable |

## Building

Build the engine first, then run these in the same directory:

```sh
bash bridge/build.sh work
bash bridge/assemble.sh work
bash bridge/gates.sh work
bash bridge/pack.sh work
```

## License

- lsteamclient and the changes to it (`patches/0002-lsteamclient-macos.patch`) are under Valve's
  Steamworks SDK license, `lsteamclient/LICENSE` in Proton.
- `steam.exe` and its change (`patches/0003-steam-helper-macos.patch`) are BSD-3-Clause, Valve's
  (`LICENSE.proton`).
- Both carry Wine's start-up code, LGPL-2.1-or-later. Its source is the engine's.
- lsteamclient also compiles in Proton's `lsteamclient/cxx.h` (Copyright 2012 Piotr Caban for
  CodeWeavers), LGPL-2.1-or-later. Its source is in Proton's tarball.
- The scripts here, `inputs.json`, `tools/` and `patches/0001-register-components.patch` are
  LGPL-2.1-or-later, like the rest of this repository.
