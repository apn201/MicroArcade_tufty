# Tufty probe transport

This transport is intentionally small and Tufty-specific.

It is UDP on port 20002, the known working Tufty route.  A JPEG frame is split
into paced 1200-byte datagrams.  The server keeps exactly one frame active and
does not begin another until the badge acknowledges it, so a slow badge cannot
accumulate stale video.

All integers are little-endian.

```
client hello:  b"TVNC" + u8 version(1) + u16 width + u16 height
server hello:  b"TVNA" + u8 version(1) + u16 width + u16 height

fragment:       u8 70 ('F') + u16 sequence + u8 index + u8 count + u16 bytes
               + JPEG baseline byte range (maximum 1200 bytes)
ack:            u8 65 ('A') + u16 sequence
input:          u8 73 ('I') + u32 sequence + u16 button_bits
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
