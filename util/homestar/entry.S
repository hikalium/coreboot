// SPDX-License-Identifier: BSD-2-Clause-Patent
// ARM64 Image for Depthcharge, also the entry of the CBFS ELF.
.section .text
.global _start
_start:
    b entry
    .word 0
    .quad 0
    .quad end_image - _start
    .quad 8
    .space 24
    .ascii "ARM\x64"
    .word 0
entry:
    msr daifset, #0xf
#ifdef QEMU
    // Match the Homestar BL31 handoff (SPSR 0x8, EL2t).
    msr spsel, #0
#endif
    // DXE installs a separate SP_EL0 exception stack. Enter PrePi using
    // SP_ELx before it allocates the first stack, even when BL31 used EL2t.
    msr spsel, #1
    isb
    // Alternate firmware may inherit Depthcharge's identity map at EL2.
    mrs x3, CurrentEL
    cmp x3, #8
    b.ne 1f
    mrs x3, sctlr_el2
    tbz x3, #0, 1f
    dsb sy
    bic x3, x3, #1
    bic x3, x3, #4
    msr sctlr_el2, x3
    isb
    tlbi alle2
    dsb sy
    isb
1:
#ifndef QEMU
    // SC7180 TLMM north GPIO44 TX, GPIO45 RX, QUP1 function 1.
    ldr x4, =0x0392c000
    ldr w5, [x4]
    bic w5, w5, #0x3ff
    mov w6, #0x207
    orr w5, w5, w6
    str w5, [x4]
    add x4, x4, #0x1000
    ldr w5, [x4]
    bic w5, w5, #0x3ff
    orr w5, w5, #7
    str w5, [x4]
    dsb sy
#endif
    // Pick a 96 MiB arena which cannot overlap the 2 MiB FD.
    adr x0, low
    adr x1, payload
    mov x2, #0xa3e00000
    cmp x1, x2
    b.lo payload
    mov x2, #0xaa000000
    cmp x1, x2
    b.hs payload
    adr x0, high
    b payload
.ltorg
.balign 8
low: .incbin "low.dtb"
.balign 8
high: .incbin "high.dtb"
.org 4096
payload: .incbin "out/HOMESTAR.fd"
end_image:
