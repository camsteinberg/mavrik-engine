# Security

Please report a vulnerability privately, not in a public issue:

- with "Report a vulnerability" under this repository's Security tab, or
- by email to security@getmavrik.app.

This covers what is made here: the patches, the build scripts and the archives on the releases page.
A flaw in Wine, DXMT, GStreamer or another part this build only carries is best reported to that
project. Tell me as well, so I can pick up its fix.

Only the current revision gets fixes.

Windows programs are not isolated from the player's files: Wine runs them as the player's own macOS
user, its `Z:` drive is the whole Mac, and a new Windows folder's Documents, Downloads, Music, Pictures
and Videos are links to the player's own. That a Windows program can read or change the player's files
is how Wine works, not a flaw in this build. A way for one to get more than the player's own rights is.
