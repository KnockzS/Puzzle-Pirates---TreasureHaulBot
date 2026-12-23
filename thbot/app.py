"""TreasureHaulBot launcher: a small Tk window around the live loop (thbot.runtime.Runtime).

START finds the Puzzle Pirates window (a list when there are several) and plays on a worker thread. Clicks go
only to that window while it is in front (the clicker's checks before every click); clicking another window
makes the bot wait, and play resumes when the game is in front again. STOP, the stop shortcut (Ctrl+Alt+X by
default) and closing the launcher end play. While the mouse is moved by hand the bot holds off, and takes the
pointer back once it has been still for 0.35 s (no START needed).
The puzzle (ordinary, Atlantis/Haunted, Vampire or Werewolf lair) is recognised automatically.

Settings live in settings.json next to the program (or %LOCALAPPDATA%\\TreasureHaulBot when that folder is
not writable); each session writes runs/<time>_<id>/events.jsonl. The game's pictures are read from the
player's own Puzzle Pirates installation, found automatically or chosen under Advanced settings > Game folder.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
import traceback
from pathlib import Path

from .tkui import ChoiceRow, CheckRow, Option, TextRow

APP = "TreasureHaulBot"
VERSION = "0.5.0"

PERF_OPTIONS = [
    Option("Maximum", "Maximum (Recommended)", "The strongest play: 3-move lookahead, up to 150 ms of "
                                               "thinking per move (300 ms in Vampire lairs, where it pays)."),
    Option("Balanced", "Balanced", "Narrower search, up to 80 ms per move (160 ms in lairs). For several clients "
                                   "on a slower computer."),
    Option("Light", "Light", "2-move lookahead, up to 40 ms per move. The lightest on the computer."),
]
EVIDENCE = [
    Option("calibration", "Calibration", "Problem pictures, the frames of the first 12 moves, a picture every 30 s "
                                         "and every Duty Report (about 30 MB per hour). For the validation sessions."),
    Option("anomaly", "Problems only", "Saves a picture of the puzzle when something looks wrong (at most "
                                       "25 per session), for later fixes."),
    Option("none", "Off", "Saves only the text log of the session."),
]
VARIANT_LABEL = {"vampire": "Vampire lair: chests count (Frenetic = 8+)",
                 "werewolf": "Werewolf lair art: chests count",
                 "ordinary": "Ordinary haul: coins and chests"}
DEFAULTS = {"performance": "Maximum", "evidence": "anomaly", "hotkey_stop": "ctrl+alt+x", "sounds": True,
            "window": "", "game_dir": "", "advanced": False}


# -- paths and settings ------------------------------------------------------------------------------------
def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def data_dir() -> Path:
    d = app_dir()
    try:
        probe = d / ".write_test"
        probe.write_text("x", encoding="utf-8")
        probe.unlink()
        return d
    except OSError:
        alt = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / APP
        alt.mkdir(parents=True, exist_ok=True)
        return alt


def load_settings(path: Path) -> dict:
    s = dict(DEFAULTS)
    try:
        got = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        got = {}
    if isinstance(got, dict):
        s.update({k: v for k, v in got.items() if k in DEFAULTS})
    if s["performance"] not in {o.key for o in PERF_OPTIONS}:
        s["performance"] = DEFAULTS["performance"]
    if s["evidence"] not in {o.key for o in EVIDENCE}:
        s["evidence"] = DEFAULTS["evidence"]
    return s


def save_settings(path: Path, s: dict) -> None:
    try:
        path.write_text(json.dumps(s, indent=1), encoding="utf-8")
    except OSError:
        pass


_REC = None
_REC_LOCK = threading.Lock()


def shared_recognizer():
    """Built once per process (sprite templates for the three art sets, ~1 s)."""
    global _REC
    with _REC_LOCK:
        if _REC is None:
            from .recognize import Recognizer
            _REC = Recognizer()
        _REC.variant = None
        return _REC


# -- worker ------------------------------------------------------------------------------------------------
class Worker:
    """One play session on one window: the runtime on a thread, plus a thread for the stop shortcut."""

    def __init__(self, settings: dict, win, runs: Path):
        self.settings, self.win, self.runs = settings, win, runs
        self.stop_flag = threading.Event()
        self.lock = threading.Lock()
        self.state = {"title": "Starting", "detail": "Loading the puzzle pictures", "variant": "", "moves": 0,
                      "hauled": 0, "t0": time.monotonic(), "ended": False}
        self.thread = threading.Thread(target=self._run, name="thbot-play", daemon=True)
        self.hk_thread = threading.Thread(target=self._hotkeys, name="thbot-hotkey", daemon=True)

    def start(self):
        self.thread.start()
        self.hk_thread.start()

    def stop(self, wait: float = 0.0):
        self.stop_flag.set()
        if wait:
            self.thread.join(wait)

    def set(self, **kw):
        with self.lock:
            self.state.update(kw)

    def snapshot(self) -> dict:
        with self.lock:
            return dict(self.state)

    def _hotkeys(self):
        from . import winapi
        spec = self.settings.get("hotkey_stop") or ""
        ok = False
        try:
            ok = bool(spec) and winapi.register_hotkey(1, spec)
        except ValueError:
            ok = False
        if spec and not ok:
            self.set(note=f"The stop shortcut {spec} is unavailable (used by another program).")
        try:
            while not self.stop_flag.is_set() and (self.thread.is_alive() or not self.state.get("ended")):
                for msg, wp in winapi.wait_messages(200):
                    if msg == winapi.WM_HOTKEY and wp == 1:
                        self.stop_flag.set()
                        self.set(title="Stopped by shortcut", detail="Press START to play again.")
                if self.state.get("ended"):
                    break
        finally:
            if ok:
                winapi.unregister_hotkey(1)

    def _on_status(self, s):
        title = {"playing": "Playing", "waiting": "Waiting", "stopped": "Stopped",
                 "idle": "Starting"}.get(s.state, s.state)
        detail = s.detail
        if detail == "the mouse is in use":
            detail = "Mouse in use: play resumes when it is still."
        elif detail == "Duty Report on screen":
            detail = "Duty Report on screen: play resumes when it closes."
        elif s.state == "waiting" and not detail:
            detail = "Waiting for the puzzle."
        self.set(title=title, detail=detail, variant=s.variant, moves=s.moves, hauled=s.hauled)

    def _run(self):
        from . import winapi
        from .capture import Grabber
        from .inputs import Clicker, InputRefused
        from .runtime import Config, Runtime, RunLog, cpu_busy_pct
        grabber = None
        try:
            busy = cpu_busy_pct(0.3)
            if busy is not None and busy >= 90:
                self.set(note=f"The computer is very busy ({busy:.0f}% CPU): play may be slower.")
            rec = shared_recognizer()
            grabber = Grabber()
            hwnd, title = self.win.hwnd, self.win.title

            def grab():
                if winapi.window_info(hwnd) is None:
                    raise InputRefused("the game window was closed")
                img, info = grabber.grab_client(hwnd)
                if img is None:
                    return None, {"why": "the game window is minimised"}
                return img, {}

            clicker = Clicker(hwnd, title, armed=True, stop_requested=self.stop_flag.is_set)
            log = RunLog(str(self.runs))
            evidence = self.settings.get("evidence", "anomaly")
            if evidence == "none":
                log.frame = lambda *a, **k: None
            log.event("session", app=APP, version=VERSION, window=self.win.to_dict(), settings=self.settings,
                      cpu_busy=busy)
            self.set(title="Waiting", detail="Click into the game window: play begins when the puzzle is in front.",
                     run_dir=log.dir)
            rt = Runtime(grab, clicker, Config(performance=self.settings.get("performance", "Maximum"),
                                               evidence=evidence), rec, log, self.stop_flag, self._on_status)
            s = rt.run()
            if s.state == "stopped" and not self.stop_flag.is_set():
                self.set(title="Stopped", detail=s.detail or "")
            elif self.stop_flag.is_set() and self.snapshot()["title"] not in ("Stopped by shortcut",):
                self.set(title="Stopped", detail="Press START to play again.")
            if self.settings.get("sounds", True) and s.state == "stopped" and not self.stop_flag.is_set():
                winapi.beep(660, 120)
        except Exception:
            self.set(title="Error", detail=traceback.format_exc(limit=2).strip().splitlines()[-1])
            try:
                p = self.runs / "launcher_error.txt"
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(traceback.format_exc(), encoding="utf-8")
            except OSError:
                pass
        finally:
            if grabber:
                grabber.close()
            self.set(ended=True)


# -- window ------------------------------------------------------------------------------------------------
class App:
    def __init__(self, root, data: Path | None = None):
        import tkinter as tk
        from tkinter import font, ttk
        from . import sprites
        self.tk, self.ttk, self.root = tk, ttk, root
        self.dir = data or data_dir()
        self.settings_path = self.dir / "settings.json"
        self.s = load_settings(self.settings_path)
        if not self.settings_path.exists():
            save_settings(self.settings_path, self.s)
        sprites.set_game_dir(self.s.get("game_dir") or None)
        self.worker: Worker | None = None
        root.title(APP)
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.close)
        f = ttk.Frame(root, padding=8)
        f.grid(sticky="nsew")
        self.vars = {}
        r = 0
        for label, key in (("Game:", "game"), ("Puzzle:", "variant")):
            ttk.Label(f, text=label).grid(row=r, column=0, sticky="w", padx=(8, 4), pady=1)
            v = tk.StringVar(value="-")
            ttk.Label(f, textvariable=v).grid(row=r, column=1, columnspan=3, sticky="w", padx=4, pady=1)
            self.vars[key] = v
            r += 1
        bold = font.nametofont("TkDefaultFont").copy()
        bold.configure(weight="bold")
        ttk.Label(f, text="Status:").grid(row=r, column=0, sticky="w", padx=(8, 4), pady=(4, 0))
        self.vars["status"] = tk.StringVar(value="Ready: press START")
        ttk.Label(f, textvariable=self.vars["status"], font=bold).grid(row=r, column=1, columnspan=3, sticky="w",
                                                                       padx=4, pady=(4, 0))
        r += 1
        self.vars["detail"] = tk.StringVar(value="")
        ttk.Label(f, textvariable=self.vars["detail"], foreground="#555", wraplength=330, justify="left").grid(
            row=r, column=0, columnspan=4, sticky="w", padx=(18, 8))
        r += 1
        ttk.Separator(f).grid(row=r, column=0, columnspan=4, sticky="ew", pady=6)
        r += 1
        self.rows = {}
        self.rows["performance"] = ChoiceRow(tk, ttk, f, r, "Performance:", PERF_OPTIONS, self.s["performance"],
                                             lambda k, n: self.changed("performance", k), desc=True)
        r += 2
        self.start_btn = ttk.Button(f, text="START", command=self.start)
        self.start_btn.grid(row=r, column=0, columnspan=4, sticky="ew", padx=8, pady=(6, 2), ipady=5)
        r += 1
        self.stop_btn = ttk.Button(f, text="STOP", command=self.stop)
        self.stop_btn.grid(row=r, column=0, columnspan=4, sticky="ew", padx=8, pady=2, ipady=5)
        r += 1
        self.vars["counts"] = tk.StringVar(value="Moves: 0   Chests: 0   Time: 0:00:00")
        ttk.Label(f, textvariable=self.vars["counts"]).grid(row=r, column=0, columnspan=4, sticky="w", padx=8,
                                                             pady=(4, 0))
        r += 1
        self.vars["note"] = tk.StringVar(value="")
        ttk.Label(f, textvariable=self.vars["note"], foreground="#555", wraplength=330, justify="left").grid(
            row=r, column=0, columnspan=4, sticky="w", padx=8)
        r += 1
        self.adv_btn = ttk.Button(f, text="Advanced settings  ▸", command=self.toggle_adv)
        self.adv_btn.grid(row=r, column=0, columnspan=4, sticky="ew", padx=8, pady=(6, 2))
        r += 1
        self.adv = ttk.Frame(f)
        self.adv.grid(row=r, column=0, columnspan=4, sticky="ew")
        self.help = tk.StringVar(value="")
        ar = 0
        self.rows["evidence"] = ChoiceRow(tk, ttk, self.adv, ar, "Problem pictures:", EVIDENCE, self.s["evidence"],
                                          lambda k, n: self.changed("evidence", k), help_var=self.help, width=20)
        ar += 1
        self.rows["hotkey_stop"] = TextRow(tk, ttk, self.adv, ar, "Stop shortcut:", self.s["hotkey_stop"],
                                           lambda v: self.changed("hotkey_stop", v.strip().lower()),
                                           help="Ends play from anywhere, e.g. ctrl+alt+x. Used from the next "
                                                "START.", help_var=self.help)
        ar += 1
        self.rows["sounds"] = CheckRow(tk, ttk, self.adv, ar, "Beep when play stops by itself",
                                       self.s["sounds"], lambda v: self.changed("sounds", v),
                                       help="A short beep when the bot stops without STOP (for example, input refused).",
                                       help_var=self.help)
        ar += 1
        ttk.Label(self.adv, text="Game folder:").grid(row=ar, column=0, sticky="w", padx=(8, 4), pady=1)
        self.vars["game_files"] = tk.StringVar(value="")
        ttk.Label(self.adv, textvariable=self.vars["game_files"], foreground="#555", wraplength=200,
                  justify="left").grid(row=ar, column=1, sticky="w", padx=4, pady=1)
        ttk.Button(self.adv, text="Choose...", command=self.choose_game_dir).grid(row=ar, column=2, sticky="e",
                                                                                padx=(4, 8), pady=1)
        ar += 1
        ttk.Button(self.adv, text="Open session logs", command=self.open_runs).grid(row=ar, column=0, columnspan=2,
                                                                                  sticky="w", padx=8, pady=4)
        ar += 1
        ttk.Label(self.adv, textvariable=self.help, foreground="#555", wraplength=330, justify="left").grid(
            row=ar, column=0, columnspan=4, sticky="w", padx=8)
        if not self.s.get("advanced"):
            self.adv.grid_remove()
        else:
            self.adv_btn.config(text="Advanced settings  ▾")
        self.refresh_game()
        self.refresh_game_files()
        self.root.after(300, self.poll)

    # -- actions -----------------------------------------------------------------------------------------
    def changed(self, key, value):
        self.s[key] = value
        save_settings(self.settings_path, self.s)
        if key == "performance" and self.worker and self.worker.thread.is_alive():
            self.vars["note"].set("The new performance setting is used from the next START.")

    def toggle_adv(self):
        self.s["advanced"] = not self.s.get("advanced")
        if self.s["advanced"]:
            self.adv.grid()
            self.adv_btn.config(text="Advanced settings  ▾")
        else:
            self.adv.grid_remove()
            self.adv_btn.config(text="Advanced settings  ▸")
        save_settings(self.settings_path, self.s)

    def refresh_game_files(self) -> bool:
        """Show whether the game's picture files were found (and where the choice came from)."""
        from . import sprites
        sprites.refresh()
        jar = sprites.find_jar()
        if jar:
            text = "Chosen folder" if self.s.get("game_dir") else "Found automatically"
        else:
            text = "Not found: choose the Puzzle Pirates folder"
        self.vars["game_files"].set(text)
        return jar is not None

    def choose_game_dir(self):
        from tkinter import filedialog
        from . import sprites
        d = filedialog.askdirectory(parent=self.root, title="Choose the Puzzle Pirates folder", mustexist=True)
        if not d:
            return
        if not sprites.find_in_dir(d, sprites.JAR_NAME):
            self.say("Not a Puzzle Pirates folder", "The Treasure Haul pictures were not found in that folder. "
                                                     "Choose the folder Puzzle Pirates is installed in.")
            return
        self.s["game_dir"] = d
        save_settings(self.settings_path, self.s)
        sprites.set_game_dir(d)
        self.refresh_game_files()

    def runs_dir(self) -> Path:
        d = self.dir / "runs"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def open_runs(self):
        try:
            os.startfile(str(self.runs_dir()))        # noqa: S606 - opens our own folder in Explorer
        except OSError:
            pass

    def refresh_game(self):
        from .capture import list_game_windows
        try:
            ws = list_game_windows()
        except Exception as e:  # pragma: no cover
            self.vars["game"].set(f"error: {e}")
            return []
        if not (self.worker and self.worker.thread.is_alive()):
            self.vars["game"].set(f"Found ({len(ws)})" if len(ws) > 1 else "Found" if ws
                                  else "Not found (start Puzzle Pirates)")
        return ws

    def pick_window(self, ws):
        if len(ws) == 1:
            return ws[0]
        pref = [w for w in ws if self.s.get("window") and w.title == self.s["window"]]
        if len(pref) == 1:
            return pref[0]
        tk, ttk = self.tk, self.ttk
        dlg = tk.Toplevel(self.root)
        dlg.title("Choose the game window")
        dlg.transient(self.root)
        dlg.grab_set()
        lb = tk.Listbox(dlg, width=60, height=min(8, len(ws)))
        for w in ws:
            lb.insert("end", f"{w.title}  ({w.client_w}x{w.client_h})")
        lb.selection_set(0)
        lb.pack(padx=8, pady=8)
        got = {}

        def ok():
            sel = lb.curselection()
            if sel:
                got["w"] = ws[sel[0]]
            dlg.destroy()
        ttk.Button(dlg, text="Use this window", command=ok).pack(pady=(0, 8))
        self.root.wait_window(dlg)
        return got.get("w")

    def say(self, status: str, detail: str = ""):
        self.vars["status"].set(status)
        self.vars["detail"].set(detail)

    def start(self):
        if self.worker and self.worker.thread.is_alive():
            if self.worker.stop_flag.is_set():
                self.worker.thread.join(3.0)
            else:
                return                                  # already playing
        if not self.refresh_game_files():
            self.say("Game files not found", "TreasureHaulBot reads the puzzle pictures from your Puzzle Pirates "
                                             "installation. Choose its folder under Advanced settings > Game folder.")
            return
        ws = self.refresh_game()
        if not ws:
            self.say("Game not found", "Start Puzzle Pirates and open a Treasure Haul, then press START.")
            return
        w = self.pick_window(ws)
        if w is None:
            return
        if w.client_w < 450 or w.client_h < 600:
            self.say("Game window too small", f"The puzzle needs at least 450 x 600 (the window is "
                                              f"{w.client_w} x {w.client_h}). Use the classic 800 x 600 size.")
            return
        self.s["window"] = w.title
        save_settings(self.settings_path, self.s)
        self.vars["game"].set(w.title[:46])
        self.vars["note"].set("")
        self.worker = Worker(dict(self.s), w, self.runs_dir())
        self.worker.start()

    def stop(self):
        if self.worker:
            self.worker.stop()
            self.say("Stopped", "Press START to play again.")

    def close(self):
        if self.worker:
            self.worker.stop(wait=3.0)
        save_settings(self.settings_path, self.s)
        self.root.destroy()

    def poll(self):
        w = self.worker
        if w is not None:
            st = w.snapshot()
            self.say(st.get("title", ""), st.get("detail", ""))
            if st.get("variant"):
                self.vars["variant"].set(VARIANT_LABEL.get(st["variant"], st["variant"]))
            secs = int(time.monotonic() - st["t0"])
            clock = f"{secs // 3600:d}:{secs % 3600 // 60:02d}:{secs % 60:02d}"
            if w.thread.is_alive():
                self.vars["counts"].set(f"Moves: {st['moves']}   Chests: {st['hauled']}   Time: {clock}")
            if st.get("note"):
                self.vars["note"].set(st["note"])
        elif int(time.monotonic()) % 3 == 0:
            self.refresh_game()
        self.root.after(300, self.poll)


# -- packaging check ---------------------------------------------------------------------------------------
def selftest(out: Path) -> dict:
    """No window is shown and nothing is sent. Builds the launcher window hidden (with a temporary settings
    folder), runs the solver on the rules engine, and, when the player's game files are found, loads the
    sprites and plays a few moves on the simulated table through the full pipeline. Writes the result as JSON.
    Without the game files the packaging checks still run and the result says the art checks were skipped."""
    import tempfile
    import tkinter as tk
    res = {"version": VERSION, "frozen": bool(getattr(sys, "frozen", False)), "ok": False}
    try:
        with tempfile.TemporaryDirectory() as td:
            root = tk.Tk()
            root.withdraw()
            a = App(root, data=Path(td))
            root.update()
            res["window"] = {k: v.get() for k, v in a.vars.items() if k != "game"}
            root.destroy()
        from .engine import VARIANTS, Game
        from .solver import Solver, params_for
        from . import duty, sprites, winapi
        v = VARIANTS["vampire"]
        g = Game(v, 1)
        sol = Solver(v.rules, params_for(v.objective, v.rules.max_chests))
        n = 0
        while n < 10 and not g.done():
            d = sol.decide(g.board, 100)
            if d.action is None:
                break
            g.step(d.action)
            n += 1
        res["engine_moves"] = n
        core_ok = n == 10
        res["game_files_found"] = sprites.find_jar() is not None
        if res["game_files_found"]:
            from .runtime import Config, Runtime
            from .sim import SimTable
            t0 = time.perf_counter()
            rec = shared_recognizer()
            res["load_s"] = round(time.perf_counter() - t0, 2)
            table = SimTable("vampire", seed=1, noise=3.0, lag_frames=1)
            s = Runtime(table.grab, table, Config(max_moves=15), rec, sleep=lambda x: None).run()
            res["sim"] = {"moves": s.moves, "ignored": table.ignored, "variant": s.variant,
                          "solve_ms": round(s.solve_ms, 1)}
            import numpy as np
            if duty.available():
                res["duty_detector"] = duty.duty_score(np.zeros((600, 800, 3), np.float32)) == 0.0
            else:
                res["duty_detector"] = "off: the game's font file was not found"
            art_ok = s.moves == 15 and table.ignored == 0 and s.variant == "vampire" and res["duty_detector"] is not False
        else:
            res["sim"] = "skipped: Puzzle Pirates game files not found"
            art_ok = True
        res["memory_mb"] = winapi.memory_mb()
        res["ok"] = core_ok and art_ok
    except Exception:
        res["error"] = traceback.format_exc()
    out.write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--selftest"]:
        return 0 if selftest(Path(argv[1] if len(argv) > 1 else "selftest.json")).get("ok") else 1
    import tkinter as tk
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)      # per-monitor aware: capture in physical pixels
    except Exception:
        pass
    root = tk.Tk()
    App(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
