// Core 1 job for the Tufty bench.  Runs on the RP2350's second core as a
// PicoVector worker job (see README.md beside this file).
//
// Position independent by construction: no globals, no tables, no function
// pointers.  The entry stub loads the parameter block address into r0.
//
// job 0  ping: count, so core 0 can prove the dispatch works
// job 1  present: convert a 160x120 RGBA8888 buffer to the ST7789's pixel
//        doubled RGB565 column order (exactly what the firmware's
//        ST7789::update() sends in LORES) and feed PIO1 directly

#include <stdint.h>

#define REG(a) (*(volatile uint32_t *)(a))

#define SIO_BASE        0xD0000000u
#define SIO_OUT_SET     (SIO_BASE + 0x018)
#define SIO_OUT_CLR     (SIO_BASE + 0x020)
#define PIO1_BASE       0x50300000u
#define PIO_FSTAT       (PIO1_BASE + 0x004)
#define PIO_FDEBUG      (PIO1_BASE + 0x008)
#define PIO_TXF0        (PIO1_BASE + 0x010)
#define TIMER0_RAWL     (0x400B0000u + 0x028)

#define PIN_CS 27
#define PIN_DC 28
#define RAMWR  0x2C

typedef struct {
    uint32_t magic;               // 0  'C1J1'
    volatile uint32_t buf;        // 4  RGBA8888 source for job 1
    volatile uint32_t started;    // 8  bumped first thing
    volatile uint32_t finished;   // 12 bumped last thing
    uint32_t width;               // 16
    uint32_t height;              // 20
    uint32_t sm;                  // 24 PIO1 state machine of the display
    volatile uint32_t job;        // 28
    volatile uint32_t counter;    // 32 ping count
    volatile uint32_t us;         // 36 duration of the last job
    volatile uint32_t pitch;      // 40 source row pitch in pixels
    uint32_t dma_ch;              // 44 the display driver's DMA channel
    uint32_t line0;               // 48 two line buffers of 2*height words each
    volatile uint32_t t_start;    // 52 TIMER0 low word when the job began
    volatile uint32_t t_end;      // 56 TIMER0 low word just before `finished`
} params_t;

#define DMA_BASE  0x50000000u
#define DMA_BUSY  (1u << 26)

static inline void put_byte(uint32_t txf, uint32_t full, uint32_t b) {
    while (REG(PIO_FSTAT) & full) { }
    REG(txf) = b * 0x01010101u;   // the PIO shifts the top byte out
}

static inline void wait_drained(uint32_t stall) {
    // TXSTALL is sticky: clear it, then wait for the state machine to stall
    // on an empty FIFO, which means every byte has left the OSR.
    REG(PIO_FDEBUG) = stall;
    while (!(REG(PIO_FDEBUG) & stall)) { }
}

// Job 1, CPU version (p007): polls the FIFO for every byte.  CPU bound at
// ~18 ms per frame whatever the display clock.
static void present_cpu(params_t *p) {
    const uint32_t sm = p->sm;
    const uint32_t txf = PIO_TXF0 + 4 * sm;
    const uint32_t full = 1u << (16 + sm);
    const uint32_t stall = 1u << (24 + sm);
    const uint32_t w = p->width, h = p->height, pitch = p->pitch;
    const uint32_t *fb = (const uint32_t *)p->buf;

    while (REG(DMA_BASE + 0x40 * p->dma_ch + 0x0C) & DMA_BUSY) { }
    wait_drained(stall);
    REG(SIO_OUT_CLR) = (1u << PIN_CS) | (1u << PIN_DC);
    put_byte(txf, full, RAMWR);
    wait_drained(stall);
    REG(SIO_OUT_SET) = 1u << PIN_DC;
    for (uint32_t x = 0; x < w; x++) {
        for (uint32_t rep = 0; rep < 2; rep++) {
            const uint32_t *col = fb + x;
            for (uint32_t y = 0; y < h; y++) {
                uint32_t src = col[y * pitch];
                uint32_t px = ((src & 0xF8u) << 8) | ((src & 0xFC00u) >> 5) |
                              ((src & 0xF80000u) >> 19);
                uint32_t hi = px >> 8, lo = px & 0xFFu;
                put_byte(txf, full, hi);
                put_byte(txf, full, lo);
                put_byte(txf, full, hi);
                put_byte(txf, full, lo);
            }
        }
    }
    wait_drained(stall);
    REG(SIO_OUT_SET) = 1u << PIN_CS;
}

// Job 2, DMA version (p008): what the firmware's update() does.  Convert one
// source column into a line buffer (both doubled output columns), let the
// display driver's own DMA channel (configured: 8-bit, read increment, write
// the PIO TX FIFO, paced by its DREQ) send it while the next column is
// converted into the other line buffer.
static void present_dma(params_t *p) {
    const uint32_t sm = p->sm;
    const uint32_t txf = PIO_TXF0 + 4 * sm;
    const uint32_t full = 1u << (16 + sm);
    const uint32_t stall = 1u << (24 + sm);
    const uint32_t w = p->width, h = p->height, pitch = p->pitch;
    const uint32_t *fb = (const uint32_t *)p->buf;
    const uint32_t ch = DMA_BASE + 0x40 * p->dma_ch;
    uint32_t *line[2] = { (uint32_t *)p->line0, (uint32_t *)(p->line0 + 4 * 2 * h) };

    while (REG(ch + 0x0C) & DMA_BUSY) { }
    wait_drained(stall);
    REG(SIO_OUT_CLR) = (1u << PIN_CS) | (1u << PIN_DC);
    put_byte(txf, full, RAMWR);
    wait_drained(stall);
    REG(SIO_OUT_SET) = 1u << PIN_DC;

    for (uint32_t x = 0; x < w; x++) {
        uint32_t *buf = line[x & 1];
        const uint32_t *col = fb + x;
        for (uint32_t y = 0; y < h; y++) {
            uint32_t src = col[y * pitch];
            uint32_t px = ((src & 0xF8u) << 8) | ((src & 0xFC00u) >> 5) |
                          ((src & 0xF80000u) >> 19);
            px = ((px & 0xFFu) << 8) | (px >> 8);          // byte swap
            uint32_t doubled = px | (px << 16);
            buf[y] = doubled;
            buf[h + y] = doubled;
        }
        while (REG(ch + 0x0C) & DMA_BUSY) { }
        REG(ch + 0x08) = 2 * h * 4;                        // TRANS_COUNT (bytes)
        REG(ch + 0x3C) = (uint32_t)buf;                    // AL3_READ_ADDR_TRIG
    }
    while (REG(ch + 0x0C) & DMA_BUSY) { }
    wait_drained(stall);
    REG(SIO_OUT_SET) = 1u << PIN_CS;
}

void core1_job(params_t *p) {
    uint32_t t0 = REG(TIMER0_RAWL);
    p->t_start = t0;
    p->started = p->started + 1;
    if (p->job == 1) {
        present_cpu(p);
    } else if (p->job == 2) {
        present_dma(p);
    } else {
        p->counter = p->counter + 1;
    }
    p->t_end = REG(TIMER0_RAWL);
    p->us = p->t_end - t0;
    __asm volatile("dmb" ::: "memory");
    p->finished = p->finished + 1;
    __asm volatile("dsb; sev" ::: "memory");
}
