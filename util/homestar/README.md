# Homestar Full ROM

Experimental coreboot + EDK II for **Lenovo IdeaPad Duet 5 Chromebook 13Q7C6, HOMESTAR, SC7180, 8 MiB GD25LQ64(B)**.
This build replaces the factory AP boot path. Normal ChromeOS boot and recovery will be unavailable.
It provides a 1920×1080 OLED console, AArch64 UEFI Shell, USB boot and a SuzyQ file update menu.
A release passes image checks and QEMU tests. Each new release still needs physical validation.

## Install from Linux

1. Verify `crossystem hwid` and `crossystem fwid` on the stock device. Back up your data.
   Start with the original AP firmware. Do not use this procedure as an in-place upgrade.
2. Read the [QTI firmware terms](https://github.com/coreboot/qc_blobs/blob/6379308814bd00a8b6e36a4715bdb86ba019a3a7/LICENSE) before downloading or using the bundle. The archive includes license and notice files.
3. On the host install Bash, Python 3, curl, coreutils and futility with gbb and dump_fmap.
   The SuzyQ host also needs lsusb, grep, /dev/serial/by-id, USB permissions and a flashrom build
   with raiden_debug_spi, AP serial selection, layout and WP support. The original setup used flashrom 1.6.0-devel.
   Ubuntu package names include `vboot-kernel-utils`, `usbutils`, and `flashrom`. Check your build with `flashrom -L`.
4. Connect stable USB PD power to C1 **first**. Keep the battery charged. Connect exactly one SuzyQ on C0.
   Require CCD Open, FlashAP permission and hardware WP disabled. Stop if USB disconnects or the host reports overcurrent.
   An EC input-current override can be lost on reconnect. Do not unplug either cable during flash or verification.
5. Save and inspect the [release installer](https://github.com/hikalium/coreboot/releases/latest/download/install-homestar.sh).
   Run it from a terminal with USB access. No EDK II compiler or checkout is required.

```bash
curl -fL --proto '=https' --proto-redir '=https' -o install-homestar.sh \
  https://github.com/hikalium/coreboot/releases/latest/download/install-homestar.sh
bash install-homestar.sh
```

The script downloads the exact matching ZIP and checks its embedded SHA-256 before extraction.
You can also put both release files in the same directory for offline use. Only use a trusted copy of the script.
For a remote SuzyQ host use `bash install-homestar.sh --ssh 'ssh -T root@your-host'`.
The SSH connection must already work. The backup stays on the client.

- `bash install-homestar.sh --self-test` runs a file-backed mock flash test without opening any device.
- `bash install-homestar.sh --prepare-only` reads twice and prepares a per-device image without writing.
- In the normal interactive flow type `HOMESTAR` to accept the terms and confirm the setup.
  Check the two reads and save the **entire** printed backup directory to another private drive before typing `INSTALL`.
  A mismatched ID, layout, checksum, chip or unexpected protection range stops installation.
- Only offsets 0 through 0x3dffff are written. GBB, VPD and the RW sections are preserved.
  The script checks flashrom verification, restores the original SPI protection and reads back the result.
  **Never write the release template or FD directly.** The EC is not flashed.
- After success, power cycle. With no bootable USB attached, expect the UEFI Shell. The AP UART is Cr50 if01, 115200 8N1.
  Run `ver`, then `exit` for setup. A FAT32 stick boots `EFI/BOOT/BOOTAA64.EFI` automatically.
  Before removing C1 power, disconnect SuzyQ to avoid unwanted charging from the host.

## Restore the factory AP code

Use the script **saved in the backup** with the same device. It uses the matching archive offline.

```bash
backup="$HOME/homestar-REPLACE-WITH-YOUR-BACKUP"
bash "$backup/recovery/install-homestar.sh" --restore "$backup"
```

Add the same `--ssh` option if needed. Confirm with `RESTORE`. This restores the AP code, retaining current mutable data.
If flashing was interrupted, keep power and SuzyQ connected. Check the WP state and the private preflight snapshot first.
Only for confirmed partial writes, unpack the saved recovery ZIP to a private directory and run
`python3 -B tools/ap.py restore "$backup" --partial --confirm RESTORE` there. The identity checks remain mandatory.
No restore procedure can guarantee recovery after power loss.

## Rebuild

Use a dedicated empty directory on Ubuntu 24.04 and a checkout named `coreboot`. See
[the workflow](https://github.com/hikalium/coreboot/blob/hikalium/main/.github/workflows/homestar.yml)
for packages and Rust setup. Use the release tag for an exact source revision. The EDK II commit is pinned in build.sh.
Running the build retrieves the licensed firmware described above. It never accesses an AP.

```bash
git clone --depth 1 --branch hikalium/main https://github.com/hikalium/coreboot.git coreboot
bash coreboot/util/homestar/build.sh all
python3 coreboot/util/homestar/package.py "homestar-$(git -C coreboot rev-parse --short=12 HEAD)"
bash dist/install-homestar.sh --self-test
```

The workflow builds the AArch64 cross compiler from pinned sources, builds DEBUG EDK II, links BL31 and wraps BL33.
Tests inspect GPT, CBFS, the embedded FD, panel pixels, serial setup, USB boot and file replacement with rollback checks.
GitHub Releases receive only the installer, the ZIP and SHA256SUMS. See REVISIONS inside the ZIP for source IDs.
Stack cookies, paths and source revisions can affect the resulting bytes.
