# Bench 20261202-110232-p010_c1_trace

Device: `{"codec_version": 11, "width": 160, "boot_pm": 10486080, "pitch": 160, "version": "3.4.0; MicroPython bw-1.29.0-gc,   on 2026-09-23", "freq": 250000000, "app": 2, "impl": "micropython", "height": 120, "raw_len": 76800, "uname": ["rp2", "rp2", "1.29.0", "bw-1.29.0-gc,   on 2026-09-23 (GNU 13.3.1 MinSizeRel)", "Pimoroni Tufty 2350 with RP2350"], "wlan": {"pm": 16, "rssi": -62, "channel": 11, "ip": "192.168.86.56", "txpower": 31}, "mem_free": 5039328}`

| name | bytes | fps | kBps | rtt_ms | recv_ms | dec_ms | pres_ms | wait_ms | gap95_ms | gapmax_ms | psnr | crc_ok | note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_c1_info | 4 | - | - | - | - | - | - | - | - | - | - | - | RuntimeError: C1INFO {"done": "0x20069884", "job": "0x200698 |

fps/kBps: end to end, PC send to badge ack. recv: header to last payload byte on the badge. dec/pres: badge decode and display.update(). wait: badge idle between its ack and the next frame header. psnr: simulated badge output vs source frame (dB).
