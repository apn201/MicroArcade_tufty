"""p004: tune the leaders, find the stall, measure feel.

p003: display.update() is 7.0 ms at the default 44 MHz PIO clock, 3.7 ms at
83 MHz, 2.5 ms at 125 MHz, but ~8.6 ms whenever vsync is on (it waits for
the panel's tearing signal).  Leader: 160x90 letterboxed PNG8, 128 colours,
83 MHz, vsync off at 56.7 fps (decode 10 ms, present 3.9, recv 2.6).  A
6.5 KB sink frame stalled at 8.6 fps while 5.8 and 7.5 KB ran at 36-41:
a TCP ACK timing trap that variable-size frames could hit.

A  presentation at 100/125 MHz, repeated (WATCH THE BADGE: garbage or
   flicker at a fast clock is invisible in these numbers)
B  sink sizes around the 6.5 KB stall, busy badge, three windows
C  leaders at 125 MHz, vsync off: PNG8 64/128/256 colours, dithered,
   JPEG q50/q70, full 160x120 vs 160x90
D  feel: 600-frame runs of the two leaders (sustained fps, jitter), and
   window 1/2/3 for latency (rtt = PC send to badge shown)
"""

DEFAULTS = {
    "mode": "LORES", "vsync": False, "framerate": 240, "present": True,
    "poll_sleep": 0, "poll_every": 4, "window": 3, "frames": 150,
    "content": "pan", "pm": "none", "pio_clock": 125_000_000,
}

P = {"kind": "local", "enc": "sink", "p": {"size": 4}, "present_local": True, "reps": 40}
W = {"width": 160, "height": 90}
SINK = {"enc": "sink", "present": True, "frames": 120}
PNGW = {"enc": "png8", "p": {"colors": 128, "codec": "png_win"}, **W}
JPGW = {"enc": "jpeg", "p": {"quality": 50, "codec": "jpeg_win"}, **W}

TESTS = [
    dict(P, name="A_pres_100", pio_clock=100_000_000),
    dict(P, name="A_pres_125", pio_clock=125_000_000),
    dict(P, name="A_pres_125_rep", pio_clock=125_000_000),

    dict(SINK, name="B_5k8", p={"size": 5800}),
    dict(SINK, name="B_6k0", p={"size": 6000}),
    dict(SINK, name="B_6k2", p={"size": 6200}),
    dict(SINK, name="B_6k5", p={"size": 6500}),
    dict(SINK, name="B_6k8", p={"size": 6800}),
    dict(SINK, name="B_7k1", p={"size": 7100}),
    dict(SINK, name="B_6k5_rep", p={"size": 6500}),
    dict(SINK, name="B_6k5_w2", p={"size": 6500}, window=2),
    dict(SINK, name="B_6k5_w4", p={"size": 6500}, window=4),

    dict(PNGW, name="C_png128_win"),
    dict(PNGW, name="C_png64_win", p={"colors": 64, "codec": "png_win"}),
    dict(PNGW, name="C_png256_win", p={"colors": 256, "codec": "png_win"}),
    dict(PNGW, name="C_png128fs_win", p={"colors": 128, "dither": "fs", "codec": "png_win"}),
    dict(PNGW, name="C_png128_l9_win", p={"colors": 128, "level": 9, "codec": "png_win"}),
    dict(name="C_png128_full", enc="png8", p={"colors": 128}),
    dict(JPGW, name="C_jpeg50_win"),
    dict(JPGW, name="C_jpeg70_win", p={"quality": 70, "codec": "jpeg_win"}),
    dict(name="C_jpeg50_full", enc="jpeg", p={"quality": 50}),
    dict(PNGW, name="C3_png128_win", content="synth3d"),
    dict(JPGW, name="C3_jpeg50_win", content="synth3d"),

    dict(PNGW, name="D_png128_win_600", frames=600),
    dict(JPGW, name="D_jpeg50_win_600", frames=600),
    dict(PNGW, name="D_png128_win_w1", window=1),
    dict(PNGW, name="D_png128_win_w2", window=2),
    dict(PNGW, name="D_png128_win_w3", window=3),
    dict(P, name="A_pres_restore_44", reps=5, pio_clock=44_000_000, vsync=True),
]
