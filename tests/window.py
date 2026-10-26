"""Replays keys and clicks in the whole window and checks the files that result."""
import concurrent.futures
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib

rook, repo = sys.argv[1], Path(__file__).resolve().parent.parent
MAIN = 'import io\nfn main() {\n    print("hello")\n    io.readLine()\n}\n'


class Window:
    def __init__(self, folder):
        self.project, self.data = Path(folder, "demo"), Path(folder, "data")
        (self.project / "src").mkdir(parents=True)
        (self.project / "rook.json").write_text('{"name": "demo", "entry": "src/main.rook"}')
        self.main = self.project / "src/main.rook"
        self.main.write_text(MAIN)
        self.environment = dict(os.environ, XDG_DATA_HOME=str(self.data), CASIDE_ROOK=rook, CASIDE_SIZE="laptop")

    def play(self, *steps, frames=60):
        """Steps are texts for frames of their own, with an empty frame between them, or numbers of frames to wait. After HOLD, buttons stay
        down from one step to the next."""
        lines, at, held = ["0"], 6, False
        for step in steps:
            if step == "HOLD":
                held = True
                continue
            if isinstance(step, int):
                at += step
                continue
            lines.append(f"{at} {step}")
            if held and "mouse1" in step:
                at += 2
                continue
            lines.append(f"{at + 1}" + (" " + step if step.startswith("mouse=") and "mouse1" not in step else ""))
            at += 3
        replay = self.data.parent / "keys.input"
        replay.write_text("\n".join(lines) + "\n")
        done = subprocess.run([rook, "run", repo, "--headless", "--renderer", "software", "--frames", str(at + frames),
                               "--input", replay, "--", self.project], env=self.environment, capture_output=True, text=True, timeout=100)
        assert done.returncode == 0, done.stderr
        return done

    def session(self):
        files = list(self.data.rglob("project_*"))
        assert len(files) == 1, files
        return json.loads(files[0].read_text())


def saves(w):
    w.play("text=//%20top", "enter", "ctrl s")
    assert w.main.read_text() == "// top\n" + MAIN
    assert not list(w.project.rglob("*.caside-new"))


def keeps_unsaved_text(w):
    w.play("text=//%20draft", "enter")
    assert w.main.read_text() == MAIN
    assert w.session()["text_0"] == "// draft\n" + MAIN
    w.play("ctrl s")
    assert w.main.read_text() == "// draft\n" + MAIN


def makes_files(w):
    w.play("ctrl n", "ctrl a", "text=src/enemy.rook", "enter", "text=namespace%20enemy", "ctrl s")
    assert Path(w.project, "src/enemy.rook").read_text() == "namespace enemy"


def asks_before_deleting(w):
    row = "mouse=90,104"
    w.play(f"{row} mouse3", "mouse=130,234", "mouse=130,234 mouse1", "escape")
    assert w.main.exists()
    w.play(f"{row} mouse3", "mouse=130,234", "mouse=130,234 mouse1", "enter")
    assert not w.main.exists() and w.session()["count"] == 0


def renames(w):
    w.play("text=//", "mouse=90,104 mouse3", "mouse=130,206", "mouse=130,206 mouse1", "ctrl a", "text=start.rook", "enter", "ctrl s")
    assert not w.main.exists() and Path(w.project, "src/start.rook").read_text() == "//" + MAIN


def loads_outside_changes(w):
    w.play(2)
    changed = w.main.stat().st_mtime + 5
    w.main.write_text("// other\n" + MAIN)
    os.utime(w.main, (changed, changed))
    w.play(160, "text=x", "ctrl s")
    assert w.main.read_text() == "x// other\n" + MAIN


def replaces(w):
    w.play("ctrl f", "text=hello", "mouse=1500,121", "mouse=1500,121 mouse1", "text=bye", "enter", "enter", "ctrl s")
    assert '"bye"' in w.main.read_text(), w.main.read_text()


def follows_errors(w):
    w.main.write_text(MAIN.replace('"hello"', "nothing"))
    w.play("ctrl f5", 250, "mouse=400,749", "mouse=400,749 mouse1", 10)
    session = w.session()
    assert (session["line_0"], session["column_0"]) == (2, 10), session


def stops_programs(w):
    w.main.write_text('import time\nimport fs\nfn main() {\n    fs.writeText("started", "")\n    time.sleepMillis(4000)\n    fs.writeText("late", "")\n}\n')
    w.play("ctrl f5", 200, "shift f5", 10)
    assert Path(w.project, "started").exists()
    time.sleep(4.5)
    assert not Path(w.project, "late").exists()


def completes(w):
    w.main.write_text("import strings\nfn main() {\n    \n}\n")
    w.play("down", "down", "end", "text=strings.repe", 200, "enter", "ctrl s")
    assert "    strings.repeat\n" in w.main.read_text(), w.main.read_text()


def formats(w):
    w.main.write_text("fn main() {\nprint(1+2)\n}\n")
    w.play(120, "ctrl shift i", 60, "ctrl s")
    assert "    print(1 + 2)" in w.main.read_text(), w.main.read_text()


def jumps(w):
    w.main.write_text("fn main() {\n    helper()\n}\nfn helper() {}\n")
    w.play(120, "down", "end", "left", "left", "left", "f12", 60)
    assert w.session()["line_0"] == 3, w.session()


def png(width, height):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + b"\x50\x90\xc0" * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def level(w, *steps):
    """Opens a level of 40 by 23 tiles of 16 pixels, which shows at one and a half its size, and gives back what is saved."""
    assets = w.project / "assets"
    assets.mkdir()
    (assets / "tiles.png").write_bytes(png(128, 32))
    file = assets / "one.tmj"
    layer = {"id": 1, "name": "ground", "type": "tilelayer", "width": 40, "height": 23, "x": 0, "y": 0, "opacity": 1, "visible": True,
             "data": [0] * 920, "ours": {"keep": [1, None]}}
    things = {"id": 2, "name": "things", "type": "objectgroup", "x": 0, "y": 0, "opacity": 1, "visible": True, "objects": [
        {"id": 1, "name": "", "type": "lamp", "x": 32, "y": 32, "width": 0, "height": 0, "rotation": 0, "visible": True, "point": True}]}
    tiles = {"firstgid": 1, "name": "tiles", "image": "tiles.png", "imagewidth": 128, "imageheight": 32, "tilewidth": 16, "tileheight": 16,
             "columns": 8, "tilecount": 16, "margin": 0, "spacing": 0}
    old = {"type": "map", "orientation": "orthogonal", "infinite": False, "width": 40, "height": 23, "tilewidth": 16, "tileheight": 16,
           "nextlayerid": 3, "nextobjectid": 2, "tilesets": [tiles], "layers": [layer, things]}
    file.write_text(json.dumps(old))
    done = w.play("ctrl p", "text=one.tmj", "enter", 5, *steps, "ctrl s", 5)
    new = json.loads(file.read_text())
    assert new["layers"][0]["ours"] == {"keep": [1, None]} if new["layers"][0]["name"] == "ground" else True
    return old, new


def at(x, y):
    """Where a point of the level is in the window."""
    left = 249 + (1807 - 249 - 280 - 960) / 2
    top = 36 + 34 + 26 + 34 + (910 - 24 - 36 - 34 - 26 - 34 - 552) / 2
    return f"mouse={round(left + x * 1.5)},{round(top + y * 1.5)}"


def drag(*points, button=1):
    steps = [at(*points[0])] + [f"{at(*point)} mouse{button}" for point in points] + [at(*points[-1])]
    return [step for step in steps]


def paints(w):
    old, new = level(w, "mouse=1660,290", "mouse=1660,290 mouse1", "HOLD", *drag((8, 8), (72, 8)))
    data = new["layers"][0]["data"]
    tile = data[0]
    assert tile > 0 and data[:6] == [tile] * 5 + [0] and sum(map(bool, data)) == 5, data[:50]
    assert new["layers"][1] == old["layers"][1] and new["tilesets"] == old["tilesets"]


def fills_and_undoes(w):
    _, new = level(w, "mouse=1660,290", "mouse=1660,290 mouse1", "f", *drag((100, 100)), "ctrl z", "ctrl shift z", "e", *drag((24, 24)))
    data = new["layers"][0]["data"]
    assert data.count(0) == 1 and data[41] == 0, data.count(0)


def places_things(w):
    _, new = level(w, "o", *drag((160, 96)), "HOLD", *drag((200, 104), (264, 136)))
    things = new["layers"][1]["objects"]
    assert [(t["id"], t["x"], t["y"], t["width"], t["height"]) for t in things[1:]] == [(2, 160, 96, 0, 0), (3, 200, 104, 64, 32)], things
    assert things[1]["point"] is True and new["nextobjectid"] == 4


def moves_and_edits_things(w):
    _, new = level(w, "HOLD", *drag((32, 32), (48, 40), (64, 48)), 3, "right", "mouse=1700,233", "mouse=1700,233 mouse1", "ctrl a", "text=exit", "tab",
                   "ctrl a", "text=door", "enter", 3, "shift down", 3)
    thing = new["layers"][1]["objects"][0]
    assert (thing["x"], thing["y"]) == (65, 64), thing
    assert (thing["name"], thing["type"]) == ("exit", "door"), thing


def makes_levels(w):
    (w.project / "tiles.png").write_bytes(png(32, 16))
    w.play("ctrl shift p", "text=new%20level", "enter", 3, "text=cave enter", 5, "ctrl s", 4)
    made = [json.loads(file.read_text()) for file in w.project.rglob("cave.tmj")]
    assert made and made[0]["type"] == "map" and len(made[0]["layers"][0]["data"]) == made[0]["width"] * made[0]["height"], made


def switches_to_text(w):
    """A change on the picture shows in the text, and a change of the text on the picture."""
    _, new = level(w, "o", *drag((160, 96)), "ctrl e", 5, "ctrl home", "ctrl e", 5, *drag((200, 104)))
    assert [(t["x"], t["y"]) for t in new["layers"][1]["objects"]] == [(32, 32), (160, 96), (200, 104)], new["layers"][1]


def keeps_unsaved_levels(w):
    old, _ = level(w)
    w.play("ctrl p", "text=one.tmj", "enter", 5, "o", *drag((160, 96)), 70)
    file = w.project / "assets/one.tmj"
    assert len(json.loads(file.read_text())["layers"][1]["objects"]) == 1
    w.play(10, "ctrl s", 5)
    assert len(json.loads(file.read_text())["layers"][1]["objects"]) == 2


def types_fast(w):
    """Letters and Enter in the same frame."""
    w.play("ctrl shift p", "text=new%20file", "enter", 3, "text=made enter", 4, "text=ab enter", "text=c", "ctrl s", 4)
    made = [file.read_text() for file in w.project.rglob("made.rook")]
    assert made == ["ab\nc"], (made, list(w.project.rglob("*")))


def stop_at(line):
    """A click beside the number of a line."""
    y = 109 + (line - 1) * 25
    return f"mouse=265,{y} mouse1"


def stops(w):
    return [int(line.split("\t")[0]) + 1 for line in w.session()["stops"].splitlines()]


COUNTING = """import fs
class Hero { var life: Int = 9; var bag: [String] = ["key"] }
fn hurt(hero: Hero, by: Int) -> Int {
    hero.life -= by
    return hero.life
}
fn main() {
    let hero = Hero()
    for i in 0..5 {
        hurt(hero, 1)
        _ = fs.writeText("life", "${hero.life}")
    }
    _ = fs.writeText("over", "")
}
"""


def stops_at_breakpoints(w):
    w.main.write_text(COUNTING)
    w.play(stop_at(11), "f5", 300, "f5", 100, "f5", 100)
    assert Path(w.project, "life").read_text() == "7" and not Path(w.project, "over").exists()
    assert stops(w) == [11] and w.session()["line_0"] == 10
    # The breakpoint is still there in the next session. Without it, the program ends.
    w.play("f5", 300, stop_at(11), "f5", 100)
    assert stops(w) == [] and Path(w.project, "over").exists()


def steps(w):
    w.main.write_text(COUNTING)
    w.play(stop_at(10), "f5", 300, "f11", 100)
    assert w.session()["line_0"] == 3
    w.play("f5", 300, "f11", 100, "f10", 100, "shift f11", 40)
    # Nothing is left to do in the line of the call.
    assert w.session()["line_0"] == 10
    # The caller in the list of functions.
    w.play("f5", 300, "f11", 100, "mouse=400,764", "mouse=400,764 mouse1", 10)
    assert w.session()["line_0"] == 9


def moves_breakpoints(w):
    w.main.write_text(COUNTING)
    w.play(stop_at(5), stop_at(10), "ctrl home", "down", "down", "enter", "enter", 5)
    assert stops(w) == [7, 12], stops(w)
    w.play("ctrl z", 5, "ctrl z", 5)
    assert stops(w) == [5, 10], stops(w)
    w.play("ctrl home", "down", "down", "shift down", "shift down", "delete", 5, stop_at(8), 5, "ctrl s")
    assert stops(w) == [3], (stops(w), w.main.read_text())


def shows_failures(w):
    w.main.write_text("fn pick(list: [Int], at: Int) -> Int {\n    return list[at]\n}\nfn main() {\n    pick([1, 2], 7)\n}\n")
    w.play("f5", 250)
    assert w.session()["line_0"] == 1


def pauses_programs(w):
    w.main.write_text("fn main() {\n    var turns = 0\n    while turns >= 0 {\n        turns += 1\n    }\n}\n")
    w.play("f5", 300, "f6", 60)
    assert w.session()["line_0"] in (2, 3), w.session()
    w.play("f5", 300, "f9", 60, "shift f5", 10)


def debugs_new_code(w):
    """A saved change reaches the program, and its breakpoints stay with their lines."""
    w.environment["SDL_VIDEODRIVER"] = "dummy"
    w.main.write_text("""import fs
import game
class Demo extends App {
    var turns: Int = 0
    override fn update(dt: Float) {
        this.turns += 1
        _ = fs.writeText("old", "${this.turns}")
    }
}
fn main() { run(Demo(), 64, 48, "demo", 1) }
""")
    w.play("f5", 400, "down", "down", "down", "down", "down", "end", "enter", "text=_%20=%20fs.writeText(%22new%22,%20%22%22)", 5, "ctrl s", 500,
           stop_at(8), 120, frames=200)
    assert Path(w.project, "new").exists() and Path(w.project, "old").exists()
    assert w.session()["line_0"] == 7 and stops(w) == [8], w.session()


def keeps_the_palette_open(w):
    """A quick click on the three dots, and one on a command."""
    w.play("mouse=1786,18", "mouse=1786,18 mouse1", 20, "text=new%20file", "enter", 3, "ctrl a", "text=dots.rook", "enter", 5)
    assert Path(w.project, "dots.rook").exists()
    w.play("mouse=1786,18", "mouse=1786,18 mouse1", 20, "text=new%20file", "mouse=800,60", "mouse=800,60 mouse1", 3, "ctrl a", "text=two.rook", "enter", 5)
    assert Path(w.project, "two.rook").exists()
    # A click elsewhere closes it, and the letters go to the page.
    w.play("mouse=1786,18", "mouse=1786,18 mouse1", 20, "mouse=300,600", "mouse=300,600 mouse1", 5, "text=//", "ctrl s")
    assert any("//" in file.read_text() for file in w.project.rglob("*.rook"))


def edits_lines(w):
    w.main.write_text("one\ntwo\nthree\n")
    w.play("alt down", "alt shift down", "ctrl enter", "text=new", "ctrl shift k", "ctrl s")
    assert w.main.read_text() == "two\none\none\nthree\n", w.main.read_text()


def switches_files(w):
    other = w.project / "src/other.rook"
    other.write_text("a\nb\n")
    w.play("ctrl p", "text=other.rook", "enter", 5, "ctrl tab", 3, "ctrl tab", 3, "text=x", "ctrl s", "alt 1", 3, "text=//", "ctrl s")
    assert other.read_text() == "xa\nb\n" and w.main.read_text() == "//" + MAIN, (other.read_text(), w.main.read_text())
    w.play("alt 2", 3, "ctrl w", 3, "ctrl shift t", 5, "text=y", "ctrl s")
    assert "y" in other.read_text(), other.read_text()


def goes_back(w):
    w.play("ctrl g", "text=4", "enter", 3, "alt left", 3)
    assert w.session()["line_0"] == 0
    w.play("ctrl g", "text=4", "enter", 3, "alt left", 3, "alt right", 3)
    assert w.session()["line_0"] == 3


def finds_again(w):
    w.main.write_text("cat dog\ncat\ncat\n")
    w.play("ctrl f", "text=cat", "escape", 3, "f3", "f3", "f3", "shift f3", "text=x", "ctrl s")
    assert w.main.read_text() == "cat dog\nx\ncat\n", w.main.read_text()


def changes_found_text(w):
    """The search is open while the text gets shorter, in every way that this can happen."""
    text = "x\n" + "word cat word cat\n" * 6
    for steps in (["mouse=700,209 mouse1", 3, "ctrl a", "delete", 5, "ctrl z", 5, "ctrl y", 5],
                  ["mouse=700,234 mouse1", 3, "ctrl shift k", "ctrl shift k", "ctrl shift k", "ctrl shift k", 5],
                  ["mouse=700,234 mouse1", 3, "ctrl backspace", "ctrl backspace", "ctrl x", 5, "ctrl z", "ctrl z", 5],
                  ["mouse=700,234 mouse1", 3, "f1", "text=delete%20lines", "enter", 5, "f1", "text=undo", "enter", 5],
                  ["ctrl n", "ctrl a", "text=src/empty.rook", "enter", 5, "ctrl tab", 5, "ctrl tab", 5]):
        w.main.write_text(text)
        w.play("ctrl f", "text=cat", 3, *steps, "ctrl s", 5)
    # Another file with as many changes as this one.
    (w.project / "src/other.rook").write_text("y\n")
    w.main.write_text(text)
    w.play("ctrl p", "text=other.rook", "enter", 5, "ctrl tab", 5, "ctrl f", "text=cat", 5, "escape", "ctrl f", "ctrl tab", 5, "ctrl tab", 5)
    changed = threading.Timer(3, lambda: w.main.write_text("x\n"))
    w.main.write_text(text)
    changed.start()
    w.play("ctrl f", "text=cat", 700)


def survives_empty_lists(w):
    w.play("ctrl p", "text=nothingiscalledthis", 3, "down", "up", "enter", "escape", 3, "mouse=320,54 mouse1", 3, "ctrl w", 3, *["tab", "left", "right"] * 8, "ctrl tab", "f3")


def changes_files_beside_brackets(w):
    w.main.write_text("{\n}\n")
    (w.project / "src/other.rook").write_text("\n\n\n")
    w.play("ctrl p", "text=other.rook", "enter", 5, "ctrl tab", 5, "ctrl tab", 5, "ctrl tab", 5)


def run(test):
    with tempfile.TemporaryDirectory() as folder:
        try:
            test(Window(folder))
        except (AssertionError, subprocess.TimeoutExpired) as error:
            return f"{test.__name__}:{error.__traceback__.tb_next.tb_lineno}: {error!r}"[:600]


tests = [changes_files_beside_brackets, survives_empty_lists, changes_found_text, keeps_the_palette_open, edits_lines, switches_files, goes_back, finds_again, saves, keeps_unsaved_text, makes_files, asks_before_deleting, renames, loads_outside_changes, replaces, follows_errors, stops_at_breakpoints, steps, moves_breakpoints, shows_failures,
         pauses_programs, debugs_new_code, stops_programs, completes, formats, jumps, paints, fills_and_undoes, places_things, moves_and_edits_things, types_fast, makes_levels, switches_to_text, keeps_unsaved_levels]
wanted = sys.argv[2:]
with concurrent.futures.ThreadPoolExecutor(4) as pool:
    failures = [text for text in pool.map(run, [t for t in tests if not wanted or t.__name__ in wanted]) if text]
print("\n".join(failures) or "ok")
sys.exit(bool(failures))
