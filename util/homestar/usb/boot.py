#!/usr/bin/env python3
"""Boot the actual ARM64 binary from a temporary FAT32 USB device, without input."""
from pathlib import Path
import subprocess
import sys
import tempfile
import time

app, image = map(lambda x: Path(x).resolve(strict=True), sys.argv[1:])


def boot(tmp, layout):
    def run(*args):
        subprocess.run(args, check=True, cwd=tmp)

    disk = Path(tmp, 'stick.img')
    with disk.open('xb') as f:
        f.truncate(96 * 1024 * 1024)
    volume = str(disk)
    if layout == 'raw':
        run('mkfs.vfat', '-F32', '-n', 'HOMESTAR', disk)
    else:
        kind = 'uefi' if layout == 'gpt' else 'c'
        table = f'label: {layout}\nstart=2048, size=188416, type={kind}\n'
        subprocess.run(['sfdisk', '--quiet', disk], input=table, text=True, check=True)
        run('mkfs.vfat', '-F32', '-n', 'HOMESTAR', '--offset=2048', disk, '94208')
        volume += '@@1048576'
    run('mmd', '-i', volume, '::/EFI', '::/EFI/BOOT')
    run('mcopy', '-i', volume, app, '::/EFI/BOOT/BOOTAA64.EFI')
    uart = Path(tmp, 'uart')
    uart.touch()
    args = ['qemu-system-aarch64', '-M', 'virt,gic-version=3,virtualization=on,highmem=off',
            '-cpu', 'cortex-a57', '-m', '2048', '-display', 'none', '-nic', 'none',
            '-monitor', 'none', '-serial', 'file:uart', '-no-reboot',
            '-device', f'loader,file={image},addr=0xb4000000,cpu-num=0,force-raw=on',
            '-device', 'loader,addr=0xb87ff000,data=0x31534648,data-len=4',
            '-device', 'qemu-xhci,id=xhci,addr=1',
            '-drive', 'id=stick,if=none,format=raw,file=stick.img,readonly=on']
    port = '1'
    if layout == 'gpt':
        args += ['-device', 'usb-hub,bus=xhci.0,port=1']
        port = '1.1'
    args += ['-device', f'usb-storage,drive=stick,bus=xhci.0,port={port},removable=on']
    proc = subprocess.Popen(args, cwd=tmp, stdin=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 90
        while proc.poll() is None and time.monotonic() < deadline:
            data = uart.read_bytes()
            if b'Hello from Rust on AArch64.' in data and b'BOOTAA64.EFI started successfully.' in data:
                for line in data.decode(errors='replace').splitlines():
                    if 'Boot00' in line and 'USB' in line.upper():
                        print(line.strip())
                print(f'PASS: xHCI USB storage ({layout}) -> FAT32 -> EFI/BOOT/BOOTAA64.EFI -> Rust on AArch64')
                break
            if b'ASSERT [' in data or b'Shell>' in data:
                raise RuntimeError(data[-1000:])
            time.sleep(.15)
        else:
            raise RuntimeError(uart.read_bytes()[-1000:])
    finally:
        proc.terminate()
        proc.wait(timeout=8)


for layout in ('raw', 'dos', 'gpt'):
    with tempfile.TemporaryDirectory() as tmp:
        boot(tmp, layout)
