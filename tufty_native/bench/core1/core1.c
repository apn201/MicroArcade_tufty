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

static void present(params_t *p) {
    const uint32_t sm = p->sm;
    const uint32_t txf = PIO_TXF0 + 4 * sm;
    const uint32_t full = 1u << (16 + sm);
    const uint32_t stall = 1u << (24 + sm);
    const uint32_t w = p->width, h = p->height, pitch = p->pitch;
    const uint32_t *fb = (const uint32_t *)p->buf;

    // The firmware leaves its last column's DMA running after update().
    while (REG(DMA_BASE + 0x40 * p->dma_ch + 0x0C) & DMA_BUSY) { }
    wait_drained(stall);

    REG(SIO_OUT_CLR) = (1u << PIN_CS) | (1u << PIN_DC);   // select, command
    put_byte(txf, full, RAMWR);
    wait_drained(stall);
    REG(SIO_OUT_SET) = 1u << PIN_DC;                       // data

    for (uint32_t x = 0; x < w; x++) {
        for (uint32_t rep = 0; rep < 2; rep++) {           // doubled columns
            const uint32_t *col = fb + x;
            for (uint32_t y = 0; y < h; y++) {
                uint32_t src = col[y * pitch];
                uint32_t px = ((src & 0xF8u) << 8) | ((src & 0xFC00u) >> 5) |
                              ((src & 0xF80000u) >> 19);
                uint32_t hi = px >> 8, lo = px & 0xFFu;
                put_byte(txf, full, hi);                   // doubled rows
                put_byte(txf, full, lo);
                put_byte(txf, full, hi);
                put_byte(txf, full, lo);
            }
        }
    }
    wait_drained(stall);
    REG(SIO_OUT_SET) = 1u << PIN_CS;
}

void core1_job(params_t *p) {
    p->started = p->started + 1;
    uint32_t t0 = REG(TIMER0_RAWL);
    if (p->job == 1) {
        present(p);
    } else {
        p->counter = p->counter + 1;
    }
    p->us = REG(TIMER0_RAWL) - t0;
    __asm volatile("dmb" ::: "memory");
    p->finished = p->finished + 1;
    __asm volatile("dsb; sev" ::: "memory");
}
