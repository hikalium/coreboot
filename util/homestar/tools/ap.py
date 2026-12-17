#!/usr/bin/env python3
"""Homestar AP only. Backups stay on the client. No hardware access in prepare."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile

from merge_full import END, NAME, SIZE, check_dumps, merge_full

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE.parent / 'out' / NAME
HOST = HERE / 'ap-host.sh'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def save(path, data):
    with path.open('xb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def run(ssh, *args, data=b''):
    # Same helper locally and on a Bash-only serial host. No ROM on the command line.
    command = ['bash', '-c', HOST.read_text(), 'homestar-ap', *args]
    if ssh:
        command = shlex.split(ssh) + [
            'export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin; '
            + ' '.join(map(shlex.quote, command))]
    return subprocess.run(command, input=data, stdout=subprocess.PIPE, check=True).stdout


def identify(ssh):
    serial = run(ssh, 'identify').decode('ascii').strip()
    require(re.fullmatch('[0-9a-fA-F]{8}-[0-9a-fA-F]{8}', serial), 'unexpected Cr50 ID')
    return serial


def read(ssh, serial):
    data = run(ssh, 'read', serial)
    require(len(data) == SIZE, 'expected exactly 8 MiB from flashrom')
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['backup', 'prepare', 'install', 'restore'])
    parser.add_argument('directory', type=Path, help='private directory, new for backup')
    parser.add_argument('--from-backup', type=Path,
                        help='backup only: import a previous stock dump pair, checking live AP identity')
    parser.add_argument('--ssh', help='e.g. "ssh -T root@duffy" (remote Bash and flashrom)')
    parser.add_argument('--template', type=Path, default=TEMPLATE)
    parser.add_argument('--confirm', choices=['INSTALL', 'RESTORE'])
    parser.add_argument('--partial', action='store_true', help='restore after a failed write')
    args = parser.parse_args()
    os.umask(0o077)
    path = args.directory
    a, b = path/'ap1.rom', path/'ap2.rom'
    original = path/'stock.sha256'
    identity = path/'cr50.id'
    target = path/'homestar-full.rom'
    if args.action == 'backup':
        serial = identify(args.ssh)
        path.mkdir(mode=0o700)
        if args.from_backup:
            old = args.from_backup
            stock, layout = check_dumps(old/'ap1.rom', old/'ap2.rom')
            hashes = (old/'stock.sha256').read_text().splitlines()
            for f in (a, b):
                require(f'{digest(stock)}  {f.name}' in hashes, 'old backup checksum mismatch')
            live = read(args.ssh, serial)
            for name in ('FMAP', 'GBB', 'RO_FRID', 'RO_VPD'):
                require(live[layout[name]] == stock[layout[name]], name + ' differs from old backup')
            for f in (a, b):
                save(f, (old/f.name).read_bytes())
            require(check_dumps(a, b)[0] == stock, 'old backup changed during import')
        else:
            for f in (a, b):
                save(f, read(args.ssh, serial))
            stock, _ = check_dumps(a, b)
        require(b'Homestar-Full-GOP' not in stock[:END] and
                'Homestar-Full-GOP'.encode('utf-16le') not in stock[:END],
                'Full ROM already installed, use your original stock backup')
        save(identity, (serial+'\n').encode())
        save(original, ''.join(f'{digest(stock)}  {f.name}\n' for f in (a, b)).encode())
        print('Two identical HOMESTAR AP backups:', digest(stock))
        return
    require(not args.from_backup, '--from-backup is for backup only')
    stock, layout = check_dumps(a, b)
    hashes = ''.join(f'{digest(stock)}  {f.name}\n' for f in (a, b))
    require(original.read_text() == hashes, 'stock backup checksum mismatch')
    if args.action == 'prepare':
        merge_full(a, b, args.template, target)
        return
    require(args.confirm == args.action.upper(), 'supply --confirm ' + args.action.upper())
    require(not args.partial or args.action == 'restore', '--partial is for restore only')
    serial = identify(args.ssh)
    require(identity.read_text().strip() == serial, 'backup belongs to another Cr50')
    with tempfile.TemporaryDirectory(dir=path) as tmp:
        expected = Path(tmp)/'merged.rom'
        merge_full(a, b, args.template, expected)
        merged = expected.read_bytes()
        require(target.read_bytes() == merged, 'prepared ROM differs from verified merge')
        live = read(args.ssh, serial)
        # GBB contains the device HWID. RO_VPD also binds this to the original unit.
        for region in ('FMAP', 'GBB', 'RO_FRID', 'RO_VPD'):
            r = layout[region]
            require(live[r] == stock[r], region + ' differs from backup')
        before, after = (stock, merged) if args.action == 'install' else (merged, stock)
        if live[:END] == after[:END]:
            print('Requested code already present. No write.')
            return
        require(args.partial or live[:END] == before[:END],
                'unexpected AP code, refusing to write')
        # Keep current mutable data, even though flashrom also limits the range.
        data = after[:END] + live[END:]
        log = Path(tempfile.mkdtemp(prefix=args.action+'-', dir=path))
        save(log/'preflight.rom', live)
        print('Private snapshot:', log/'preflight.rom', flush=True)
        result = run(args.ssh, 'write', serial, digest(live[:END]), digest(data), data=data)
        save(log/'readback.rom', result)
        require(len(result) == SIZE and result[:END] == after[:END],
                'readback failed, keep power and SuzyQ connected')
        for region in ('FMAP', 'GBB', 'RO_FRID', 'RO_VPD'):
            r = layout[region]
            require(result[r] == stock[r], 'readback mismatch in ' + region)
        print('Verified AP 0x000000-0x3dffff. Readback:', log/'readback.rom')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        sys.exit(f'STOP: {error}')
