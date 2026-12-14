#!/usr/bin/env python3
"""
Xiaobai PPT - Local client setup regression tests.

Usage / Examples: python -m unittest tests.test_client_setup
Dependencies: Python standard library.
"""

import json
import os
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

from workbench import client_setup as setup


class ClientSetupTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory(dir=SCRIPTS.parents[2])
        self.addCleanup(workspace.cleanup)
        self.home = Path(workspace.name)

    def test_json_merge_then_byte_exact_restore(self):
        path = self.home / '.claude.json'
        original = b'{"other":1,"mcpServers":{"external":{"command":"test"}}}\r\n'
        path.write_bytes(original)
        self.assertTrue(setup.configure_client('claude-code', self.home)['ok'])
        data = json.loads(path.read_bytes())
        entry = data['mcpServers'].pop('xiaobai-ppt')
        self.assertEqual(data, json.loads(original))
        self.assertTrue(Path(entry['command']).is_absolute())
        self.assertEqual(entry['args'], [str(SCRIPTS / 'mcp_server.py')])
        self.assertTrue(setup.restore_client('claude-code', self.home)['ok'])
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse(os.path.lexists(self.home / '.claude/skills/ppt-master'))

    def test_codex_replace_legacy_env_at_eof_once(self):
        path = self.home / '.codex/config.toml'
        path.parent.mkdir()
        original = (b'model="test"\n[mcp_servers.other]\ncommand="test"\n'
                    b'[mcp_servers.xiaobai-ppt]\ncommand="npx"\n'
                    b'[mcp_servers.xiaobai-ppt.env]\nXIAOBAI_PPT_HOME="old"')
        path.write_bytes(original)
        self.assertTrue(setup.configure_client('codex', self.home)['ok'])
        first = path.read_bytes()
        self.assertTrue(setup.configure_client('codex', self.home)['ok'])
        self.assertEqual(path.read_bytes(), first)
        data = tomllib.loads(first.decode())
        self.assertEqual(data['model'], 'test')
        self.assertEqual(data['mcp_servers']['other']['command'], 'test')
        self.assertNotIn('env', data['mcp_servers']['xiaobai-ppt'])
        self.assertTrue(setup.restore_client('codex', self.home)['ok'])
        self.assertEqual(path.read_bytes(), original)

    def test_codex_repairs_duplicate_legacy_tables(self):
        path = self.home / '.codex/config.toml'
        path.parent.mkdir()
        block = b'[mcp_servers.xiaobai-ppt]\ncommand="npx"\n[mcp_servers.xiaobai-ppt.env]\nA="1"\n'
        path.write_bytes(block * 2 + b'[other]\nvalue=3\n')
        result = setup.configure_client('codex', self.home)
        self.assertTrue(result['ok'], result)
        data = tomllib.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(data['other'], {'value': 3})
        self.assertNotIn('env', data['mcp_servers']['xiaobai-ppt'])

    def test_restore_refuses_newer_edits_and_unknown_skills(self):
        path = self.home / '.trae/mcp.json'
        self.assertTrue(setup.configure_client('trae', self.home)['ok'])
        path.write_bytes(b'{"myChange":true}')
        self.assertFalse(setup.restore_client('trae', self.home)['ok'])
        self.assertEqual(path.read_bytes(), b'{"myChange":true}')
        other = self.home / '.qoder/skills/ppt-master/SKILL.md'
        other.parent.mkdir(parents=True)
        other.write_bytes(b'custom')
        self.assertFalse(setup.configure_client('qoder', self.home)['ok'])
        self.assertEqual(other.read_bytes(), b'custom')
        self.assertFalse((self.home / '.qoder/mcp.json').exists())

    def test_malformed_config_does_not_install_skill_or_backup(self):
        path = self.home / '.workbuddy/mcp.json'
        path.parent.mkdir()
        path.write_bytes(b'{"mcpServers":[]}')
        self.assertFalse(setup.configure_client('workbuddy', self.home)['ok'])
        self.assertEqual(list(path.parent.iterdir()), [path])
        self.assertEqual(path.read_bytes(), b'{"mcpServers":[]}')
