# Credits

Mavrik Engine is based on [Wine](https://www.winehq.org) and on the Wine sources CodeWeavers publishes with CrossOver.
Each patch names its author.

## Code

| Project | Used for |
|---|---|
| [highball-engine](https://github.com/gauthierpiarrette/highball-engine) | Wine patches by Gauthier Piarrette, Alexander Theißen, Andrii Rozhanskyi, Tx and prsloan, and the structure of the build |
| [Proton](https://github.com/ValveSoftware/Proton) | The Steam bridge and its loader support, video and app package patches |
| [neutron](https://github.com/fourlexboehm/neutron) | Controller and Game Mode support, and the controller test program |
| [athei/wine](https://github.com/athei/wine) | Socket and controller patches by Alexander Theißen |
| [winecx-gptk](https://github.com/frankea/winecx-gptk) | An MSync patch by Adam Franke, and the approach to testing a finished engine |
| [Recall](https://github.com/AsherJN/recall) | The design of raw mouse input, by Josh Nelson |
| [MetalHorizon](https://github.com/alexandreunitypro/MetalHorizon-FH6-Mac-Launcher) | The WinHTTP WebSocket fix, by Alexandre |
| [MacGameFix](https://github.com/MathiasKowoll/MacGameFix) | Two ntdll patches for copy protection under Rosetta, by Hrava and Mathias Kowoll |
| [MoltenVK, Aarav Rai](https://github.com/KhronosGroup/MoltenVK/pull/2904) | Pipeline cache data without asking its size first |
| [alexdremov/MoltenVK](https://github.com/alexdremov/MoltenVK) | The approach behind accepting undescribed attributes and floats in integer attachments |
| [MacPorts](https://www.macports.org) | `WINEDLLPATH_PREPEND`, from the game-porting-toolkit port |
| Wine merge request [11880](https://gitlab.winehq.org/wine/wine/-/merge_requests/11880) | The transparent cursor, by Elvin Hayatov |

## Reference

These projects informed the design of parts of the engine:

- Chromium, Firefox and WebKit: process names in the Dock
- DXVK: frame latency
- [Gcenx's Wine builds](https://github.com/Gcenx/macOS_Wine_builds): build configuration for macOS
- [heroic-epic-integration](https://github.com/BananaWorks07/heroic-epic-integration) by Etaash Mathamsetty: the Epic
  Games Launcher replacement
- Ivo Ivanov, in Wine bug [60322](https://bugs.winehq.org/show_bug.cgi?id=60322): local host names
- [NotProton](https://github.com/NotProtonNot/NotProton): the Steam bridge on macOS
- OpenAL Soft: following the default audio device
- SDL and VLC: full-screen windows on macOS
- yabai: detecting Mission Control

## Components

Mavrik Engine includes DXMT, MoltenVK, GStreamer, FFmpeg, GnuTLS, FreeType, SDL, Wine Mono, Wine Gecko and the
Liberation fonts. [NOTICE.md](NOTICE.md) has the full list.
