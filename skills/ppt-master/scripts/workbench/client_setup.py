#!/usr/bin/env python3
"""
Xiaobai PPT - Local client setup and conservative rollback.

Usage: python scripts/workbench/client_setup.py list|configure|restore [client_id]
Examples: python scripts/workbench/client_setup.py configure codex
Dependencies: Python standard library.
"""

import argparse
import base64
import hashlib
import json
import os
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

SCRIPTS = Path(__file__).resolve().parents[1]
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from console_encoding import configure_utf8_stdio

SKILL = SCRIPTS.parent
VENV = SKILL.parents[1] / '.venv'
PYTHON = VENV / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
NAME = 'xiaobai-ppt'
ENTRY = {'command': str(PYTHON), 'args': [str(SCRIPTS / 'mcp_server.py')]}


@dataclass(frozen=True)
class Client:
    id: str
    label: str
    root: Path
    config: Path
    skill: Path

    @property
    def backup(self) -> Path:
        return self.config.with_name(self.config.name + '.xiaobai-ppt.bak')

    @property
    def linked(self) -> bool:
        return (self.skill.is_symlink() or self.skill.is_junction()) and self.skill.resolve() == SKILL


def _clients(home: Path | None) -> list[Client]:
    home = Path(home) if home is not None else Path.home()
    specs = [
        ('agy', 'Antigravity (AGY)', '.gemini', '.gemini/config/mcp_config.json'),
        ('codex', 'Codex', '.codex', '.codex/config.toml'),
        ('claude-code', 'Claude Code', '.claude', '.claude.json'),
        ('workbuddy', 'WorkBuddy', '.workbuddy', '.workbuddy/mcp.json'),
        ('trae', 'Trae', '.trae', '.trae/mcp.json'),
        ('qoder', 'Qoder', '.qoder', '.qoder/mcp.json'),
    ]
    return [Client(key, label, home / root, home / config,
                   home / root / ('config' if key == 'agy' else '') / 'skills/ppt-master')
            for key, label, root, config in specs]


def _unique(pairs: list) -> dict:
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError('JSON 中有重复字段，请先检查配置。')
    return data


def _parse(text: str, codex: bool) -> tuple[dict, dict]:
    if codex:
        data = tomllib.loads(text)
        key = 'mcp_servers'
    else:
        data = json.loads(text, object_pairs_hook=_unique) if text.strip() else {}
        key = 'mcpServers'
    if not isinstance(data, dict) or not isinstance(data.get(key, {}), dict):
        raise ValueError(f'请先检查 {key} 配置格式。')
    return data, data.setdefault(key, {})


def _render(client: Client, original: bytes) -> bytes:
    text = original.decode('utf-8-sig')
    codex = client.id == 'codex'
    if not codex:
        data, servers = _parse(text, False)
        if servers.get(NAME) == ENTRY:
            return original
        servers[NAME] = ENTRY
        return (json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + '\n').encode()

    # Replace whole owned tables, including a trailing env table at EOF. Check
    # semantic equality before writing: apparent headers may be string data.
    parts = re.split(r'(?m)(?=^[ \t]*\[)', text)
    owned = re.compile(r'''\s*\[\s*mcp_servers\s*\.\s*(?:xiaobai-ppt|"xiaobai-ppt"|'xiaobai-ppt')\s*(?:\.\s*env\s*)?\]''')
    kept = ''.join(part for part in parts if not owned.match(part))
    try:
        data, servers = _parse(text, True)
    except tomllib.TOMLDecodeError:
        # Older installers appended duplicate server and env tables. Only
        # repair independently valid tables, never ambiguous multiline data.
        tables = [part for part in parts if owned.match(part)]
        if len(tables) < 2 or '"""' in text or "'" * 3 in text:
            raise
        for table in tables:
            tomllib.loads(table)
        data, servers = _parse(kept, True)
    else:
        if servers.get(NAME) == ENTRY:
            return original
    servers[NAME] = ENTRY
    block = '\n'.join(f'{key} = {json.dumps(value, ensure_ascii=False)}' for key, value in ENTRY.items())
    updated = f'{kept.rstrip()}\n\n[mcp_servers.{NAME}]\n{block}\n'.lstrip('\n')
    if tomllib.loads(updated) != data:
        raise ValueError('无法安全合并 Codex 配置，请检查小白 PPT 服务条目。')
    return updated.encode()


def list_clients(home: Path | None = None) -> list[dict]:
    """Report installation status without creating client files."""
    result = []
    for client in _clients(home):
        configured = linked = False
        try:
            linked = client.linked
            _, servers = _parse(client.config.read_text(encoding='utf-8-sig'), client.id == 'codex')
            configured = servers.get(NAME) == ENTRY
        except (OSError, ValueError):
            pass
        result.append(dict(id=client.id, label=client.label,
                           detected=client.root.is_dir() or client.config.is_file(),
                           configured=configured, skill_installed=linked, has_backup=client.backup.is_file()))
    return result


def _read(path: Path) -> bytes | None:
    if path.is_symlink() or path.is_junction():
        raise ValueError('配置或备份是链接，请手动检查。')
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _replace(path: Path, expected: bytes | None, content: bytes | None) -> None:
    staged = path.with_name(f'.{path.name}.{uuid4().hex}')
    try:
        if content is not None:
            with staged.open('xb') as stream:
                staged.chmod(0o600)
                stream.write(content)
        if _read(path) != expected:
            raise ValueError('文件已变更，请刷新后重试。')
        if content is not None:
            staged.replace(path)
        elif expected is not None:
            path.unlink()
    finally:
        staged.unlink(missing_ok=True)


def _unlink_skill(client: Client) -> None:
    if client.linked:
        if client.skill.is_junction():
            client.skill.rmdir()
        else:
            client.skill.unlink()


def _install(client: Client, before: bytes | None, backup: bytes | None) -> None:
    if not PYTHON.is_file() or not (SCRIPTS / 'mcp_server.py').is_file():
        raise ValueError('运行环境不完整，请先修复安装。')
    after = _render(client, before or b'')
    linked = client.linked
    if not linked and os.path.lexists(client.skill):
        raise ValueError('已有其他 ppt-master 技能，请先手动备份并移走。')
    if linked and after == before:
        return
    if backup is not None:
        raise ValueError('已有备份，请先还原或手动检查备份。')
    record = json.dumps({'original': None if before is None else base64.b64encode(before).decode(),
                         'installed': hashlib.sha256(after).hexdigest(), 'added_link': not linked}).encode()
    client.config.parent.mkdir(parents=True, exist_ok=True)
    _replace(client.backup, None, record)
    created = False
    try:
        if not linked:
            client.skill.parent.mkdir(parents=True, exist_ok=True)
            if os.name == 'nt':
                import _winapi
                _winapi.CreateJunction(str(SKILL), str(client.skill))
            else:
                client.skill.symlink_to(SKILL, target_is_directory=True)
            created = True
        if before != after:
            _replace(client.config, before, after)
    except (OSError, ValueError):
        if created:
            _unlink_skill(client)
        _replace(client.backup, record, None)
        raise


def _restore(client: Client, current: bytes | None, backup: bytes | None) -> None:
    if backup is None:
        raise ValueError('没有可还原的备份。')
    record = json.loads(backup)
    if not isinstance(record, dict) or not isinstance(record.get('added_link'), bool) or 'original' not in record:
        raise ValueError('备份无效，请手动检查。')
    if current is None or hashlib.sha256(current).hexdigest() != record.get('installed'):
        raise ValueError('接入后配置已变更，为避免覆盖，请手动检查备份。')
    original = record['original']
    if original is not None:
        if not isinstance(original, str):
            raise ValueError('备份无效，请手动检查。')
        original = base64.b64decode(original, validate=True)
    if _render(client, original or b'') != current:
        raise ValueError('备份与当前版本不匹配，请手动检查。')
    if current != original:
        _replace(client.config, current, original)
    if record['added_link']:
        _unlink_skill(client)
    _replace(client.backup, backup, None)


def _change(client_id: str, home: Path | None, restore: bool) -> dict:
    client = next((c for c in _clients(home) if c.id == client_id), None)
    if not client:
        return dict(ok=False, message='请选择支持的客户端。')
    try:
        action = _restore if restore else _install
        action(client, _read(client.config), _read(client.backup))
    except (OSError, ValueError) as exc:
        return dict(ok=False, message=f'{client.label}：{exc}')
    status = '已还原' if restore else '配置已写入'
    return dict(ok=True, message=f'{client.label} {status}，请重启客户端。')


def configure_client(client_id: str, home: Path | None = None) -> dict:
    """Configure one explicitly selected client."""
    return _change(client_id, home, False)


def restore_client(client_id: str, home: Path | None = None) -> dict:
    """Restore only an unchanged installation with its matching backup."""
    return _change(client_id, home, True)


def main(argv=None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('list', 'configure', 'restore'):
        command = commands.add_parser(name, help=f'{name} local client configuration')
        if name != 'list':
            command.add_argument('client_id')
        command.add_argument('--home', type=Path)
    args = parser.parse_args(argv)
    if args.command == 'list':
        print(json.dumps(list_clients(args.home)))
        return 0
    action = configure_client if args.command == 'configure' else restore_client
    result = action(args.client_id, args.home)
    print(json.dumps(result))
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
