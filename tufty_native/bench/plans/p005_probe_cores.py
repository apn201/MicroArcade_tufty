"""p005: what can we reach below MicroPython?  And which display clock is clean?

Photos from p004 show 125 MHz (and some earlier fast-clock tests) corrupting
the panel: dropped bytes, colour-swapped and repeated columns.  The numbers
looked great but the screen was junk, so the clock must be judged by eye.

A_probe2     inline assembler, native .mpy architecture, SIO CPUID, VTOR,
             a harmless core-1 boot-ROM FIFO echo (is core 1 idle and
             launchable?), the display's PIO state machine and DMA channel
A_pio_check  INTERACTIVE: the badge shows a test pattern at each display
             clock; press A if it is clean, C if it shows junk (25 s each)
"""

DEFAULTS = {"mode": "LORES", "vsync": False, "framerate": 240, "present": True,
            "poll_sleep": 0, "pm": "none", "pio_clock": 44_000_000}

TESTS = [
    dict(kind="local", reps=1, name="A_probe2", enc="sink", p={"size": 4}, codec="probe2"),
    dict(kind="local", reps=60, name="A_pio_check", enc="sink", p={"size": 4}, codec="pio_check",
         clocks=[50_000_000, 55_555_556, 62_500_000, 71_428_571, 83_333_333, 100_000_000]),
]
