# MapleStory EXP Tracker (macOS and Windows)

**English** | [한국어](README.ko.md)

A small overlay for **MapleStory Classic World**. It runs on macOS and Windows. To install it, see [Mac](#mac) or [Windows](#windows). It sits on top of the game window and shows how fast you're earning EXP, so you can compare farming spots.

It reads the `EXP 58,130 [17.93%]` number from the game's bottom bar every 2 seconds and shows:

- **EXP gained and EXP/min and EXP/hr** over the last 1, 5, 10 and 30 minutes, the last hour, and the whole session.
- **EXP or % of a level.** Press the **EXP** button under the overlay to switch the table and graph to percent, such as 1.08%/min and 64.83%/hr. Going from 98% to 3% of the next level counts as 5%.
- **A session timer** in the top-right corner. It starts with your first EXP after you press **Start session**, and freezes when you end it. It shows "idle" while you're not gaining EXP.
- **Time to next level**, based on your last 5 minutes.
- **Your current EXP out of the EXP needed for this level**, with a progress bar.
- **A rate graph**: EXP/min every 30 seconds over the last hour.
- **Level-ups and deaths.** A level-up counts the EXP that finished the old level plus what carried over; a death counts as an EXP loss.
- **A status dot**: green means it's reading OK, yellow means it ignored a bad reading, red means it can't find the game window.

The overlay sticks to the game window and moves with it. Clicks pass through it to the game, and it only shows while MapleStory is the active app.

## Language

The overlay is in English or Korean, following your system language. To choose yourself, use **⋯ → Language / 언어**; it changes right away. Column names in saved files are always in English.

## Mac

For Macs with Apple Silicon (M1 or newer). You don't need Python or Terminal. On an Intel Mac, [run it from source](#run-it-from-source-mac).

### Install

1. Download [**EXP-Tracker-Mac.zip**](https://github.com/nhoon2002/maple-exp-tracker/releases/latest/download/EXP-Tracker-Mac.zip), double-click it, and drag **EXP Tracker** into your **Applications** folder. Do this before you open it.
2. Open it from Applications. It isn't signed with an Apple developer account, so macOS blocks it the first time. Click **Done** (not **Move to Trash**), go to **System Settings → Privacy & Security**, scroll down and click **Open Anyway**.
3. It asks for Screen Recording permission, which it needs to read the EXP number. Click **Open System Settings**, turn on **EXP Tracker** under **Screen & System Audio Recording**, then quit and open the app again.
4. Open MapleStory in **windowed mode** and click into it. The overlay appears at the top right.

The overlay only shows while the game is in front. A short message says so when the app opens; tick **Don't show this at startup** to stop it. Click the Dock icon at any time to check that the tracker is running. Quit from the Dock, or with **⋯ → Quit EXP Tracker**.

### Updating

The app checks GitHub for a new version when it opens and once a day. When there is one, a blue **Update** button appears under the overlay. (Version 1.0.0 doesn't check, so update that one by hand.)

Quit the tracker first, then replace the app in Applications with the new one. Your sessions and settings are kept, because they are saved separately in `~/Library/Application Support/EXP Tracker` (or use **⋯ → Open sessions folder**).

macOS treats each version as a new app, so you may have to repeat steps 2 and 3. If EXP Tracker is already turned on under Screen Recording but it still asks, select it there, remove it with the **−** button, and open the app again.

### Building it

GitHub builds it: **Actions → Mac build → Run workflow**, then download **EXP Tracker for Mac** from the finished run and unzip it once to get `EXP-Tracker-Mac.zip`. Share that one: an app built on your own Mac with `./build_mac.sh` may not open on older versions of macOS.

## Windows

For Windows 10 and 11 on a normal 64-bit (Intel or AMD) PC. You don't need Python. It has been used with the real game on Windows 11 at 1366x768 and 100% display scaling. Other resolutions and scaling haven't been tried.

### Install

1. Get the **EXP Tracker** zip, then right-click it and choose **Extract All**. Don't run it from inside the zip.
2. Open MapleStory in **windowed mode**.
3. Run **EXP Tracker.exe**. It isn't signed, so Windows may say "Windows protected your PC": choose **More info → Run anyway**.
4. Click into the game. The overlay appears at the top right.

To update, replace the folder with the new one. Your sessions and settings are kept, because they are saved separately in `%LOCALAPPDATA%\EXP Tracker` (or use **⋯ → Open sessions folder**).

### What's different from the Mac

- **There's no % view or update check yet.**
- **The map name isn't detected.** Starting a session doesn't set the spot label on Windows. Type it with **⋯ → Set spot label…** before you start; it stays until you change it.
- **The same menu is on the tray icon**, next to the clock.
- **The EXP numbers have to be visible.** If another window covers them, reading pauses, and EXP earned meanwhile is added at the next reading. To keep reading while they're covered, quit the tracker, then right-click `EXP Tracker.exe` and choose **Run as administrator**. MapleStory runs as administrator, and Windows only lets other administrator programs capture its window. Reading always pauses while the game is minimised.

### If something's wrong

- **No overlay:** click into the game. If it still doesn't appear, check the tray icon is there and that the game isn't minimised.
- **"can't see the game's EXP bar":** something is covering the EXP numbers, or the game is minimised.
- **Wrong or missing numbers:** this can happen at display scaling such as 125% or 150%, or at game resolutions other than 1366x768, which haven't been tried. Quit the tracker, open a terminal in its folder and run `& ".\EXP Tracker.exe" --calibrate`. It saves `EXP Tracker RESULTS.zip` to your Desktop, with screenshots of the game (including chat and character names) and what was read.

### Sharing it

Send friends the zip, and point them to [Is this allowed?](#is-this-allowed) first.

### Building it

GitHub builds it: **Actions → Windows build → Run workflow**, then download **EXP Tracker** from the finished run.

## Run it from source (Mac)

You only need this for an Intel Mac or to change the code. Otherwise use the [Mac app](#mac).

### Requirements

- macOS on Apple Silicon or Intel. It was built and tested on macOS 15 (Sequoia) with a Retina display.
- **Python 3.10+** from [python.org](https://www.python.org/downloads/) or Homebrew (`brew install python`). Tesseract is not needed.
- MapleStory Classic World in **windowed mode**, in a window titled `MapleStory`.

### Set up

```bash
git clone https://github.com/nhoon2002/maple-exp-tracker.git ~/maple-exp-tracker
cd ~/maple-exp-tracker
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

### Dock app (optional)

```bash
./make_app.sh
```

This builds `~/Applications/EXP Tracker.app` and adds it to your Dock. The app launches the overlay with no Terminal window. It doesn't show a "running" dot in the Dock, which is normal for overlay apps. Run `./make_app.sh` again if you move this folder.

## Mac settings

### 1. Screen Recording permission (required)

The tracker takes screenshots of the game window to read the EXP number. Without this permission, macOS hides other apps' windows from it and the overlay never appears.

1. Open **System Settings → Privacy & Security → Screen & System Audio Recording**.
2. Turn on the app you launch the tracker from:
   - **The Mac app**: turn on **EXP Tracker**.
   - **The Dock app made by `make_app.sh`**: turn on **Python**, or **EXP Tracker** if that's what's listed. The first launch shows a popup with an **Open System Settings** button that takes you straight there.
   - **From a terminal**: turn on your terminal app, such as **Terminal**, **iTerm**, **Ghostty** or **cmux**.
3. Quit the tracker and start it again. macOS only applies the permission after a restart.

> macOS Sequoia sometimes asks again for Screen Recording approval, roughly every month or after a system update. If the overlay disappears or the status dot turns red with "capture failed", check this setting first.

### 2. No other settings are needed

- **Accessibility permission isn't needed.** The tracker never sends key presses or reads your keyboard.
- **Input Monitoring permission isn't needed.** There are no global hotkeys; the controls are buttons on the overlay.

### 3. Game settings

- Keep the game **windowed**. Fullscreen mode removes the title bar and moves the HUD, which isn't supported yet (see [Troubleshooting](#troubleshooting)).
- Keep the bottom status bar visible. The tracker reads EXP from it.

## Usage

Open **EXP Tracker** like any other app. If you run it from source on a Mac, use any one of these:

- Click **EXP Tracker** in the Dock (after running `./make_app.sh`).
- Double-click **`Start EXP Tracker.command`** in Finder. This opens a Terminal window that has to stay open.
- Run `./run.sh` in a terminal.

Then click into MapleStory and the overlay appears in the top-right corner of the game window.

**Nothing is counted until you press Start session and gain some EXP.** After you press it, the overlay shows **WAITING FOR EXP**, and the timer, rates and log begin with your first kill. Before you press it, the overlay shows **NOT STARTED** with your current EXP and level progress, but it doesn't count or log anything. This means opening the tracker before you get to your farming spot won't skew your rates.

### Controls

Under the overlay there's a small button bar. It's the only part that takes clicks, and clicking it doesn't take focus away from the game.

| Control | What it does |
|---|---|
| **Start session** | Starts a new session. The timer, counting and logging begin when you first gain EXP. On the Mac, the spot label is set automatically to the map you're on, and checked again at your first EXP. It's read from the minimap title (e.g. "The Burnt Land III"). |
| **End session** | Shown in place of **Start session** while a session is running. It stops counting, freezes the overlay on the final numbers (marked **ENDED**) and saves a summary. The button then goes back to **Start session**. |
| **EXP** / **%** | Switches the table and graph between EXP and % of a level. The Mac app remembers your choice. Also **⋯ → Show as % of level**. Mac only for now. |
| **Update** | Only shown when a new version is out. Shows what's new, with a link to download it. **⋯ → Check for updates…** checks right away. Mac only. |
| **⋯ → Hide / Show stats** | Hides the stats panel. The button bar stays so you can bring it back. |
| **⋯ → Overlay position** | Top right, Top left (under the minimap), Top center or Bottom right. |
| **⋯ → Opacity** | 100% / 80% / 60% / 40% / 25%, so you can see the game through the panel. |
| **⋯ → Language / 언어** | System default, English or 한국어 (Korean). |
| **⋯ → Set spot label…** | Sets the label by hand. It's shown on the overlay and saved with the session. On the Mac it overrides the automatic map name, and the next **Start session** detects the map again. |
| **⋯ → Show summary when a session ends** | Turns the popup after **End session** on or off (Mac only). Sessions are saved either way, and sessions with no EXP never show it. |
| **⋯ → Restart session (don't save)** | While a session is running, it throws the session away and starts counting again from zero. Otherwise it clears the frozen stats from the last session. |
| **⋯ → Open sessions folder** | Opens `sessions/` in Finder. |
| **⋯ → Quit EXP Tracker** | Saves the running session (if there is one and it gained any EXP), then quits. Ctrl-C in a terminal does the same. |

The same menu is also in the macOS menu bar as **EXP**. On a MacBook with a notch and a crowded menu bar, macOS may hide it, which is why the overlay has its own buttons.

### Saved data (`sessions/`)

Files are only written while a session is running.

- `YYYYMMDD-HHMMSS.csv`: every EXP reading in the session, with its time, EXP, %, what kind of reading it was, EXP gained and the running total.
- `YYYYMMDD-HHMMSS.json`: the summary written when the session ends. It has the duration, active time, EXP gained, EXP/min and /hr, the same gain in % of a level, best 5-minute rate, level-ups, deaths and spot label.
- `summary.csv`: one row per ended session, for comparing farming spots in a spreadsheet.

If your `summary.csv` was started by version 1.0.0, it keeps its original columns, without the % ones. The `.json` files always have them.

The overlay position, opacity, language, EXP or % choice and spot label are saved in `settings.json`, next to `sessions/`. From source, both are in the project folder.

## How it works

| File | What it does |
|---|---|
| `capture.py` | Loads `capture_mac.py` or `capture_win.py`. |
| `capture_mac.py` | Finds the MapleStory window and screenshots only that window, without starting another program. This works even when other windows cover the game. It then crops out the HUD strip. |
| `ocr.py` | Reads the numbers. The HUD uses a fixed pixel font, so each character is matched exactly against saved samples in `templates.json`. A read takes about 3ms. General text-recognition tools misread this font (for example 58 → 59), so they're only a fallback: if a character has no saved sample yet, macOS's built-in text recognition (Vision) reads it once and the new sample is saved. |
| `state.py` | Tracks the session. Each reading of EXP and % (shown to 2 decimals) narrows down the exact EXP needed for the level, and a reading that doesn't fit is thrown away as a misread. It also handles level-ups, deaths, big one-off gains such as quest rewards, and idle time: after 60 seconds with no EXP, the session timer pauses, so standing in town doesn't lower your session average. |
| `capture_win.py` | The same for Windows. It asks Windows for the game window's picture, and reads the EXP strip off the screen if that's refused. |
| `session.py` | Shared by both overlays: the background thread that captures and reads every 2 seconds, saving sessions, and settings. |
| `tracker.py` | The Mac overlay window, button bar and menus. |
| `tracker_win.py` | The Windows overlay window, button bar, menus and tray icon. |
| `i18n.py` | The Korean translations and choosing the language. |
| `paths.py` | Where sessions, settings and newly learned digits are saved. |
| `updates.py`, `version.py` | The Mac app's update check, and the version number to raise for each release. |
| `win_check.py` | What `--calibrate` runs on Windows. |

Run the tests with:

```bash
.venv/bin/python -m unittest test_state test_windows test_updates test_i18n -v
```

## Troubleshooting

- **No overlay at all.** Check the Screen Recording permission above, then make sure MapleStory is the active app (click into it). The overlay hides while another app is in front.
- **Red dot: "MapleStory window not found".** The game isn't running, or its window title isn't `MapleStory`. The names to look for are at the top of `capture_mac.py`.
- **The spot label is wrong or isn't set (Mac).** It's read from the minimap title at the top left when you press **Start session**, so keep the minimap open. If it can't be read, the previous label stays. You can always set it by hand with **⋯ → Set spot label…**. The area it reads is `MAP_TITLE_CROP` in `capture_mac.py`.
- **The numbers look wrong.** Run `./run.sh --calibrate` from source, or `"/Applications/EXP Tracker.app/Contents/MacOS/EXP Tracker" --calibrate` in Terminal with the Mac app. It saves what the tracker sees to a `calibrate` folder next to `sessions/` (`hud_x3.png` is the cropped EXP strip) and prints the number it read. If you resized the game window or went fullscreen, the crop area in `capture_mac.py` (`CROP`) may need adjusting.
- **Slow first read of a new digit.** This is expected: the first time a digit appears that has no saved sample yet, the fallback text recognition reads it (about 0.5s) and saves the sample.

## Is this allowed?

The tracker only **takes screenshots of the game window and reads the EXP number shown on screen**, the same thing OBS or Discord screen-share do. It doesn't:

- read or change the game's memory
- inject code into the game
- change game files
- look at network traffic
- send any key presses or clicks to the game

That said, Nexon's terms of service ban unauthorized third-party software in broad terms, and only Nexon decides how they enforce that. Use it at your own risk.
