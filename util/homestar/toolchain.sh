#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
set -euo pipefail
here=$(dirname "$(realpath "$0")")
cd "$here/../../.."
rev=cc0afe460271dbd03f1071f28813d68a2960a96a
dest="$PWD/coreboot/util/crossgcc/xgcc"
if [[ ! -x $dest/bin/aarch64-elf-gcc ]]; then
    git -C coreboot fetch --no-tags --depth=1 https://github.com/MrChromebox/coreboot.git "$rev"
    mkdir -p tc/util/crossgcc/tarballs
    git -C coreboot archive "$rev" util/crossgcc | tar -xC tc
    while read -r sha file; do
        if ! test -s "$file"; then
            name=${file##*/}
            curl -fLSs --retry 3 "https://www.coreboot.org/releases/crossgcc-sources/$name" -o "$file" || {
                url=$(cd tc/util/crossgcc && ./buildgcc -u | tr -s '[:space:]' '\n' | grep -F "/$name" | sort -u)
                curl -fLSs --retry 3 "$url" -o "$file"
            }
        fi
    done <"$here/toolchain.sha256"
    sha256sum -c "$here/toolchain.sha256"
    make -C tc/util/crossgcc build-aarch64 CPUS="${JOBS:-4}" BUILD_LANGUAGES=c \
        DEST="$dest" BUILDGCC_OPTIONS=--nocolor
fi
test "$("$dest/bin/aarch64-elf-gcc" -dumpfullversion)" = 14.2.0
