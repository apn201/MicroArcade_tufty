"""p001: broad first sweep.

A  display presentation cost and on-badge decode cost of every codec
   (local loops: no network inside the timing)
B  raw link: payload size x in-flight window x Wi-Fi power save x loop sleep
C  end to end: codec over the link with presentation, on panned game
   screenshots and on a synthetic 3D scene

Each test is a dict; DEFAULTS fill anything missing.  See server.py for keys.
"""

DEFAULTS = {
    "mode": "LORES", "vsync": True, "framerate": 90, "present": True,
    "poll_sleep": 1, "poll_every": 1, "window": 2, "frames": 120,
    "content": "pan",
}

L = {"kind": "local", "reps": 20}
SINK = {"enc": "sink", "present": False}

TESTS = [
    # ---- A: presentation (local, sink codec, display.update timed) ----
    dict(L, name="A_present_lores_vsync", enc="sink", p={"size": 4}, present_local=True, reps=30),
    dict(L, name="A_present_lores_novsync", enc="sink", p={"size": 4}, present_local=True, reps=30, vsync=False),
    dict(L, name="A_present_lores_fr30", enc="sink", p={"size": 4}, present_local=True, reps=15, framerate=30),
    dict(L, name="A_present_lores_fr240", enc="sink", p={"size": 4}, present_local=True, reps=30, framerate=240),
    dict(L, name="A_present_hires_vsync", enc="sink", p={"size": 4}, present_local=True, reps=30, mode="HIRES"),
    dict(L, name="A_present_hires_novsync", enc="sink", p={"size": 4}, present_local=True, reps=30, mode="HIRES", vsync=False),

    # ---- A: decode only (local) ----
    dict(L, name="A_dec_rgba_copy", enc="rgba", p={"direct": False}),
    dict(L, name="A_dec_rgb565", enc="rgb565", p={"codec": "rgb565"}),
    dict(L, name="A_dec_rgb565w", enc="rgb565"),
    dict(L, name="A_dec_pal8", enc="pal8", p={"codec": "pal8"}),
    dict(L, name="A_dec_pal8w", enc="pal8"),
    dict(L, name="A_dec_pal4", enc="pal4"),
    dict(L, name="A_dec_pal8f", enc="pal8f"),
    dict(L, name="A_dec_tiles8_full", enc="tiles8"),
    dict(L, name="A_dec_pal8il", enc="pal8il"),
    dict(L, name="A_dec_jpeg50_into", enc="jpeg", p={"quality": 50}),
    dict(L, name="A_dec_jpeg50_into_b", enc="jpeg", p={"quality": 50, "codec": "jpeg_into_b"}),
    dict(L, name="A_dec_jpeg50_load", enc="jpeg", p={"quality": 50, "codec": "jpeg_load"}),
    dict(L, name="A_dec_jpeg30_into", enc="jpeg", p={"quality": 30}),
    dict(L, name="A_dec_jpeg75_into", enc="jpeg", p={"quality": 75}),
    dict(L, name="A_dec_jpeg90_444", enc="jpeg", p={"quality": 90, "subsampling": 0}),
    dict(L, name="A_dec_jpeg50_hires", enc="jpeg", p={"quality": 50}, mode="HIRES", reps=10),
    dict(L, name="A_dec_png8_l6_into", enc="png8", p={"level": 6}),
    dict(L, name="A_dec_png8_l6_load", enc="png8", p={"level": 6, "codec": "png_load"}),
    dict(L, name="A_dec_png8_l1_into", enc="png8", p={"level": 1}),

    # ---- A: CPU clock ----
    dict(L, name="A_dec_pal8w_200mhz", enc="pal8", freq=200_000_000),
    dict(L, name="A_dec_jpeg50_200mhz", enc="jpeg", p={"quality": 50}, freq=200_000_000),
    dict(L, name="A_present_200mhz", enc="sink", p={"size": 4}, present_local=True, reps=30, freq=200_000_000),
    dict(L, name="A_dec_pal8w_basefreq", enc="pal8", freq=0),

    # ---- B: link (sink codec, no present) ----
    dict(SINK, name="B_ping_w1", p={"size": 16}, window=1, frames=100),
    dict(SINK, name="B_4k_w1", p={"size": 4096}, window=1, frames=80),
    dict(SINK, name="B_19k_w1", p={"size": 19200}, window=1, frames=60),
    dict(SINK, name="B_19k_w2", p={"size": 19200}, window=2, frames=60),
    dict(SINK, name="B_38k_w2", p={"size": 38400}, window=2, frames=50),
    dict(SINK, name="B_77k_w1", p={"size": 76800}, window=1, frames=30),
    dict(SINK, name="B_77k_w2", p={"size": 76800}, window=2, frames=30),
    dict(SINK, name="B_77k_w3", p={"size": 76800}, window=3, frames=30),
    dict(SINK, name="B_19k_w2_sleep0", p={"size": 19200}, window=2, frames=60, poll_sleep=0),
    dict(SINK, name="B_77k_w2_sleep0", p={"size": 76800}, window=2, frames=30, poll_sleep=0),
    dict(SINK, name="B_77k_w2_poll8", p={"size": 76800}, window=2, frames=30, poll_sleep=0, poll_every=8),
    dict(SINK, name="B_ping_w1_pmnone", p={"size": 16}, window=1, frames=100, pm="none"),
    dict(SINK, name="B_19k_w2_pmnone", p={"size": 19200}, window=2, frames=60, pm="none"),
    dict(SINK, name="B_77k_w2_pmnone", p={"size": 76800}, window=2, frames=30, pm="none"),
    dict(SINK, name="B_77k_w2_pmnone_s0", p={"size": 76800}, window=2, frames=30, pm="none", poll_sleep=0),
    dict(SINK, name="B_ping_w1_pmrestore", p={"size": 16}, window=1, frames=60, pm="restore"),

    # ---- C: end to end on panned screenshots, power save off ----
    dict(name="C_rgba_direct", enc="rgba", pm="none", frames=60),
    dict(name="C_rgb565w", enc="rgb565", pm="none", frames=80),
    dict(name="C_pal8w", enc="pal8", pm="none"),
    dict(name="C_pal8w_fs", enc="pal8", p={"dither": "fs"}, pm="none"),
    dict(name="C_pal8w_s0", enc="pal8", pm="none", poll_sleep=0),
    dict(name="C_pal8w_w1", enc="pal8", pm="none", window=1),
    dict(name="C_pal8w_w3", enc="pal8", pm="none", window=3),
    dict(name="C_pal8w_novsync", enc="pal8", pm="none", vsync=False),
    dict(name="C_pal4_fs", enc="pal4", p={"dither": "fs"}, pm="none"),
    dict(name="C_pal8il", enc="pal8il", pm="none"),
    dict(name="C_tiles8_pan", enc="tiles8", pm="none"),
    dict(name="C_tiles8_pan_fs", enc="tiles8", p={"dither": "fs"}, pm="none"),
    dict(name="C_tiles8_static", enc="tiles8", pm="none", content="static"),
    dict(name="C_jpeg30", enc="jpeg", p={"quality": 30}, pm="none"),
    dict(name="C_jpeg50", enc="jpeg", p={"quality": 50}, pm="none"),
    dict(name="C_jpeg70", enc="jpeg", p={"quality": 70}, pm="none"),
    dict(name="C_png8_l6", enc="png8", p={"level": 6}, pm="none"),

    # ---- C: synthetic 3D (full-frame motion) ----
    dict(name="C3_pal8w", enc="pal8", pm="none", content="synth3d"),
    dict(name="C3_rgb565w", enc="rgb565", pm="none", content="synth3d", frames=80),
    dict(name="C3_jpeg50", enc="jpeg", p={"quality": 50}, pm="none", content="synth3d"),
    dict(name="C3_tiles8", enc="tiles8", pm="none", content="synth3d"),

    # ---- C: power save comparison, then restore boot setting ----
    dict(name="C_pal8w_pmrestore", enc="pal8", pm="restore"),
]
