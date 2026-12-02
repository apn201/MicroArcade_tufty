@ Entry for the core 1 job blob.  Offset 0 is the entry point; the word at
@ `params_ptr` is patched on the badge with the parameter block's address.
    .syntax unified
    .thumb
    .section .text.entry, "ax"
    .global _start
    .global params_ptr
    .thumb_func
_start:
    ldr r0, params_ptr
    b.w core1_job
    .align 2
params_ptr:
    .word 0xC1A55E77    @ placeholder, found and patched by the loader
