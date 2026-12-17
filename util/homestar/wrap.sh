#!/bin/bash
set -eu
here=$(dirname "$(realpath "$0")")
opts=()
case "$1" in
    qemu)
        opts=(-DQEMU)
        sed -e 's/a88000/9000000/g;s/0x4000>/0x1000>/;s/qcom,geni-debug-uart/arm,pl011/' \
            -e 's/17a00000/8000000/g;s/17a60000/80a0000/;s/0x100000>/0xf60000>/' \
            -e 's/<1 1 8>, <1 2 8>, <1 3 8>, <1 0 8>/<1 13 8>, <1 14 8>, <1 11 8>, <1 10 8>/' \
            "$here/serial.dts" >low.dts ;;
    homestar)
        dtc -I dts -O dtb -o handoff.dtb "$here/handoff.dts"
        cp "$here/serial.dts" low.dts ;;
    *) exit 1 ;;
esac
sed 's/a4000000/ac000000/g' low.dts >high.dts
for bank in low high; do dtc -I dts -O dtb -o "$bank.dtb" "$bank.dts"; done
aarch64-linux-gnu-gcc "${opts[@]}" -c "$here/entry.S" -o "$1.o"
aarch64-linux-gnu-ld -Ttext=0xb4000000 -e _start -o "$1.elf" "$1.o"
aarch64-linux-gnu-objcopy -O binary "$1.elf" "$1.Image"
