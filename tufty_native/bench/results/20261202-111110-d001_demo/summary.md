# Bench 20261202-111110-d001_demo

Device: `{"codec_version": 13, "width": 160, "boot_pm": 10486080, "pitch": 160, "version": "3.4.0; MicroPython bw-1.29.0-gc,   on 2026-09-23", "freq": 250000000, "app": 2, "impl": "micropython", "height": 120, "raw_len": 76800, "uname": ["rp2", "rp2", "1.29.0", "bw-1.29.0-gc,   on 2026-09-23 (GNU 13.3.1 MinSizeRel)", "Pimoroni Tufty 2350 with RP2350"], "wlan": {"pm": 16, "rssi": -63, "channel": 11, "ip": "192.168.86.56", "txpower": 31}, "mem_free": 2347200}`

| name | bytes | fps | kBps | rtt_ms | recv_ms | dec_ms | pres_ms | wait_ms | gap95_ms | gapmax_ms | psnr | crc_ok | note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| demo_city_png128 | 5721 | 67.15 | 384.20 | 27.10 | 2.75 | 10.71 | 0.01 | 0.90 | 21.70 | 272.60 | 35.86 | - |  |
| demo_3d_png128 | 4915 | 77.35 | 380.20 | 24.50 | 0.96 | 10.48 | 0.01 | 0.97 | 18.10 | 61.40 | 37.55 | - |  |
| demo_city_jpeg70 | 4506 | 60.66 | 273.30 | 32.20 | 0.58 | 14.83 | 0.01 | 0.58 | 19.60 | 56.30 | 25.35 | - |  |

fps/kBps: end to end, PC send to badge ack. recv: header to last payload byte on the badge. dec/pres: badge decode and display.update(). wait: badge idle between its ack and the next frame header. psnr: simulated badge output vs source frame (dB).
