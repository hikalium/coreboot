#!/usr/bin/env python3
"""Verify the Full ROM, extract BL33 and exercise the per-device merge."""
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

from merge_full import NAME, END, SIZE, check_gpt, regions

rom = Path('out') / NAME
here = Path(__file__).resolve().parent


def run(*cmd):
    return subprocess.check_output(cmd, stderr=subprocess.STDOUT)


def check(ok, what):
    if not ok:
        raise ValueError(what)


def check_image(tmp):
    data = rom.read_bytes()
    check(len(data) == SIZE, 'ROM size')
    check_gpt(data)
    check(data.startswith(Path('coreboot/build/cbfs/fallback/bootblock.bin').read_bytes()), 'bootblock')
    check(b'libqtisec.a(' in Path('coreboot/build/3rdparty/arm-trusted-firmware/bl31/bl31.map').read_bytes(), 'TF-A library')
    print('8 MiB Homestar ROM: 4 KiB-sector GPT header and entry CRC, bootblock, ELF, TF-A link OK')
    cb = 'coreboot/build/cbfstool'
    listing = run(cb, rom, 'print').decode()
    for name in ('romstage', 'ramstage', 'qclib', 'aop', 'pmiccfg', 'dcb', 'dcb_longsys1p8',
                 'spi_fw', 'uart_fw', 'i2c_fw', 'bl31', 'payload'):
        check('fallback/' + name + ' ' in listing, name)
    run(cb, rom, 'extract', '-n', 'fallback/payload', '-m', 'arm64', '-f', tmp / 'bl33')
    elf = (tmp / 'bl33').read_bytes()
    entry, phoff = struct.unpack_from('<QQ', elf, 24)
    offset, base = struct.unpack_from('<QQ', elf, phoff + 8)
    pos = offset + entry - base
    img = Path('homestar.Image').read_bytes()
    fd = Path('out/HOMESTAR.fd').read_bytes()
    check(entry == 0xb4000000 and elf[pos:pos+len(img)] == img and img[4096:] == fd, 'BL33 / FD')
    ram = Path('coreboot/build/cbfs/fallback/ramstage.map').read_text()
    for sym in ('b8000000 A _framebuffer', 'b8800000 A _eframebuffer', 'ps8640_get_edid',
                'sn65dsi86_bridge_read_edid', 'mdp_dsi_video_on'):
        check(sym in ram, sym)
    build = Path('edk2/Build/Homestar-AARCH64')
    matches = [p for p in build.glob('*_GCC/FV/HOMESTAR.fd') if p.read_bytes() == fd]
    check(len(matches) == 1, 'matching EDK II output directory')
    fv = matches[0].with_name('FVMAIN.Fv.txt').read_text().upper()
    for guid in ('DDD9E83C-DAC2-46D6-8F07-26D8D5D0B340', 'CCCB0C28-4B24-11D5-9A5A-0090273FC14D',
                 '7C04A583-9E3E-4F1C-AD65-E05268D0B4D1'):
        check(guid in fv, guid)
    modules = {parts[1]: parts[0].upper() for line in matches[0].with_name('Guid.xref').read_text().splitlines()
               if len(parts := line.split()) == 2}
    for name in ('HomestarPlatform', 'SmbiosDxe', 'NonDiscoverablePciDeviceDxe', 'XhciDxe',
                 'UsbBusDxe', 'UsbMassStorageDxe', 'PartitionDxe', 'Fat', 'BootManagerPolicyDxe'):
        check(name in modules and modules[name] in fv, name)
    print('CBFS stages and SC7180 components OK. Extracted BL33 @ 0xb4000000 matches Image and FD')
    print('Both EDID paths, framebuffer 0xb8000000..0xb87fffff, GOP, GraphicsConsole and Shell present')
    print('Platform, SMBIOS, xHCI, USB mass storage, partition, FAT and boot policy drivers present')


def check_merge(tmp):
    layout = regions(rom)
    blob = bytearray(rom.read_bytes())
    blob[0x18040] ^= 1
    blob[layout['RO_VPD'].start] = 0x55
    blob[layout['RW_VPD'].start] = 0x66
    blob[layout['RW_SECTION_A'].start] = 0x77
    blob[layout['RW_LEGACY'].start] = 0x88
    gbb = tmp / 'gbb'
    run('futility', 'gbb', '-c', '0x100,0x1000,0,0x1000', gbb)
    first, second, target = tmp / 'a', tmp / 'b', tmp / 'new'
    cmd = [sys.executable, here / 'merge_full.py', first, second, rom, target]

    def reject(expected):
        r = subprocess.run(cmd, capture_output=True)
        check(r.returncode and expected in r.stderr and not target.exists(), expected)

    for board in ('COACHZ', 'HOMESTAR'):
        run('futility', 'gbb', '-s', '--hwid=' + board + ' TEST', gbb)
        start = layout['GBB'].start
        blob[start:start+gbb.stat().st_size] = gbb.read_bytes()
        start = layout['RO_FRID'].start
        tag = b'Google_Homestar.test\0'
        blob[start:start+len(tag)] = tag
        first.write_bytes(blob)
        second.write_bytes(blob)
        if board != 'HOMESTAR':
            reject(b'HWID')
    blob[4096+16] ^= 1
    first.write_bytes(blob)
    reject(b'identical dumps')
    second.write_bytes(blob)
    reject(b'GPT')
    blob[4096+16] ^= 1
    first.write_bytes(blob)
    second.write_bytes(blob)
    run(*cmd)
    check(target.read_bytes() == rom.read_bytes()[:END] + blob[END:], 'preserve factory areas')
    check(subprocess.run(cmd, capture_output=True).returncode != 0, 'overwrite protection')
    print('Synthetic merge preserves every byte from 0x3e0000. Wrong HWID, mismatched reads, bad GPT and overwrite rejected')


with TemporaryDirectory() as td:
    check_image(Path(td))
    check_merge(Path(td))
