#!/usr/bin/env python3
"""Exercise the MCP wire transports and their shared Workbench state."""

import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from pptx import Presentation
from werkzeug.serving import make_server

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import mcp_server
from tests.test_visual_review import write_reviewed_slide
from workbench import mcp_protocol, server


class McpTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.projects = Path(temp.name) / 'projects'
        self.projects.mkdir()
        self.app = server.create_app(str(self.projects), idle_timeout=0)
        self.client = self.app.test_client()
        self.headers = {}
        self.initialize('2025-03-26')

    def initialize(self, version):
        response = self.client.post('/mcp', json={'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                                                   'params': {'protocolVersion': version}})
        self.assertEqual(response.json['result']['protocolVersion'], version)
        self.assertEqual(response.json['result']['serverInfo']['version'],
                         self.client.get('/api/health').json['version'])
        self.headers = {'Mcp-Session-Id': response.headers['Mcp-Session-Id']}

    def rpc(self, method, **params):
        return self.client.post('/mcp', headers=self.headers, json={
            'jsonrpc': '2.0', 'id': 2, 'method': method, 'params': params}).json

    def tool(self, name, **args):
        result = self.rpc('tools/call', name=name, arguments=args)['result']
        self.assertFalse(result.get('isError'), result)
        return json.loads(result['content'][0]['text'])

    def test_lifecycle(self):
        self.assertEqual(self.rpc('ping')['result'], {})
        names = {t['name'] for t in self.rpc('tools/list')['result']['tools']}
        self.assertEqual(names, set(mcp_protocol.TOOLS))
        example = self.tool('list_examples')['examples'][0]
        tid = self.tool('create_task', example_id=example['id'], topic='City parks')['task_id']
        self.assertEqual(self.tool('get_task', task_id=tid)['status'], 'submitted')
        self.assertEqual(self.tool('list_tasks')['tasks'][0]['task_id'], tid)
        project = Path(self.tool('claim_task', task_id=tid)['project_dir'])
        self.assertEqual(self.tool('claim_task', task_id=tid)['project_dir'], str(project))
        self.assertEqual(self.tool('get_outline_status', task_id=tid)['status'], 'missing')
        text = '# Parks\n\n## Park access\n- More paths'
        self.tool('submit_outline', task_id=tid, markdown=text)
        outline = self.tool('get_outline_status', task_id=tid)
        self.assertEqual(outline['status'], 'ready')
        self.assertEqual(outline['markdown'].strip(), text)
        revised = self.client.post(f'/api/tasks/{tid}/outline/revise', json={'global_note': 'Add counts'})
        self.assertEqual(revised.status_code, 200)
        pending = self.tool('get_outline_status', task_id=tid)
        self.assertEqual(pending['status'], 'revising')
        self.assertEqual(pending['pending_revision']['global_note'], 'Add counts')
        self.tool('submit_outline', task_id=tid, markdown=text + ' for 3 parks')
        self.tool('report_progress', task_id=tid, stage='spec', done=1, total=2, message='Reviewing')
        request_id = self.tool('ask_user', task_id=tid, question='Which park?')['request_id']
        task = self.tool('get_task', task_id=tid)
        self.assertEqual(task['runtime']['stage'], 'spec')
        self.assertEqual(task['inbox'][0]['request']['id'], request_id)
        (project / 'exports').mkdir(exist_ok=True)
        path = project / 'exports' / 'parks.pptx'
        deck = Presentation()
        deck.slides.add_slide(deck.slide_layouts[0])
        deck.save(path)
        self.assertTrue(self.rpc('tools/call', name='finish_task', arguments=dict(task_id=tid))['result']['isError'])
        self.client.post(f'/api/tasks/{tid}/outline/confirm', json={})
        deck.save(path)
        self.assertTrue(self.rpc('tools/call', name='finish_task', arguments=dict(task_id=tid))['result']['isError'])
        svg, _, _, _ = write_reviewed_slide(project)
        original = svg.read_bytes()
        os.utime(path, (1, 1))
        empty = Presentation()
        for kind in ('stale', 'missing', 'empty', 'corrupt', 'no slides', 'wrong count', 'unchecked'):
            with self.subTest(kind=kind):
                if kind == 'missing':
                    path.unlink()
                elif kind == 'empty':
                    path.touch()
                elif kind == 'corrupt':
                    path.write_bytes(b'PK broken')
                elif kind == 'no slides':
                    empty.save(path)
                elif kind == 'wrong count':
                    deck.slides.add_slide(deck.slide_layouts[0])
                    deck.save(path)
                elif kind == 'unchecked':
                    empty.slides.add_slide(empty.slide_layouts[0])
                    empty.save(path)
                    svg.write_text('<svg/>')
                result = self.rpc('tools/call', name='finish_task', arguments=dict(task_id=tid))['result']
                self.assertTrue(result['isError'])
                self.assertEqual(self.tool('get_task', task_id=tid)['status'], 'processing')
        svg.write_bytes(original)
        export = self.tool('get_exports', task_id=tid)['exports'][0]
        self.assertTrue(export['preview_url'].endswith('/preview'))
        self.assertEqual(export['name'], 'parks.pptx')
        (path.parent / 'broken.pptx').touch()
        denied = self.rpc('tools/call', name='submit_outline', arguments=dict(task_id=tid, markdown='changed'))
        self.assertTrue(denied['result']['isError'])
        owner = self.headers
        self.initialize('2024-11-05')
        denied = self.rpc('tools/call', name='claim_task', arguments={'task_id': tid})
        self.assertTrue(denied['result']['isError'])
        denied = self.rpc('tools/call', name='finish_task', arguments={'task_id': tid})
        self.assertTrue(denied['result']['isError'])
        self.headers = owner
        finished = self.tool('finish_task', task_id=tid, summary='Exported parks.pptx')
        self.assertEqual(finished['runtime']['state'], 'done')
        self.assertEqual(finished['exports'], [export])
        self.assertEqual(self.tool('get_task', task_id=tid)['status'], 'done')
        web = f'/api/tasks/{tid}'
        self.assertEqual([item['name'] for item in self.client.get(web + '/progress').json['exports']], [path.name])
        self.assertEqual(self.client.get(web + '/exports/broken.pptx').status_code, 409)
        path.write_bytes(b'incomplete')
        self.assertEqual(self.client.get(web).json['status'], 'failed')
        self.assertEqual(self.tool('claim_task', task_id=tid)['project_dir'], str(project))

    def test_material_retry_and_cancel(self):
        example = self.tool('list_examples')['examples'][0]
        tid = self.tool('create_task', example_id=example['id'], topic='Parks', submit=False)['task_id']
        api = f'/api/tasks/{tid}'
        upload = self.client.post(api + '/uploads', data={'file': (io.BytesIO(b'# parks'), 'notes.md')})
        self.assertEqual(upload.status_code, 201)
        self.assertEqual(self.client.post(api + '/submit').status_code, 200)
        claim = self.tool('claim_task', task_id=tid)
        item = claim['materials'][0]
        self.assertEqual(item['status'], 'staged')
        imported = Path(claim['sources_dir']) / item['name']
        imported.write_bytes(Path(item['path']).read_bytes())
        retry = self.tool('claim_task', task_id=tid)['materials'][0]
        self.assertEqual((retry['status'], retry['path']), ('imported', str(imported)))
        self.assertEqual(self.client.post(api + '/cancel').status_code, 200)
        for name, args in [('claim_task', {}), ('finish_task', {'status': 'failed'}),
                           ('report_progress', {'message': 'x'}), ('ask_user', {'question': 'x'}),
                           ('submit_outline', {'markdown': '## X'})]:
            result = self.rpc('tools/call', name=name, arguments=dict(args, task_id=tid))['result']
            self.assertTrue(result['isError'], name)

    def test_finish_failed(self):
        example = self.tool('list_examples')['examples'][0]
        tid = self.tool('create_task', example_id=example['id'], topic='Parks')['task_id']
        denied = self.rpc('tools/call', name='finish_task', arguments={'task_id': tid})
        self.assertTrue(denied['result']['isError'])
        project = Path(self.tool('claim_task', task_id=tid)['project_dir'])
        denied = self.rpc('tools/call', name='finish_task', arguments={'task_id': tid, 'status': 'pending'})
        self.assertTrue(denied['result']['isError'])
        self.tool('submit_outline', task_id=tid, markdown='# Parks\n\n## Access\n- Paths')
        self.assertEqual(self.client.post(f'/api/tasks/{tid}/outline/confirm', json={}).status_code, 200)
        confirmed = self.tool('get_outline_status', task_id=tid)
        finished = self.tool('finish_task', task_id=tid, status='failed', error='Export failed')
        self.assertEqual(finished['runtime']['state'], 'failed')
        self.assertEqual(finished['runtime']['error']['message'], 'Export failed')
        self.assertFalse(mcp_protocol.agent_bridge.Paths(project).lease.exists())
        hint = self.client.get(f'/api/tasks/{tid}/progress').json['agent_hint']
        self.assertIn(tid, hint)
        self.assertIn('重新领取', hint)
        self.initialize('2025-03-26')
        self.assertEqual(self.tool('claim_task', task_id=tid)['project_dir'], str(project))
        self.assertEqual(self.tool('get_outline_status', task_id=tid), confirmed)
        self.assertEqual(self.tool('get_task', task_id=tid)['status'], 'processing')

    def test_errors_and_origin(self):
        self.assertEqual(self.client.post('/mcp', data='{').json['error']['code'], -32700)
        self.assertEqual(self.client.post('/mcp', json={}).json['error']['code'], -32600)
        self.assertEqual(self.rpc('tools/call', name='unknown')['error']['code'], -32602)
        for args in ({'topic': 'x'}, {'example_id': 'unknown', 'topic': 'x'}):
            result = self.rpc('tools/call', name='create_task', arguments=args)['result']
            self.assertTrue(result['isError'])
            self.assertIn('bauhaus', result['content'][0]['text'])
            self.assertIn('/#/new', result['content'][0]['text'])
        for key in ('Host', 'Origin'):
            self.assertEqual(self.client.post('/mcp', headers={key: 'https://example.org'}).status_code, 403)

    def test_stdio_restart(self):
        requests = [dict(jsonrpc='2.0', id=1, method='initialize', params={'clientInfo': {'name': 'studio'}})]
        requests.extend(dict(jsonrpc='2.0', id=i, method='tools/call', params=dict(
            name='create_task', arguments=dict(example_id='bauhaus', topic='Parks'))) for i in (2, 3))
        stream = io.BytesIO(b''.join(json.dumps(item).encode() + b'\n' for item in requests))
        restarted = server.create_app(str(self.projects), idle_timeout=0)
        calls = []

        def post(url, line, headers):
            calls.append(json.loads(line)['id'])
            client = self.client if len(calls) == 1 else restarted.test_client()
            response = client.post('/mcp', data=line, headers=headers)
            if calls[-1] == 3:
                raise ConnectionResetError('lost response')
            data = io.BytesIO(response.data)
            data.status, data.headers = response.status_code, response.headers
            return data

        with (patch.object(sys, 'argv', ['mcp_server']), patch.object(sys, 'stdin') as stdin,
              patch.object(sys, 'stdout', io.StringIO()) as stdout, patch.object(mcp_server, 'post', post),
              patch.object(mcp_server, 'endpoint', return_value='/mcp'), self.assertLogs(level='ERROR')):
            stdin.buffer = stream
            mcp_server.main()
        self.assertEqual(calls, [1, 2, 1, 2, 3])
        replies = [json.loads(line) for line in stdout.getvalue().splitlines()]
        self.assertEqual([r['id'] for r in replies], [1, 2, 3])
        self.assertIn('error', replies[-1])
        connection = restarted.extensions['xiaobai_connection']
        self.assertEqual(connection['client_name'], 'studio')
        self.assertGreaterEqual(connection['last_tool_at'], connection['last_initialize_at'])

    def test_stdio(self):
        http = make_server('127.0.0.1', 0, self.app)
        thread = threading.Thread(target=http.serve_forever)
        thread.start()
        self.addCleanup(http.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(http.shutdown)
        server.write_json_atomic(server._workbench_dir(self.projects) / server.LOCK_FILE_NAME,
                                 {'pid': os.getpid(), 'port': http.server_port})
        messages = [
            {'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2024-11-05'}},
            {'method': 'notifications/initialized'}, {'id': 2, 'method': 'ping'},
            {'id': 3, 'method': 'tools/list'}, {'id': 4, 'method': 'tools/call',
                                                'params': {'name': 'workbench_status'}},
        ]
        stream = '\n'.join(json.dumps(dict(msg, jsonrpc='2.0')) for msg in messages)
        proc = subprocess.run([sys.executable, str(SCRIPTS / 'mcp_server.py'), '--projects-root', str(self.projects)],
                              input=' \t\n' + stream + '\n{\n\n', capture_output=True, text=True, timeout=20)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        replies = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual([r['id'] for r in replies], [1, 2, 3, 4, None])
        self.assertEqual(replies[0]['result']['protocolVersion'], '2024-11-05')
        self.assertEqual(replies[1]['result'], {})
        self.assertIn('finish_task', [tool['name'] for tool in replies[2]['result']['tools']])
        self.assertEqual(json.loads(replies[3]['result']['content'][0]['text'])['port'], http.server_port)
        self.assertEqual(replies[4]['error']['code'], -32700)
