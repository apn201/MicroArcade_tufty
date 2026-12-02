# Bench 20261202-104851-p006_core1

Device: `{"codec_version": 7, "width": 160, "boot_pm": 10486080, "pitch": 160, "version": "3.4.0; MicroPython bw-1.29.0-gc,   on 2026-09-23", "freq": 250000000, "app": 2, "impl": "micropython", "height": 120, "raw_len": 76800, "uname": ["rp2", "rp2", "1.29.0", "bw-1.29.0-gc,   on 2026-09-23 (GNU 13.3.1 MinSizeRel)", "Pimoroni Tufty 2350 with RP2350"], "wlan": {"pm": 16, "rssi": -81, "channel": 11, "ip": "192.168.86.56", "txpower": 31}, "mem_free": 5477088}`

| name | bytes | fps | kBps | rtt_ms | recv_ms | dec_ms | pres_ms | wait_ms | gap95_ms | gapmax_ms | psnr | crc_ok | note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_c1_info | 4 | - | - | - | - | - | - | - | - | - | - | - | RuntimeError: C1INFO {"ping_us": 2, "go": "0x20069868", "can |
| A_c1_present_44 | 5354 | - | - | - | - | 43.64 | - | - | - | - | 25.60 | - |  |
| A_c1_present_55 | 5354 | - | - | - | - | 43.69 | - | - | - | - | 25.60 | - |  |
| C_base_png128_win_44 | 5676 | 38.62 | 219.20 | 63.90 | 7.20 | 9.90 | 7.45 | 0.90 | 46.90 | 166.30 | 35.88 | - |  |
| C_c1_png128_win_44 | 5676 | 18.12 | 102.90 | 165.10 | 1.44 | 52.68 | 0.01 | 0.63 | 61.30 | 74.10 | 35.88 | - |  |
| C_c1_png256_win_44 | 6233 | 17.91 | 111.60 | 165.90 | 2.58 | 52.18 | 0.01 | 0.71 | 60.90 | 68.60 | 37.28 | - |  |
| C_c1_jpeg50_win_44 | 3305 | 17.48 | 57.80 | 171.90 | 0.60 | 55.56 | 0.01 | 0.65 | 61.00 | 74.00 | 24.14 | - |  |
| C_c1_jpeg70_win_44 | 4417 | 17.15 | 75.70 | 175.00 | 0.88 | 56.40 | 0.01 | 0.64 | 63.90 | 73.80 | 25.51 | - |  |
| C_c1_pal8w_win_44 | 15424 | 14.80 | 228.30 | 192.00 | 26.00 | 40.53 | 0.01 | 0.62 | 85.20 | 295.50 | 37.28 | - |  |
| C_c1_png128_full_44 | 6289 | 15.26 | 96.00 | 181.40 | 9.34 | 54.66 | 0.01 | 1.14 | 81.50 | 356.40 | 36.03 | - |  |
| C_c1_jpeg50_full_44 | 4431 | 15.88 | 70.40 | 189.00 | 0.73 | 61.21 | 0.01 | 0.63 | 67.10 | 78.60 | 23.92 | - |  |
| C_c1_png128_win_w2 | 5676 | 17.98 | 102.00 | 109.70 | 1.80 | 52.76 | 0.01 | 0.67 | 60.00 | 94.50 | 35.88 | - |  |
| C3_c1_png128_win_44 | 4899 | 17.87 | 87.60 | 162.60 | 2.77 | 52.11 | 0.01 | 0.63 | 59.40 | 158.80 | 37.59 | - |  |
| C3_c1_jpeg50_win_44 | 1358 | 18.30 | 24.90 | 164.30 | 0.26 | 53.35 | 0.01 | 0.64 | 58.20 | 66.40 | 32.08 | - |  |
| D_c1_png128_win_600 | 5708 | 17.20 | 98.20 | 165.50 | 2.28 | 52.59 | 0.01 | 2.60 | 61.60 | 1455.20 | 35.87 | - |  |
| Z_pio_check | 4 | - | - | - | - | - | - | - | - | - | - | - | RuntimeError: PIOCHECK no badge api |

fps/kBps: end to end, PC send to badge ack. recv: header to last payload byte on the badge. dec/pres: badge decode and display.update(). wait: badge idle between its ack and the next frame header. psnr: simulated badge output vs source frame (dB).
