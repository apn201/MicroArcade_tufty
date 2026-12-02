"""p006: put core 1 to work.

Core 1 runs PicoVector's job worker (PV_DUAL_CORE), which is why it ignored
the boot ROM handshake in p005.  We find PicoVector's pv_job/pv_go/pv_done
in SRAM by diffing around blits, then plant our own zig-compiled machine
code (core1/core1.c) as a job.  Our job converts a back buffer to the
panel's pixel-doubled RGB565 and feeds the display PIO itself, so core 0
only receives and decodes while core 1 presents the previous frame.

A_c1_info          discovery + a ping job (no hardware touched)
A_c1_present_*     core 1 presents a JPEG frame: timing at 44 MHz (look at
                   the badge: the city frame should appear cleanly)
C_*                end to end, core 0 decode || core 1 present, safe clock
Z_pio_check        INTERACTIVE, last: A = clean, C = junk per clock

If core 1 faults the badge may freeze on the next drawing call: reset it.
"""

DEFAULTS = {
    "mode": "LORES", "vsync": False, "framerate": 240, "present": True,
    "poll_sleep": 0, "poll_every": 4, "window": 3, "frames": 150,
    "content": "pan", "pm": "none", "pio_clock": 44_000_000,
}

W = {"width": 160, "height": 90}
C1 = {"core1": True, "present": False}

TESTS = [
    dict(C1, kind="local", reps=1, name="A_c1_info", enc="sink", p={"size": 4}, codec="c1_info"),
    dict(C1, kind="local", reps=20, name="A_c1_present_44", enc="jpeg", p={"quality": 70, "codec": "c1_present_local"}),
    dict(C1, kind="local", reps=20, name="A_c1_present_55", enc="jpeg", p={"quality": 70, "codec": "c1_present_local"}, pio_clock=55_555_556),

    dict(name="C_base_png128_win_44", enc="png8", p={"colors": 128, "codec": "png_win"}, **W),
    dict(C1, name="C_c1_png128_win_44", enc="png8", p={"colors": 128, "codec": "c1_png"}, **W),
    dict(C1, name="C_c1_png256_win_44", enc="png8", p={"colors": 256, "codec": "c1_png"}, **W),
    dict(C1, name="C_c1_jpeg50_win_44", enc="jpeg", p={"quality": 50, "codec": "c1_jpeg"}, **W),
    dict(C1, name="C_c1_jpeg70_win_44", enc="jpeg", p={"quality": 70, "codec": "c1_jpeg"}, **W),
    dict(C1, name="C_c1_pal8w_win_44", enc="pal8", p={"codec": "c1_pal8w"}, **W),
    dict(C1, name="C_c1_png128_full_44", enc="png8", p={"colors": 128, "codec": "c1_png"}),
    dict(C1, name="C_c1_jpeg50_full_44", enc="jpeg", p={"quality": 50, "codec": "c1_jpeg"}),
    dict(C1, name="C_c1_png128_win_w2", enc="png8", p={"colors": 128, "codec": "c1_png"}, window=2, **W),
    dict(C1, name="C3_c1_png128_win_44", enc="png8", p={"colors": 128, "codec": "c1_png"}, content="synth3d", **W),
    dict(C1, name="C3_c1_jpeg50_win_44", enc="jpeg", p={"quality": 50, "codec": "c1_jpeg"}, content="synth3d", **W),
    dict(C1, name="D_c1_png128_win_600", enc="png8", p={"colors": 128, "codec": "c1_png"}, frames=600, **W),

    dict(kind="local", reps=60, name="Z_pio_check", enc="sink", p={"size": 4}, codec="pio_check",
         clocks=[50_000_000, 55_555_556, 62_500_000, 71_428_571, 83_333_333, 100_000_000]),
]
