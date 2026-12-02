"""p009: why does core 1 take ~17 ms to start a job?  (unattended)

p007/p008: a do-nothing ping job had a 16.7 ms round trip, and presenting
cost the same ~18 ms by CPU or DMA at any display clock, so the time is in
waking core 1, not in the work.  The PicoVector worker sleeps in WFE; our
single SEV seems not to wake it and something periodic does instead.
A_c1_info times 8 pings with one SEV and 8 with SEV repeated until the job
starts (core 1 stamps TIMER0 at job start), then core 1's own time for a
CPU-fed and a DMA-fed present.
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
    dict(C1, **LOC, name="A_c1dma_present_50", pio_clock=50_000_000),
    dict(name="C_base_png128_win", enc="png8", p={"colors": 128, "codec": "png_win"}, **W),
    dict(name="C_base_png128_win_50", enc="png8", p={"colors": 128, "codec": "png_win"}, pio_clock=50_000_000, **W),
    dict(C1, **PNG, name="C_c1_png128_win", **W),
    dict(C1, **PNG, name="C_c1_png128_win_50", pio_clock=50_000_000, **W),
    dict(C1, **JPG, name="C_c1_jpeg50_win_50", pio_clock=50_000_000, **W),
    dict(C1, name="C_c1_png128_full_50", enc="png8", p={"colors": 128, "codec": "c1_png"}, pio_clock=50_000_000),
    dict(C1, **PNG, name="C3_c1_png128_win_50", content="synth3d", pio_clock=50_000_000, **W),
    dict(C1, **PNG, name="D_c1_png128_win_50_600", frames=600, pio_clock=50_000_000, **W),
]
