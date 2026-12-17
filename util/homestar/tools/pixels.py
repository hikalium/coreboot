#!/usr/bin/env python3
"""Find the actual 16x38 scaled GraphicsConsole glyphs in the captured BGRX scanout."""
from pathlib import Path
import re


def font():
    src = Path('edk2/MdeModulePkg/Universal/Console/GraphicsConsoleDxe/LaffStd.c')
    glyphs = {}
    for line in src.read_text().splitlines():
        values = [int(x, 16) for x in re.findall('0x[0-9a-fA-F]+', line)]
        if len(values) == 21 and 32 <= values[0] < 127:
            glyphs[chr(values[0])] = values[2:]
    if len(glyphs) != 95:
        raise ValueError('unexpected EDK II font')
    return glyphs


def positions(mask, label):
    rows = [b''.join(bytes(int(b) for b in f'{glyphs[c][i]:08b}') for c in label)
            for i in range(19)]
    rows = [bytes(b for pixel in row for b in (pixel, pixel)) for row in rows for _ in range(2)]
    n = max(range(38), key=lambda i: sum(rows[i]))
    start = 0
    while (pos := mask.find(rows[n], start)) >= 0:
        start = pos + 1
        base = pos - 1920 * n
        if base < 0 or pos % 1920 + len(rows[n]) > 1920:
            continue
        if all(mask.startswith(line, base + 1920 * i) for i, line in enumerate(rows)):
            yield base % 1920, base // 1920


glyphs = font()
for stage, labels in (
    ('boot', [('Homestar-Full-GOP', 1)]),
    ('shell', [('Shell>', 2), ('UEFI Interactive Shell v2.2', 2), ('ver', 1)]),
    ('front', [('Lenovo Duet 5 Chromebook', 1), ('Qualcomm Snapdragon 7c', 1), ('RAM: 2048 MB', 1), ('USB File Update (SuzyQ)', 1)]),
    ('setup', [('System Configuration', 1), ('Driver Health Manager', 1), ('Press ESC to exit.', 1)]),
):
    raw = Path(f'panel-{stage}.raw').read_bytes()
    if len(raw) != 1920 * 1080 * 4:
        raise ValueError('bad framebuffer size')
    # Both yellow prompts and grey console text use a non-zero green channel.
    mask = raw[1::4].translate(bytes([0] + [1] * 255))
    for label, count in labels:
        # The front page banner and exit hint use dark glyphs on a light background.
        pixels = mask.translate(bytes.maketrans(b'\x00\x01', b'\x01\x00')) if stage == 'front' or label == 'Press ESC to exit.' else mask
        hits = list(positions(pixels, label))
        print(f'{stage}: {label!r} pixels at {hits}')
        if label == 'Shell>' and hits and hits[0][0] != 0:
            raise ValueError('console does not span the panel width')
        if len(hits) < count:
            raise ValueError(f'no visible {label!r}')
