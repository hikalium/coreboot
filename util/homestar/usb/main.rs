// SPDX-License-Identifier: MIT
//! AArch64 UEFI removable-media smoke test. No disk or variable writes.
#![no_std]
#![no_main]

use core::{ffi::c_void, panic::PanicInfo, ptr};

type Status = usize;
const INVALID_PARAMETER: Status = (1 << 63) | 2;
const NOT_READY: Status = (1 << 63) | 6;

#[repr(C)]
struct TextOutput {
    reset: *const c_void,
    output: unsafe extern "efiapi" fn(*mut Self, *const u16) -> Status,
    test: *const c_void,
    query_mode: *const c_void,
    set_mode: *const c_void,
    set_attribute: unsafe extern "efiapi" fn(*mut Self, usize) -> Status,
    clear: unsafe extern "efiapi" fn(*mut Self) -> Status,
}
#[repr(C)]
struct TextInput {
    reset: *const c_void,
    read_key: unsafe extern "efiapi" fn(*mut Self, *mut [u16; 2]) -> Status,
    #[cfg(serial_update)]
    wait_for_key: *mut c_void,
}
#[repr(C)]
struct SystemTable {
    header: [u64; 3],
    vendor: *const u16,
    revision: u32,
    stdin_handle: *mut c_void,
    input: *mut TextInput,
    stdout_handle: *mut c_void,
    output: *mut TextOutput,
    #[cfg(serial_update)]
    stderr_handle: *mut c_void,
    #[cfg(serial_update)]
    stderr: *mut TextOutput,
    #[cfg(serial_update)]
    runtime: *mut c_void,
    #[cfg(serial_update)]
    boot: *const BootServices,
}

#[cfg(serial_update)]
#[repr(C)]
struct BootServices {
    header: [u64; 3],
    // RaiseTPL through SetTimer, in EFI_BOOT_SERVICES order.
    before_wait: [*const c_void; 9],
    wait: unsafe extern "efiapi" fn(usize, *mut *mut c_void, *mut usize) -> Status,
}

#[no_mangle]
unsafe extern "efiapi" fn efi_main(_: *mut c_void, st: *const SystemTable) -> Status {
    if st.is_null() || (*st).output.is_null() {
        return INVALID_PARAMETER;
    }
    let out = (*st).output;
    ((*out).set_attribute)(out, 0x0f);
    ((*out).clear)(out);
    for (color, line) in [
        #[cfg(serial_update)]
        (0x0e, "  USB UPDATE v2   /   Transferred via SuzyQ.\r\n\r\n"),
        (0x0b, "  HOMESTAR   /   ARM64   /   UEFI\r\n\r\n"),
        (0x0a, "  BOOTAA64.EFI started successfully.\r\n\r\n"),
        (0x0f, "  Hello from Rust on AArch64.\r\n"),
        #[cfg(serial_update)]
        (0x07, "  G: gray   B: black   W: wait for key   P: poll keyboard\r\n"),
        (0x07, "  Press Enter to return to firmware.\r\n"),
    ] {
        let mut buf = [0u16; 96];
        for (dst, src) in buf.iter_mut().zip(line.encode_utf16()) {
            *dst = src;
        }
        ((*out).set_attribute)(out, color);
        let result = ((*out).output)(out, buf.as_ptr());
        if result >> 63 != 0 {
            return result;
        }
    }
    let input = (*st).input;
    if input == ptr::null_mut() {
        return 0;
    }
    let mut key = [0u16; 2];
    #[cfg(serial_update)]
    let mut wait = true;
    loop {
        #[cfg(serial_update)]
        if wait {
            let mut index = 0;
            let mut event = (*input).wait_for_key;
            let status = ((*(*st).boot).wait)(1, &mut event, &mut index);
            if status >> 63 != 0 {
                return status;
            }
        }
        match ((*input).read_key)(input, &mut key) {
            0 if key[1] == 13 => return 0,
            #[cfg(serial_update)]
            0 if matches!(key[1], 66 | 71 | 80 | 87) => {
                let line = match key[1] {
                    66 | 71 => {
                        let gray = key[1] == 71;
                        ((*out).set_attribute)(out, if gray { 0x70 } else { 0x07 });
                        ((*out).clear)(out);
                        if gray { "GRAY" } else { "BLACK" }
                    }
                    _ => {
                        wait = key[1] == 87;
                        if wait { "WAIT" } else { "POLL" }
                    }
                };
                let mut msg = [0u16; 88];
                let chars = "  USB UPDATE v2  ".encode_utf16()
                    .chain(line.encode_utf16())
                    .chain("  |  B/G background  W/P input  Enter exits\r\n".encode_utf16());
                for (dst, src) in msg.iter_mut().zip(chars) {
                    *dst = src;
                }
                ((*out).output)(out, msg.as_ptr());
            }
            0 | NOT_READY => core::hint::spin_loop(),
            status => return status,
        }
    }
}

#[panic_handler]
fn panic(_: &PanicInfo) -> ! {
    loop { core::hint::spin_loop() }
}
