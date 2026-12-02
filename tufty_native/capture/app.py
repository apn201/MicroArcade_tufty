"""Tufty Cast: stream a game window from this PC to the Tufty, OBS style.

    python tufty_native/capture/app.py                       # GUI
    python tufty_native/capture/app.py --profile "Cyberpunk 2077" --headless
    python tufty_native/capture/app.py --window screen1 --headless --keys A=a,C=d

Pick a game profile (or a window), press Start, then launch Micro Arcade on
the badge.  The badge app v2 (tufty_native/apps/tufty_arcade) connects to TCP
20002, the same port as the arcade service, so run one or the other.  The
badge's buttons become keyboard keys in the game.

Capture copies what is on screen: keep the game visible and run fullscreen
games in borderless mode (or pick "Entire screen").
"""

import argparse
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "service"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "service"))   # microstream

import profiles as P  # noqa: E402
import winapi  # noqa: E402
from native_arcade import NativeArcadeServer  # noqa: E402
from source import ButtonKeyProfile, WindowSource  # noqa: E402

BUTTONS = ("A", "B", "C", "UP", "DOWN")


def parse_keys(text, base):
    keys = dict(base)
    for part in filter(None, (p.strip() for p in (text or "").split(","))):
        button, _, key = part.partition("=")
        if button.upper() not in BUTTONS:
            raise ValueError("unknown badge button %r" % button)
        keys[button.upper()] = key.strip()
    return keys


def resolve_source(spec):
    """'screenN' or 'window:<title part>' -> (target, title) or (None, None)."""
    spec = spec or "screen1"
    if spec.lower().startswith("screen"):
        index = int(spec[6:] or 1)
        monitors = dict(winapi.list_monitors())
        if index in monitors:
            return ("monitor", monitors[index]), "Entire screen %d" % index
        return None, None
    title_part = spec.split(":", 1)[1] if spec.lower().startswith("window:") else spec
    return winapi.find_window(title_part)


class Session:
    """One capture source plus one arcade server, on a background thread."""

    def __init__(self, target, profile, port):
        self.source = WindowSource(target, mode=profile["mode"], fps=profile["fps"],
                                   grab_width=profile["grab_width"],
                                   only_when_focused=profile["focus_only"],
                                   backend=profile["backend"])
        self.keys = ButtonKeyProfile(profile["keys"])
        self.source.start()
        self.server = NativeArcadeServer(self.source, self.keys, port=port,
                                         fps=profile["fps"], window=profile["window"])
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.error = None

    def _run(self):
        try:
            self.server.run()
        except Exception as exc:          # surfaced in the GUI status line
            self.error = "%s: %s" % (type(exc).__name__, exc)
        finally:
            self.server.close()
            self.source.stop()

    def start(self):
        self.thread.start()

    def stop(self):
        self.server.stop()
        self.thread.join(timeout=2)


def run_headless(args):
    profs = P.load()
    profile = P.find(profs, args.profile) if args.profile else P.normalise(P.DEFAULT)
    if profile is None:
        sys.exit("no profile %r (have: %s)" % (args.profile, ", ".join(p["name"] for p in profs)))
    profile = dict(profile)
    if args.window:
        profile["source"] = args.window
    if args.mode:
        profile["mode"] = args.mode
    if args.keys:
        profile["keys"] = parse_keys(args.keys, profile["keys"])
    if args.keys_always:
        profile["focus_only"] = False
    target, title = resolve_source(profile["source"])
    if not target:
        sys.exit("source %r not found" % profile["source"])
    print("capturing: %s  (profile %s)" % (title, profile["name"]))
    session = Session(target, P.normalise(profile), args.port)
    session.start()
    try:
        while session.thread.is_alive():
            time.sleep(0.5)
    except KeyboardInterrupt:
        session.stop()


def run_gui(args):
    import tkinter as tk
    from tkinter import messagebox, simpledialog, ttk
    from PIL import Image, ImageTk

    root = tk.Tk()
    root.title("Tufty Cast")
    root.resizable(False, False)
    state = {"session": None, "windows": [], "photo": None, "profiles": P.load(),
             "last": (0, 0, 0, time.time())}

    left = ttk.Frame(root, padding=8)
    left.grid(row=0, column=0, sticky="ns")
    right = ttk.Frame(root, padding=8)
    right.grid(row=0, column=1, sticky="n")

    # --- profile row
    prow = ttk.Frame(left)
    prow.grid(row=0, column=0, sticky="we")
    ttk.Label(prow, text="Profile").grid(row=0, column=0, sticky="w")
    profile_var = tk.StringVar()
    profile_box = ttk.Combobox(prow, textvariable=profile_var, state="readonly", width=26)
    profile_box.grid(row=0, column=1, padx=4)
    save_btn = ttk.Button(prow, text="Save as...")
    save_btn.grid(row=0, column=2)
    del_btn = ttk.Button(prow, text="Delete")
    del_btn.grid(row=0, column=3, padx=(4, 0))

    # --- source list
    ttk.Label(left, text="Capture").grid(row=1, column=0, sticky="w", pady=(8, 0))
    listbox = tk.Listbox(left, width=56, height=9, exportselection=False)
    listbox.grid(row=2, column=0, sticky="we")
    ttk.Button(left, text="Refresh list", command=lambda: refresh()).grid(row=3, column=0, sticky="w", pady=4)

    # --- picture + tuning
    opts = ttk.Frame(left)
    opts.grid(row=4, column=0, sticky="we")
    mode = tk.StringVar(value="fit")
    ttk.Radiobutton(opts, text="Fit (16:9 shows as 160x90)", variable=mode,
                    value="fit").grid(row=0, column=0, columnspan=2, sticky="w")
    ttk.Radiobutton(opts, text="Fill (crop to 4:3, 160x120)", variable=mode,
                    value="fill").grid(row=1, column=0, columnspan=2, sticky="w")
    fps = tk.IntVar(value=60)
    grab = tk.StringVar(value="320")
    backend = tk.StringVar(value="auto")
    inflight = tk.StringVar(value="2 (smoother)")
    tune = ttk.Frame(opts)
    tune.grid(row=0, column=2, rowspan=4, sticky="nw", padx=(16, 0))
    ttk.Label(tune, text="FPS cap").grid(row=0, column=0, sticky="w")
    ttk.Spinbox(tune, from_=5, to=60, textvariable=fps, width=6).grid(row=0, column=1, sticky="w")
    ttk.Label(tune, text="Capture width").grid(row=1, column=0, sticky="w")
    ttk.Combobox(tune, textvariable=grab, values=["160", "320", "480", "640"], width=6,
                 state="readonly").grid(row=1, column=1, sticky="w")
    ttk.Label(tune, text="Capture").grid(row=2, column=0, sticky="w")
    ttk.Combobox(tune, textvariable=backend, values=["auto", "dxgi", "gdi"], width=6,
                 state="readonly").grid(row=2, column=1, sticky="w")
    ttk.Label(tune, text="Frames in flight").grid(row=3, column=0, sticky="w")
    ttk.Combobox(tune, textvariable=inflight, values=["1 (lowest delay)", "2 (smoother)"],
                 width=14, state="readonly").grid(row=3, column=1, sticky="w")

    # --- keys
    ttk.Label(left, text="Badge button -> key").grid(row=5, column=0, sticky="w", pady=(8, 0))
    keys_frame = ttk.Frame(left)
    keys_frame.grid(row=6, column=0, sticky="w")
    entries = {}
    for i, b in enumerate(BUTTONS):
        ttk.Label(keys_frame, text=b, width=6).grid(row=i // 3, column=(i % 3) * 2, sticky="w")
        e = ttk.Entry(keys_frame, width=9)
        e.grid(row=i // 3, column=(i % 3) * 2 + 1, sticky="w", padx=(0, 8))
        entries[b] = e
    ttk.Label(left, text="key names: left up space enter esc tab shift ctrl alt a-z 0-9",
              foreground="#666").grid(row=7, column=0, sticky="w")
    focus_only = tk.BooleanVar(value=True)
    ttk.Checkbutton(left, text="Send keys only while the captured window is in front",
                    variable=focus_only).grid(row=8, column=0, sticky="w", pady=4)

    start_btn = ttk.Button(left, text="Start")
    start_btn.grid(row=9, column=0, sticky="w", pady=6)
    status = ttk.Label(left, text="pick a profile or a window, then Start", width=70,
                       wraplength=480)
    status.grid(row=10, column=0, sticky="w")

    ttk.Label(right, text="What the badge shows (2x)").grid(row=0, column=0, sticky="w")
    canvas = tk.Canvas(right, width=320, height=240, bg="black", highlightthickness=0)
    canvas.grid(row=1, column=0)

    # --- helpers
    def refresh():
        monitors = [(("monitor", rect), "Entire screen %d" % i, rect)
                    for i, rect in winapi.list_monitors()]
        state["windows"] = monitors + [w for w in winapi.list_windows() if w[1] != "Tufty Cast"]
        listbox.delete(0, tk.END)
        for _hwnd, title, (_x, _y, w, h) in state["windows"]:
            listbox.insert(tk.END, "%s   (%dx%d)" % (title[:60], w, h))

    def select_source(spec):
        spec = spec or "screen1"
        if spec.lower().startswith("screen"):
            want = "entire screen %s" % (spec[6:] or "1")
            match = lambda title: title.lower() == want
        else:
            part = (spec.split(":", 1)[1] if ":" in spec else spec).lower()
            match = lambda title: part in title.lower()
        for i, (_h, title, _r) in enumerate(state["windows"]):
            if match(title):
                listbox.selection_clear(0, tk.END)
                listbox.selection_set(i)
                listbox.see(i)
                return True
        return False

    def show_profiles(select=None):
        names = [p["name"] for p in state["profiles"]]
        profile_box["values"] = names
        if select in names:
            profile_var.set(select)
        elif names and profile_var.get() not in names:
            profile_var.set(names[0])

    def apply_profile(p, with_source=True):
        mode.set(p["mode"])
        fps.set(p["fps"])
        grab.set(str(p["grab_width"]))
        backend.set(p["backend"])
        inflight.set("1 (lowest delay)" if p["window"] == 1 else "2 (smoother)")
        focus_only.set(p["focus_only"])
        for b in BUTTONS:
            entries[b].delete(0, tk.END)
            entries[b].insert(0, p["keys"].get(b, ""))
        if with_source and not select_source(p["source"]):
            status.config(text="profile %s: source %s not found; pick one" % (p["name"], p["source"]))

    def current_profile(name):
        sel = listbox.curselection()
        source, match = "screen1", ""
        if sel:
            target, title, _r = state["windows"][sel[0]]
            if isinstance(target, tuple):
                source = "screen" + title.rsplit(" ", 1)[-1]
            else:
                source, match = "window:" + title, title
        return P.normalise({
            "name": name, "source": source, "match": match, "mode": mode.get(),
            "keys": {b: entries[b].get().strip() for b in BUTTONS},
            "focus_only": focus_only.get(), "fps": fps.get(), "grab_width": int(grab.get()),
            "backend": backend.get(), "window": 1 if inflight.get().startswith("1") else 2})

    def on_profile(_event=None):
        p = P.find(state["profiles"], profile_var.get())
        if p:
            apply_profile(p)

    def on_source(_event=None):
        sel = listbox.curselection()
        if not sel or state["session"]:
            return
        p = P.for_title(state["profiles"], state["windows"][sel[0]][1])
        if p and p["name"] != profile_var.get():
            profile_var.set(p["name"])
            apply_profile(p, with_source=False)
            status.config(text="profile %s selected for this window" % p["name"])

    def save_profile():
        sel = listbox.curselection()
        default = profile_var.get() or "My game"
        if sel and not isinstance(state["windows"][sel[0]][0], tuple):
            default = state["windows"][sel[0]][1][:40]
        name = simpledialog.askstring("Save profile", "Profile name:", initialvalue=default,
                                      parent=root)
        if not name:
            return
        try:
            ButtonKeyProfile({b: entries[b].get() for b in BUTTONS})
        except ValueError as exc:
            messagebox.showerror("Tufty Cast", str(exc), parent=root)
            return
        new = current_profile(name.strip())
        state["profiles"] = [p for p in state["profiles"] if p["name"].lower() != new["name"].lower()]
        state["profiles"].insert(0, new)
        P.save(state["profiles"])
        show_profiles(new["name"])
        status.config(text="saved profile %s to profiles.json" % new["name"])

    def delete_profile():
        name = profile_var.get()
        if not name or not messagebox.askyesno("Tufty Cast", "Delete profile %s?" % name, parent=root):
            return
        state["profiles"] = [p for p in state["profiles"] if p["name"] != name]
        if not state["profiles"]:
            state["profiles"] = [P.normalise(P.DEFAULT)]
        P.save(state["profiles"])
        show_profiles()
        on_profile()

    def start_stop():
        if state["session"]:
            state["session"].stop()
            state["session"] = None
            start_btn.config(text="Start")
            status.config(text="stopped")
            return
        sel = listbox.curselection()
        if not sel:
            status.config(text="pick what to capture first")
            return
        target, title, _rect = state["windows"][sel[0]]
        try:
            prof = current_profile(profile_var.get() or "unsaved")
            ButtonKeyProfile(prof["keys"])
            session = Session(target, prof, args.port)
        except (ValueError, OSError) as exc:
            status.config(text=str(exc))
            return
        session.start()
        state["session"] = session
        state["last"] = (0, 0, 0, time.time())
        start_btn.config(text="Stop")
        if not isinstance(target, tuple):
            winapi.focus(target)

    profile_box.bind("<<ComboboxSelected>>", on_profile)
    listbox.bind("<<ListboxSelect>>", on_source)
    save_btn.config(command=save_profile)
    del_btn.config(command=delete_profile)
    start_btn.config(command=start_stop)

    def tick():
        s = state["session"]
        if s:
            srv = s.server
            if s.error:
                status.config(text="error: " + s.error)
            elif not s.thread.is_alive():
                status.config(text="stopped (window closed?)")
            else:
                sent, acked, nbytes, t = state["last"]
                now = time.time()
                dt = max(0.001, now - t)
                rate = (srv.total_acked - acked) / dt
                kb = (srv.total_bytes - nbytes) / max(1, srv.total_sent - sent) / 1024
                state["last"] = (srv.total_sent, srv.total_acked, srv.total_bytes, now)
                if srv.client is not None and srv.handshaken:
                    status.config(text="badge connected | %.0f fps | delay %.0f ms | %.1f kB/frame | "
                                       "%s grab %.0f ms | keys %d" % (
                                           rate, srv.last_delay_ms, kb, s.source.backend,
                                           s.source.capture_ms, s.source.keys_sent))
                else:
                    status.config(text="waiting for badge on port %d | %s grab %.0f ms" % (
                        args.port, s.source.backend, s.source.capture_ms))
            frame = srv.latest
            if frame is not None:
                img = Image.fromarray(frame)
                img.thumbnail((320, 240), Image.BOX)
                state["photo"] = ImageTk.PhotoImage(img)
                canvas.delete("all")
                canvas.create_image(160, 120, image=state["photo"])
        root.after(500, tick)

    def on_close():
        if state["session"]:
            state["session"].stop()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    refresh()
    show_profiles()
    on_profile()
    tick()
    root.mainloop()


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--profile", help="saved profile name")
    ap.add_argument("--window", help="override the source: screen1, screen2 or part of a window title")
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--mode", choices=("fit", "fill"))
    ap.add_argument("--keys", default="", help="override keys, e.g. A=a,C=d,UP=w,DOWN=s,B=space")
    ap.add_argument("--keys-always", action="store_true",
                    help="send keys even when the captured window is not in front")
    ap.add_argument("--port", type=int, default=20002)
    args = ap.parse_args()
    if args.headless:
        if not (args.profile or args.window):
            ap.error("--headless needs --profile or --window")
        run_headless(args)
    else:
        run_gui(args)


if __name__ == "__main__":
    main()
