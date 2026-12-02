"""p010: trace the 17 ms core 1 handshake (unattended, ~1 minute).

p009: core 1 wakes in 25 us and presents in 6.98 ms, yet a ping job's round
trip seen from core 0 is 17 ms.  A_c1_info now stamps every stage on the
shared 1 us TIMER0: the dispatch call, core 1's start and end, and when core
0 sees `finished`.
"""

DEFAULTS = {"mode": "LORES", "vsync": False, "framerate": 240, "present": True,
            "poll_sleep": 0, "pm": "none", "pio_clock": 44_000_000}

TESTS = [
    dict(core1=True, present=False, c1_job=2, kind="local", reps=1, name="A_c1_info",
         enc="sink", p={"size": 4}, codec="c1_info"),
]
