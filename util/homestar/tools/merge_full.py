#!/usr/bin/env python3
"""Prepare a per-device Homestar Full ROM offline. No device access."""
import hashlib
from pathlib import Path
import struct
import subprocess
import sys
import zlib

from merge import SIZE, check_dumps, read, regions

NAME = 'homestar-edk2-full-template.rom'
END = 0x3e0000


def check_gpt(data):
    header = bytearray(data[4096:4096 + 92])
    crc = struct.unpack_from('<I', header, 16)[0]
    header[16:20] = bytes(4)
    entry = data[8192:8192+128]
    start, end = struct.unpack_from('<QQ', entry, 32)
    if (data[510:512] != b'\x55\xaa' or header[:8] != b'EFI PART' or
            zlib.crc32(header) != crc or struct.unpack_from('<QIII', header, 72) !=
            (2, 1, 128, zlib.crc32(entry)) or start != 3 or not start <= end < 24 or
            data[0x3000:0x3006] != b'\x7fELF\x02\x01'):
        raise ValueError('invalid SC7180 bootblock GPT or ELF')


def merge_full(first, second, template, target):
    stock, layout = check_dumps(first, second)
    image = read(template, SIZE)
    if (layout != regions(template) or layout['BOOTBLOCK'] != slice(0, 0x18000) or
            layout['COREBOOT'] != slice(0x18000, END)):
        raise ValueError('stock FMAP does not match the Homestar template')
    digest = hashlib.sha256(image).hexdigest()
    if digest + '  ' + NAME not in template.with_name('SHA256SUMS').read_text().splitlines():
        raise ValueError('template SHA256 mismatch')
    check_gpt(image)
    check_gpt(stock)
    if 'Homestar-Full-GOP'.encode('utf-16le') not in image and b'Homestar-Full-GOP' not in image:
        raise ValueError('wrong firmware')
    result = image[:END] + stock[END:]
    if result == stock:
        raise ValueError('already installed')
    with target.open('xb') as f:
        f.write(result)
    print(hashlib.sha256(result).hexdigest(), target)


if __name__ == '__main__':
    if len(sys.argv) != 5:
        sys.exit('usage: merge_full.py ap1.rom ap2.rom ' + NAME + ' new.rom')
    try:
        merge_full(*map(Path, sys.argv[1:]))
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(f'stopped: {error}')
