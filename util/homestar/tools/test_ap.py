"""Exercise the ap.py CLI with synthetic flash, without opening any USB devices."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import ap
from merge_full import END, regions

# Keep the actual WP handling, hashes, stdin/stdout transport and cleanup in the test.
FAKE = r'''
lsusb() { echo 'fake Cr50'; }
flashrom() {
    [[ $1 == -p && $2 == raiden_debug_spi:target=AP,serial=00000000-11111111 &&
       $3 == -c && $4 == 'GD25LQ64(B)' ]] || exit 81
    shift 4
    case "$1" in
        -r) cp "$SIM/flash" "$2" ;;
        --wp-status)
            echo 'Found GD25LQ64(B)'
            len=00000000
            if grep -qx hardware "$SIM/wp"; then len=00400000; fi
            echo "Protection range: start=0x00000000 length=0x$len"
            echo "Protection mode: $(cat "$SIM/wp")" ;;
        --wp-disable) [[ $2 == --wp-range=0,0 ]]; echo disabled >"$SIM/wp" ;;
        --wp-range=0,0x400000) [[ $2 == --wp-enable ]]; echo hardware >"$SIM/wp" ;;
        -l)
            [[ $3 == -i && $4 == homestar_code && $5 == -w ]]
            grep -qx '00000000:003dffff homestar_code' "$2"
            grep -qx disabled "$SIM/wp"
            if [[ -e $SIM/fail ]]; then return 42; fi
            dd if="$6" of="$SIM/flash" bs=4096 count=992 conv=notrunc status=none ;;
        *) exit 82 ;;
    esac
}
'''


def test(folder, template):
    os.environ['SIM'] = str(folder)
    host = ap.HOST.read_text().replace('set -- /dev/serial/by-id/usb-Google_Inc._Cr50_*-if00-port0',
                                       FAKE + '\nset -- /dev/null')
    if FAKE not in host:
        raise RuntimeError('mock unavailable')
    ap.HOST = folder/'mock.sh'
    ap.HOST.write_text(host.replace('serial=${1##*_Cr50_}', 'serial=00000000-11111111'))
    wp, flash = folder/'wp', folder/'flash'
    wp.write_text('hardware\n')
    rom = template.read_bytes()
    layout = regions(template)
    stock = bytearray(rom)
    stock[:END] = stock[:END].replace(b'Homestar-Full-GOP', b'Xomestar-Full-GOP').replace(
        'Homestar-Full-GOP'.encode('utf-16le'), 'Xomestar-Full-GOP'.encode('utf-16le'))
    gbb = folder/'gbb'
    subprocess.run(['futility', 'gbb', '-c', '0x100,0x1000,0,0x1000', gbb], check=True)
    subprocess.run(['futility', 'gbb', '-s', '--hwid=HOMESTAR TEST', gbb], check=True)
    offset = layout['GBB'].start
    stock[offset:offset+gbb.stat().st_size] = gbb.read_bytes()
    tag = b'Google_Homestar.test\0'
    offset = layout['RO_FRID'].start
    stock[offset:offset+len(tag)] = tag
    flash.write_bytes(stock)
    backup = folder/'private'

    def invoke(action, *opts):
        sys.argv = ['ap.py', action, str(backup), '--template', str(template), *opts]
        ap.main()

    def reject(reason, *args):
        try:
            invoke(*args)
        except ValueError as exc:
            if reason in str(exc):
                return
            raise
        raise AssertionError('accepted ' + reason)

    invoke('backup')
    invoke('prepare')
    reject('supply --confirm', 'install')
    install = ('install', '--confirm', 'INSTALL')
    restore = ('restore', '--confirm', 'RESTORE')
    (folder/'fail').touch()
    try:
        invoke(*install)
    except subprocess.CalledProcessError as exc:
        assert exc.returncode == 42
    else:
        raise AssertionError('failed write reported success')
    assert wp.read_text().strip() == 'hardware' and flash.read_bytes() == stock
    (folder/'fail').unlink()
    stock[layout['RW_VPD'].start] ^= 1
    flash.write_bytes(stock)
    invoke(*install)
    assert flash.read_bytes() == rom[:END] + stock[END:]
    assert wp.read_text().strip() == 'hardware'
    original = backup
    backup = folder/'imported'
    invoke('backup', '--from-backup', str(original))
    invoke('prepare')
    invoke(*restore)
    assert flash.read_bytes() == stock
    wp.write_text('disabled\n')
    partial = bytearray(stock)
    partial[0x18001] ^= 1
    flash.write_bytes(partial)
    reject('unexpected AP code', *restore)
    invoke(*restore, '--partial')
    assert flash.read_bytes() == stock and wp.read_text().strip() == 'disabled'
    print('PASS simulated backup, prepare, WP recovery, install, restore and partial recovery')


if __name__ == '__main__':
    if not __debug__:
        sys.exit('run without -O')
    with tempfile.TemporaryDirectory() as folder:
        test(Path(folder), Path(sys.argv[1]) if len(sys.argv) > 1 else ap.TEMPLATE)
