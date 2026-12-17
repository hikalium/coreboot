#!/usr/bin/env python3
"""Read actual framebuffer pixels from QEMU. No emulation of the DSI bridge."""
import json
import os
from pathlib import Path
import re
import select
import tempfile
import subprocess
import time


def capture(panel):
    name = 'panel' if panel else 'no-panel'
    fd = Path('out/HOMESTAR.fd').read_bytes()
    if len(fd) != 2097152 or Path('qemu.Image').read_bytes()[4096:] != fd:
        raise ValueError('QEMU firmware mismatch')
    with tempfile.TemporaryDirectory() as td:
        serial = td + '/uart'
        for suffix in ('.in', '.out'):
            os.mkfifo(serial + suffix)
        rx = os.open(serial + '.out', os.O_RDWR)
        tx = os.open(serial + '.in', os.O_RDWR)
        args = ['qemu-system-aarch64', '-M', 'virt,gic-version=3,virtualization=on,highmem=off',
                '-cpu', 'cortex-a57', '-m', '2048', '-display', 'none', '-nic', 'none',
                '-serial', 'pipe:' + serial, '-monitor', 'none', '-no-reboot',
                '-qmp', 'stdio',
                '-device', 'loader,file=qemu.Image,addr=0xb4000000,cpu-num=0,force-raw=on']
        if panel:
            args += ['-device', 'loader,addr=0xb87ff000,data=0x31534648,data-len=4']
        proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                bufsize=0)
        log = b''
        sent = False
        try:
            def reply_line():
                if not select.select([proc.stdout], [], [], 10)[0]:
                    raise RuntimeError('QMP timeout')
                return json.loads(proc.stdout.readline())

            if 'QMP' not in reply_line():
                raise RuntimeError('missing QMP greeting')

            def qmp(cmd, **kwargs):
                proc.stdin.write(json.dumps(dict(execute=cmd, arguments=kwargs)).encode() + b'\n')
                while True:
                    reply = reply_line()
                    if 'error' in reply:
                        raise ValueError(reply)
                    if 'return' in reply:
                        break

            def save(stage):
                path = Path(f'{name}-{stage}.raw').resolve()
                qmp('pmemsave', val=0xb8000000, size=1920 * 1080 * 4, filename=str(path))
                if panel:
                    subprocess.run(['convert', '-size', '1920x1080', '-depth', '8',
                                    'bgra:' + str(path), '-alpha', 'off', str(path.with_suffix('.png'))],
                                   check=True)
                elif any(path.read_bytes()):
                    raise ValueError('unexpected framebuffer write without panel')

            qmp('qmp_capabilities')
            start = time.monotonic()
            boot = False
            setup = 'shell'
            while time.monotonic() - start < 90:
                if select.select([rx], [], [], .1)[0]:
                    data = os.read(rx, 4096)
                    if not data:
                        break
                    log += data
                if not boot and time.monotonic() - start > 3:
                    save('boot')
                    boot = True
                if not sent and b'Shell>' in log:
                    os.write(tx, b'ver\r')
                    sent = True
                if setup == 'shell' and log.count(b'Shell>') >= 2:
                    time.sleep(.3)
                    save('shell')
                    os.write(tx, b'exit\r')
                    setup = 'front'
                elif setup == 'front' and b'Boot the Default' in log and b'System Configuration' in log:
                    time.sleep(.3)
                    save('front')
                    os.write(tx, b'\x1b[B')
                    setup = 'selected'
                elif setup == 'selected' and b'Advanced' in log:
                    os.write(tx, b'\r')
                    setup = 'opening'
                elif setup == 'opening' and b'Driver Health Manager' in log and b'Press ESC to exit.' in log:
                    time.sleep(.3)
                    save('setup')
                    setup = 'done'
                    break
        finally:
            os.close(rx)
            os.close(tx)
            if proc.poll() is None:
                proc.stdin.write(b'{"execute":"quit"}\n')
            proc.wait(timeout=10)
            clean = re.sub(rb'\x1b\[[0-9;?=]*[a-zA-Z]', b'', log).decode(errors='replace')
            Path(f'{name}.log').write_text(clean)
        if clean.count('Shell>') < 2 or clean.count('UEFI Interactive Shell v2.2') < 2:
            raise ValueError(clean[-700:])
        for field in ('Lenovo Duet 5 Chromebook', 'Qualcomm Snapdragon 7c Gen 2', 'RAM: 2048 MB', 'FW: Homestar-Full-GOP'):
            if field not in clean:
                raise ValueError('missing board information: ' + field)
        if setup != 'done':
            raise ValueError(f'UEFI setup stopped at {setup}: {clean[-700:]}')
        print(name, 'serial Shell ver, exit, System Configuration OK', flush=True)


capture(True)
capture(False)
