"""Manage a game’s Steam launch options and compatibility tool."""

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
COMPAT_PATH = ('InstallConfigStore', 'Software', 'Valve', 'Steam', 'CompatToolMapping')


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


def setting(text, path, replacement=..., *, raw=False, block=False):
    node = parse(text)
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
    if not isinstance(node.value, list if block else str):
        raise ValueError(f'Unexpected Steam configuration type for {path[-1]}.')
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


def option(text, app_id, replacement=..., *, raw=False):
    return setting(text, (*APP_PATH, app_id, 'LaunchOptions'), replacement, raw=raw)


def compatibility(text, app_id, replacement=...):
    return setting(text, (*COMPAT_PATH, app_id), replacement, raw=True, block=True)


def compatibility_fields(value):
    if value is None:
        return None
    entries = parse('"tool" ' + value).value
    if len(entries) != 1 or not isinstance(entries[0].value, list):
        raise ValueError('The Steam compatibility backup is invalid.')
    fields = entries[0].value
    if any(not isinstance(field.value, str) for field in fields):
        raise ValueError('The Steam compatibility entry contains an unexpected block.')
    return {field.key.casefold(): field.value for field in fields}


def compatibility_override(tool):
    indent = '\t' * len(COMPAT_PATH)
    fields = {'name': tool, 'config': '', 'priority': '250'}
    body = ''.join(f'{indent}\t{quote(key)}\t\t{quote(value)}\n' for key, value in fields.items())
    return f'{{\n{body}{indent}}}'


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


def change_option(steam, state, account_id, app_id, enable, proton_tool=None):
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
    if not enable and not saved and current != installed:
        return False

    if enable and saved is None:
        previous = None if current == installed else current
        original = option(text, app_id, raw=True) if previous is not None else None
        saved = {'previous': previous, 'original': original, 'installed': installed}
    replacement = installed if enable else saved['previous'] if saved else None
    updates = []
    if current != replacement:
        original = saved.get('original') if saved and not enable else None
        if original is not None:
            if not TOKEN.fullmatch(original) or decode(original) != replacement:
                raise ValueError('The Steam launch option backup is invalid.')
            updated = option(text, app_id, original, raw=True)
        else:
            updated = option(text, app_id, replacement)
        updates.append((config, source, updated))

    saved_tool = saved.get('compatibility') if saved else None
    if proton_tool or saved_tool:
        compat_config = steam / 'config/config.vdf'
        compat_source = compat_config.read_bytes()
        compat_text = compat_source.decode('utf-8-sig')
        original = compatibility(compat_text, app_id)
        fields = compatibility_fields(original)
        if proton_tool and saved_tool is None and (fields is None or
                fields.get('name') != proton_tool or fields.get('priority') != '250'):
            saved_tool = {'previous': original, 'installed': compatibility_override(proton_tool)}
            saved['compatibility'] = saved_tool
        if saved_tool:
            previous_tool = compatibility_fields(saved_tool['previous'])
            installed_tool = compatibility_fields(saved_tool['installed'])
            interrupted = compatibility_fields(saved_tool.get('before_switch'))
            expected = (previous_tool, installed_tool)
            if 'before_switch' in saved_tool:
                expected += (interrupted,)
            if fields not in expected:
                raise ValueError('Steam compatibility was edited after setup. Review the game’s Proton selection.')
            if proton_tool and installed_tool['name'] != proton_tool:
                saved_tool['before_switch'] = original
                saved_tool['installed'] = compatibility_override(proton_tool)
            target = 'installed' if enable else 'previous'
            if fields != compatibility_fields(saved_tool[target]):
                updated = compatibility(compat_text, app_id, saved_tool[target])
                updates.append((compat_config, compat_source, updated))

    if updates and (steam_running() or any(path.read_bytes() != before for path, before, _ in updates)):
        raise RuntimeError('Steam is writing its configuration. Close Steam and try again.')
    if enable:
        atomic_write(record, json.dumps(saved).encode())
    written = []
    try:
        for path, before, after in updates:
            encoding = 'utf-8-sig' if before.startswith(b'\xef\xbb\xbf') else 'utf-8'
            atomic_write(path, after.encode(encoding))
            written.append((path, before))
    except OSError:
        for path, before in reversed(written):
            atomic_write(path, before)
        raise
    if not enable:
        record.unlink(missing_ok=True)
    elif saved_tool and 'before_switch' in saved_tool:
        del saved_tool['before_switch']
        atomic_write(record, json.dumps(saved).encode())
    return True


def configure_steam(steam, state, app_id, enable, allow_restart, proton_tool=None):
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
        return change_option(steam, state, account_id, app_id, enable, proton_tool)
    finally:
        if was_running:
            subprocess.Popen([command], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
