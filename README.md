# CASIDE

CASIDE is an editor for Rook games. Open a project, run the game beside its source, then save a change to see it in the running game.

## Run from source

Keep `CASIDE` and `CastrelEngine` in the same directory. The editor uses the panels package from `../CastrelEngine/examples/panels` and needs a Castrel build with `drawUI()` and `game.embed.Host.preview()`.

From the CASIDE checkout, install the [Linux build dependencies](https://github.com/Fanorisky/CastrelEngine/tree/frame-stability#build-on-linux) and build the matching engine. Skip the clone if you already have that checkout.

```sh
git clone --recurse-submodules --branch frame-stability https://github.com/Fanorisky/CastrelEngine.git ../CastrelEngine
cmake -S ../CastrelEngine -B ../CastrelEngine/build -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build ../CastrelEngine/build -j 2
export CASIDE_ROOK="$(cd ../CastrelEngine/build && pwd)/rook"
```

Use your own project directory after `--`, or run `"$CASIDE_ROOK" run .` for the project picker. The editor uses `CASIDE_ROOK` for the compiler, language server, debugger and exports. If it's unset, CASIDE looks for `rook` on your PATH.

New files use `.rk`. CASIDE opens the entry named in `rook.json` and accepts existing `.rook` files. Without an entry it looks for `src/main.rk`, then `src/main.rook`, then the same names at the project root.

## Run a game

| Shortcut | Action |
| --- | --- |
| Ctrl+Shift+P | Choose **Run beside the files**, **Run in a tab** or **Run in its own window** |
| Ctrl+F5 | Run with live reload |
| F5 | Start or continue debugging |
| Shift+Esc | Return the keyboard to the editor |
| Ctrl+Shift+R | Open Performance and record a report with the record button |
| Shift+F5 | Stop |

Click the preview to play. Press Shift+Esc to edit, then Ctrl+S to save. Compatible changes take effect in the running game. Moving between a tab and a side pane keeps the game running. Moving to a separate window restarts it.

## Preview quality

Hover over **Fill** or the selected screen size above the game to see the transfer method, picture dimensions and any frame rate limit. The toolbar counts fresh pictures shown by the editor. The Performance panel measures the game itself.

In **Performance**, check P95 and P99 for slow frames and compare the number over budget with GC time and preview readbacks. Live totals cover the last 120 frames. Open a recorded report and hover over a bar for the allocations, GC pauses and presentation time in that frame. Heap sweep time is separate from the full collection pauses. Games with no state changes in drawing callbacks can set `config.skipHiddenDraws = true` to avoid drawing into a hidden preview.

**Auto preview quality** is on by default. Change it in the screen size menu. CASIDE remembers the setting per project.

- A game beside the code sends up to 60 pictures per second, or 30 while you type or drag the divider. If the editor stays slow, it can request 75% or 50% of the pixels along each side. The game keeps its window size and clock.
- Clicking the game, opening its tab, going full screen or pausing restores full resolution. A hidden tab stops requesting pictures. The game keeps running until you pause or stop it.
- Profiling and recording use the full picture at the game's own rate.

On Linux, compatible EGL drivers let the editor draw the game's shared texture directly. Other setups use a shared-memory pixel copy. To compare the two paths, start the editor with `CASTREL_SHARED_TEXTURES=0` and check the screen size tooltip.

## Tests

Run these from CASIDE with the same compiler. The window tests need Python 3 and Pillow. On a Linux machine without a display, set `SDL_VIDEO_DRIVER=offscreen` and `SDL_AUDIO_DRIVER=dummy`.

```sh
"$CASIDE_ROOK" test .
python3 tests/window.py "$CASIDE_ROOK"
```
