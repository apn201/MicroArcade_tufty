"""Tufty Cast: stream a game window from this PC to the Tufty, OBS style.

    python tufty_native/capture/app.py                 # window picker GUI
    python tufty_native/capture/app.py --window Cyberpunk --headless

Pick a window, press Start, then launch Micro Arcade on the badge.  The
badge app v2 (tufty_native/apps/tufty_arcade) connects to TCP 20002, the
same port as the arcade service, so run one or the other.  The badge's
buttons become keyboard keys in the game window; keys are only sent while
that window has focus.

Capture copies the window's on-screen pixels: keep it visible (not covered
or minimised) and run fullscreen games in borderless mode.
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

import winapi  # noqa: E402
from native_arcade import NativeArcadeServer  # noqa: E402
from source import DEFAULT_KEYS, ButtonKeyProfile, WindowSource  # noqa: E402

BUTTONS = ("A", "B", "C", "UP", "DOWN")


def parse_keys(text):
    keys = dict(DEFAULT_KEYS)
    for part in filter(None, (p.strip() for p in (text or "").split(","))):
        button, _, key = part.partition("=")
        if button.upper() not in BUTTONS:
            raise ValueError("unknown badge button %r" % button)
        keys[button.upper()] = key.strip()
    return keys


class Session:
    """One capture source plus one arcade server, on a background thread."""

    def __init__(self, hwnd, mode, keys, port, fps, focus_only):
        self.source = WindowSource(hwnd, mode=mode, fps=fps, only_when_focused=focus_only)
        self.profile = ButtonKeyProfile(keys)
        self.source.start()
        self.server = NativeArcadeServer(self.source, self.profile, port=port, fps=fps, window=2)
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

    def latest(self):
        return self.server.latest


def run_headless(args):
    if args.window.lower().startswith("screen"):
        index = int(args.window[6:] or 1)
        monitors = dict(winapi.list_monitors())
        if index not in monitors:
            sys.exit("no monitor %d" % index)
        hwnd, title = ("monitor", monitors[index]), "entire screen %d" % index
    else:
        hwnd, title = winapi.find_window(args.window)
    if not hwnd:
        sys.exit("no visible window title contains %r" % args.window)
    print("capturing: %s" % title)
    session = Session(hwnd, args.mode, parse_keys(args.keys), args.port, args.fps,
                      not args.keys_always)
    session.start()
    try:
        while session.thread.is_alive():
            time.sleep(0.5)
    except KeyboardInterrupt:
        session.stop()


def run_gui(args):
    import tkinter as tk
    from tkinter import ttk
    from PIL import Image, ImageTk

    root = tk.Tk()
    root.title("Tufty Cast")
    root.resizable(False, False)
    state = {"session": None, "windows": [], "photo": None, "last": (0, 0, 0, time.time())}

    left = ttk.Frame(root, padding=8)
    left.grid(row=0, column=0, sticky="ns")
    right = ttk.Frame(root, padding=8)
    right.grid(row=0, column=1, sticky="n")

    ttk.Label(left, text="Game window").grid(row=0, column=0, sticky="w")
    listbox = tk.Listbox(left, width=48, height=14, exportselection=False)
    listbox.grid(row=1, column=0, columnspan=2, sticky="we")

    def refresh():
        monitors = [(("monitor", rect), "Entire screen %d" % i, rect)
                    for i, rect in winapi.list_monitors()]
        state["windows"] = monitors + [w for w in winapi.list_windows() if w[1] != "Tufty Cast"]
        listbox.delete(0, tk.END)
        for _hwnd, title, (_x, _y, w, h) in state["windows"]:
            listbox.insert(tk.END, "%s   (%dx%d)" % (title[:60], w, h))
    ttk.Button(left, text="Refresh", command=refresh).grid(row=2, column=0, sticky="w", pady=4)

    mode = tk.StringVar(value=args.mode)
    ttk.Label(left, text="Picture").grid(row=3, column=0, sticky="w", pady=(8, 0))
    ttk.Radiobutton(left, text="Fit (16:9 shows as 160x90)", variable=mode,
                    value="fit").grid(row=4, column=0, columnspan=2, sticky="w")
    ttk.Radiobutton(left, text="Fill (crop to 4:3, 160x120)", variable=mode,
                    value="fill").grid(row=5, column=0, columnspan=2, sticky="w")

    ttk.Label(left, text="Badge button -> key").grid(row=6, column=0, sticky="w", pady=(8, 0))
    keys_frame = ttk.Frame(left)
    keys_frame.grid(row=7, column=0, columnspan=2, sticky="w")
    initial = parse_keys(args.keys)
    entries = {}
    for i, b in enumerate(BUTTONS):
        ttk.Label(keys_frame, text=b, width=5).grid(row=i, column=0, sticky="w")
        e = ttk.Entry(keys_frame, width=10)
        e.insert(0, initial[b])
        e.grid(row=i, column=1, sticky="w")
        entries[b] = e
    ttk.Label(keys_frame, text="names: left up space enter esc a-z 0-9 shift ctrl alt",
              foreground="#666").grid(row=len(BUTTONS), column=0, columnspan=2, sticky="w")

    focus_only = tk.BooleanVar(value=not args.keys_always)
    ttk.Checkbutton(left, text="Send keys only while the game has focus",
                    variable=focus_only).grid(row=8, column=0, columnspan=2, sticky="w", pady=4)

    start_btn = ttk.Button(left, text="Start")
    start_btn.grid(row=9, column=0, sticky="w", pady=6)
    status = ttk.Label(left, text="pick a window, then Start", width=56)
    status.grid(row=10, column=0, columnspan=2, sticky="w")

    ttk.Label(right, text="What the badge shows (2x)").grid(row=0, column=0, sticky="w")
    canvas = tk.Canvas(right, width=320, height=240, bg="black", highlightthickness=0)
    canvas.grid(row=1, column=0)

    def start_stop():
        if state["session"]:
            state["session"].stop()
            state["session"] = None
            start_btn.config(text="Start")
            status.config(text="stopped")
            return
        sel = listbox.curselection()
        if not sel:
            status.config(text="pick a window first")
            return
        hwnd, title, _rect = state["windows"][sel[0]]
        try:
            keys = {b: entries[b].get() for b in BUTTONS}
            ButtonKeyProfile(keys)
            session = Session(hwnd, mode.get(), keys, args.port, args.fps, focus_only.get())
        except (ValueError, OSError) as exc:
            status.config(text=str(exc))
            return
        session.start()
        state["session"] = session
        state["last"] = (0, 0, 0, time.time())
        start_btn.config(text="Stop")
        if not isinstance(hwnd, tuple):
            winapi.focus(hwnd)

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
                fps = (srv.total_acked - acked) / dt
                kb = (srv.total_bytes - nbytes) / max(1, srv.total_sent - sent) / 1024
                state["last"] = (srv.total_sent, srv.total_acked, srv.total_bytes, now)
                badge = "badge connected" if srv.client is not None and srv.handshaken else \
                    "waiting for badge on port %d" % args.port
                status.config(text="%s | %.0f fps on badge | %.1f kB/frame | %s grab %.0f ms | keys %d" % (
                    badge, fps, kb, s.source.backend, s.source.capture_ms, s.source.keys_sent))
            frame = s.latest()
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
    tick()
    root.mainloop()


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--window", help="part of the window title, or screen1/screen2 (headless)")
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--mode", choices=("fit", "fill"), default="fit")
    ap.add_argument("--keys", default="", help="e.g. A=a,C=d,UP=w,DOWN=s,B=space")
    ap.add_argument("--keys-always", action="store_true",
                    help="send keys even when the game window is not focused")
    ap.add_argument("--port", type=int, default=20002)
    ap.add_argument("--fps", type=int, default=60)
    args = ap.parse_args()
    if args.headless:
        if not args.window:
            ap.error("--headless needs --window")
        run_headless(args)
    else:
        run_gui(args)


if __name__ == "__main__":
    main()
