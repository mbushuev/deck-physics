"""Cache and resume verified NVIDIA downloads for all game profiles."""

from contextlib import contextmanager
import fcntl
from hashlib import file_digest
from http.client import HTTPException
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import NamedTemporaryFile
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


NVIDIA_HOST = 'us.download.nvidia.com'
BLOCK = 256 * 1024
ATTEMPTS = 3
TEMPORARY_HTTP_ERRORS = {408, 425, 429, 500, 502, 503, 504}
CONTENT_RANGE = re.compile(r'bytes (\d+)-(\d+)/(\d+)')


class DownloadInterrupted(Exception):
    pass


def cache_directory():
    root = Path(os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache')
    return root / 'deck-physics/nvidia'


@contextmanager
def progress_dialog(title):
    command = ['zenity', '--progress', f'--title={title}', '--text=Connecting to NVIDIA…',
               '--percentage=0', '--width=440', '--auto-close', '--no-cancel']
    with subprocess.Popen(command, stdin=subprocess.PIPE, bufsize=0) as dialog:
        def update(percent, message):
            try:
                dialog.stdin.write(f'#{message}\n{percent}\n'.encode())
            except BrokenPipeError:
                pass

        try:
            yield update
        except BaseException:
            if dialog.poll() is None:
                dialog.terminate()
            raise


def verified(path, size, expected):
    try:
        with path.open('rb') as source:
            return (os.fstat(source.fileno()).st_size == size
                    and file_digest(source, 'sha256').hexdigest() == expected)
    except (FileNotFoundError, IsADirectoryError):
        return False


def import_archive(source, destination, size, expected):
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=destination.parent, delete=False) as copy:
        temporary = Path(copy.name)
        try:
            with source.open('rb') as stream:
                shutil.copyfileobj(stream, copy)
            copy.close()
            if not verified(temporary, size, expected):
                raise RuntimeError(f'{source.name} changed while copying it into the NVIDIA cache.')
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)


def received_bytes(partial):
    return partial.stat().st_size if partial.is_file() else 0


def transfer(url, partial, size, offset, progress):
    headers = {'Accept-Encoding': 'identity'}
    if offset:
        headers['Range'] = f'bytes={offset}-'
    with urlopen(Request(url, headers=headers), timeout=25) as response:
        server = urlsplit(response.geturl())
        if server.scheme != 'https' or server.netloc != NVIDIA_HOST:
            raise RuntimeError('The NVIDIA download was redirected to another server.')
        if response.headers.get('Content-Encoding', 'identity').lower() != 'identity':
            raise RuntimeError('NVIDIA returned an unsupported content encoding.')
        end = size - 1
        if response.status == 206:
            interval = CONTENT_RANGE.fullmatch(response.headers.get('Content-Range', ''))
            if not interval:
                raise RuntimeError('NVIDIA returned an invalid download range.')
            start, end, total = map(int, interval.groups())
            if start != offset or total != size or not start <= end < size:
                raise RuntimeError('NVIDIA returned an unexpected download range.')
        elif response.status == 200:
            offset = 0
        else:
            raise RuntimeError(f'NVIDIA returned an unexpected HTTP status ({response.status}).')
        length = response.headers.get('Content-Length')
        if length is not None and (not length.isdecimal() or int(length) != end + 1 - offset):
            raise RuntimeError('NVIDIA returned an unexpected package size.')
        message = 'Resuming download from NVIDIA…' if offset else 'Downloading from NVIDIA…'
        if offset:
            progress(95 * offset // size, message)
        with partial.open('ab' if offset else 'wb') as output:
            for block in iter(lambda: response.read(BLOCK), b''):
                if offset + len(block) > end + 1:
                    raise RuntimeError('The NVIDIA download exceeds the expected size.')
                output.write(block)
                offset += len(block)
                progress(95 * offset // size, message)
    if offset != size:
        raise DownloadInterrupted('The connection ended before all package bytes arrived.')


def download_archive(url, destination, size, expected, progress):
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    partial = destination.with_suffix(destination.suffix + '.part')
    lock_path = destination.with_name(f'.{destination.name}.lock')
    with lock_path.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if verified(destination, size, expected):
            progress(100, 'Reusing verified package.')
            return destination
        if received_bytes(partial) > size:
            partial.unlink()
        for attempt in range(ATTEMPTS):
            offset = received_bytes(partial)
            try:
                if offset != size:
                    transfer(url, partial, size, offset, progress)
            except HTTPError as error:
                if error.code == 416 and offset:
                    partial.unlink(missing_ok=True)
                elif error.code not in TEMPORARY_HTTP_ERRORS:
                    raise RuntimeError(f'NVIDIA download failed (HTTP {error.code}).') from error
                failure = error
            except (URLError, ConnectionError, TimeoutError, HTTPException, DownloadInterrupted) as error:
                failure = error
            else:
                progress(97, 'Checking SHA-256…')
                if verified(partial, size, expected):
                    partial.replace(destination)
                    progress(100, 'Package verified.')
                    return destination
                partial.unlink(missing_ok=True)
                failure = RuntimeError('The NVIDIA download does not match the verified package.')
                if not offset or attempt + 1 == ATTEMPTS:
                    raise failure
            if attempt + 1 < ATTEMPTS:
                progress(95 * received_bytes(partial) // size, f'Reconnecting to NVIDIA ({attempt + 2}/{ATTEMPTS})…')
                sleep(attempt + 1)
        raise RuntimeError(f'Could not finish downloading {destination.name}. Retry setup to resume. {failure}') from failure
