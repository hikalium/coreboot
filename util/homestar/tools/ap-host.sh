#!/bin/bash
# Run via ap.py. All binary input/output uses stdin/stdout; diagnostics go to stderr.
set -euo pipefail
umask 077
export LC_ALL=C
action=$1
expected=${2:-}
codehash=${3:-}
hash=${4:-}
set -- /dev/serial/by-id/usb-Google_Inc._Cr50_*-if00-port0
[[ $# == 1 && -c $1 && $(lsusb -d 18d1:5014 | wc -l) == 1 ]] ||
    { echo "Expected one external Cr50 (18d1:5014) and UART if00" >&2; exit 1; }
serial=${1##*_Cr50_}
serial=${serial%-if00-port0}
[[ $serial =~ ^[[:xdigit:]]{8}-[[:xdigit:]]{8}$ ]] || exit 1
if [[ $action == identify ]]; then printf '%s\n' "$serial"; exit 0; fi
[[ $serial == "$expected" ]] || { echo "Cr50 serial changed" >&2; exit 1; }
flash() {
    flashrom -p "raiden_debug_spi:target=AP,serial=$serial" -c 'GD25LQ64(B)' "$@" >&2
}
work=$(mktemp -d)
cd "$work"
reprotect=0
finish() {
    rc=$?
    trap - EXIT
    if (( reprotect )); then
        echo "Restoring original SPI protection" >&2
        flash --wp-range=0,0x400000 --wp-enable || rc=1
        check_wp hardware || rc=1
    fi
    rm -f -- status.log live.rom target.rom layout readback.rom
    rmdir "$work"
    exit "$rc"
}
trap finish EXIT
trap 'exit 1' HUP INT TERM
check_wp() {
    flash --wp-status 2>status.log || { cat status.log >&2; return 1; }
    cat status.log >&2
    local len=00000000
    if [[ $1 == hardware ]]; then len=00400000; fi
    grep -Fq 'GD25LQ64(B)' status.log &&
    grep -Fq "Protection range: start=0x00000000 length=0x$len" status.log &&
    grep -Fxq "Protection mode: $1" status.log
}
if [[ $action == read ]]; then
    flash -r live.rom
    cat live.rom
    exit 0
fi
[[ $action == write && $hash =~ ^[a-f0-9]{64}$ && $codehash =~ ^[a-f0-9]{64}$ ]] || exit 1
cat >target.rom
[[ $(stat -c %s target.rom) == 8388608 ]]
printf '%s  target.rom\n' "$hash" | sha256sum -c - >&2
printf '00000000:003dffff homestar_code\n' >layout
flash -r live.rom
[[ $(stat -c %s live.rom) == 8388608 ]]
[[ $(head -c 4063232 live.rom | sha256sum | cut -d' ' -f1) == "$codehash" ]] ||
    { echo "AP code changed since preflight" >&2; exit 1; }
if check_wp hardware; then
    reprotect=1
    flash --wp-disable --wp-range=0,0
    check_wp disabled
else
    check_wp disabled || { echo "Unexpected WP mode/range, stopping" >&2; exit 1; }
fi
flash -l layout -i homestar_code -w target.rom
if (( reprotect )); then
    flash --wp-range=0,0x400000 --wp-enable
    check_wp hardware
    reprotect=0
else
    check_wp disabled
fi
flash -r readback.rom
cat readback.rom
