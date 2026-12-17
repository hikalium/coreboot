#!/bin/bash
set -euo pipefail
here=$(dirname "$(realpath "$0")")
out=${1:?provide a build output directory}
mkdir -p "$out/EFI/BOOT"
flags=()
if [[ ${SERIAL_UPDATE:-0} == 1 ]]; then flags+=(--cfg serial_update); fi
rustc "${flags[@]}" --edition=2021 --target aarch64-unknown-uefi -C opt-level=s -C panic=abort \
    -C link-arg=/timestamp:0 -C link-arg=/debug:none -C strip=symbols \
    "$here/main.rs" -o "$out/EFI/BOOT/BOOTAA64.EFI"
cd "$out"
file EFI/BOOT/BOOTAA64.EFI
sha256sum EFI/BOOT/BOOTAA64.EFI >SHA256SUMS
export TZ=UTC
touch -d "@${SOURCE_DATE_EPOCH:-1794787200}" EFI/BOOT/BOOTAA64.EFI
zip -q -X - EFI/BOOT/BOOTAA64.EFI >homestar-usb-test.zip
