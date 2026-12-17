#!/usr/bin/env python3
"""Exercise the menu, actual AP serial protocol, FAT writes and next boot."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from send import Link, make_packet

orig, new, image = (Path(f).resolve(strict=True) for f in sys.argv[1:])
old, data = orig.read_bytes(), new.read_bytes()
packet = make_packet('BOOTAA64.EFI', data, old)


def test(tmp):
    def run(*cmd):
        return subprocess.check_output(cmd, cwd=tmp)

    disk = tmp/'stick.img'
    with disk.open('xb') as f:
        f.truncate(96 * 1024 * 1024)
    run('mkfs.vfat', '-F32', disk)
    run('mmd', '-i', disk, '::/EFI', '::/EFI/BOOT')
    run('mcopy', '-i', disk, orig, '::/EFI/BOOT/BOOTAA64.EFI')
    for suffix in ('.in', '.out'):
        os.mkfifo(tmp/('uart' + suffix))
    args = ['qemu-system-aarch64', '-M', 'virt,gic-version=3,virtualization=on,highmem=off',
            '-cpu', 'cortex-a57', '-m', '2048', '-display', 'none', '-nic', 'none',
            '-monitor', 'none', '-serial', 'pipe:uart', '-no-reboot',
            '-device', f'loader,file={image},addr=0xb4000000,cpu-num=0,force-raw=on',
            '-device', 'loader,addr=0xb87ff000,data=0x31534648,data-len=4',
            '-device', 'qemu-xhci,id=xhci,addr=1',
            '-drive', 'id=stick,if=none,format=raw,file=stick.img',
            '-device', 'usb-storage,drive=stick,bus=xhci.0,removable=on']
    for stage in ('update', 'reboot'):
        rx = os.open(tmp/'uart.out', os.O_RDWR)
        tx = os.open(tmp/'uart.in', os.O_RDWR)
        proc = subprocess.Popen(args, cwd=tmp, stdin=subprocess.DEVNULL)
        try:
            with (tmp/'session.log').open('wb') as log:
                link = Link(rx, tx, log)
                banner = link.wait(b'Press Enter to return to firmware.', 45)
                if stage == 'reboot':
                    assert b'USB UPDATE v2' in banner
                    print('PASS: automatic USB boot after update: v2')
                    continue
                assert b'USB UPDATE v2' not in banner
                link.menu('app')
                print('PASS: entered USB File Update from v1')
                for bad in (packet[:-1]+bytes([packet[-1]^1]), make_packet('BOOTAA64.EFI', data, b'wrong')):
                    try:
                        link.transfer(bad)
                    except RuntimeError as e:
                        if b'HS1 ERROR CRC Error' not in link.buf:
                            raise
                        link.wait(b"HS1 ERROR CRC Error")
                    else:
                        raise AssertionError('accepted damaged packet or incorrect original')
                    link.wait(b'Press Enter to return to the UEFI menu.')
                    link.write(b'\r')
                    link.wait(b'Boot the Default')
                    link.menu('menu')
                print('PASS: bad packet and incorrect original rejected')
                result = link.transfer(packet)
                assert b'HS000000.BAK' in result
                print('PASS: transfer, staged write, backup and readback')
                link.wait(b'Press Enter to return to the UEFI menu.')
                link.write(b'\r')
                link.wait(b'Boot the Default')
        except Exception:
            print((tmp/'session.log').read_bytes()[-1300:])
            raise
        finally:
            proc.terminate()
            proc.wait(timeout=10)
            os.close(rx)
            os.close(tx)
        for name, expected in [('BOOTAA64.EFI', data), ('HS000000.BAK', old)]:
            assert run('mtype', '-i', disk, '::/EFI/BOOT/' + name) == expected
        run('fsck.fat', '-n', disk)
        print('PASS: mtype byte comparisons and fsck.fat')


with tempfile.TemporaryDirectory() as td:
    test(Path(td))
