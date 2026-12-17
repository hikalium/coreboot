#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Assemble a public template and a matching, digest-pinned installer."""
from hashlib import sha256
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo

here = Path(__file__).resolve().parent
root = here.parents[2]
out = root/'out'
dist = root/'dist'
tag = sys.argv[1]
if not re.fullmatch(r'homestar-[0-9a-f]{12}(-[0-9]+(-[0-9]+)?)?', tag):
    sys.exit('Invalid release tag')
dist.mkdir(exist_ok=True)
files = {}


def add(name, source):
    if source.is_symlink() or name in files:
        raise ValueError(name)
    files[name] = source.read_bytes()


def sums(data):
    return ''.join(f'{sha256(v).hexdigest()}  {k}\n' for k, v in sorted(data.items())).encode()


for item in ['ap.py', 'ap-host.sh', 'merge.py', 'merge_full.py', 'test_ap.py']:
    add('tools/'+item, here/'tools'/item)
add('tools/send.py', here/'usb/send.py')
add('README.md', here/'README.md')
add('homestar.config', here/'homestar.config')
for item in ['homestar-edk2-full-template.rom', 'HOMESTAR.fd', 'SHA256SUMS']:
    add('out/'+item, out/item)
for name, path in {
    'coreboot': 'coreboot/COPYING',
    'QTI': 'coreboot/3rdparty/qc_blobs/LICENSE',
    'TF-A': 'coreboot/3rdparty/arm-trusted-firmware/docs/license.rst',
    'vboot': 'coreboot/3rdparty/vboot/LICENSE',
    'EDK2': 'edk2/License.txt',
    'libfdt': 'edk2/MdePkg/Library/BaseFdtLib/libfdt/BSD-2-Clause',
    'brotli': 'edk2/MdeModulePkg/Library/BrotliCustomDecompressLib/brotli/LICENSE',
}.items():
    add('licenses/'+name+'.txt', root/path)
for component in ['aop', 'boot', 'qc_sec', 'qtiseclib', 'qup_fw']:
    source = root/'coreboot/3rdparty/qc_blobs/sc7180'/component
    add(f'licenses/{component}-LICENSE.txt', source/'LICENSE')
    for notice in ['NOTICE.txt', 'notice.txt']:
        if (source/notice).is_file():
            add(f'licenses/{component}-NOTICE.txt', source/notice)
revs = []
for repo in ['coreboot', 'edk2', 'coreboot/3rdparty/arm-trusted-firmware',
             'coreboot/3rdparty/vboot', 'coreboot/3rdparty/qc_blobs']:
    rev = subprocess.check_output(['git', '-C', root/repo, 'rev-parse', 'HEAD'], text=True).strip()
    revs.append(f'{repo} {rev}\n')
files['REVISIONS'] = ''.join(revs).encode()
files['KIT-SHA256SUMS'] = sums(files)
archive = dist/'homestar-full.zip'
with ZipFile(archive, 'w') as z:
    for name, data in sorted(files.items()):
        info = ZipInfo(name, (2026, 12, 17, 0, 0, 0))
        info.external_attr = 0o100644 << 16
        z.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=9)
digest = sha256(archive.read_bytes()).hexdigest()
installer = dist/'install-homestar.sh'
installer.write_text((here/'install.sh.in').read_text().replace('@TAG@', tag).replace('@SHA256@', digest))
installer.chmod(0o755)
(dist/'SHA256SUMS').write_bytes(sums({p.name: p.read_bytes() for p in [archive, installer]}))
print((dist/'SHA256SUMS').read_text())
