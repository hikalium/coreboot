#!/usr/bin/env python3
"""Validate the FMAP, GBB and board identity of two Homestar AP reads."""
import re
import subprocess
from pathlib import Path

SIZE = 0x800000
LEGACY = slice(0x692000, SIZE)

def regions(path):
    rows = subprocess.check_output(['futility', 'dump_fmap', '-p', path], text=True)
    areas = {}
    for row in rows.splitlines():
        name, offset, length = row.split()
        start, size = int(offset), int(length)
        if name in areas or start < 0 or size <= 0 or start + size > SIZE:
            raise ValueError('invalid FMAP')
        if name != 'RW_LEGACY' and start + size > LEGACY.start:
            raise ValueError('unexpected overlap with RW_LEGACY')
        areas[name] = slice(start, start + size)
    if (areas['FMAP'], areas['GBB'], areas['RO_FRID'], areas['RW_LEGACY']) != (
            slice(0x3e0000, 0x3e1000), slice(0x3e1000, 0x3e3f00),
            slice(0x3e3f00, 0x3e4000), LEGACY):
        raise ValueError('unexpected Trogdor layout')
    return areas

def read(path, size):
    if not path.is_file() or path.stat().st_size != size:
        raise ValueError(f'{path}: expected a regular file of {size} bytes')
    return path.read_bytes()

def check_dumps(first, second):
    stock = read(first, SIZE)
    if first.samefile(second) or stock != read(second, SIZE):
        raise ValueError('need two separate identical dumps')
    layout = regions(first)
    hwid = subprocess.check_output(['futility', 'gbb', '-g', '--hwid', first], text=True)
    if not re.search(r'^hardware_id:\s*HOMESTAR(?:[ -]|$)', hwid, re.I | re.M):
        raise ValueError('expected HOMESTAR GBB HWID')
    if not stock[layout['RO_FRID']].lower().startswith(b'google_homestar.'):
        raise ValueError('expected Google_Homestar RO_FRID')
    return stock, layout
