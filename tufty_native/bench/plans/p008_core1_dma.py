"""p008: core 1 presents with DMA (unattended, nothing to watch).

p007: core 1 presenting from SRAM took 18 ms whatever the display clock,
so it was CPU bound polling the FIFO for each of 153,600 bytes.  Job 2
does what the firmware does: convert one column into a line buffer and let
the display driver's own DMA channel feed the PIO while the next column is
converted.  Expected ~7 ms at the stock 44 MHz clock, overlapped with core
0's receive and decode.  i001 (judged by eye): 50 MHz clean, 55.6+ junk.
"""

DEFAULTS = {
    "mode": "LORES", "vsync": False, "framerate": 240, "present": True,
    "poll_sleep": 0, "poll_every": 4, "window": 3, "frames": 150,
    "content": "pan", "pm": "none", "pio_clock": 44_000_000,
}

W = {"width": 160, "height": 90}
C1 = {"core1": True, "present": False, "c1_job": 2}
PNG = {"enc": "png8", "p": {"colors": 128, "codec": "c1_png"}}
JPG = {"enc": "jpeg", "p": {"quality": 50, "codec": "c1_jpeg"}}
LOC = {"kind": "local", "reps": 20, "enc": "jpeg", "p": {"quality": 70, "codec": "c1_present_local"}}

TESTS = [
    dict(C1, kind="local", reps=1, name="A_c1_info", enc="sink", p={"size": 4}, codec="c1_info"),
    dict(C1, **LOC, name="A_c1dma_present_44"),
    dict(C1, **LOC, name="A_c1cpu_present_44", c1_job=1),
    dict(C1, **LOC, name="A_c1dma_present_50", pio_clock=50_000_000),

    dict(name="C_base_png128_win", enc="png8", p={"colors": 128, "codec": "png_win"}, **W),
    dict(C1, **PNG, name="C_c1_png128_win", **W),
    dict(C1, name="C_c1_png256_win", enc="png8", p={"colors": 256, "codec": "c1_png"}, **W),
    dict(C1, **JPG, name="C_c1_jpeg50_win", **W),
    dict(C1, name="C_c1_jpeg70_win", enc="jpeg", p={"quality": 70, "codec": "c1_jpeg"}, **W),
    dict(C1, name="C_c1_pal8w_win", enc="pal8", p={"codec": "c1_pal8w"}, **W),
    dict(C1, name="C_c1_png128_full", enc="png8", p={"colors": 128, "codec": "c1_png"}),
    dict(C1, name="C_c1_png64_full", enc="png8", p={"colors": 64, "codec": "c1_png"}),
    dict(C1, **JPG, name="C_c1_jpeg50_full"),
    dict(C1, **PNG, name="C_c1_png128_win_w2", window=2, **W),
    dict(C1, **PNG, name="C3_c1_png128_win", content="synth3d", **W),
    dict(C1, **JPG, name="C3_c1_jpeg50_win", content="synth3d", **W),
    dict(C1, **PNG, name="D_c1_png128_win_600", frames=600, **W),

    # 50 MHz: the fastest display clock judged clean by eye (i001)
    dict(C1, **PNG, name="E_c1_png128_win_50", pio_clock=50_000_000, **W),
    dict(C1, **JPG, name="E_c1_jpeg50_win_50", pio_clock=50_000_000, **W),
    dict(C1, name="E_c1_png128_full_50", enc="png8", p={"colors": 128, "codec": "c1_png"}, pio_clock=50_000_000),
]
