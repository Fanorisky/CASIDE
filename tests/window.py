"""Replays keys and clicks in the whole window and checks the files that result."""
import concurrent.futures
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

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
        """Steps are texts for frames of their own, with an empty frame between them, or numbers of frames to wait."""
        lines, at = ["0"], 6
        for step in steps:
            if isinstance(step, int):
                at += step
                continue
            lines += [f"{at} {step}", f"{at + 1}"]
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
    w.play(f"{row} mouse2", "mouse=130,234", "mouse=130,234 mouse1", "escape")
    assert w.main.exists()
    w.play(f"{row} mouse2", "mouse=130,234", "mouse=130,234 mouse1", "enter")
    assert not w.main.exists() and w.session()["count"] == 0


def renames(w):
    w.play("text=//", "mouse=90,104 mouse2", "mouse=130,206", "mouse=130,206 mouse1", "ctrl a", "text=start.rook", "enter", "ctrl s")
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
    w.play("f5", 250, "mouse=400,749", "mouse=400,749 mouse1", 10)
    session = w.session()
    assert (session["line_0"], session["column_0"]) == (2, 10), session


def stops_programs(w):
    w.main.write_text('import time\nimport fs\nfn main() {\n    fs.writeText("started", "")\n    time.sleepMillis(4000)\n    fs.writeText("late", "")\n}\n')
    w.play("f5", 200, "shift f5", 10)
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


def run(test):
    with tempfile.TemporaryDirectory() as folder:
        try:
            test(Window(folder))
        except (AssertionError, subprocess.TimeoutExpired) as error:
            return f"{test.__name__}: {error!r}"[:600]


tests = [saves, keeps_unsaved_text, makes_files, asks_before_deleting, renames, loads_outside_changes, replaces, follows_errors,
         stops_programs, completes, formats, jumps]
wanted = sys.argv[2:]
with concurrent.futures.ThreadPoolExecutor(4) as pool:
    failures = [text for text in pool.map(run, [t for t in tests if not wanted or t.__name__ in wanted]) if text]
print("\n".join(failures) or "ok")
sys.exit(bool(failures))
