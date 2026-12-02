# Bench 20261202-104728-p006_core1

Device: `{"codec_version": 6, "width": 160, "boot_pm": 10486080, "pitch": 160, "version": "3.4.0; MicroPython bw-1.29.0-gc,   on 2026-09-23", "freq": 250000000, "app": 2, "impl": "micropython", "height": 120, "raw_len": 76800, "uname": ["rp2", "rp2", "1.29.0", "bw-1.29.0-gc,   on 2026-09-23 (GNU 13.3.1 MinSizeRel)", "Pimoroni Tufty 2350 with RP2350"], "wlan": {"pm": 16, "rssi": -81, "channel": 11, "ip": "192.168.86.56", "txpower": 31}, "mem_free": 1490752}`

| name | bytes | fps | kBps | rtt_ms | recv_ms | dec_ms | pres_ms | wait_ms | gap95_ms | gapmax_ms | psnr | crc_ok | note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_c1_info | 4 | - | - | - | - | - | - | - | - | - | - | - | RuntimeError: C1FIND {'error': 'no go/done pair', 'cands': 6 |
| A_c1_present_44 | 5354 | - | - | - | - | - | - | - | - | - | 25.60 | - | RuntimeError: C1FIND {'error': 'no go/done pair', 'cands': 6 |
| A_c1_present_55 | 5354 | - | - | - | - | - | - | - | - | - | 25.60 | - | RuntimeError: C1FIND {'error': 'no go/done pair', 'cands': 1 |
| C_base_png128_win_44 | 5676 | 41.69 | 236.60 | 63.30 | 5.46 | 9.98 | 7.43 | 0.66 | 47.90 | 163.90 | 35.88 | - |  |
| C_c1_png128_win_44 | 5676 | - | - | - | - | - | - | - | - | - | 35.88 | - | RuntimeError: C1FIND {'error': 'no go/done pair', 'cands': 3 |
| C_c1_png256_win_44 | 6233 | - | - | - | - | - | - | - | - | - | 37.28 | - | RuntimeError: C1FIND {'error': 'no go/done pair', 'cands': 4 |
| C_c1_jpeg50_win_44 | 3305 | - | - | - | - | - | - | - | - | - | 24.14 | - | RuntimeError: C1FIND {'error': 'no go/done pair', 'cands': 3 |
| C_c1_jpeg70_win_44 | 4417 | - | - | - | - | - | - | - | - | - | 25.51 | - | RuntimeError: C1FIND {'error': 'no go/done pair', 'cands': 6 |
| C_c1_pal8w_win_44 | 15424 | - | - | - | - | - | - | - | - | - | 37.28 | - | RuntimeError: C1FIND {'error': 'no go/done pair', 'cands': 1 |
| C_c1_png128_full_44 | 6289 | - | - | - | - | - | - | - | - | - | 36.03 | - | RuntimeError: C1FIND {'error': 'no go/done pair', 'cands': 9 |
| C_c1_jpeg50_full_44 | 4431 | - | - | - | - | - | - | - | - | - | 23.92 | - | RuntimeError: C1FIND {'error': 'no go/done pair', 'cands': 1 |
| C_c1_png128_win_w2 | 5676 | - | - | - | - | - | - | - | - | - | 35.88 | - | RuntimeError: C1FIND {'error': 'no go/done pair', 'cands': 1 |
| C3_c1_png128_win_44 | 4899 | - | - | - | - | - | - | - | - | - | 37.59 | - | RuntimeError: C1FIND {'error': 'no go/done pair', 'cands': 8 |
| C3_c1_jpeg50_win_44 | 1358 | - | - | - | - | - | - | - | - | - | 32.08 | - | RuntimeError: C1FIND {'error': 'no go/done pair', 'cands': 8 |
| D_c1_png128_win_600 | 5708 | - | - | - | - | - | - | - | - | - | 35.87 | - | RuntimeError: C1FIND {'error': 'no go/done pair', 'cands': 1 |
| Z_pio_check | 4 | - | - | - | - | - | - | - | - | - | - | - | RuntimeError: PIOCHECK no badge api |

fps/kBps: end to end, PC send to badge ack. recv: header to last payload byte on the badge. dec/pres: badge decode and display.update(). wait: badge idle between its ack and the next frame header. psnr: simulated badge output vs source frame (dB).
