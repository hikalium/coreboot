#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Use a clean coreboot checkout named "coreboot" in a dedicated directory.
set -euo pipefail
here=$(dirname "$(realpath "$0")")
cd "$here/../../.."
test "$here" = "$PWD/coreboot/util/homestar"
export LC_ALL=C TZ=UTC SOURCE_DATE_EPOCH=1794787200 JOBS=${JOBS:-4}
export GIT_TERMINAL_PROMPT=0 UPDATED_SUBMODULES=1 PYTHONDONTWRITEBYTECODE=1
edk=0ece89ffa2f632f50211beecd876e1ab4e3df415
case "${1:-all}" in
    fetch|all)
        # This target uses the QTI binary license described in README.md.
        git -C coreboot submodule update --init --checkout --depth 1 \
            3rdparty/{arm-trusted-firmware,vboot,qc_blobs}
        if ! test -d edk2/.git; then
            git init -q edk2
            git -C edk2 remote add origin https://github.com/hikalium/edk2.git
        fi
        git -C edk2 fetch --no-tags --depth=1 origin "$edk"
        git -C edk2 checkout -q --detach "$edk"
        git -C edk2 submodule update --init --checkout --depth 1 --jobs 4
        bash "$here/toolchain.sh"
        if [[ ${1:-all} == fetch ]]; then exit 0; fi ;;
    build|test) ;;
    *) echo "Usage: bash build.sh {all|fetch|build|test}" >&2; exit 2 ;;
esac
test "$(git -C edk2 rev-parse HEAD)" = "$edk"
for sub in 3rdparty/{arm-trusted-firmware,vboot,qc_blobs}; do
    test "$(git -C coreboot rev-parse "HEAD:$sub")" = "$(git -C "coreboot/$sub" rev-parse HEAD)"
done
if [[ ${1:-all} != test ]]; then
    mkdir -p out
    (
        cd edk2
        export GCC_AARCH64_PREFIX=aarch64-linux-gnu- PYTHONHASHSEED=0
        set +u
        set --
        source edksetup.sh
        make -C BaseTools -j"$JOBS"
        build -a AARCH64 -t GCC -b DEBUG -p ArmVirtPkg/Homestar.dsc -n "$JOBS" \
            -D FIRMWARE_VER=Homestar-Full-GOP-debug -D SOURCE_DATE_EPOCH="$SOURCE_DATE_EPOCH"
        cp Build/Homestar-AARCH64/DEBUG_GCC/FV/HOMESTAR.fd ../out/
    )
    bash "$here/wrap.sh" homestar
    cp "$here/homestar.config" coreboot/.config
    make -C coreboot olddefconfig
    for flag in BOARD_GOOGLE_HOMESTAR USE_QC_BLOBS ARM64_USE_ARM_TRUSTED_FIRMWARE \
                MAINBOARD_DO_NATIVE_VGA_INIT LINEAR_FRAMEBUFFER PAYLOAD_ELF; do
        grep -qx "CONFIG_$flag=y" coreboot/.config
    done
    grep -qx '# CONFIG_VBOOT is not set' coreboot/.config
    make -C coreboot -j"$JOBS"
    cp coreboot/build/coreboot.rom out/homestar-edk2-full-template.rom
    (cd out && sha256sum HOMESTAR.fd homestar-edk2-full-template.rom >SHA256SUMS)
fi
(cd out && sha256sum -c SHA256SUMS)
bash "$here/wrap.sh" qemu
bash "$here/wrap.sh" homestar
python3 "$here/tools/verify.py"
python3 "$here/tools/qemu.py"
python3 "$here/tools/pixels.py"
export RUSTUP_TOOLCHAIN=1.91.1
bash "$here/usb/build.sh" usb-v1
SERIAL_UPDATE=1 bash "$here/usb/build.sh" usb-v2
python3 "$here/usb/boot.py" usb-v1/EFI/BOOT/BOOTAA64.EFI qemu.Image
python3 "$here/usb/update_test.py" usb-v1/EFI/BOOT/BOOTAA64.EFI usb-v2/EFI/BOOT/BOOTAA64.EFI qemu.Image
