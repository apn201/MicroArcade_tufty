# Bench 20261202-103732-p005_probe_cores

Device: `{"codec_version": 5, "width": 160, "boot_pm": 10486080, "pitch": 160, "version": "3.4.0; MicroPython bw-1.29.0-gc,   on 2026-09-23", "freq": 250000000, "app": 2, "impl": "micropython", "height": 120, "raw_len": 76800, "uname": ["rp2", "rp2", "1.29.0", "bw-1.29.0-gc,   on 2026-09-23 (GNU 13.3.1 MinSizeRel)", "Pimoroni Tufty 2350 with RP2350"], "wlan": {"pm": 16, "rssi": -86, "channel": 11, "ip": "192.168.86.56", "txpower": 31}, "mem_free": 555520}`

| name | bytes | fps | kBps | rtt_ms | recv_ms | dec_ms | pres_ms | wait_ms | gap95_ms | gapmax_ms | psnr | crc_ok | note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_probe2 | 4 | - | - | - | - | - | - | - | - | - | - | - | RuntimeError: PROBE2 {"asm_thumb": false, "cpuid": 0, "pio1_ |
| A_pio_check | 4 | - | - | - | - | - | - | - | - | - | - | - | RuntimeError: PIOCHECK no badge api |

fps/kBps: end to end, PC send to badge ack. recv: header to last payload byte on the badge. dec/pres: badge decode and display.update(). wait: badge idle between its ack and the next frame header. psnr: simulated badge output vs source frame (dB).
