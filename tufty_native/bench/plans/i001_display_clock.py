"""i001: INTERACTIVE display clock check.  Start only when the person is at
the badge.  The badge waits (no timeout) for B, then shows a test pattern at
each clock: A = clean, C = junk."""

DEFAULTS = {"mode": "LORES", "vsync": False, "present": True, "poll_sleep": 0,
            "pm": "none", "pio_clock": 44_000_000}

TESTS = [
    dict(kind="local", reps=600, name="I_display_clock", enc="sink", p={"size": 4}, codec="pio_check",
         clocks=[50_000_000, 55_555_556, 62_500_000, 71_428_571, 83_333_333, 100_000_000]),
]
