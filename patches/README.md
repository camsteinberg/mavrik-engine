# Wine patches

Applied in order to the Wine sources from CrossOver 26.3.0. Each patch's header has its author and the reason for the
change. DXMT's patches are in [dxmt](../dxmt/README.md).

| Patch | Change | Origin |
|---|---|---|
| [0001](0001-use-the-real-user-name.patch) | advapi32, shell32: Use the macOS user name for the profile directory | [highball-engine 0001](https://github.com/gauthierpiarrette/highball-engine) |
| [0002](0002-wined3d-auto-renderer-opengl-first.patch) | wined3d: Prefer the OpenGL renderer | [highball-engine 0002](https://github.com/gauthierpiarrette/highball-engine) |
| [0003](0003-mavrik-engine-identity.patch) | loader: Use Mavrik Engine's bundle identifier and support links | Mavrik |
| [0004](0004-steam-bridge-loader.patch) | ntdll: Forward steamclient calls to lsteamclient | [Proton](https://github.com/ValveSoftware/wine) |
| [0005](0005-makedep-cpp-sources.patch) | makedep: Support C++ sources | [Proton](https://github.com/ValveSoftware/wine) |
| [0006](0006-game-name-in-the-dock.patch) | winemac: Show the program's name in the Dock | Mavrik |
| [0007](0007-game-name-in-the-menu-bar.patch) | ntdll: Show the program's name in the menu bar | Mavrik, based on CrossOver |
| [0008](0008-dock-floor-only-while-floating.patch) | winemac: Don't keep inactive full-screen windows above other apps | Mavrik |
| [0009](0009-coreaudio-period-frame-size.patch) | winecoreaudio: Use the requested period as the device's buffer size | [Wine](https://gitlab.winehq.org/wine/wine) |
| [0010](0010-msync-unregister-early-return.patch) | ntdll: Unregister from msync objects when a wait returns early | [highball-engine 0014](https://github.com/gauthierpiarrette/highball-engine) |
| [0011](0011-wine-mono-11.3.0.patch) | mscoree: Update Wine Mono to 11.3.0 | [Wine](https://gitlab.winehq.org/wine/wine) |
| [0012](0012-faudio-26.10.patch) | faudio: Import upstream release 26.10 | [Wine](https://gitlab.winehq.org/wine/wine) |
| [0013](0013-winemac-transparent-cursor.patch) | winemac: Replace hidden cursor with transparent cursor | [Wine MR 11880](https://gitlab.winehq.org/wine/wine/-/merge_requests/11880) |
| [0014](0014-winemac-keep-the-hidden-cursor-hidden.patch) | winemac: Restore the transparent cursor after activation | Mavrik |
| [0015](0015-winemac-release-the-clip-in-mission-control.patch) | winemac: Release the cursor clip in Mission Control | Mavrik |
| [0016](0016-setupapi-copyflg-no-overwrite.patch) | setupapi: Support COPYFLG_NO_OVERWRITE in CopyFiles sections | Mavrik |
| [0017](0017-wine-inf-metric-compatible-fonts.patch) | wine.inf: Install metric-compatible fonts | Mavrik |
| [0018](0018-ntdll-winedllpath-prepend.patch) | ntdll: Add WINEDLLPATH_PREPEND | [highball-engine 0003](https://github.com/gauthierpiarrette/highball-engine) |
| [0019](0019-macos-mirror-teb-fiberdata.patch) | kernelbase: Mirror the TEB's FiberData on macOS | [highball-engine 0008](https://github.com/gauthierpiarrette/highball-engine) |
| [0020](0020-macos-swap-fiberdata-and-qos-slot.patch) | ntdll: Swap FiberData with the pthread QoS slot on macOS | [highball-engine 0009](https://github.com/gauthierpiarrette/highball-engine) |
| [0021](0021-mfreadwrite-video-processor-sample-allocator.patch) | mfreadwrite/reader: Rely on the video processor sample allocator | [highball-engine 0010](https://github.com/gauthierpiarrette/highball-engine) |
| [0022](0022-macos-lasterror-in-gs-slot.patch) | ntdll: Keep LastErrorValue in step with %gs:0x68 on macOS | [highball-engine 0011](https://github.com/gauthierpiarrette/highball-engine) |
| [0023](0023-ntdll-nx-compat-from-main-image-permanent-under-rosetta.patch) | ntdll: Keep no-exec on under Rosetta and decide it from the main executable | [highball-engine 0013](https://github.com/gauthierpiarrette/highball-engine) |
| [0024](0024-macos-lasterror-callback-return-once.patch) | ntdll: Don't write LastErrorValue back twice on callback return | [highball-engine 0016](https://github.com/gauthierpiarrette/highball-engine) |
| [0025](0025-kernelbase-getintegrateddisplaysize-stub.patch) | kernelbase: Add stub for GetIntegratedDisplaySize() | [Wine](https://gitlab.winehq.org/wine/wine) |
| [0026](0026-macos-commit-charge-is-the-footprint.patch) | ntdll: Report the memory footprint as the commit charge on macOS | [highball-engine 0018](https://github.com/gauthierpiarrette/highball-engine) |
| [0027](0027-advapi32-credenumerate-empty-keychain-is-not-an-error.patch) | advapi32: Don't fail CredEnumerateW() when the Keychain has no match | [highball-engine 0019](https://github.com/gauthierpiarrette/highball-engine) |
| [0028](0028-winemac-retina-horzres-not-doubled.patch) | winemac: Don't double HORZRES and VERTRES in retina mode | [athei/wine](https://github.com/athei/wine) |
| [0029](0029-opengl32-es2-compat-calls-in-legacy-contexts.patch) | opengl32: Provide GL_ARB_ES2_compatibility functions in legacy contexts | [highball-engine 0021](https://github.com/gauthierpiarrette/highball-engine) |
| [0030](0030-mmdevapi-spatial-static-object-order.patch) | mmdevapi: Put static spatial audio objects in channel mask order | [highball-engine 0022](https://github.com/gauthierpiarrette/highball-engine) |
| [0031](0031-kernelbase-app-packages-from-the-registry.patch) | kernelbase: Read installed app packages from the registry | [highball-engine 0024](https://github.com/gauthierpiarrette/highball-engine) |
| [0032](0032-ntdll-timezone-names-for-utc3-zones.patch) | ntdll: Tell the UTC+3 time zones apart | [highball-engine 0026](https://github.com/gauthierpiarrette/highball-engine) |
| [0033](0033-ntdll-dll-redirection-dotlocal-folder.patch) | ntdll: Support .local DLL redirection folders | [highball-engine 0027](https://github.com/gauthierpiarrette/highball-engine) |
| [0034](0034-winemac-hide-the-dock-in-full-screen.patch) | winemac: Hide the Dock and menu bar behind full-screen windows | Mavrik |
| [0035](0035-winebus-console-pads-as-xinput-pads.patch) | winebus, xinput: Expose PlayStation controllers as XInput devices | [neutron](https://github.com/fourlexboehm/neutron) |
| [0036](0036-winemac-pad-home-and-share-to-the-game.patch) | winemac: Pass the Home and Share buttons to the game | [neutron](https://github.com/fourlexboehm/neutron) |
| [0037](0037-loader-in-the-engine-app-bundle.patch) | ntdll: Start programs from an app bundle to support Game Mode | Mavrik, based on [neutron](https://github.com/fourlexboehm/neutron) |
| [0038](0038-winecoreaudio-period-in-device-frames.patch) | winecoreaudio: Set the buffer size in device frames | Mavrik |
| [0039](0039-winemac-raw-mouse-while-the-game-holds-the-pointer.patch) | winemac: Deliver raw mouse input while a game captures the pointer | Mavrik, based on [Recall](https://github.com/AsherJN/recall) |
| [0040](0040-winemac-fit-below-the-notch.patch) | winemac: Add an option to keep full-screen windows below the notch | Mavrik |
| [0041](0041-wineboot-no-lookup-of-a-local-host-name.patch) | wineboot: Don't look up .local host names | Mavrik |
| [0042](0042-ws2_32-own-host-name-from-the-interface-addresses.patch) | ws2_32: Resolve the local host name from the network interfaces | Mavrik |
| [0043](0043-winecoreaudio-follow-the-default-output.patch) | winecoreaudio: Follow the default output device | Mavrik |
| [0044](0044-win32u-winemac-refit-windows-after-an-outside-mode-change.patch) | win32u: Update windows after the host changes the display mode | Mavrik |
| [0045](0045-kernelbase-per-exe-command-line-append.patch) | kernelbase: Support extra command line options per program | [highball-engine 0006](https://github.com/gauthierpiarrette/highball-engine) |
| [0046](0046-winemac-release-the-clip-on-a-reset.patch) | winemac: Handle reset parameter in ClipCursor | [Wine](https://gitlab.winehq.org/wine/wine) |
| [0047](0047-winemac-activate-a-window-restored-from-the-dock.patch) | winemac.drv: Set window foreground when doing unminimization | [Wine](https://gitlab.winehq.org/wine/wine) |
| [0048](0048-winemac-display-changes-from-the-reconfiguration-callback.patch) | winemac.drv: Detect display changes with CGDisplayRegisterReconfigurationCallback | [Wine](https://gitlab.winehq.org/wine/wine) |
| [0049](0049-winecoreaudio-mix-surround-down-to-the-output.patch) | winecoreaudio.drv: Mix surround sound down to the output channels | [Wine](https://gitlab.winehq.org/wine/wine) |
| [0050](0050-mmdevapi-spatial-audio-period-from-the-device.patch) | mmdevapi: Retrieve the period from the device | [Wine](https://gitlab.winehq.org/wine/wine) |
| [0051](0051-ntdll-crash-on-faults-in-foreign-threads.patch) | ntdll: Terminate the process when a thread without a TEB faults | [highball-engine 0028](https://github.com/gauthierpiarrette/highball-engine) |
| [0052](0052-concrt140-msvcp90-concurrent-vector-from-upstream.patch) | concrt140, msvcp90: Sync concurrent_vector with upstream | [Wine](https://gitlab.winehq.org/wine/wine) |
| [0053](0053-ntdll-dualstack-ipv4-options.patch) | ntdll: Set IPv4 options on dual-stack sockets through their IPv6 counterparts | [highball-engine 0034](https://github.com/gauthierpiarrette/highball-engine) |
| [0054](0054-ws2_32-sio-udp-netreset-from-upstream.patch) | ws2_32: Add support for SIO_UDP_NETRESET | [Wine](https://gitlab.winehq.org/wine/wine) |
| [0055](0055-ntdll-prepend-skip-for-named-programs.patch) | ntdll: Add MAVRIK_PREPEND_SKIP | Mavrik |
| [0056](0056-winemac-show-the-metal-surface-that-draws.patch) | winemac: Show a Metal surface as soon as it draws | Mavrik |
| [0057](0057-winemac-minimise-a-window-that-covers-the-screen.patch) | winemac: Allow full-screen windows to be minimized while the Dock is hidden | Mavrik |
| [0058](0058-win32u-server-setfocus-takes-no-foreground-from-another-program.patch) | win32u, server: Don't let SetFocus() take the foreground from another process | Mavrik |
| [0059](0059-wined3d-report-a-windows-11-24h2-driver-version.patch) | wined3d: Report Windows 11 24H2 driver versions | Mavrik |
| [0061](0061-winemac-raw-mouse-moves-at-the-mouse-rate.patch) | winemac: Send raw mouse movement from a separate thread | Mavrik |
| [0062](0062-ntdll-msync-exit-when-the-wineserver-is-gone.patch) | ntdll: Exit when the wineserver is gone during an msync wait | [winecx-gptk](https://github.com/frankea/winecx-gptk) |
| [0063](0063-dinput-keep-a-fast-mouse-from-filling-a-small-buffer.patch) | dinput: Merge mouse movement when the event buffer is half full | Mavrik |
| [0064](0064-win32u-emulated-sizes-larger-than-the-screen.patch) | win32u: Accept emulated display modes larger than the screen | Mavrik |
| [0065](0065-ntdll-wait-on-address-entry-removed-before-it-is-cleared.patch) | ntdll: Make sure entry is removed from queue if unlocked entry.addr precheck in RtlWaitOnAddress() suggests so | [Wine](https://gitlab.winehq.org/wine/wine) |
| [0068](0068-server-report-a-failed-connect-under-kqueue.patch) | server: Complete pending polls when a connect fails under kqueue | [athei/wine](https://github.com/athei/wine) |
| [0069](0069-winhttp-websocket-owns-its-connection.patch) | winhttp: Move the connection from the request to the WebSocket | [MetalHorizon](https://github.com/alexandreunitypro/MetalHorizon-FH6-Mac-Launcher) |
| [0070](0070-winebus-keep-iohid-devices-until-destroyed.patch) | winebus: Keep a reference to IOHID devices until they are destroyed | [athei/wine](https://github.com/athei/wine) |
| [0071](0071-ntdll-processor-flags-and-breakpoints-under-rosetta.patch) | ntdll: Answer as an x86 processor does where Rosetta differs, with processor flags and breakpoints on request | Hrava, in [MacGameFix](https://github.com/MathiasKowoll/MacGameFix) |
| [0072](0072-ntdll-cpuid-decrypted-in-place-under-rosetta.patch) | ntdll: Run a CPUID that Rosetta skipped after it was rewritten | [MacGameFix](https://github.com/MathiasKowoll/MacGameFix) |
