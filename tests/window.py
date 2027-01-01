"""Replays keys and clicks in the whole window and checks the files that result."""
import concurrent.futures
import json
import os
from pathlib import Path
import shutil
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
        (self.project / "rook.json").write_text('{"name": "demo", "entry": "src/main.rk"}')
        self.main = self.project / "src/main.rk"
        self.main.write_text(MAIN)
        self.environment = dict(os.environ, XDG_DATA_HOME=str(self.data), CASIDE_ROOK=rook, CASIDE_SIZE="laptop")

    def play(self, *steps, frames=60, extra=(), renderer="software"):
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
            if isinstance(step, tuple):
                # A finger that stays for a number of frames.
                lines.append(f"{at} {step[0]}")
                at += step[1]
                if len(step) < 3:
                    lines.append(f"{at}")
                    at += 1
                continue
            lines.append(f"{at} {step}")
            if held and "mouse1" in step:
                at += 2
                continue
            lines.append(f"{at + 1}" + (" " + step if step.startswith("mouse=") and "mouse1" not in step else ""))
            at += 3
        replay = self.data.parent / "keys.input"
        replay.write_text("\n".join(lines) + "\n")
        done = subprocess.run([rook, "run", repo, "--headless", "--renderer", renderer, *extra, "--frames", str(at + frames),
                               "--input", replay, *(["--", self.project] if self.project else [])], env=self.environment, capture_output=True, text=True, timeout=100)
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


def legacy_sources(w):
    """A named legacy entry takes precedence over the default. Both kinds can be edited."""
    legacy = w.project / "src/main.rook"
    legacy.write_text("fn main() {\nprint(1+2)\n}\n")
    (w.project / "rook.json").write_text(json.dumps({"name": "demo", "entry": "src/main.rook"}))
    w.play(120, "ctrl shift i", 60, "ctrl s")
    assert "    print(1 + 2)" in legacy.read_text() and w.main.read_text() == MAIN
    w.play("ctrl p", "text=main.rk", "enter", 3, "text=//", "ctrl s")
    assert w.main.read_text() == "//" + MAIN


def prefers_rk(w):
    (w.project / "rook.json").write_text('{"name":"demo"}')
    legacy = w.project / "src/main.rook"
    legacy.write_text(MAIN)
    saves(w)
    assert legacy.read_text() == MAIN


def project_entry(w):
    custom = w.project / "src/launch.rk"
    custom.write_text(MAIN)
    (w.project / "rook.json").write_text(json.dumps({"name": "demo", "entry": "src/launch.rk"}))
    w.play("text=//", "ctrl s")
    assert custom.read_text() == "//" + MAIN and w.main.read_text() == MAIN


def keeps_unsaved_text(w):
    w.play("text=//%20draft", "enter")
    assert w.main.read_text() == MAIN
    assert w.session()["text_0"] == "// draft\n" + MAIN
    w.play("ctrl s")
    assert w.main.read_text() == "// draft\n" + MAIN


def makes_files(w):
    w.play("ctrl n", "ctrl a", "text=src/enemy.rk", "enter", "text=namespace%20enemy", "ctrl s")
    assert Path(w.project, "src/enemy.rk").read_text() == "namespace enemy"


def asks_before_deleting(w):
    row = "mouse=90,104"
    w.play(f"{row} mouse3", "mouse=130,234", "mouse=130,234 mouse1", "escape")
    assert w.main.exists()
    w.play(f"{row} mouse3", "mouse=130,234", "mouse=130,234 mouse1", "enter")
    assert not w.main.exists() and w.session()["count"] == 0


def renames(w):
    w.play("text=//", "mouse=90,104 mouse3", "mouse=130,206", "mouse=130,206 mouse1", "ctrl a", "text=start.rk", "enter", "ctrl s")
    assert not w.main.exists() and Path(w.project, "src/start.rk").read_text() == "//" + MAIN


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
    """The stopped process must be gone when the editor writes the next file."""
    w.main.write_text("""import time
import fs
fn main() {
    _ = fs.writeText("started", "")
    for i in 0..3000 {
        let go = match fs.exists("continue.txt") { Ok(ready) => ready, Err(_) => false }
        if go { _ = fs.writeText("late", ""); return }
        time.sleepMillis(10)
    }
}
""")
    w.play("ctrl f5", 200, "shift f5", 10, "ctrl n", "ctrl a", "text=continue.txt", "enter", "ctrl s", 60)
    assert Path(w.project, "started").exists()
    assert Path(w.project, "continue.txt").exists()
    assert not Path(w.project, "late").exists()
    assert not games(w)


def completes(w):
    w.main.write_text("import strings\nfn main() {\n    \n}\n")
    w.play("down", "down", "end", "text=strings.repe", 200, "enter", "ctrl s")
    assert "    strings.repeat()\n" in w.main.read_text(), w.main.read_text()


def suggest(w, text, *steps):
    """Types at `|` and gives back the file."""
    before = text[:text.index("|")]
    w.main.write_text(text.replace("|", ""))
    w.play("ctrl home", *["down"] * before.count("\n"), "end", 150, *steps, 5, "ctrl s")
    return w.main.read_text()


def completes_locals(w):
    text = suggest(w, "fn main() {\n    let counter = 1\n    |\n}\n", "text=cou", 60, "enter")
    assert "    counter\n}" in text, text


def completes_broken_files(w):
    text = suggest(w, "class A {\n    var speed: Int = 1\n    fn go() {\n        |\n    }\n}\nfn bad( { let = }\n", "text=this.sp", 60, "enter")
    assert "        this.speed\n" in text, text


def completes_imports(w):
    text = suggest(w, "import strings\nfn main() {\n    |\n}\n", "text=json.par", 80, "enter", "text=1")
    assert text == "import strings\nimport json\nfn main() {\n    json.parse(1)\n}\n", text
    text = suggest(w, "import strings\nfn main() {\n    |\n}\n", "text=json.par", 80, "enter", 5, "ctrl z")
    assert text == "import strings\nfn main() {\n    json.par\n}\n", text


def completes_overrides(w):
    text = suggest(w, "class A { fn area(by: Int) -> Int { return by } }\nclass B extends A {\n    |\n}\nfn main() {}\n", "text=override%20fn%20", 60, "enter", "text=%20%2B%201")
    assert "    override fn area(by: Int) -> Int {\n        return super.area(by) + 1\n    }\n}" in text, text


def completes_loosely(w):
    text = suggest(w, "fn drawSomeText(size: Int) {}\nfn main() {\n    |\n}\n", "text=dst", 60, "enter", "text=4")
    assert "    drawSomeText(4)\n" in text, text


def completes_with_the_mouse(w):
    names = "".join(f"    let value{i:02} = {i}\n" for i in range(20))
    text = suggest(w, "fn main() {\n" + names + "    |\n}\n", "text=value", 60, "mouse=345,660", "mouse=345,660 wheeldown", "mouse=345,660", "mouse=345,660 mouse1", "mouse=345,660")
    line = text.split("\n")[21].strip()
    assert line.startswith("value") and int(line[5:]) >= 3, text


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
    made = [file.read_text() for file in w.project.rglob("made.rk")]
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
    w.play("f5", 400, "shift escape", "ctrl tab", "down", "down", "down", "down", "down", "end", "enter", "text=_%20=%20fs.writeText(%22new%22,%20%22%22)", 5, "ctrl s", 500,
           stop_at(8), 120, frames=200)
    assert Path(w.project, "new").exists() and Path(w.project, "old").exists()
    assert w.session()["line_0"] == 7 and stops(w) == [8], w.session()


def menu(x, y):
    """Opens a menu and chooses the row there."""
    return [f"mouse={x},18", f"mouse={x},18 mouse1", 2, f"mouse={x + 20},{y}", f"mouse={x + 20},{y} mouse1", 2]


def keeps_the_palette_open(w):
    """A quick click on the command that opens the list, and one on a command."""
    w.play(*menu(185, 53), 20, "text=new%20file", "enter", 3, "ctrl a", "text=dots.rk", "enter", 5)
    assert Path(w.project, "dots.rk").exists()
    w.play(*menu(185, 53), 20, "text=new%20file", "mouse=800,60", "mouse=800,60 mouse1", 3, "ctrl a", "text=two.rk", "enter", 5)
    assert Path(w.project, "two.rk").exists()
    # A click elsewhere closes it, and the letters go to the page.
    w.play(*menu(185, 53), 20, "mouse=300,600", "mouse=300,600 mouse1", 5, "text=//", "ctrl s")
    assert any("//" in file.read_text() for file in w.project.rglob("*.rk"))


def edits_lines(w):
    w.main.write_text("one\ntwo\nthree\n")
    w.play("alt down", "alt shift down", "ctrl enter", "text=new", "ctrl shift k", "ctrl s")
    assert w.main.read_text() == "two\none\none\nthree\n", w.main.read_text()


def erases_where_the_cursor_is(w):
    line = '    override fn update(dt: Float) {        \tif pressed("f11") { display.toggleFullscreen() }'
    w.main.write_text(f"fn a() {{\n{line}\n        if b {{\n")
    # In front of the "if", where the picture shows it.
    w.play(*click("mouse=655,134"), "backspace", "backspace", "ctrl s")
    assert w.main.read_text().splitlines()[1] == line.replace(" \t", ""), w.main.read_text()


def switches_files(w):
    other = w.project / "src/other.rk"
    other.write_text("a\nb\n")
    w.play("ctrl p", "text=other.rk", "enter", 5, "ctrl tab", 3, "ctrl tab", 3, "text=x", "ctrl s", "alt 1", 3, "text=//", "ctrl s")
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
                  ["ctrl n", "ctrl a", "text=src/empty.rk", "enter", 5, "ctrl tab", 5, "ctrl tab", 5]):
        w.main.write_text(text)
        w.play("ctrl f", "text=cat", 3, *steps, "ctrl s", 5)
    # Another file with as many changes as this one.
    (w.project / "src/other.rk").write_text("y\n")
    w.main.write_text(text)
    w.play("ctrl p", "text=other.rk", "enter", 5, "ctrl tab", 5, "ctrl f", "text=cat", 5, "escape", "ctrl f", "ctrl tab", 5, "ctrl tab", 5)
    changed = threading.Timer(3, lambda: w.main.write_text("x\n"))
    w.main.write_text(text)
    changed.start()
    w.play("ctrl f", "text=cat", 700)


def survives_empty_lists(w):
    w.play("ctrl p", "text=nothingiscalledthis", 3, "down", "up", "enter", "escape", 3, "mouse=320,54 mouse1", 3, "ctrl w", 3, *["tab", "left", "right"] * 8, "ctrl tab", "f3")


def changes_files_beside_brackets(w):
    w.main.write_text("{\n}\n")
    (w.project / "src/other.rk").write_text("\n\n\n")
    w.play("ctrl p", "text=other.rk", "enter", 5, "ctrl tab", 5, "ctrl tab", 5, "ctrl tab", 5)


PAGE = """<!-- The first menu -->
<column class="screen"   padding="10" spacing="8">
  <label id="title">Hello</label>
  <row spacing="4">   <button id="one" width="80" height="30">One</button>
    <button id="two" width="80" height="30">Two</button>
  </row>
  <include   src="none.ui"/>
</column>
"""
STYLE = """/* Colors */
label { color: #ffcc00 }   /* gold */
#one { radius: 4;
  fill: #203040 }
"""


def page(w, *steps, source=PAGE, style=STYLE, save=True, **options):
    """Opens a page, does something, and returns its text and the text of its style sheet."""
    assets = w.project / "assets"
    assets.mkdir(exist_ok=True)
    (assets / "menu.ui").write_text(source)
    (assets / "menu.style").write_text(style)
    w.play("ctrl p", "text=menu.ui", "enter", 6, *steps, 3, *(["ctrl s", 4] if save else []), **options)
    return (assets / "menu.ui").read_text(), (assets / "menu.style").read_text()


def on(x, y):
    """Where a point of the page is in the window, on its first screen."""
    return f"mouse={round(688 + x * 0.75)},{round(220 + y * 0.75)}"


def click(place, button=1):
    return [place, f"{place} mouse{button}", place]


ONE, TWO = on(50, 40), on(134, 40)


def keeps_pages(w):
    """Everything can be undone, up to the same bytes."""
    source = PAGE.replace("  <include   src=\"none.ui\"/>\n", "")
    steps = [*click(ONE), "ctrl d", "delete", *click(TWO), "ctrl g", "ctrl u", "right", "shift up", "delete"]
    changed, _ = page(w, *steps, source=source)
    assert changed != source
    assert page(w, *steps, *["ctrl z"] * 12, source=source) == (source, STYLE)


def changes_one_attribute(w):
    """Dragging the corner of a button, then its fields, then its style sheet."""
    corner, further = on(92, 55), on(112, 55)
    new, _ = page(w, *click(ONE), corner, "HOLD", corner + " mouse1", on(100, 55) + " mouse1", further + " mouse1", further)
    assert new == PAGE.replace('id="one" width="80"', 'id="one" width="100"'), new
    new, _ = page(w, *click(ONE), *click("mouse=1665,398"), "ctrl a", "text=120", "tab", "ctrl a", "text=44", "enter")
    assert new == PAGE.replace('id="one" width="80" height="30"', 'id="one" width="120" height="44"'), new
    new, style = page(w, *click(ONE), *click("mouse=1665,186"), "ctrl a", "text=Start", "enter")
    assert new == PAGE.replace(">One<", ">Start<") and style == STYLE, new


def moves_elements(w):
    """Behind the other button, and a copy with Alt."""
    end = on(168, 40)
    dragged = [*click(ONE), "HOLD", ONE + " mouse1", on(100, 40) + " mouse1", end + " mouse1", end + " mouse1", end]
    new, _ = page(w, *dragged)
    row = new[new.index("<row"):new.index("</row")]
    assert row.index('"two"') < row.index('"one"') and new.count("<button") == 2, new
    new, _ = page(w, *[step + " alt" if step != "HOLD" else step for step in dragged])
    assert new.count("<button") == 3 and 'id="one-2"' in new and new.index('"two"') < new.index('"one-2"'), new


def adds_elements(w):
    new, _ = page(w, *click(TWO), "a", 3, "text=checkbox", "enter", 4)
    assert "<checkbox" in new and new.index('"two"') < new.index("<checkbox") < new.index("</row"), new
    new, _ = page(w, *click("mouse=305,606"), 3, source="")
    assert "<column" in new, new
    # A template hides the usual element of its name, and a list keeps its one element.
    source = """<template name="meter" size="Float = 4"><label>{size}</label></template>
<column width="100%" height="100%">
  <list id="all" each="item in game.items" row-height="20" height="60" width="200"><label>one</label></list>
</column>
"""
    new, _ = page(w, *click(on(8, 8)), 2, "escape", 2, "a", 3, "text=meter", "enter", 4, source=source)
    assert "</list>\n  <meter" in new and "value=" not in new, new


def changes_styles(w):
    """A rule changes in its own file, which is saved with the page."""
    new, style = page(w, *click(ONE), *click("mouse=1650,334"), 3, "down", "enter", 4, *click("mouse=1700,686"), "ctrl a", "text=9", "enter")
    assert new == PAGE and style == STYLE.replace("radius: 4", "radius: 9"), (new, style)


def starts_pages(w):
    """From an empty page to a module of the program, with a class and its rule."""
    panels = repo.parent / "CastrelEngine/examples/panels"
    (w.project / "rook.json").write_text(json.dumps({"name": "demo", "entry": "src/main.rk", "dependencies": {"panels": str(panels)}}))
    new, style = page(w, *click("mouse=929,355"), 3, "a", 3, "text=column", "enter", 5, *click("mouse=1545,214"), 4, "enter", 4, "text=bar", "enter", 6,
                      *click("mouse=1700,278"), 4, "down", "enter", 4, *click("mouse=1700,566"), "text=8", "enter", 4, *click("mouse=600,700"), 4, *click("mouse=1590,394"), 5, source="", style="")
    assert new == '<column spacing="6" width="100%" height="100%" items-x="stretch" class="bar"/>\n' and style == ".bar { padding: 8 }\n", (new, style)
    assert (w.project / "src/menu.rk").read_text() == 'import panels as panels\n\n@generate panels.page("menu.ui", "menu.style")\n'


def joins_text_and_picture(w):
    new, _ = page(w, "ctrl e", 3, *click("mouse=1300,335"), "ctrl home", "down", "down", "end", "text=<label>x</label>", 4, "ctrl s", *click("mouse=580,337"), "delete")
    assert "<label>x</label>" in new and 'id="one"' not in new, new


def keeps_unsaved_pages(w):
    """Drafts of a page and of a style sheet that has no tab."""
    new, style = page(w, *click(ONE), *click("mouse=1650,334"), 3, "down", "enter", 4, *click("mouse=1700,686"), "ctrl a", "text=9", "enter", *click(TWO), "delete", 70, save=False)
    assert (new, style) == (PAGE, STYLE)
    w.play(12, "ctrl s", 5)
    new, style = [(w.project / "assets" / name).read_text() for name in ("menu.ui", "menu.style")]
    assert 'id="two"' not in new and "radius: 9" in style, (new, style)


def opens_broken_pages(w):
    source = PAGE.replace("</row>", "</rows>")
    assert page(w, *click(ONE), "delete", "a", 2, "escape", "ctrl e", 3, "ctrl e", source=source)[0] == source


GAME = """import game
import game.graphics as gfx
import game.ui as ui
import panels as panels

@generate panels.page("menu.ui", "menu.style")

class Shown extends App {
    var root: ui.Root = ui.Root()
    override fn init() { gfx.scaleMode("window"); gfx.sharp(); gfx.antialias(4); this.root.add(load()) }
    override fn draw() { rect(0, 0, 640, 360, 0x14161a); this.root.place(0, 0, 640, 360); this.root.draw() }
}
fn main() { run(Shown(), 640, 360, "Shown", 1) }
"""


def looks_like_the_game(w):
    """The picture of a page has the same pixels as its game."""
    from PIL import Image
    source = """<column id="all" padding="10" spacing="8">
  <row spacing="6"><heading>Night watch</heading><button id="one" width="90">Battle</button></row>
  <progress id="health" value="0.7" width="140"/><slider id="sound" value="0.4" width="140"/><checkbox id="music" value="true">Music</checkbox>
  <scroll height="60" width="200"><column spacing="4"><label>One</label><label>Two</label><label>Three</label><label>Four</label></column></scroll>
</column>
"""
    style = "button { fill: #704020; radius: 6; border: 2 #ffcc88; shadow: 0 2 4 #00000080 }\n"
    panels = repo.parent / "CastrelEngine/examples/panels"
    (w.project / "rook.json").write_text(json.dumps({"name": "demo", "entry": "src/main.rk", "dependencies": {"panels": str(panels)}}))
    w.main.write_text(GAME)
    shots = [w.data.parent / "game.png", w.data.parent / "canvas.png"]
    page(w, "0", 3, "g", 3, "mouse=1600,880", source=source, style=style, save=False, extra=["--screenshot", shots[1]], renderer="gl")
    done = subprocess.run([rook, "run", w.project, "--headless", "--renderer", "gl", "--frames", "40", "--screenshot", shots[0]], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    game, canvas = [Image.open(shot).convert("RGB") for shot in shots]
    # The page begins above the visible part.
    wanted = game.crop((0, 10, 640, 350)).tobytes()
    places = [(x, y) for x in range(586, 592) for y in range(121, 128) if canvas.crop((x, y + 10, x + 640, y + 350)).tobytes() == wanted]
    assert len(places) == 1, places


PLAYED = """
import game
import game.input as input
import fs
class Demo extends App {
    fn note(line: String) { _ = fs.writeText("log", match fs.readText("log") { Ok(text) => text, Err(_) => "" } + line + "\\n") }
    override fn init() { this.note("start ${env.args().length}") }
    override fn resize(w: Int, h: Int) { this.note("size ${w} ${h}") }
    override fn update(dt: Float) {
        if pressed("mouse1") { this.note("mouse ${mouseX()} ${mouseY()}") }
        if input.typedText() != "" { this.note("text ${input.typedText()}") }
        if released("shift") { this.note("shift up") }
        if pressed("f6") { this.note("f6") }
        if pressed("q") { assert(false, "broken game") }
    }
    override fn draw() { clear(0x204060) }
}
fn main() { let config = GameConfig(320, 180, "Demo", 1); config.resizable = true; config.quitOnEscape = false; runWithConfig(Demo(), config) }
""".replace("import fs\n", "import env\nimport fs\n", 1)


def played(w):
    w.environment["SDL_VIDEODRIVER"] = "dummy"
    w.main.write_text(PLAYED)


def log(w):
    return Path(w.project, "log").read_text().splitlines()


def compact_preview(w):
    """The 2x preview fills its pane and a press puts a marker under the pointer."""
    from PIL import Image
    w.environment["CASIDE_SIZE"] = "phone"
    w.main.write_text("""import game
import game.graphics as gfx
class Demo extends App {
    var x: Float = -20
    var y: Float = -20
    override fn init() { gfx.scaleMode("stretch") }
    override fn update(dt: Float) {
        if pressed("mouse1") { this.x = mouseX(); this.y = mouseY() }
    }
    override fn draw() {
        clear(0x1b3561)
        gfx.rectangle(this.x - 5, this.y - 5, 10, 10, gfx.Color(0xf01c5c))
    }
}
fn main() { run(Demo(), 320, 180, "Preview", 2) }
""")
    shot = w.data.parent / "preview.png"
    w.play("ctrl f5", 170, *click("mouse=100,265"), renderer="gl", extra=["--screenshot", shot])
    image = Image.open(shot).convert("RGB")
    assert image.size == (1544, 720)
    assert image.getpixel((40, 460)) == (27, 53, 97)
    assert image.getpixel((200, 530)) == (240, 28, 92)


def marks_lines_on_a_phone(w):
    """A tap beside a line number sets a breakpoint and another one removes it."""
    w.environment["CASIDE_SIZE"] = "phone"
    w.play(60, *click("mouse=20,122"), 60)
    assert stops(w) == [2], w.session()
    w.play(60, *click("mouse=20,122"), 60)
    assert stops(w) == [], w.session()


def waits_for_the_finger(w):
    """A finger clicks when it goes up. Staying for the hint or sliding away does nothing."""
    played(w)
    w.environment["CASIDE_SIZE"] = "phone"
    run, side, text, off = (f"touch0={at} mouse={at} mouse1" for at in ("587,22", "25,22", "600,250", "400,200"))
    w.play(60, (run, 60), 200)
    w.play(60, (run, 5, "on"), (off, 5), 200)
    assert not (w.project / "log").exists(), log(w)
    # The drawer covers the text, and a tap beside it only closes the drawer.
    w.play(60, (side, 4), 30, (text, 4), 30, "text=no", "ctrl s", 10)
    assert w.main.read_text() == PLAYED
    w.play(60, (side, 4), 30, (text, 4), 30, (text, 4), 30, "text=//", "ctrl s", 10)
    assert "//" in w.main.read_text()
    w.main.write_text(PLAYED)
    w.play(60, (run, 5), 220)
    assert "start 0" in log(w), log(w)


def types_above_a_keyboard(w):
    """On a phone on its side, the keyboard leaves the whole height above it to the text."""
    from PIL import Image
    w.environment["CASIDE_SIZE"] = "phone"
    w.main.write_text("fn main() {\n    print(1)\n}\n" + "// more\n" * 30)
    touch = "touch0=400,97 mouse=400,97 mouse1 keyboard=234"
    shots = [w.data.parent / "open.png", w.data.parent / "closed.png"]
    w.play(60, (touch, 4, "on"), ("keyboard=234", 20, "on"), frames=-3, extra=["--screenshot", shots[0]])
    w.play(60, (touch, 4, "on"), ("keyboard=234", 20), 20, extra=["--screenshot", shots[1]])
    typing, whole = (Image.open(shot).convert("RGB") for shot in shots)
    # The button that runs the game gives way to text, and comes back with the room.
    green = [any(g > 150 and r < 120 and b < 150 for _, (r, g, b) in image.crop((550, 8, 580, 38)).getcolors()) for image in (typing, whole)]
    assert green == [False, True], green


def shows_games_in_a_tab(w):
    """The game takes all keys until Shift Esc, and those keys change no file."""
    played(w)
    w.play("ctrl f5", 300, "text=hi", "f6", 5, *click("mouse=349,202"), 5, "HOLD", "shift", "shift escape", 10, "text=no", "ctrl s", "ctrl tab", 5, "text=//", "ctrl s", "ctrl tab", 5, "text=me", 20, "ctrl f5", 300)
    lines = log(w)
    assert lines.count("start 0") == 2 and "text hi" in lines and "f6" in lines and "text me" in lines and "text no" not in lines, lines
    assert any(line.startswith("mouse 4 22") for line in lines), lines
    assert w.main.read_text() == "//" + PLAYED
    session = w.session()
    assert session["where"] == "tab" and session["played"], session


def preview_settings(w):
    """The size and auto quality have independent checkmarks and survive a restart."""
    played(w)
    sizes = [*click("mouse=355,86"), 3]
    w.play("ctrl f5", 220, *sizes, "down", "enter", 15, *sizes, "text=a", "enter")
    session = w.session()
    assert session["size"] == 1 and not session["autoPreview"], session
    w.play("ctrl f5", 220, *sizes, "text=a", "enter")
    session = w.session()
    assert session["size"] == 1 and session["autoPreview"], session
    assert w.main.read_text() == PLAYED and not games(w)


def shows_games_beside_the_files(w):
    played(w)
    w.play("ctrl shift p", "text=run%20beside", 5, "enter", 5, "ctrl f5", 300, "text=//", "ctrl s", 5, *click("mouse=1300,400"), 5, "text=hi", 10)
    lines = log(w)
    assert "text hi" in lines and not any("//" in line for line in lines), lines
    assert w.main.read_text() == "//" + PLAYED and w.session()["where"] == "beside"
    assert not games(w), "a game outlives the window"


def reloads_legacy_module(w):
    """A .rk game picks up a .rook edit while its preview stays open."""
    from PIL import Image
    w.environment["CASIDE_SIZE"] = "1280x800"
    shade = w.project / "src/shade.rook"
    shade.write_text("namespace shade\nfn color() -> Int { return 0x1b3561 }\n")
    w.main.write_text("""import fs
import game
import game.graphics as gfx
import shade
class Demo extends App {
    var previous: Int = 0
    override fn init() { gfx.scaleMode("stretch") }
    override fn update(dt: Float) {
        if this.previous != shade.color() {
            let old = match fs.readText("colors") { Ok(text) => text, Err(_) => "" }
            _ = fs.writeText("colors", old + "${this.previous} ${shade.color()}\\n")
            this.previous = shade.color()
        }
    }
    override fn draw() { clear(this.previous) }
}
fn main() { run(Demo(), 320, 180, "Live", 2) }
""")
    shot = w.data.parent / "live.png"
    w.play("ctrl p", "text=shade.rook", "enter", 5, "ctrl shift p", "text=run%20beside", "enter", 5,
           "ctrl f5", 240, "ctrl home", "down", "home", "shift end",
           "text=fn%20color()%20-%3E%20Int%20%7B%20return%200x175b53%20%7D", "ctrl s", 220,
           renderer="gl", extra=["--screenshot", shot])
    assert "0x175b53" in shade.read_text(), shade.read_text()
    assert (w.project / "colors").read_text().splitlines() == [f"0 {0x1b3561}", f"{0x1b3561} {0x175b53}"]
    assert Image.open(shot).convert("RGB").getpixel((1000, 400)) == (23, 91, 83)
    assert not games(w)


def survives_broken_games(w):
    played(w)
    w.play("ctrl f5", 300, "q", 90, *click("mouse=960,522"), 300, "text=again", 10, "shift f5", 20, "text=//", "ctrl s", 5)
    lines = log(w)
    assert lines.count("start 0") == 2 and "text again" in lines, lines
    assert w.main.read_text() == "//" + PLAYED
    assert not games(w), "a game outlives the window"


def returns_to_games(w):
    """A breakpoint shows its line, and going on shows the game again."""
    played(w)
    line = PLAYED.split("\n").index('        if pressed("f6") { this.note("f6") }') + 1
    w.play(stop_at(line), "f5", 400, "shift escape", "f5", 60, stop_at(line), "f5", 60, "text=hi", 10)
    assert "text hi" in log(w), log(w)
    assert w.session()["line_0"] == line - 1 and w.main.read_text() == PLAYED


def shows_where_time_goes(w):
    """The running game writes a report, which opens beside it."""
    played(w)
    # The button of the panel, then ten seconds of recording.
    w.play("ctrl f5", 300, "shift escape", 5, "ctrl shift r", 60, *click("mouse=320,841"), 1500)
    files = list(w.project.glob("castrel-report-*.json"))
    assert len(files) == 1, files
    report = json.loads(files[0].read_text())
    assert w.main.read_text() == PLAYED and not games(w)
    assert report["summary"]["frames"] > 100 and len(report["frames"]) == report["summary"]["frames"], report["summary"]


def content(w, files, *steps):
    """Opens files and gives the lines of the panel with problems, which the F8 key goes through."""
    for name, text in files.items():
        path = w.project / "assets" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
    w.play("ctrl p", "text=" + next(iter(files)), "enter", 40, *steps)


SHADER = """import "tools.rksl"
shader Fade {
    uniform power: Float = 1
    fn first() -> Float { return nope }
    fragment fn main(input: SpriteInput) -> Vec4 {
        return input.colour * power
    }
}
"""


def marks_shaders(w):
    # F8 goes to a mistake, and what is typed there shows which one it was.
    files = {"fade.rksl": SHADER, "tools.rksl": "module tools {\n    fn half(x: Float) -> Float { return x / 2 }\n}\n"}
    content(w, files, "f8", "text=A", 30, "f8", "text=B", "ctrl s")
    text = (w.project / "assets/fade.rksl").read_text()
    assert "return Anope" in text and "Bcolour" in text, text


def marks_tables(w):
    content(w, {"data.json": '{"a": 1\n "b": [2,]}\n'}, "f8", "text=,", 60, "f8", "delete", "ctrl s")
    assert json.loads((w.project / "assets/data.json").read_text()) == {"a": 1, "b": [2]}


def marks_pages(w):
    content(w, {"menu.ui": '<column>\n    <lable/>\n</column>\n', "menu.style": ".a { width: x }\n"}, "f8", 10, "text=X", "ctrl s")
    text = (w.project / "assets/menu.ui").read_text() + (w.project / "assets/menu.style").read_text()
    assert text.count("X") == 1, text


def copies_from_broken_pages(w):
    # The canvas still shows the last text that was fine, which is longer than the one there is now.
    steps = ["ctrl e", 3, *click("mouse=1300,335"), "ctrl a", "text=%3C", 4, *click("mouse=580,337"), 4, "ctrl c", 4]
    assert page(w, *steps)[0] == "<"


def finds_templates(w):
    # Without a program, the page takes the templates of its folder, so only the real mistake is left.
    content(w, {"menu.ui": '<column>\n    <box/>\n    <lable/>\n</column>\n', "bits.ui": '<template name="box"><row/></template>\n'}, "f8", 10, "text=X", "ctrl s")
    assert "<Xlable/>" in (w.project / "assets/menu.ui").read_text() or "X<lable/>" in (w.project / "assets/menu.ui").read_text(), (w.project / "assets/menu.ui").read_text()


def completes_shaders(w):
    files = {"fade.rksl": SHADER.replace("nope", "1").replace("colour", "color"), "tools.rksl": "module tools {\n    fn half(x: Float) -> Float { return x / 2 }\n}\n"}
    content(w, files, "ctrl home", "down", "down", "down", "end", "left", "left", "text=%20+%20tools.ha", 40, "enter", "text=(1)", 40, "ctrl s")
    text = (w.project / "assets/fade.rksl").read_text()
    assert "return 1 + tools.half(1) }" in text, text


def runs_menus(w):
    other = w.project / "src/other.rk"
    other.write_text("a\n")
    # From the mouse, over a second title, and from the keyboard.
    w.play(*menu(28, 53), "ctrl a", "text=src/by_mouse.rk", "enter", 5)
    assert (w.project / "src/by_mouse.rk").exists()
    w.play("mouse=68,18", "mouse=68,18 mouse1", 2, "mouse=30,18", 2, "mouse=60,81", "mouse=60,81 mouse1", 2, "ctrl a", "text=src/folder", "enter", 5)
    assert (w.project / "src/folder").is_dir()
    w.play("alt", 2, "right", "left", "down", "enter", 2, "ctrl a", "text=src/by_key.rk", "enter", 5)
    assert (w.project / "src/by_key.rk").exists()
    w.play("alt f", 2, "escape", "text=x", "ctrl s", frames=10)
    # Without a file to work on, the commands do nothing.
    before = w.main.read_text()
    w.play("ctrl w", 3, "ctrl w", 3, "ctrl w", 3, *menu(68, 118), "text=y", "ctrl s")
    assert w.main.read_text() == before


def preferences(w):
    return json.loads(next(w.data.rglob("preferences*")).read_text())


def closes_the_side(w):
    pull = lambda *points: [f"mouse={points[0]},400", "HOLD", *[f"mouse={x},400 mouse1" for x in points], f"mouse={points[-1]},400"]
    w.play(*pull(249, 200, 120, 60, 4))
    assert not preferences(w)["sideShown"]
    w.play(*pull(2, 40, 200, 320))
    assert preferences(w)["sideShown"] and abs(preferences(w)["side"] - 320) < 4, preferences(w)
    # Too far and back again, the line stays under the pointer.
    w.play(*pull(320, 100, 30, 100, 300))
    assert preferences(w)["sideShown"] and abs(preferences(w)["side"] - 300) < 4, preferences(w)


def slide(*points):
    return [f"mouse={points[0]}", "HOLD", *[f"mouse={point} mouse1" for point in points], f"mouse={points[-1]}"]


def changes_sizes_without_selecting(w):
    # The lines reach a little over the text. It keeps its cursor.
    w.play("down", *slide("251,180", "300,200", "340,230"), 3, "text=//side", "ctrl s")
    assert w.main.read_text() == MAIN.replace("fn main", "//sidefn main") and preferences(w)["side"] > 320
    w.main.write_text(MAIN)
    w.play("ctrl home", "down", "ctrl j", 5, *slide("600,688", "700,300", "800,160"), 3, "text=//panel", "ctrl s")
    assert w.main.read_text() == MAIN.replace("fn main", "//panelfn main") and preferences(w)["panel"] > 560


def changes_the_game_without_selecting(w):
    played(w)
    w.play("ctrl shift p", "text=run%20beside", 5, "enter", 5, "ctrl f5", 200, "shift escape", *slide("1025,300", "900,200", "500,130"), 3, "text=//", "ctrl s", 5)
    assert w.main.read_text() == "//" + PLAYED and w.session()["share"] > 0.7, w.session()


def keeps_room_for_files(w):
    w.play("ctrl j", 5, *slide("600,690", "600,400", "600,200"), 5)
    chosen = preferences(w)["panel"]
    assert chosen > 580
    w.environment["CASIDE_SIZE"] = "1280x606"
    w.play("mouse=700,158", "mouse=700,158 mouse1", 3, "text=//low", "ctrl s")
    assert w.main.read_text() == MAIN.replace('("hello")', '("hello")//low') and preferences(w)["panel"] == chosen


def returns_to_the_start(w):
    draft = "// not saved yet\n"
    w.play("text=" + draft.strip().replace(" ", "%20"), "enter", 3, *menu(28, 388), 5, "ctrl n", "ctrl s", "f5", "ctrl j", "ctrl b", "text=x", 20)
    assert w.main.read_text() == MAIN and preferences(w)["open"] == ""
    assert w.session()["text_0"] == draft + MAIN
    # The next window begins there, and the project in the list brings the text back.
    before, w.project = w.project, ""
    w.play(5, "mouse=850,268", "mouse=850,268 mouse1", 10, "ctrl s")
    w.project = before
    assert w.main.read_text() == draft + MAIN, w.main.read_text()
    w.play(*menu(28, 388), 3, "mouse=1297,268", "mouse=1297,268 mouse1", 3)
    assert preferences(w)["recent"] == ""


def sorts_tabs(w):
    for name in ["b.rk", "c.rk"]:
        (w.project / "src" / name).write_text("a\n")
        w.play("ctrl p", "text=" + name, "enter", 5)
    pull = [f"mouse={x},52 mouse1" for x in (300, 330, 420, 500, 560)]
    w.play("mouse=300,52", "HOLD", *pull, "mouse=560,52", 3)
    session = w.session()
    names = [Path(session[f"path_{i}"]).name for i in range(3)]
    assert names == ["b.rk", "c.rk", "main.rk"] and session["current"] == 2, (names, session["current"])


def export(w, *steps, **options):
    return w.play(120, "ctrl shift b", 60, *steps, **options)


HERO = "namespace hero\n// 🌙 scale\nclass Hero {\n    var life: Int = 3\n    fn hurt(by: Int, twice: Bool = false) -> Int { return this.life - by }\n}\nfn scale(by: Int) -> Int { return by * 2 }\n"
DUEL = 'import hero\nfn main() {\n    let one = hero.Hero()\n    let scale = 4\n    print("🌙 ${one.hurt(1)}"); print(hero.scale(one.life) + scale)\n}\n'


def heroes(w):
    (w.project / "src/hero.rk").write_text(HERO)
    (w.project / "tests").mkdir()
    (w.project / "tests/hero.rk").write_text('import src.hero\ntest "scales" { assert(hero.scale(2) == 4, "scale") }\n')
    w.main.write_text(DUEL)
    return lambda: {path.relative_to(w.project).as_posix(): path.read_text() for path in w.project.rglob("*.rk")}


def go(line, column=1):
    return ("ctrl g", f"text={line}", "enter", *["right"] * (column - 1))


CALL = go(5, DUEL.split("\n")[4].index("scale(") + 2)


def changes_names(w):
    files = heroes(w)
    before = files()
    # hero.scale in the call, not the local with the same name.
    w.play(40, *CALL, "f2", 60, "text=double", 5, "enter", 90)
    after = files()
    assert after["src/main.rk"] == DUEL.replace("hero.scale", "hero.double"), after
    assert after["src/hero.rk"] == HERO.replace("fn scale", "fn double") and "hero.double(2)" in after["tests/hero.rk"]
    assert subprocess.run([rook, "test", w.project / "tests/hero.rk"], capture_output=True).returncode == 0
    # One undo takes it back everywhere, and redo does it again.
    for path, text in before.items():
        (w.project / path).write_text(text)
    shutil.rmtree(w.data)
    w.play(40, *CALL, "f2", 60, "text=double", 5, "enter", 90, "ctrl z", 60)
    assert files() == before
    shutil.rmtree(w.data)
    w.play(40, *CALL, "f2", 60, "text=double", 5, "enter", 90, "ctrl z", 30, "ctrl y", 60)
    assert files() == after


def keeps_open_files_open(w):
    files = heroes(w)
    # The other file has text that is not saved. It gets the name, but nobody saves it.
    w.play(40, "ctrl p", "text=src/hero", 10, "enter", 20, "text=//%20mine", "enter", "ctrl tab", 40, *CALL, "f2", 60, "text=double", 5, "enter", 90)
    assert files()["src/hero.rk"] == HERO and "hero.double(2)" in files()["tests/hero.rk"]
    session = w.session()
    drafts = [session[key] for key in session if key.startswith("text_")]
    assert drafts == ["// mine\n" + HERO.replace("fn scale", "fn double")], drafts


def refuses_names(w):
    files = heroes(w)
    before = files()
    # A name of the system, a clash, and leaving the box.
    w.play(40, *go(2, 5), "f2", 60, "text=other", 5, "enter", 60)
    w.play(40, *go(3, 10), "f2", 60, "text=scale", 5, "enter", 90, "escape")
    w.play(40, *go(3, 10), "f2", 60, "text=other", 5, "escape", 30)
    assert files() == before


def lists_uses(w):
    heroes(w)
    # The third place of the function is in the tests.
    w.play(40, *CALL, "shift f12", 90, "mouse=400,826", "mouse=400,826 mouse1", 20)
    session = w.session()
    assert session["path_1"].endswith("tests/hero.rk") and (session["line_1"], session["column_1"]) == (1, 28), session


def exports_for_linux(w):
    w.main.write_text(MAIN)
    export(w, "enter", 200)
    made = w.project / "out/demo-linux"
    assert subprocess.run([made / "demo"], input="", capture_output=True, text=True, timeout=30, env={"PATH": "/usr/bin:/bin"}).stdout == "hello\n"
    assert w.session()["export"] == str(w.project / "out") and "castlevm" in w.session()["exported_0"]
    # The files of the last export give way, but others stay until the answer.
    w.main.write_text(MAIN.replace("hello", "again"))
    export(w, "enter", 200)
    assert subprocess.run([made / "demo"], input="", capture_output=True, text=True, timeout=30).stdout == "again\n"
    (made / "notes.txt").write_text("mine")
    export(w, "enter", 60, "escape", "enter", 5)
    assert (made / "notes.txt").read_text() == "mine"
    export(w, "enter", 60, "enter", 200)
    assert not (made / "notes.txt").exists() and (made / "demo").exists()
    assert [path.name for path in (w.project / "out").iterdir()] == ["demo-linux"]


def keeps_the_last_export(w):
    export(w, "enter", 200)
    made = w.project / "out/demo-linux"
    w.main.write_text(MAIN.replace('"hello"', "nothing"))
    export(w, "enter", 120, "enter", 10)
    session = w.session()
    assert (session["line_0"], session["column_0"]) == (2, 10), session
    assert [path.name for path in (w.project / "out").iterdir()] == ["demo-linux"] and (made / "demo").exists()


def saves_before_exports(w):
    w.play("text=//%20top", "enter", "ctrl shift b", 60, "enter", 200)
    assert w.main.read_text() == "// top\n" + MAIN and (w.project / "out/demo-linux/demo").exists()


def stops_exports(w):
    slow = Path(w.data.parent, "slow")
    slow.write_text(f'#!/bin/sh\nif [ "$1" = bundle ]; then mkdir -p "$4"; touch "$4/half"; sleep 60; fi\nexec {rook} "$@"\n')
    slow.chmod(0o755)
    w.environment["CASIDE_ROOK"] = str(slow)
    export(w, "enter", 60, "enter", 10)
    assert (w.project / "out").exists() and not list((w.project / "out").iterdir())
    (w.project / "out").rmdir()
    (w.project / "out").write_text("a file")
    export(w, "enter", 30)
    assert (w.project / "out").read_text() == "a file"


def names_missing_tools(w):
    w.environment["ROOK_PLATFORM_TOOLS"] = str(tools(w, "MISSING  Web runtime: get it", 1))
    export(w, "right", 5, "enter", 60)
    assert not (w.project / "out").exists()


def tools(w, line, status, name="web"):
    folder = w.data.parent / "tools"
    folder.mkdir(exist_ok=True)
    tool = folder / f"rook-platform-{name}"
    tool.write_text(f"""#!/usr/bin/env python3
import json, pathlib, sys
if sys.argv[1] == "doctor":
    print({line!r}); sys.exit({status})
project = json.loads((pathlib.Path(sys.argv[2]) / "project.json").read_text())
output = pathlib.Path(project["output"])
output.mkdir()
(output / "index.html").write_text(str(project["release"]))
""")
    tool.chmod(0o755)
    return folder


ANDROID = """#!/usr/bin/env python3
import json, os, pathlib, sys
if sys.argv[1] == "doctor":
    print("ok       Android SDK: here"); sys.exit()
project = json.loads((pathlib.Path(sys.argv[2]) / "project.json").read_text())
key = {name: os.environ.get("CASTREL_ANDROID_" + name) for name in ("KEYSTORE", "KEY_ALIAS", "KEYSTORE_PASSWORD", "KEY_PASSWORD")}
if key["KEYSTORE_PASSWORD"] == "wrong":
    print("android: signing failed", file=sys.stderr); print("java.io.IOException: keystore password was incorrect", file=sys.stderr); sys.exit(1)
shown, process = [], os.getpid()
while process > 1:
    folder = pathlib.Path("/proc", str(process))
    shown.append((folder / "cmdline").read_bytes().decode(errors="replace"))
    process = int((folder / "stat").read_text().rpartition(")")[2].split()[1])
pathlib.Path(project["output"]).write_text(json.dumps({"release": project["release"], "seen": any("s3cret pass" in text for text in shown), **key}))
"""
KEYTOOL = """#!/usr/bin/env python3
import json, os, sys
open(sys.argv[sys.argv.index("-keystore") + 1], "w").write(os.environ["CASTREL_ANDROID_KEYSTORE_PASSWORD"] + "|" + sys.argv[sys.argv.index("-alias") + 1])
"""


def android(w):
    folder = tools(w, "ok", 0)
    java = w.data.parent / "java/bin"
    java.mkdir(parents=True)
    for file, text in ((folder / "rook-platform-android", ANDROID), (java / "keytool", KEYTOOL)):
        file.write_text(text)
        file.chmod(0o755)
    w.environment |= {"ROOK_PLATFORM_TOOLS": str(folder), "JAVA_HOME": str(java.parent), "HOME": str(w.data.parent)}
    return w.project / "out"


def exports_for_android(w):
    out = android(w)
    export(w, "right", "right", 240, "enter", 240)
    made = json.loads((out / "demo-android-test.apk").read_text())
    assert not made["release"] and made["KEYSTORE"] is None
    # A file that no export made stays until the answer.
    (out / "demo-android-test.apk").write_text("mine")
    export(w, 240, "enter", 30, "escape", "enter", 5)
    assert (out / "demo-android-test.apk").read_text() == "mine" and len(list(out.iterdir())) == 1


FORM = ["tab"] * 8
PASSWORD = ("tab", "tab", "tab", "text=s3cret%20pass")


def signature(key, **other):
    return {"release": True, "seen": False, "KEYSTORE": str(key), "KEY_ALIAS": "demo", "KEYSTORE_PASSWORD": "s3cret pass", "KEY_PASSWORD": None} | other


def makes_keys(w):
    out, key = android(w), w.data.parent / "keys/my key.p12"
    export(w, "right", "right", 240, *["tab"] * 5, "enter", *["tab"] * 3, "text=~/keys/my%20key.p12", *PASSWORD, "tab", "text=other", "enter", 60)
    assert not key.parent.exists() and not out.exists()
    export(w, 240, *FORM, *PASSWORD, "tab", "text=s3cret%20pass", "enter", 300)
    assert key.read_text() == "s3cret pass|demo" and [file.name for file in key.parent.iterdir()] == ["my key.p12"]
    assert json.loads((out / "demo-android.apk").read_text()) == signature(key)
    assert not [file for file in w.data.rglob("*") if file.is_file() and "s3cret" in file.read_text(errors="replace")]


def signs_releases(w):
    out, key = android(w), w.project / "own.jks"
    key.write_text("a key")
    export(w, "right", "right", 240, *["tab"] * 6, "enter", "tab", "tab", "text=own.jks", "tab", "tab", "text=demo", "tab", "text=s3cret%20pass", "tab", "text=own", "enter", 240)
    assert json.loads((out / "demo-android.aab").read_text()) == signature(key, KEY_PASSWORD="own")
    # A failure keeps the last one.
    export(w, 240, *FORM, "tab", "tab", "tab", "text=wrong", "enter", 240)
    assert json.loads((out / "demo-android.aab").read_text()) == signature(key, KEY_PASSWORD="own") and len(list(out.iterdir())) == 1
    assert key.read_text() == "a key"


def fits_low_windows(w):
    out, key = android(w), w.project / "own.jks"
    key.write_text("a key")
    w.environment["CASIDE_SIZE"] = "900x400"
    export(w, "right", "right", 240, *["tab"] * 5, "enter", "tab", "tab", "tab", "text=own.jks", "tab", "tab", "text=demo", "tab", "text=s3cret%20pass", 5,
           # The button stays at the bottom, 12 points from the edge.
           "mouse=676,355", "mouse=676,355 mouse1", 240)
    assert json.loads((out / "demo-android.apk").read_text()) == signature(key)


def exports_for_the_web(w):
    w.environment["ROOK_PLATFORM_TOOLS"] = str(tools(w, "ok       Web runtime: here", 0))
    export(w, "right", 5, "enter", 120)
    made = w.project / "out/demo-web/index.html"
    assert made.read_text() == "True"
    export(w, "tab", "tab", "tab", "tab", "tab", "enter", "tab", "tab", "enter", 120)
    assert made.read_text() == "False" and w.session()["exportKind"] == 1


def games(w):
    found = []
    for process in Path("/proc").glob("[0-9]*"):
        try:
            if (process / "cwd").resolve() == w.project.resolve() and b"run" in (process / "cmdline").read_bytes():
                found.append(process.name)
        except OSError:
            pass
    return found


def run(test):
    with tempfile.TemporaryDirectory() as folder:
        try:
            test(Window(folder))
        except (AssertionError, subprocess.TimeoutExpired) as error:
            return f"{test.__name__}:{error.__traceback__.tb_next.tb_lineno}: {error!r}"[:600]


tests = [compact_preview, waits_for_the_finger, types_above_a_keyboard, marks_lines_on_a_phone, preview_settings, reloads_legacy_module, legacy_sources, prefers_rk, project_entry, shows_where_time_goes, changes_names, keeps_open_files_open, refuses_names, lists_uses, exports_for_linux, keeps_the_last_export, saves_before_exports, stops_exports, names_missing_tools, exports_for_the_web, exports_for_android, makes_keys, signs_releases, fits_low_windows, runs_menus, closes_the_side, changes_sizes_without_selecting, changes_the_game_without_selecting, keeps_room_for_files, returns_to_the_start, sorts_tabs, returns_to_games, shows_games_in_a_tab, shows_games_beside_the_files, survives_broken_games, looks_like_the_game, keeps_pages, changes_one_attribute, moves_elements, adds_elements, changes_styles, starts_pages, joins_text_and_picture, keeps_unsaved_pages, opens_broken_pages, changes_files_beside_brackets, survives_empty_lists, changes_found_text, keeps_the_palette_open, edits_lines, erases_where_the_cursor_is, switches_files, goes_back, finds_again, saves, keeps_unsaved_text, makes_files, asks_before_deleting, renames, loads_outside_changes, replaces, follows_errors, stops_at_breakpoints, steps, moves_breakpoints, shows_failures,
         pauses_programs, debugs_new_code, stops_programs, completes, completes_locals, completes_broken_files, completes_imports, completes_overrides, completes_loosely, completes_with_the_mouse, marks_shaders, marks_tables, marks_pages, copies_from_broken_pages, finds_templates, completes_shaders, formats, jumps, paints, fills_and_undoes, places_things, moves_and_edits_things, types_fast, makes_levels, switches_to_text, keeps_unsaved_levels]
wanted = sys.argv[2:]
with concurrent.futures.ThreadPoolExecutor(4) as pool:
    failures = [text for text in pool.map(run, [t for t in tests if not wanted or t.__name__ in wanted]) if text]
print("\n".join(failures) or "ok")
sys.exit(bool(failures))
