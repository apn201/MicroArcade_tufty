"""p007: core 1 presenting from SRAM.

p006 proved the hijack: our zig-built code runs on core 1 as a PicoVector
job (pv_go 0x20069868, pv_job 0x2006986c, pv_done 0x20069884).  But core 1
needed 43 ms per present, because its code and the back buffers were in
PSRAM and the panel's column order missed the XIP cache on every pixel.
Now code, parameters and both back buffers live in the unused SRAM tail of
the HIRES-sized framebuffer.  Expected: ~7 ms per present at 44 MHz, fully
overlapped with core 0's receive and decode.
"""

DEFAULTS = {
    "mode": "LORES", "vsync": False, "framerate": 240, "present": True,
    "poll_sleep": 0, "poll_every": 4, "window": 3, "frames": 150,
    "content": "pan", "pm": "none", "pio_clock": 44_000_000,
}

W = {"width": 160, "height": 90}
C1 = {"core1": True, "present": False}
PNG = {"enc": "png8", "p": {"colors": 128, "codec": "c1_png"}}

TESTS = [
    dict(C1, kind="local", reps=1, name="A_c1_info", enc="sink", p={"size": 4}, codec="c1_info"),
    dict(C1, kind="local", reps=20, name="A_c1_present_44", enc="jpeg", p={"quality": 70, "codec": "c1_present_local"}),
    dict(C1, kind="local", reps=20, name="A_c1_present_55", enc="jpeg", p={"quality": 70, "codec": "c1_present_local"}, pio_clock=55_555_556),
    dict(C1, kind="local", reps=20, name="A_c1_present_62", enc="jpeg", p={"quality": 70, "codec": "c1_present_local"}, pio_clock=62_500_000),

    dict(name="C_base_png128_win_44", enc="png8", p={"colors": 128, "codec": "png_win"}, **W),
    dict(C1, **PNG, name="C_c1_png128_win_44", **W),
    dict(C1, name="C_c1_png256_win_44", enc="png8", p={"colors": 256, "codec": "c1_png"}, **W),
    dict(C1, name="C_c1_jpeg50_win_44", enc="jpeg", p={"quality": 50, "codec": "c1_jpeg"}, **W),
    dict(C1, name="C_c1_jpeg70_win_44", enc="jpeg", p={"quality": 70, "codec": "c1_jpeg"}, **W),
    dict(C1, name="C_c1_pal8w_win_44", enc="pal8", p={"codec": "c1_pal8w"}, **W),
    dict(C1, name="C_c1_png128_full_44", enc="png8", p={"colors": 128, "codec": "c1_png"}),
    dict(C1, name="C_c1_png64_full_44", enc="png8", p={"colors": 64, "codec": "c1_png"}),
    dict(C1, name="C_c1_jpeg50_full_44", enc="jpeg", p={"quality": 50, "codec": "c1_jpeg"}),
    dict(C1, **PNG, name="C_c1_png128_win_w2", window=2, **W),
    dict(C1, **PNG, name="C_c1_png128_win_w4", window=4, **W),
    dict(C1, **PNG, name="C3_c1_png128_win_44", content="synth3d", **W),
    dict(C1, name="C3_c1_jpeg50_win_44", enc="jpeg", p={"quality": 50, "codec": "c1_jpeg"}, content="synth3d", **W),
    dict(C1, **PNG, name="D_c1_png128_win_600", frames=600, **W),

    dict(kind="local", reps=60, name="Z_pio_check", enc="sink", p={"size": 4}, codec="pio_check",
         clocks=[50_000_000, 55_555_556, 62_500_000, 71_428_571, 83_333_333]),
]
