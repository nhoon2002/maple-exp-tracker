# Windows support: design

Status: approved

## Why
The owner swaps between a Mac and a Windows PC and wants the same EXP overlay on both. They may also
share the Windows version with friends.

## Goals
- Same stats, buttons, menu and session files (except automatic map names, below) on Windows 10 and 11 (64-bit Intel/AMD).
- Ships as a zip: unzip, double-click `EXP Tracker.exe`. No Python needed.
- The Mac version behaves exactly as it does now.

## Not doing
- Syncing sessions between machines. They stay local (owner's decision).
- Installer, code signing, auto-update, exclusive fullscreen, Windows on ARM.
- Anything that injects into the game, reads its memory or sends it input.

## Approaches
1. **Separate Windows overlay, shared core (picked).** Low risk to the Mac app; visual changes are made twice.
2. One Qt overlay for both. One UI to maintain, but rewrites a Mac overlay that works.
3. Electron/Overwolf. A full rewrite for features this doesn't need.

Packaging: a `.bat` launcher was considered; the owner picked the `.exe` zip because it is easier to share.

## Design
Builder's calls unless marked as the owner's.

**Shared code.** Move `Tracker`, the formatting helpers and settings load/save from `tracker.py` into
`session.py`, which imports nothing platform-specific. The session tests patch names inside `tracker`, so they
move to `session` too. `tracker.py` stays the Mac overlay. `state.py` is unchanged.

**Capture.** `capture.py` loads a Mac or Windows backend. The PC check showed that the game runs as administrator,
so `PrintWindow` only works if the tracker does too. Windows therefore tries `PrintWindow`, then reads the EXP strip
off the screen if no other window covers it. Administrator is optional, never required.

**Coordinates.** The Mac crop areas are fractions of an image that includes the title bar. Windows gets its own,
measured from the game's client area (no title bar or borders). The app declares itself DPI-aware before any
window call, and converts between Windows' physical pixels and Qt's logical ones.

**Digit reader.** The bracket finder uses a fixed 10-pixel minimum, but brackets are 7 pixels tall at 1x, so it
locks onto another green HUD element. Use `DIGIT_ROWS` as the minimum instead. Checked on a scratch copy with the
saved sample: reads correctly at 1x, 2x, 3x and 4x. 125%, 150% and 175% still fail; write code for those only if
the PC check shows they happen. Whether Windows uses the same font and colours is also unknown.

**Text recognition.** Left out of the first Windows version. All 13 characters already have samples, so digits do
not need it. The cost is that map names are not detected on Windows: the spot label is set by hand.

**Overlay.** `tracker_win.py`, using Qt (PySide6): a click-through stats window plus a button bar that takes
clicks without taking focus from the game. Both stay on top, follow the game window, and show only while the
game is in front. Same layout, positions, opacity choices and menu; the tray icon replaces the menu-bar item.

**Files.** On Windows, sessions, settings and the log go in
`%LOCALAPPDATA%\EXP Tracker`, so replacing the app folder keeps them. Mac locations do not change.

**Build.** PyInstaller, folder mode. A manually started GitHub Actions workflow on a Windows machine runs the
tests and uploads the zip. The repo is private, so friends are sent the zip.

**README.** Windows install steps, the "Windows protected your PC" prompt, and use-at-your-own-risk wording.

## Order and checks
1. **PC check first.** Build a small exe with only Windows capture, the digit fix and a bare test overlay.
   **Owner runs it with the game open and sends back the zip it makes.**
2. While waiting: split out the shared code and move the tests. Checked on the Mac.
3. Windows overlay, adjusted to what step 1 shows. Owner tries it in the game.

The PC check saves one zip to the Desktop containing:
- Windows version, display scale, and whether the game and the tracker run as administrator.
- The game window's title, program name, size, position and DPI. Only if no game window is found, a list of
  open windows, which the owner can look over before sending.
- A screenshot from each capture method, and how much of each is black.
- What the digit reader found, and any errors.
- Whether the test overlay sat above the game without taking focus.

It tells the owner that screenshots include in-game chat and character names.

## Risks
- Capture may return a black image, or the game's anti-cheat may object. Step 1 finds out before the overlay is built.
- If the game runs as administrator, the tracker may need to as well.
- If `windows-capture` turns out to be needed, Windows 10 will show a yellow border around the game.
- No Windows machine is available during development; GitHub's can run tests and builds but not the game.
