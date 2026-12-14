"""Exercise Workbench polling and recovery with the browser entry point in Node."""

import shutil
import subprocess
import unittest
from pathlib import Path


class WorkbenchPollingTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node is required for the Workbench UI')
    def test_reconnect_confirm_and_recover(self):
        script = Path(__file__).resolve().parents[1] / 'workbench/static/app.js'
        harness = r"""
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const timers = new Map(), nodes = new Map();
function node(key) {
  if (!nodes.has(key)) nodes.set(key, {
    isConnected: true, dataset: {}, showModal() {}, classList: {remove() {}}, addEventListener() {},
    querySelector: node, querySelectorAll() { return []; }
  });
  return nodes.get(key);
}
let connection = {last_initialize_at: Date.now() / 1000};
let status = 'submitted', offline = false, version = '1-6', copied;
const task = {task_id: 'example-task', example_id: 'demo'};
const window = {addEventListener() {}, setTimeout() {}, clearInterval(id) { timers.delete(id); },
  setInterval(fn, ms) { timers.set(ms, fn); return ms; }};
const document = {getElementById: node, querySelector: node, querySelectorAll: () => []};
async function fetch(path) {
  let value = {};
  if (path.endsWith('/assistants')) value = {
    clients: [{id:'codex', label:'Codex', detected:true}], connection,
    stdio: {command:'python', args:['mcp.py']}, http_url:'http://localhost/mcp'
  };
  if (path.endsWith('/tasks')) value = {tasks: []};
  if (path.endsWith(task.task_id)) {
    if (offline) throw Error('network failure');
    value = {...task, status};
  }
  if (path.includes('/progress?')) value = {
    status, agent_hint: '请通过 MCP 继续 example-task', runtime: {slug: 'demo', error: {message: 'Traceback'}},
    outline: {status: 'confirmed'}, slides: [{name: 'P01.svg'}],
    page_preview: {pages: [{name: 'P01.svg', number: 1, svg_version: version}]}
  };
  return {ok: true, text: async () => JSON.stringify(value)};
}
const navigator = {clipboard: {writeText: async text => { copied = text; }}};
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), {
  window, document, navigator, fetch, location: {hash: '#/task/example-task'}, URLSearchParams
});
const flush = () => new Promise(resolve => setImmediate(resolve));
(async () => {
  await flush();
  assert.match(node('#pane').innerHTML, /撤回修改/);
  assert.match(node('#handoff-state').textContent, /已握手/);
  node('#client-choice').value = 'codex';
  node('#connect-ai').onclick();
  await flush();
  assert.match(node('#stdio-config').textContent, /\[mcp_servers.xiaobai-ppt\]\ncommand = "python"/);
  assert.match(node('#http-config').textContent, /url = "http:/);
  connection.last_tool_at = Date.now() / 1000;
  node('#check-client').onclick();
  await flush();
  assert.match(node('#connection-state').textContent, /已就绪/);
  offline = true;
  await timers.get(4000)();
  offline = false;
  status = 'processing';
  await timers.get(4000)();
  await flush();
  assert.match(node('#pane').innerHTML, /P01.svg\?v=1-6/);
  version = '1-8';
  await timers.get(2000)();
  assert.match(node('#pane').innerHTML, /P01.svg\?v=1-8/);
  for (status of ['interrupted', 'failed']) {
    await timers.get(2000)();
    assert.match(node('#pane').innerHTML, /复制继续制作提示/);
    assert.doesNotMatch(node('#pane').innerHTML, /Traceback/);
    await node('[data-resume]').onclick();
    assert.match(copied, /MCP.*example-task/);
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        subprocess.run(['node', '-e', harness, str(script)], check=True, timeout=15)

    @unittest.skipUnless(shutil.which('node'), 'Node is required for the Workbench UI')
    def test_draft_upload_during_autosave_and_resubmit(self):
        script = Path(__file__).resolve().parents[1] / 'workbench/static/app.js'
        harness = r"""
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const nodes = new Map(), timers = new Map(), writes = [];
function node(key) {
  if (!nodes.has(key)) nodes.set(key, {
    isConnected: true, classList: {remove() {}}, addEventListener() {},
    querySelector: node, querySelectorAll: () => [], value: ''
  });
  return nodes.get(key);
}
const location = {hash: '#/example/demo/make'};
const window = {addEventListener() {}, setInterval() {}, clearTimeout(id) { timers.delete(id); },
  setTimeout(fn, ms) { timers.set(ms, fn); return ms; },
  history: {replaceState(_, title, url) { location.hash = url; }}};
const document = {getElementById: node, querySelector: node, querySelectorAll: () => []};
let release, uploads = [];
async function fetch(path, options) {
  let value = {};
  if (path.endsWith('/examples')) value = {examples:[{id:'demo', title:'Demo'}]};
  if (path.endsWith('/tasks')) value = {tasks:[]};
  if (path.endsWith('/draft1')) value = {uploads_present:uploads};
  if (options.method !== 'GET') writes.push(path);
  if (options.method === 'POST' && path.endsWith('/tasks')) {
    await new Promise(resolve => { release = resolve; });
    value = {task_id:'draft1'};
  }
  if (path.endsWith('/uploads')) {
    assert.equal(options.body.getAll('files').length, 2);
    uploads = [{name:'one.txt', size:3}];
    value = {uploads};
  }
  return {ok:true, text:async () => JSON.stringify(value), json:async () => value};
}
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), {
  window, document, location, fetch, URLSearchParams, FormData
});
const flush = () => new Promise(resolve => setImmediate(resolve));
(async () => {
  await flush();
  const topic = node('#f-topic'), files = node('#f-files');
  topic.value = 'first';
  topic.oninput();
  timers.get(500)();
  await flush();
  topic.value = 'second';
  topic.oninput();
  files.files = [{size:3}, {size:4}];
  const uploading = files.onchange();
  release();
  await uploading;
  assert.equal(location.hash, '#/example/demo/make?draft=draft1');
  assert.match(node('#upload-state').textContent, /1 \/ 2/);
  assert.match(node('#upload-list').innerHTML, /one.txt/);
  files.files = [{size:200 * 1024 * 1024}];
  await files.onchange();
  assert.match(node('#upload-state').textContent, /200 MB/);
  await node('#submit-btn').onclick();
  assert.deepEqual(writes, ['/api/tasks', '/api/tasks/draft1', '/api/tasks/draft1/uploads', '/api/tasks/draft1/submit']);
  assert.equal(location.hash, '#/task/draft1');
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        subprocess.run(['node', '-e', harness, str(script)], check=True, timeout=15)
