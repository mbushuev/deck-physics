"""Fetch and stage the checked ZLUDA Wine bridge for the full Batman patch."""

import json
import os
from pathlib import Path
import re
import shutil
import tarfile
from tempfile import NamedTemporaryFile, TemporaryDirectory
from urllib.parse import urlsplit
from urllib.request import urlopen

from NvidiaPackages import cache_directory, verified


RELEASES = 'https://github.com/mbushuev/zluda-wine/releases/download/'
ASSET = 'BatmanAsylumBridge.tar.gz'
HOSTS = {'github.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com'}
FILES = {
    'bridge/i386-windows/nvcuda.dll',
    'bridge/x86_64-unix/nvcuda.so',
    'bridge/x86_64-windows/nvcuda.dll',
    'native/deck-physics-rrb-cpu-mappings.so',
    'native/deck-physics-rrb-native.so',
}


def stage_archive(archive, target):
    with TemporaryDirectory(dir=target.parent) as work:
        stage = Path(work) / 'runtime'
        seen = set()
        total = 0
        with tarfile.open(archive, mode='r|gz') as package:
            for member in package:
                total += member.size
                if (member.name not in FILES or member.name in seen
                        or member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE)
                        or member.size <= 0 or total > 32 * 1024 * 1024):
                    raise ValueError('The Batman bridge archive contains unexpected files.')
                seen.add(member.name)
                output = stage / member.name
                output.parent.mkdir(parents=True, exist_ok=True)
                with package.extractfile(member) as source, output.open('xb') as dest:
                    shutil.copyfileobj(source, dest)
        if seen != FILES:
            raise ValueError('The Batman bridge archive is incomplete.')
        stage.rename(target)


def prepare_runtime(target, pin_path):
    pin = json.loads(pin_path.read_text(encoding='utf-8'))
    if not isinstance(pin, dict):
        raise ValueError('Invalid Batman bridge release pin. Download the patch again.')
    tag, size, digest = (pin.get(key) for key in ('tag', 'size', 'sha256'))
    if (not isinstance(tag, str) or not re.fullmatch(r'batman-asylum-v[1-9][0-9]*', tag)
            or type(size) is not int or not 0 < size <= 8 * 1024 * 1024
            or not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest)):
        raise ValueError('Invalid Batman bridge release pin. Download the patch again.')

    cache = cache_directory().parent / 'bridges'
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    package = cache / f'{digest}-{ASSET}'
    if not verified(package, size, digest):
        print('Downloading the Batman Arkham Asylum bridge from GitHub.', flush=True)
        with NamedTemporaryFile(dir=cache, delete=False) as download:
            temporary = Path(download.name)
            try:
                with urlopen(RELEASES + tag + '/' + ASSET, timeout=30) as source:
                    server = urlsplit(source.geturl())
                    if server.scheme != 'https' or server.netloc not in HOSTS:
                        raise ValueError('Unexpected Batman bridge download location.')
                    download.write(source.read(size + 1))
                download.close()
                if not verified(temporary, size, digest):
                    raise ValueError('The Batman bridge archive did not match its SHA-256.')
                os.replace(temporary, package)
            finally:
                temporary.unlink(missing_ok=True)
    try:
        stage_archive(package, target)
    except tarfile.TarError as error:
        raise ValueError('Could not read the verified Batman bridge archive.') from error
