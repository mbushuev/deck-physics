"""Manage one Steam launch option without rewriting other KeyValues."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import stat
import subprocess
from tempfile import NamedTemporaryFile
from time import monotonic, sleep


STEAM_ID_BASE = 76561197960265728
TOKEN = re.compile(r'\s+|//[^\n]*|"(?:[^"\\]|\\.)*"|[{}]|[^\s{}"]+')
APP_PATH = ('UserLocalConfigStore', 'Software', 'Valve', 'Steam', 'apps')


@dataclass
class Value:
    key: str
    value: str | list
    start: int
    end: int
    value_start: int
    closing: int


def decode(token):
    if not token.startswith('"'):
        return token
    return re.sub(r'\\(["\\])', r'\1', token[1:-1])


def quote(value):
    return '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'


def parse(text):
    tokens = []
    position = 0
    for match in TOKEN.finditer(text):
        if match.start() != position:
            raise ValueError('Steam configuration contains an unreadable KeyValues token.')
        position = match.end()
        token = match[0]
        if not (token.isspace() or token.startswith('//')):
            tokens.append((token, match.start(), match.end()))
    if position != len(text):
        raise ValueError('Steam configuration contains an unreadable KeyValues token.')

    def read(index, nested=False):
        children = []
        while index < len(tokens):
            name, start, _ = tokens[index]
            if name == '}' and nested:
                return children, index + 1
            if name in ('{', '}') or index + 1 == len(tokens):
                raise ValueError('Steam configuration has an incomplete KeyValues entry.')
            token, begin, end = tokens[index + 1]
            index += 2
            if token == '{':
                value, index = read(index, nested=True)
                _, closing, end = tokens[index - 1]
            elif token == '}':
                raise ValueError('Steam configuration has an incomplete KeyValues entry.')
            else:
                value, closing = decode(token), end
            children.append(Value(decode(name), value, start, end, begin, closing))
        if nested:
            raise ValueError('Steam configuration has an unclosed KeyValues block.')
        return children, index

    children, _ = read(0)
    return Value('', children, 0, len(text), 0, len(text))


def child(parent, name):
    if not isinstance(parent.value, list):
        raise ValueError(f'Expected a Steam configuration block for {parent.key}.')
    matches = [entry for entry in parent.value if entry.key.casefold() == name.casefold()]
    if len(matches) > 1:
        raise ValueError(f'Multiple Steam configuration entries match {name}.')
    return matches[0] if matches else None


def option(text, app_id, replacement=..., *, raw=False):
    node = parse(text)
    path = (*APP_PATH, app_id, 'LaunchOptions')
    for depth, key in enumerate(path):
        entry = child(node, key)
        if entry is None:
            if replacement is ... or replacement is None:
                return None if replacement is ... else text
            if depth == 0:
                raise ValueError('Steam’s local user configuration is missing its root block.')
            # Insert the missing Steam/app hierarchy, preserving every existing byte.
            levels = path[depth:]
            indent = '\t' * depth
            content = indent + quote(levels[0])
            for name in levels[1:]:
                content += '\n' + indent + '{\n'
                indent += '\t'
                content += indent + quote(name)
            content += '\t\t' + (replacement if raw else quote(replacement)) + '\n'
            for _ in levels[1:]:
                indent = indent[:-1]
                content += indent + '}\n'
            line = text.rfind('\n', 0, node.closing) + 1
            closing_indent = text[line:node.closing]
            if closing_indent.isspace() or line == node.closing:
                return text[:line] + content + text[line:]
            return text[:node.closing] + '\n' + content + text[node.closing:]
        node = entry
    if not isinstance(node.value, str):
        raise ValueError('Steam LaunchOptions must be a text value.')
    if replacement is ...:
        return text[node.value_start:node.end] if raw else node.value
    if replacement is None:
        start = text.rfind('\n', 0, node.start) + 1
        end = text.find('\n', node.end)
        if end >= 0 and not text[start:node.start].strip() and not text[node.end:end].strip():
            return text[:start] + text[end + 1:]
        return text[:node.start] + text[node.end:]
    value = replacement if raw else quote(replacement)
    return text[:node.value_start] + value + text[node.end:]


def processes(name):
    for directory in Path('/proc').iterdir():
        if directory.name.isdecimal():
            try:
                if directory.stat().st_uid == os.getuid() and (directory / 'comm').read_text().strip() == name:
                    yield directory
            except OSError:
                continue


def steam_running():
    return next(processes('steam'), None) is not None


def account(steam):
    users = child(parse((steam / 'config/loginusers.vdf').read_text(encoding='utf-8-sig')), 'users')
    if users is None or not isinstance(users.value, list):
        raise ValueError('Sign in to Steam first so Deck Physics can find the active account.')
    known = {entry.key: entry for entry in users.value if entry.key.isascii() and entry.key.isdecimal()
             and isinstance(entry.value, list) and 0 < int(entry.key) - STEAM_ID_BASE < 2**32}
    live = set()
    for process in processes('steamwebhelper'):
        try:
            args = (process / 'cmdline').read_bytes().split(b'\0')
        except OSError:
            continue
        for arg in args:
            match = re.fullmatch(rb'--?steamid=([0-9]+)', arg)
            if match and (key := match[1].decode()) in known:
                live.add(key)
    if not live:
        for flag in ('MostRecent', 'AutoLogin'):
            live = {key for key, entry in known.items()
                    if (value := child(entry, flag)) is not None and value.value == '1'}
            if live:
                break
    if not live:
        live = set(known)
    if len(live) != 1:
        raise ValueError('Deck Physics could not identify one Steam account. Sign in to the intended account.')
    return str(int(live.pop()) - STEAM_ID_BASE)


def atomic_write(path, data):
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            if path.exists():
                os.fchmod(stream.fileno(), stat.S_IMODE(path.stat().st_mode))
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def wrapper_option(state):
    return f'{shlex.quote(str(state / "current/run"))} %command%'


def enabled_in_steam(steam, state, app_id):
    try:
        config = steam / 'userdata' / account(steam) / 'config/localconfig.vdf'
        return option(config.read_text(encoding='utf-8-sig'), app_id) == wrapper_option(state)
    except (OSError, ValueError):
        return False


def change_option(steam, state, account_id, app_id, enable):
    config = steam / 'userdata' / account_id / 'config/localconfig.vdf'
    source = config.read_bytes()
    text = source.decode('utf-8-sig')
    current = option(text, app_id)
    installed = wrapper_option(state)
    receipts = state / 'steam-launch-options'
    receipts.mkdir(mode=0o700, parents=True, exist_ok=True)
    record = receipts / f'{account_id}-{app_id}.json'
    saved = json.loads(record.read_text()) if record.is_file() else None
    if saved and (saved['installed'] != installed or current not in (installed, saved['previous'])):
        raise ValueError('Steam launch options were edited after setup. Review the current options in Steam.')
    if enable:
        if not saved:
            previous = None if current == installed else current
            original = option(text, app_id, raw=True) if previous is not None else None
            atomic_write(record, json.dumps({'previous': previous, 'original': original,
                                              'installed': installed}).encode())
        replacement = installed
    elif saved:
        replacement = saved['previous']
    elif current == installed:
        replacement = None
    else:
        return False
    if current != replacement:
        if steam_running() or config.read_bytes() != source:
            raise RuntimeError('Steam is writing its configuration. Close Steam and try again.')
        original = saved.get('original') if saved and not enable else None
        if original is not None:
            if not TOKEN.fullmatch(original) or decode(original) != replacement:
                raise ValueError('The Steam launch option backup is invalid.')
            updated = option(text, app_id, original, raw=True)
        else:
            updated = option(text, app_id, replacement)
        encoding = 'utf-8-sig' if source.startswith(b'\xef\xbb\xbf') else 'utf-8'
        atomic_write(config, updated.encode(encoding))
    if not enable:
        record.unlink(missing_ok=True)
    return True


def configure_steam(steam, state, app_id, enable, allow_restart):
    if not (app_id.isascii() and app_id.isdecimal()):
        raise ValueError('Invalid Steam game ID.')
    account_id = account(steam)
    config = steam / 'userdata' / account_id / 'config/localconfig.vdf'
    option(config.read_text(encoding='utf-8-sig'), app_id)
    was_running = steam_running()
    command = shutil.which('steam')
    if was_running:
        if not allow_restart:
            raise RuntimeError('Close Steam before changing its launch options.')
        if not command:
            raise RuntimeError('The Steam executable could not be found.')
        subprocess.Popen([command, '-shutdown'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = monotonic() + 25
        while steam_running() and monotonic() < deadline:
            sleep(0.25)
        if steam_running():
            raise RuntimeError('Steam is still open. Close it and retry.')
    try:
        return change_option(steam, state, account_id, app_id, enable)
    finally:
        if was_running:
            subprocess.Popen([command], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
