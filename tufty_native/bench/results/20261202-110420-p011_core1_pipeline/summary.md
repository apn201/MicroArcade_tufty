# Bench 20261202-110420-p011_core1_pipeline

Device: `{"codec_version": 12, "width": 160, "boot_pm": 10486080, "pitch": 160, "version": "3.4.0; MicroPython bw-1.29.0-gc,   on 2026-09-23", "freq": 250000000, "app": 2, "impl": "micropython", "height": 120, "raw_len": 76800, "uname": ["rp2", "rp2", "1.29.0", "bw-1.29.0-gc,   on 2026-09-23 (GNU 13.3.1 MinSizeRel)", "Pimoroni Tufty 2350 with RP2350"], "wlan": {"pm": 16, "rssi": -62, "channel": 11, "ip": "192.168.86.56", "txpower": 31}, "mem_free": 5648224}`

| name | bytes | fps | kBps | rtt_ms | recv_ms | dec_ms | pres_ms | wait_ms | gap95_ms | gapmax_ms | psnr | crc_ok | note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_c1_info | 4 | - | - | - | - | - | - | - | - | - | - | - | RuntimeError: C1INFO {"done": "0x20069884", "job": "0x200698 |
| A_c1dma_present_44 | 5354 | - | - | - | - | 8.32 | - | - | - | - | 25.60 | - |  |
| A_c1dma_present_50 | 5354 | - | - | - | - | 7.46 | - | - | - | - | 25.60 | - |  |
| C_base_png128_win_50 | 5676 | 51.37 | 291.60 | 55.90 | 1.71 | 10.16 | 6.48 | 0.55 | 24.80 | 73.50 | 35.88 | - |  |
| C_c1_png128_win_44 | 5676 | 67.94 | 385.70 | 42.30 | 3.10 | 10.51 | 0.01 | 0.63 | 20.00 | 51.40 | 35.88 | - |  |
| C_c1_png128_win_50 | 5676 | 68.00 | 386.00 | 42.00 | 3.04 | 10.56 | 0.01 | 0.63 | 20.20 | 54.50 | 35.88 | - |  |
| C_c1_png256_win_50 | 6233 | 59.64 | 371.80 | 49.80 | 5.70 | 10.28 | 0.01 | 0.58 | 24.60 | 33.40 | 37.28 | - |  |
| C_c1_jpeg50_win_50 | 3305 | 64.86 | 214.40 | 44.90 | 0.58 | 13.78 | 0.01 | 0.55 | 18.50 | 61.70 | 24.14 | - |  |
| C_c1_jpeg70_win_50 | 4417 | 60.62 | 267.80 | 48.40 | 0.74 | 14.75 | 0.01 | 0.60 | 21.10 | 47.80 | 25.51 | - |  |
| C_c1_pal8w_win_50 | 15424 | 40.62 | 626.50 | 73.00 | 20.85 | 2.90 | 0.01 | 0.62 | 36.40 | 50.40 | 37.28 | - |  |
| C_c1_png128_full_50 | 6289 | 53.39 | 335.80 | 56.70 | 5.45 | 12.54 | 0.01 | 0.58 | 26.80 | 33.80 | 36.03 | - |  |
| C_c1_png128_win_50_w2 | 5676 | 69.11 | 392.30 | 27.20 | 2.20 | 10.70 | 0.01 | 1.06 | 20.40 | 55.30 | 35.88 | - |  |
| C3_c1_png128_win_50 | 4899 | 77.05 | 377.50 | 36.60 | 1.39 | 10.46 | 0.01 | 0.68 | 19.00 | 51.20 | 37.59 | - |  |
| D_c1_png128_win_50_600 | 5708 | 68.50 | 391.00 | 41.90 | 3.09 | 10.66 | 0.01 | 0.40 | 21.50 | 47.80 | 35.87 | - |  |

fps/kBps: end to end, PC send to badge ack. recv: header to last payload byte on the badge. dec/pres: badge decode and display.update(). wait: badge idle between its ack and the next frame header. psnr: simulated badge output vs source frame (dB).
