# Bench 20261202-110042-p009_core1_wake

Device: `{"codec_version": 10, "width": 160, "boot_pm": 10486080, "pitch": 160, "version": "3.4.0; MicroPython bw-1.29.0-gc,   on 2026-09-23", "freq": 250000000, "app": 2, "impl": "micropython", "height": 120, "raw_len": 76800, "uname": ["rp2", "rp2", "1.29.0", "bw-1.29.0-gc,   on 2026-09-23 (GNU 13.3.1 MinSizeRel)", "Pimoroni Tufty 2350 with RP2350"], "wlan": {"pm": 16, "rssi": -62, "channel": 11, "ip": "192.168.86.56", "txpower": 31}, "mem_free": 7171232}`

| name | bytes | fps | kBps | rtt_ms | recv_ms | dec_ms | pres_ms | wait_ms | gap95_ms | gapmax_ms | psnr | crc_ok | note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_c1_info | 4 | - | - | - | - | - | - | - | - | - | - | - | RuntimeError: C1INFO {"repeat_sev_wake_us": [23, 24, 26, 28, |
| A_c1dma_present_44 | 5354 | - | - | - | - | 17.95 | - | - | - | - | 25.60 | - |  |
| A_c1dma_present_50 | 5354 | - | - | - | - | 17.98 | - | - | - | - | 25.60 | - |  |
| C_base_png128_win | 5676 | 49.83 | 282.80 | 58.00 | 1.53 | 10.17 | 7.32 | 0.59 | 25.50 | 56.40 | 35.88 | - |  |
| C_base_png128_win_50 | 5676 | 50.02 | 283.90 | 55.60 | 2.28 | 10.20 | 6.45 | 0.60 | 28.00 | 59.50 | 35.88 | - |  |
| C_c1_png128_win | 5676 | 33.04 | 187.50 | 89.20 | 1.18 | 28.09 | 0.01 | 0.58 | 34.90 | 56.80 | 35.88 | - |  |
| C_c1_png128_win_50 | 5676 | 28.93 | 164.20 | 97.00 | 4.84 | 28.04 | 0.01 | 1.31 | 61.80 | 81.70 | 35.88 | - |  |
| C_c1_jpeg50_win_50 | 3305 | 29.52 | 97.60 | 99.80 | 1.54 | 31.41 | 0.01 | 0.57 | 49.80 | 58.80 | 24.14 | - |  |
| C_c1_png128_full_50 | 6289 | 25.96 | 163.30 | 111.20 | 7.74 | 29.86 | 0.01 | 0.69 | 62.10 | 90.80 | 36.03 | - |  |
| C3_c1_png128_win_50 | 4899 | 34.20 | 167.60 | 87.10 | 0.54 | 27.76 | 0.01 | 0.55 | 32.00 | 53.60 | 37.59 | - |  |
| D_c1_png128_win_50_600 | 5708 | 33.17 | 189.30 | 89.20 | 1.27 | 28.06 | 0.01 | 0.32 | 34.60 | 56.10 | 35.87 | - |  |

fps/kBps: end to end, PC send to badge ack. recv: header to last payload byte on the badge. dec/pres: badge decode and display.update(). wait: badge idle between its ack and the next frame header. psnr: simulated badge output vs source frame (dB).
