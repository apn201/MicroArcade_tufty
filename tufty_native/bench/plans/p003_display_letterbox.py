"""p003: faster display clock, 16:9 letterboxing, the TCP buffer cliff.

p002: no _thread (single core only); MicroPython deflate is slow (27 ms),
the C inflate inside PNG decoding is 11 ms.  Best end to end: JPEG q50 at
36-38 fps, PNG8 at 33.5 fps.  Payloads up to ~5 KB were already buffered by
lwIP while the badge was busy; larger ones stalled.  The ST7789 driver caps
its PIO clock at 44 MHz (display.set_max_pio_clock); at a 250 MHz system
clock the next steps are 62.5, 83.3 and 125 MHz.

A  display.update() cost vs PIO clock, vsync on/off
   (WATCH THE BADGE during A: a too-fast clock shows as garbage on screen)
B  buffer cliff: sink frames of 3..9 KB while the badge is busy presenting
C  end to end: full 160x120 vs letterboxed 160x90 (a 16:9 game at full
   width), JPEG / PNG8 / pal8, at 44 and 83 MHz display clock
"""

DEFAULTS = {
    "mode": "LORES", "vsync": True, "framerate": 240, "present": True,
    "poll_sleep": 0, "poll_every": 4, "window": 3, "frames": 150,
    "content": "pan", "pm": "none", "pio_clock": 44_000_000,
}

P = {"kind": "local", "enc": "sink", "p": {"size": 4}, "present_local": True, "reps": 40}
W = {"width": 160, "height": 90}
F = 83_333_333
SINK = {"enc": "sink", "present": True, "frames": 120}
LD = {"kind": "local", "reps": 20}

TESTS = [
    dict(kind="local", reps=1, name="A_probe", enc="sink", p={"size": 4}, codec="probe"),
    dict(P, name="A_pres_44_vs"),
    dict(P, name="A_pres_44_novs", vsync=False),
    dict(P, name="A_pres_62_novs", vsync=False, pio_clock=62_500_000),
    dict(P, name="A_pres_83_novs", vsync=False, pio_clock=F),
    dict(P, name="A_pres_83_vs", pio_clock=F),
    dict(P, name="A_pres_125_novs", vsync=False, pio_clock=125_000_000),
    dict(P, name="A_pres_125_vs", pio_clock=125_000_000),
    dict(P, name="A_pres_back_44", vsync=False),

    dict(LD, name="A_dec_jpeg50_win", enc="jpeg", p={"quality": 50, "codec": "jpeg_win"}, **W),
    dict(LD, name="A_dec_png8_win", enc="png8", p={"codec": "png_win"}, **W),
    dict(LD, name="A_dec_png8c128_win", enc="png8", p={"colors": 128, "codec": "png_win"}, **W),
    dict(LD, name="A_dec_pal8w_win", enc="pal8", p={"codec": "pal8w_win"}, **W),

    dict(SINK, name="B_3k_busy", p={"size": 3000}),
    dict(SINK, name="B_4k_busy", p={"size": 4000}),
    dict(SINK, name="B_5k_busy", p={"size": 5000}),
    dict(SINK, name="B_5k8_busy", p={"size": 5800}),
    dict(SINK, name="B_6k5_busy", p={"size": 6500}),
    dict(SINK, name="B_7k5_busy", p={"size": 7500}),
    dict(SINK, name="B_9k_busy", p={"size": 9000}),
    dict(SINK, name="B_5k_busy_w2", p={"size": 5000}, window=2),
    dict(SINK, name="B_5k_busy_w5", p={"size": 5000}, window=5),

    dict(name="C_jpeg50", enc="jpeg", p={"quality": 50}),
    dict(name="C_jpeg50_83", enc="jpeg", p={"quality": 50}, pio_clock=F),
    dict(name="C_jpeg50_83_novs", enc="jpeg", p={"quality": 50}, pio_clock=F, vsync=False),
    dict(name="C_jpeg50_win", enc="jpeg", p={"quality": 50, "codec": "jpeg_win"}, **W),
    dict(name="C_jpeg50_win_83", enc="jpeg", p={"quality": 50, "codec": "jpeg_win"}, pio_clock=F, **W),
    dict(name="C_jpeg70_win_83", enc="jpeg", p={"quality": 70, "codec": "jpeg_win"}, pio_clock=F, **W),
    dict(name="C_png8", enc="png8"),
    dict(name="C_png8_83", enc="png8", pio_clock=F),
    dict(name="C_png8c64_83", enc="png8", p={"colors": 64}, pio_clock=F),
    dict(name="C_png8_win", enc="png8", p={"codec": "png_win"}, **W),
    dict(name="C_png8_win_83", enc="png8", p={"codec": "png_win"}, pio_clock=F, **W),
    dict(name="C_png8c128_win_83", enc="png8", p={"colors": 128, "codec": "png_win"}, pio_clock=F, **W),
    dict(name="C_png8c128_win_83_novs", enc="png8", p={"colors": 128, "codec": "png_win"}, pio_clock=F, vsync=False, **W),
    dict(name="C_pal8w_win_83", enc="pal8", p={"codec": "pal8w_win"}, pio_clock=F, **W),
    dict(name="C3_jpeg50_win_83", enc="jpeg", p={"quality": 50, "codec": "jpeg_win"}, pio_clock=F, content="synth3d", **W),
    dict(name="C3_png8_win_83", enc="png8", p={"codec": "png_win"}, pio_clock=F, content="synth3d", **W),

    # repeat the two leaders: Wi-Fi varies run to run
    dict(name="C_jpeg50_win_83_rep", enc="jpeg", p={"quality": 50, "codec": "jpeg_win"}, pio_clock=F, **W),
    dict(name="C_png8_win_83_rep", enc="png8", p={"codec": "png_win"}, pio_clock=F, **W),
    dict(P, name="A_pres_restore_44", reps=5),
]
