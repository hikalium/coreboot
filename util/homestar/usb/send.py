#!/usr/bin/env python3
"""Send a file only after selecting USB File Update on a Homestar AP console."""
import argparse
import contextlib
import os
from pathlib import Path
import re
import select
import shlex
import struct
import subprocess
import sys
import termios
import time
import tty
import zlib

LIMIT = 8 * 1024 * 1024
CHUNK = 256


def make_packet(name, data, old):
    if not re.fullmatch(r'[A-Z0-9_-]{1,8}\.[A-Z0-9_-]{1,3}', name) or name.endswith('.BAK') or name == 'HSFILE.TMP':
        raise ValueError('use an uppercase 8.3 file name, excluding *.BAK and HSFILE.TMP')
    if not 1 <= len(data) <= LIMIT or (old is not None and len(old) > LIMIT):
        raise ValueError('invalid length (1 byte to 8 MiB)')
    prev = (0xffffffff, 0) if old is None else (len(old), zlib.crc32(old))
    buf = struct.pack('<12sIII', name.encode(), len(data), *prev) + data
    return buf + struct.pack('<I', zlib.crc32(buf))


class Link:
    def __init__(self, rx, tx, log=None):
        self.rx, self.tx, self.log = rx, tx, log
        self.buf = b''

    def write(self, data):
        while data:
            n = os.write(self.tx, data)
            if n == 0:
                raise EOFError('serial write')
            data = data[n:]

    def wait(self, token, timeout=8):
        end = time.monotonic() + timeout
        while True:
            idx = self.buf.find(token)
            if idx >= 0:
                msg, self.buf = self.buf[:idx+len(token)], self.buf[idx+len(token):]
                return msg
            if (b'HS1 ERROR ' in self.buf and b'\n' in self.buf.split(b'HS1 ERROR ')[1]) or b'ASSERT [' in self.buf:
                raise RuntimeError(self.buf[-600:])
            left = end - time.monotonic()
            if left <= 0 or not select.select([self.rx], [], [], left)[0]:
                raise TimeoutError((token, self.buf[-500:]))
            data = os.read(self.rx, 16384)
            if not data:
                raise EOFError(self.buf[-500:])
            if self.log:
                self.log.write(data)
                self.log.flush()
            self.buf = (self.buf + data)[-131072:]

    def menu(self, start):
        if start == 'ready':
            return
        if start == 'app':
            self.write(b'\r')
            self.wait(b'Boot the Default', 20)
        # Start on Default Boot. Never press Enter unless the update help is visible.
        for _ in range(4):
            time.sleep(.4)
            self.write(b'\x1b[B')
        self.wait(b'Receive a file')
        time.sleep(.4)
        self.write(b'\r')
        self.wait(b'HS1 READY', 15)

    def transfer(self, packet):
        self.write(b'U')
        for pos in [0, *range(24, len(packet), CHUNK)]:
            self.wait(b'HS1 NEXT %08X' % pos)
            size = 24 if pos == 0 else CHUNK
            self.write(packet[pos:pos+size].hex().encode())
        return self.wait(b'HS1 DONE', 90)


@contextlib.contextmanager
def connect(port, ssh):
    if ssh:
        # Raw bidirectional pipe. Only the serial host needs Bash and coreutils.
        cmd = ('export PATH=/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin; set -eu; exec 4<>' + shlex.quote(port) +
               '; stty raw -echo -ixon -ixoff -crtscts clocal min 1 time 0 <&4; '
               'cat <&4 & reader=$!; trap "kill $reader 2>/dev/null || :" EXIT; cat >&4')
        with subprocess.Popen(shlex.split(ssh) + ['/bin/bash -c ' + shlex.quote(cmd)],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0) as p:
            try:
                yield p.stdout.fileno(), p.stdin.fileno()
            finally:
                p.stdin.close()
                try:
                    p.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    p.terminate()
    else:
        fd = os.open(port, os.O_RDWR | os.O_NOCTTY)
        saved = termios.tcgetattr(fd)
        try:
            tty.setraw(fd)
            attr = termios.tcgetattr(fd)
            attr[2] &= ~termios.CRTSCTS
            attr[4] = attr[5] = termios.B115200
            termios.tcsetattr(fd, termios.TCSANOW, attr)
            yield fd, fd
        finally:
            termios.tcsetattr(fd, termios.TCSANOW, saved)
            os.close(fd)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--port', required=True, help='Cr50 AP UART, if01')
    p.add_argument('--ssh', help='optional ssh -T user@serial-host')
    p.add_argument('--start', choices=['ready', 'menu', 'app'], default='ready')
    p.add_argument('--name', default='BOOTAA64.EFI')
    p.add_argument('--log', type=Path)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--original', type=Path, help='local copy of current USB file')
    mode.add_argument('--create', action='store_true', help='require that the file is absent')
    p.add_argument('file', type=Path)
    a = p.parse_args()
    if 'Cr50_' in a.port and not a.port.endswith('-if01-port0'):
        p.error('only the AP console (if01) can receive the update')
    data = a.file.read_bytes()
    packet = make_packet(a.name, data, a.original.read_bytes() if a.original else None)
    with contextlib.ExitStack() as ctx:
        log = ctx.enter_context(a.log.open('xb')) if a.log else None
        rx, tx = ctx.enter_context(connect(a.port, a.ssh))
        link = Link(rx, tx, log)
        link.menu(a.start)
        result = link.transfer(packet)
        print(re.sub(rb'\x1b\[[0-9;?]*[a-zA-Z]', b'', result).decode(errors='replace').strip()[-400:])
        print(f'{a.name}: {len(data)} bytes CRC32 {zlib.crc32(data):08X}')


if __name__ == '__main__':
    main()
