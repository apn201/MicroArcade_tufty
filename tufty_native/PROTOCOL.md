# Tufty probe transport

This transport is intentionally small and Tufty-specific.

It is TCP, not the old UDP rectangle transport: TCP removes fragment loss and
ack-window freezes.  The server maintains a single pending frame, so a slow
badge cannot accumulate stale video.

All integers are little-endian.

```
client hello:  b"TVNC" + u8 version(1) + u16 width + u16 height
server hello:  b"TVNA" + u8 version(1) + u16 width + u16 height

frame:         b"F" + u32 sequence + u16 width + u16 height + u32 jpeg_bytes
               + JPEG baseline payload

input:         b"I" + u32 sequence + u16 button_bits
```

The client presents only a fully received and successfully decoded frame.
Buttons are sent after every present and at least every 33 ms when idle.

Button bits are Tufty-native:

| bit | control |
|---:|---|
| 0 | B / select / fire |
| 1 | A / left |
| 2 | UP / forward |
| 3 | DOWN / back |
| 4 | C / auxiliary |
