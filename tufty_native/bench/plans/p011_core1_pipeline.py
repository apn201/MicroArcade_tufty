"""p011: core 1 pipeline with import-free hot paths (unattended).

p010 traced the 17 ms core 1 handshake to two in-function imports (~8 ms
each on Badgeware, whose import hook runs even for loaded modules).  With
those gone, core 1 presents a frame (7 ms) while core 0 receives and
decodes the next one.
"""

DEFAULTS = {
    "mode": "LORES", "vsync": False, "framerate": 240, "present": True,
    "poll_sleep": 0, "poll_every": 4, "window": 3, "frames": 150,
    "content": "pan", "pm": "none", "pio_clock": 44_000_000,
}

W = {"width": 160, "height": 90}
C1 = {"core1": True, "present": False, "c1_job": 2}
F50 = {"pio_clock": 50_000_000}
PNG = {"enc": "png8", "p": {"colors": 128, "codec": "c1_png"}}
JPG = {"enc": "jpeg", "p": {"quality": 50, "codec": "c1_jpeg"}}
LOC = {"kind": "local", "reps": 20, "enc": "jpeg", "p": {"quality": 70, "codec": "c1_present_local"}}

TESTS = [
    dict(C1, kind="local", reps=1, name="A_c1_info", enc="sink", p={"size": 4}, codec="c1_info"),
    dict(C1, **LOC, name="A_c1dma_present_44"),
    dict(C1, **LOC, **F50, name="A_c1dma_present_50"),

    dict(name="C_base_png128_win_50", enc="png8", p={"colors": 128, "codec": "png_win"}, **F50, **W),
    dict(C1, **PNG, name="C_c1_png128_win_44", **W),
    dict(C1, **PNG, **F50, name="C_c1_png128_win_50", **W),
    dict(C1, **F50, name="C_c1_png256_win_50", enc="png8", p={"colors": 256, "codec": "c1_png"}, **W),
    dict(C1, **JPG, **F50, name="C_c1_jpeg50_win_50", **W),
    dict(C1, **F50, name="C_c1_jpeg70_win_50", enc="jpeg", p={"quality": 70, "codec": "c1_jpeg"}, **W),
    dict(C1, **F50, name="C_c1_pal8w_win_50", enc="pal8", p={"codec": "c1_pal8w"}, **W),
    dict(C1, **F50, name="C_c1_png128_full_50", enc="png8", p={"colors": 128, "codec": "c1_png"}),
    dict(C1, **PNG, **F50, name="C_c1_png128_win_50_w2", window=2, **W),
    dict(C1, **PNG, **F50, name="C3_c1_png128_win_50", content="synth3d", **W),
    dict(C1, **PNG, **F50, name="D_c1_png128_win_50_600", frames=600, **W),
]
