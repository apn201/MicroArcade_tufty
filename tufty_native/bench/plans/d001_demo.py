"""d001: demo, ~2 minutes, nothing to press.  The p011 winner, so it can be
judged by eye: 160x90 letterboxed 128-colour PNG8, core 1 presenting at the
stock 44 MHz display clock, on the city pan and the 3D floor."""

DEFAULTS = {
    "mode": "LORES", "vsync": False, "framerate": 240, "present": False,
    "poll_sleep": 0, "poll_every": 4, "window": 2, "content": "pan", "pm": "none",
    "pio_clock": 44_000_000, "core1": True, "c1_job": 2, "width": 160, "height": 90,
    "unique": 240,
}

PNG = {"enc": "png8", "p": {"colors": 128, "codec": "c1_png"}}

TESTS = [
    dict(PNG, name="demo_city_png128", frames=2400),
    dict(PNG, name="demo_3d_png128", content="synth3d", frames=2400),
    dict(name="demo_city_jpeg70", enc="jpeg", p={"quality": 70, "codec": "c1_jpeg"}, frames=1200),
]
