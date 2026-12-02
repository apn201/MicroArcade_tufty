"""p002: remove the serial bottleneck.

p001 showed the badge spends each frame receiving, then decoding, then
presenting, one after another; a 1 ms loop sleep was costing ~40% of link
throughput; vsync at framerate 90 costs 12 ms but 8.9 ms at 240; PNG8 gives
lossless 256-colour frames at a third of the bytes.

A  capability probe; vsync presentation vs framerate; decode cost of
   deflated palette frames and smaller PNG palettes
B  link with no loop sleep: payload size x window
C  end to end with the p001 lessons applied (sleep 0, fr 240, window 3)
D  core 1 presents while core 0 receives and decodes (last: if the
   threading hangs the badge, everything else is already logged)
"""

DEFAULTS = {
    "mode": "LORES", "vsync": True, "framerate": 240, "present": True,
    "poll_sleep": 0, "poll_every": 4, "window": 3, "frames": 150,
    "content": "pan", "pm": "none",
}

L = {"kind": "local", "reps": 20}
SINK = {"enc": "sink", "present": False}
P = {"enc": "sink", "p": {"size": 4}, "present_local": True, "reps": 30}
THR = {"present": False}

TESTS = [
    dict(L, name="A_probe", enc="sink", p={"size": 4}, codec="probe", reps=1),

    dict(L, **P, name="A_present_vs_fr120", framerate=120),
    dict(L, **P, name="A_present_vs_fr180", framerate=180),
    dict(L, **P, name="A_present_vs_fr240", framerate=240),
    dict(L, **P, name="A_present_vs_fr400", framerate=400),
    dict(L, **P, name="A_present_vs_fr1000", framerate=1000),
    dict(L, **P, name="A_present_novs_fr1000", framerate=1000, vsync=False),

    dict(L, name="A_dec_zpal8_l1", enc="zpal8", p={"level": 1}),
    dict(L, name="A_dec_zpal8_l6", enc="zpal8", p={"level": 6}),
    dict(L, name="A_dec_zpal8_l9", enc="zpal8", p={"level": 9}),
    dict(L, name="A_dec_png8_c256_l9", enc="png8", p={"level": 9}),
    dict(L, name="A_dec_png8_c128", enc="png8", p={"colors": 128}),
    dict(L, name="A_dec_png8_c64", enc="png8", p={"colors": 64}),
    dict(L, name="A_dec_png8_c64_fs", enc="png8", p={"colors": 64, "dither": "fs"}),
    dict(L, name="A_dec_zpal8_synth", enc="zpal8", content="synth3d"),
    dict(L, name="A_dec_png8_synth", enc="png8", content="synth3d"),

    dict(SINK, name="B_2k_w3", p={"size": 2048}, frames=150),
    dict(SINK, name="B_5k_w3", p={"size": 5000}, frames=150),
    dict(SINK, name="B_10k_w3", p={"size": 10000}, frames=120),
    dict(SINK, name="B_20k_w2", p={"size": 20000}, window=2, frames=100),
    dict(SINK, name="B_20k_w3", p={"size": 20000}, frames=100),
    dict(SINK, name="B_20k_w4", p={"size": 20000}, window=4, frames=100),
    dict(SINK, name="B_20k_w3_poll1", p={"size": 20000}, frames=100, poll_every=1),
    dict(SINK, name="B_40k_w3", p={"size": 40000}, frames=60),

    dict(name="C_pal8w", enc="pal8"),
    dict(name="C_zpal8_l6", enc="zpal8"),
    dict(name="C_zpal8_l1", enc="zpal8", p={"level": 1}),
    dict(name="C_png8", enc="png8"),
    dict(name="C_png8_c128", enc="png8", p={"colors": 128}),
    dict(name="C_png8_novsync", enc="png8", vsync=False),
    dict(name="C_jpeg50", enc="jpeg", p={"quality": 50}),
    dict(name="C_jpeg50_novsync", enc="jpeg", p={"quality": 50}, vsync=False),
    dict(name="C_jpeg85", enc="jpeg", p={"quality": 85}),
    dict(name="C_rgb565w", enc="rgb565", frames=100),
    dict(name="C3_zpal8", enc="zpal8", content="synth3d"),
    dict(name="C3_png8", enc="png8", content="synth3d"),
    dict(name="C3_jpeg50", enc="jpeg", p={"quality": 50}, content="synth3d"),

    dict(THR, name="D_thr_pal8w", enc="pal8", p={"codec": "thr_pal8w"}),
    dict(THR, name="D_thr_zpal8", enc="zpal8", p={"codec": "thr_zpal8"}),
    dict(THR, name="D_thr_png8", enc="png8", p={"codec": "thr_png"}),
    dict(THR, name="D_thr_jpeg50", enc="jpeg", p={"quality": 50, "codec": "thr_jpeg"}),
    dict(THR, name="D_thr_jpeg85", enc="jpeg", p={"quality": 85, "codec": "thr_jpeg"}),
    dict(THR, name="D3_thr_zpal8", enc="zpal8", p={"codec": "thr_zpal8"}, content="synth3d"),
    dict(THR, name="D_thr_zpal8_w4", enc="zpal8", p={"codec": "thr_zpal8"}, window=4),
]
