# CASIDE

CASIDE is an editor for Rook games. Open a project, run the game beside its source, then save a change to see it in the running game.

## Run from source

Keep `CASIDE` and `CastrelEngine` side by side. The editor imports the panels package from `../CastrelEngine/examples/panels` and uses Castrel's build of `rook` to run games.

Install the [Linux build dependencies](https://github.com/Fanorisky/CastrelEngine#build-on-linux). From the CASIDE directory, clone Castrel if you don't already have it.

```sh
git clone https://github.com/Fanorisky/CastrelEngine.git ../CastrelEngine
```

CASIDE needs the frame counters in `game.embed.Timings`. If your checkout predates `Timings.p95`, run `git -C ../CastrelEngine fetch origin` followed by `git -C ../CastrelEngine switch --detach 7ec4a6e3275b6011c7e641d4c41e69c3c7561c02` to use a [compatible revision](https://github.com/Fanorisky/CastrelEngine/commit/7ec4a6e3275b6011c7e641d4c41e69c3c7561c02).

Fetch the versions of Rook and CastleVM pinned by Castrel, build the SDK and open Chess. Repeat these steps after updating Castrel.

```sh
git -C ../CastrelEngine submodule update --init --recursive
cmake -S ../CastrelEngine -B ../CastrelEngine/build -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build ../CastrelEngine/build -j 2
export CASIDE_ROOK="$(cd ../CastrelEngine/build && pwd)/rook"
"$CASIDE_ROOK" run . -- ../CastrelEngine/examples/chess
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
| Ctrl+Shift+R | Open Performance |
| Shift+F5 | Stop |

Click the preview to play. Press Shift+Esc to edit, then Ctrl+S to save. Compatible changes take effect in the running game. Moving between a tab and a side pane keeps the game running. Moving to a separate window restarts it.

## Preview quality

Hover over **Fill** or the selected screen size above the game to see the transfer method, picture dimensions and any frame rate limit. The toolbar counts fresh pictures shown by the editor. The Performance panel measures the game itself.

**Auto preview quality** is on by default. Change it in the screen size menu. CASIDE remembers the setting per project.

- A game beside the code sends up to 60 pictures per second, or 30 while you type or drag the divider. If the editor stays slow, it can request 75% or 50% of the pixels along each side. The game keeps its window size and clock.
- Clicking the game, opening its tab, going full screen or pausing restores full resolution. A hidden tab stops requesting pictures while the game keeps running.
- Live performance measurements and recordings request full resolution at the game's own rate, even when the preview is hidden.

If your game changes state only in `update()` and redraws the whole picture each frame, set `config.skipHiddenDraws = true` before `runWithConfig`. Castrel then skips `draw()` and `drawUI()` while CASIDE requests no pictures. By default both callbacks still run.

On Linux, compatible EGL drivers let the editor draw the game's shared texture directly. Other setups use a shared-memory pixel copy. To compare the two paths, start the editor with `CASTREL_SHARED_TEXTURES=0` and check the screen size tooltip.

## Investigate a slow frame

1. Start the game with **Ctrl+F5** to measure normal execution. **F5** starts the debugger, which uses the interpreter.
2. Press **Shift+Esc** to return keyboard focus to the editor, then **Ctrl+Shift+R** to open **Performance**. Live measurements cover up to 120 recent game frames. Check P95 and P99 for spikes and **Over budget** for how often the game exceeded its target.
3. Click **Record 10 s** and reproduce the slowdown. Open the resulting `castrel-report-*.json` in the game's project folder. For a game running in its own window, press **F3** there to record a report.
4. Hover over a bar in the report to see allocations, presentation time and any GC pauses, heap sweep work or preview readbacks. When several frames share a bar, it shows the slowest one.

**Over budget with GC** counts late frames that included a collection. Compare the pause with the frame's total duration to see how much time it took. **Heap sweep** measures separate work between frames. The [Castrel frame times guide](https://fanorisky.github.io/CastrelEngine/guide/frame-times.html) explains how to read the timings.

## Tests

Run these from CASIDE with the same compiler. The window tests need Python 3 and Pillow. On a Linux machine without a display, set `SDL_VIDEO_DRIVER=offscreen` and `SDL_AUDIO_DRIVER=dummy`.

```sh
"$CASIDE_ROOK" test .
python3 tests/window.py "$CASIDE_ROOK"
```
