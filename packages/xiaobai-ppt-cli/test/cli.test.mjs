import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { runClientSetup } from '../src/clients.mjs';

const PKG_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const BIN = path.join(PKG_DIR, 'bin', 'xiaobai-ppt.mjs');

function makeTempDir(prefix) {
  return fs.mkdtempSync(path.join(os.tmpdir(), prefix));
}

test('CLI --help exits 0 and prints subcommands', () => {
  const res = spawnSync(process.execPath, [BIN, '--help'], { encoding: 'utf8' });
  assert.equal(res.status, 0);
  assert.match(res.stdout, /xiaobai-ppt init/);
  assert.match(res.stdout, /xiaobai-ppt mcp/);
});

test('mcp subcommand fails fast with JSON-RPC error when uninitialized', () => {
  const tmp = makeTempDir('xiaobai-ppt-uninit-');
  try {
    const req = `${JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'initialize', params: {} })}\n`;
    const res = spawnSync(process.execPath, [BIN, 'mcp', '--dir', tmp], {
      input: req,
      encoding: 'utf8',
      timeout: 5000,
    });
    assert.equal(res.status, 0);
    const reply = JSON.parse(res.stdout.trim());
    assert.equal(reply.jsonrpc, '2.0');
    assert.equal(reply.id, 1);
    assert.equal(reply.error.code, -32001);
    assert.match(reply.error.message, /npx -y xiaobai-ppt init/);
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});

test('client commands share the workbench configuration and restore contract', () => {
  const app = path.resolve(PKG_DIR, '../..');
  const home = fs.mkdtempSync(path.join(PKG_DIR, '.clients-'));
  const run = (action, id) => runClientSetup(app, action, id, home);
  try {
    assert.equal(run('list').some(c => c.detected), false);
    assert.equal(run('configure', 'unknown').ok, false);
    assert.equal(run('configure', 'codex').ok, true);
    const codex = run('list').find(c => c.id === 'codex');
    assert.ok(codex.detected && codex.configured && codex.skill_installed);
    assert.equal(run('restore', 'codex').ok, true);
    assert.equal(fs.existsSync(path.join(home, '.codex', 'config.toml')), false);
  } finally {
    fs.rmSync(home, { recursive: true, force: true });
  }
});
