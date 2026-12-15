#!/usr/bin/env python3
"""Xiaobai PPT - Local MCP protocol and Workbench tool bindings."""

import hashlib
import json
import secrets
import time
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote, urlsplit

from flask import jsonify, request

import agent_bridge
from confirm_ui.outline_store import outline_paths, publish_outline, read_outline_view
from project_management.cli import ProjectManager
from visual_review import GENERATE_MARKERS, requires_visual_review, validate_visual_review

VERSIONS = ('2025-03-26', '2024-11-05')
TYPES = {'string': str, 'boolean': bool, 'object': dict, 'integer': int}
TASK = {'task_id': 'string'}
# Description, argument types and required arguments drive discovery and validation.
TOOLS = {
    'workbench_status': ('Inspect the running Workbench and optionally open its page.', {'open_browser': 'boolean'}, ()),
    'list_examples': ('Browse curated example previews.', {}, ()),
    'list_tasks': ('Read recent task summaries.', {}, ()),
    'get_task': ('Read the task, uploads, progress, outline, inbox and exports.', TASK, ('task_id',)),
    'create_task': ('Select a gallery example and create a task; submits by default.',
                    {'example_id': 'string', 'topic': 'string', 'display_title': 'string',
                     'params': 'object', 'submit': 'boolean'}, ('example_id', 'topic')),
    'claim_task': ('Claim a submitted task and bind its project to this session. Follow material_instructions before outlining.', TASK, ('task_id',)),
    'finish_task': ('Finish after outline confirmation and valid PPTX export (done), or record a failure (failed).',
                    {**TASK, 'status': 'string', 'summary': 'string', 'error': 'string'}, ('task_id',)),
    'submit_outline': ('Publish the outline for user review.', {**TASK, 'markdown': 'string'}, ('task_id', 'markdown')),
    'get_outline_status': ('Read outline markdown, review status and comments.', TASK, ('task_id',)),
    'report_progress': ('Report a runtime stage, completed units or message.',
                        {**TASK, 'stage': 'string', 'done': 'integer', 'total': 'integer',
                         'unit': 'string', 'message': 'string'}, ('task_id',)),
    'ask_user': ('Post a blocking inbox question. Read its answer with get_task.',
                 {**TASK, 'question': 'string'}, ('task_id', 'question')),
    'get_exports': ('List exported presentations and preview links.', TASK, ('task_id',)),
}


class ToolInputError(ValueError):
    """Carry a user-facing MCP validation message."""


def error(code, message, ident=None):
    return {'jsonrpc': '2.0', 'id': ident, 'error': {'code': code, 'message': message}}


def dispatch(msg, call_tool, app_version):
    if isinstance(msg, list):
        if not msg:
            return error(-32600, '请至少发送一个请求。')
        responses = []
        for item in msg:
            reply = dispatch(item, call_tool, app_version) if isinstance(item, dict) else error(-32600, '请求格式有误，请重新连接 MCP。')
            if reply is not None:
                responses.append(reply)
        return responses or None
    if not isinstance(msg, dict) or msg.get('jsonrpc') != '2.0' or not isinstance(msg.get('method'), str):
        return error(-32600, '请求格式有误，请重新连接 MCP。')
    ident = msg.get('id')
    if 'id' not in msg:
        return None
    if type(ident) not in (str, int):
        return error(-32600, '请提供有效的请求编号。')
    method = msg['method']
    params = msg.get('params', {})
    if not isinstance(params, dict):
        return error(-32602, '请按名称填写请求参数。', ident)
    if method == 'initialize':
        version = params.get('protocolVersion')
        result = {'protocolVersion': version if version in VERSIONS else VERSIONS[0],
                  'capabilities': {'tools': {}}, 'serverInfo': {'name': 'xiaobai-ppt', 'version': app_version}}
    elif method == 'ping':
        result = {}
    elif method == 'tools/list':
        result = {'tools': [
            {'name': name, 'description': desc, 'inputSchema': {
                'type': 'object', 'properties': {k: {'type': t} for k, t in fields.items()},
                'required': list(required), 'additionalProperties': False}}
            for name, (desc, fields, required) in TOOLS.items()]}
    elif method == 'tools/call':
        name = params.get('name')
        args = params.get('arguments', {})
        if not isinstance(name, str) or name not in TOOLS or not isinstance(args, dict):
            return error(-32602, '工具名称或参数有误，请刷新工具列表后重试。', ident)
        _, fields, required = TOOLS[name]
        try:
            if any(k not in fields or (k != 'example_id' and type(v) is not TYPES[fields[k]])
                   for k, v in args.items()):
                raise ToolInputError('参数名称或类型有误，请按工具说明填写。')
            for key in required:
                if key not in args and name != 'create_task':
                    raise ToolInputError(f'请填写必需参数 {key}。')
            value = call_tool(name, args)
            result = {'content': [{'type': 'text', 'text': json.dumps(value, ensure_ascii=False)}]}
        except (ValueError, OSError, agent_bridge.BridgeError) as exc:
            message = str(exc) if isinstance(exc, ToolInputError) else '无法完成操作，请刷新任务并检查输入后重试。'
            result = {'isError': True, 'content': [{'type': 'text', 'text': message}]}
    else:
        return error(-32601, '找不到此方法，请刷新工具列表后重试。', ident)
    return {'jsonrpc': '2.0', 'id': ident, 'result': result}


def material_size(path: Path) -> int:
    """Use the logical stream length, not the directory size on filtered volumes."""
    with path.open('rb') as stream:
        return stream.seek(0, 2)


def material_handoff(task, uploads, project):
    """Resolve the submission snapshot against staged and already imported files."""
    materials = []
    folders = [('staged', uploads)]
    if project:
        folders.insert(0, ('imported', project / 'sources'))
    for item in task.get('uploads', []):
        name = item['name']
        status, path = 'missing', None
        if name == Path(name).name:
            for state, folder in folders:
                candidate = folder / name
                try:
                    if candidate.is_file() and not candidate.is_symlink() and material_size(candidate) == item['size']:
                        status, path = state, str(candidate)
                        break
                except OSError:
                    continue
        materials.append(dict(item, path=path, status=status))
    return dict(materials=materials, uploads_dir=str(uploads), sources_dir=str(project / 'sources') if project else None,
                material_instructions='仅对 staged 路径执行 project_manager.py import-sources <project_dir> <paths...> --copy；'
                                      '复用 imported 文件，核对转换结果。missing 请先核对 sources 或询问用户，不要跳过。')


@lru_cache(maxsize=128)
def _slide_count(path, mtime_ns, size):
    from pptx import Presentation

    try:
        if not path.is_file() or path.is_symlink() or not path.stat().st_size:
            return 0
        slides = Presentation(str(path)).slides
        return len(slides) if all(slide.shapes is not None for slide in slides) else 0
    except Exception:
        # ZIP, XML and relationship errors can surface lazily while traversing slides.
        return 0


def _check_delivery(project, exports):
    outline = read_outline_view(project)
    _, state = outline_paths(project)
    if (outline['status'] != 'confirmed'
            or json.loads(state.read_text(encoding='utf-8')).get('outline_sha256') != outline['outline_sha256']):
        raise ToolInputError('请先提交大纲并等待用户确认，再完成任务。')
    svgs = list((project / 'svg_output').glob('*.svg'))
    threshold = state.stat().st_mtime_ns
    quality = project / 'validation' / 'svg_quality_report.json'
    if svgs or quality.exists():
        from svg_to_pptx.pptx_package.cli import _quality_gate_status, _quality_report_context, _svg_source_fingerprint

        try:
            report = _quality_report_context(project, _svg_source_fingerprint(svgs))
            passed = _quality_gate_status(report)[0] == 'passed'
        except (AttributeError, OSError, ValueError):
            passed = False
        if not passed:
            raise ToolInputError('请运行最终 SVG 质量检查（--canonical-authoring --stage final --json），修复问题后重新导出。')
        threshold = max(threshold, quality.stat().st_mtime_ns)
    if requires_visual_review(project):
        try:
            validate_visual_review(project, svgs)
            for svg in svgs:
                review = project / '.review' / f'{svg.stem}.json'
                threshold = max(threshold, review.stat().st_mtime_ns)
        except (ValueError, OSError) as exc:
            raise ToolInputError(f'请先完成逐页视觉复核并重新导出：{exc}') from exc
    valid = []
    for item in exports:
        path = project / 'exports' / item['name']
        try:
            stat = path.stat()
        except OSError:
            continue
        if stat.st_mtime_ns < threshold or path.is_symlink():
            continue
        count = _slide_count(path, stat.st_mtime_ns, stat.st_size)
        if count and count == outline['slide_count'] and (not svgs or count == len(svgs)):
            valid.append(item)
    if not valid:
        raise ToolInputError('请在项目 exports 目录重新导出可打开且页数与已确认大纲一致的 PPTX，再重试完成任务。')
    return valid


@lru_cache(maxsize=128)
def _validated_names(project, stamps, names):
    # The rail and detail poll repeatedly; reuse validation only for unchanged inputs.
    try:
        return frozenset(item['name'] for item in _check_delivery(project, [{'name': name} for name in names]))
    except (ValueError, OSError):
        return frozenset()


def delivery_exports(project, exports):
    """Hide stale or invalid artifacts from completed task views."""
    if not exports:
        return []
    names = tuple(sorted(item['name'] for item in exports))
    paths = [*outline_paths(project), project / 'validation' / 'svg_quality_report.json',
             *sorted((project / 'svg_output').glob('*.svg')), *(project / 'exports' / name for name in names)]
    paths.extend(project / name for name in GENERATE_MARKERS)
    if requires_visual_review(project):
        paths.extend((project / '.review').glob('*.json'))
        paths.extend((project / '.preview').glob('*.png'))
    stamps = []
    for path in paths:
        try:
            stat = path.stat()
            stamps.append((path, stat.st_mtime_ns, stat.st_size, path.is_symlink()))
        except FileNotFoundError:
            stamps.append((path, None))
        except OSError:
            return []
    valid = _validated_names(project, tuple(stamps), names)
    return [item for item in exports if item['name'] in valid]


OWNER_TOOLS = ('finish_task', 'report_progress', 'submit_outline', 'ask_user')


def mount(app, projects, lock, server, app_version):
    sessions = {}
    connection = app.extensions['xiaobai_connection'] = dict(last_initialize_at=None, last_tool_at=None, client_name=None)

    def run(name, args, session):
        base = request.host_url.rstrip('/')
        if name == 'workbench_status':
            if args.get('open_browser'):
                server._open_browser_async(base)
            return dict(running=True, url=base, port=urlsplit(base).port or 80, mcp_http_url=base + '/mcp',
                        repo_root=str(server._repo_root(projects)), task_count=server._count_tasks(server._tasks_dir(projects)))
        if name == 'list_tasks':
            return {'tasks': server._list_task_summaries(projects)}
        if name == 'list_examples':
            return {'examples': [dict(id=e['id'], title=e['title'], style=e['category'], canvas=e['canvas'],
                                      slide_count=len(e['pages']), preview_url=f"{base}/static/examples/{e['id']}/01.webp")
                                 for e in server._examples().values()]}
        if name == 'create_task':
            catalog = server._examples()
            if not isinstance(args.get('example_id'), str) or args['example_id'] not in catalog:
                raise ToolInputError(f"请先在 {base}/#/new 选择示例。可用编号： {', '.join(catalog)}")
            if 'topic' not in args:
                raise ToolInputError('请填写任务主题。')
            if args.get('submit', True) and not args['topic'].strip():
                raise ToolInputError('请填写主题后再提交。')
            task = server._create_task_record(projects, catalog[args['example_id']], args)
            if args.get('submit', True):
                server._submit_task_record(task, server._task_dir_path(projects, task['task_id']))
            return {'task_id': task['task_id']}

        tid = args['task_id']
        if not server.TASK_ID_RE.fullmatch(tid):
            raise ToolInputError('任务编号有误，请从工作台复制任务提示。')
        path = 'tasks/' + tid
        url = base + '/#/task/' + tid
        task_dir = server._task_dir_path(projects, tid)
        task = server._normalize_task(server._read_json_object(task_dir / server.TASK_FILE_NAME))
        runtime = server._runtime_index(projects).get(tid)
        project = Path(runtime['project_dir']) if runtime else None
        status = server._derived_state(task, runtime)
        if status == 'cancelled' and (name == 'claim_task' or name in OWNER_TOOLS):
            raise ToolInputError('任务已取消，请停止制作。')
        assignment = server._assignment_for(projects, tid) or {}
        if project and assignment.get('agent_id') == session and status == 'processing':
            heartbeat = agent_bridge.parse_iso(runtime['view'].get('heartbeat_at'))
            if heartbeat and (agent_bridge.utc_now() - heartbeat).total_seconds() >= agent_bridge.LEASE_TTL_SECONDS / 2:
                agent_bridge.beat(project)
        outline = None
        if name in ('get_task', 'get_outline_status', 'submit_outline'):
            outline = read_outline_view(project) if project else dict(status='missing', markdown='', pending_revision=None)
        if name == 'get_outline_status':
            return outline
        if name in OWNER_TOOLS and (assignment.get('agent_id') != session or not project or status != 'processing'):
            raise ToolInputError('请先通过 MCP 领取或重新领取此任务。')
        if name == 'finish_task':
            outcome = args.get('status', 'done')
            if outcome not in ('done', 'failed'):
                raise ToolInputError('请将完成状态设为 done 或 failed。')
            if outcome == 'done':
                _check_delivery(project, server._file_listing(project / 'exports', server._EXPORT_NAME_RE))
            if args.get('summary'):
                agent_bridge.say(project, args['summary'])
            if outcome == 'failed' and args.get('error'):
                agent_bridge.fail_run(project, 'task_failed', args['error'])
            agent_bridge.end_run(project, outcome)
            runtime = server._runtime_index(projects)[tid]
        if name in ('get_task', 'get_exports', 'finish_task'):
            progress = server._task_progress_payload(task, runtime)
            if status == 'done' or (name == 'finish_task' and outcome == 'done'):
                progress['exports'] = delivery_exports(project, progress['exports'])
            exports = [dict(item, url=f"{base}/api/{path}/exports/{quote(item['name'])}", preview_url=url + '/preview')
                       for item in progress['exports']]
            if name == 'get_exports':
                return {'exports': exports}
            if name == 'finish_task':
                return dict(runtime=progress['runtime'], exports=exports)
            return dict(task, status=status, assignment=assignment or None, runtime=progress['runtime'],
                        uploads_present=server._uploads_listing(task_dir), progress=progress, outline=outline,
                        inbox=progress['requests'], exports=exports)
        if name == 'claim_task':
            if not task.get('submitted_at') or status == 'done':
                raise ToolInputError('请选择已提交且尚未完成的任务。')
            if assignment.get('agent_id') != session and (assignment or project) and status not in ('failed', 'interrupted'):
                expiry = agent_bridge.parse_iso(runtime['view'].get('lease_expires_at')) if runtime else None
                if expiry:
                    seconds = max(1, int((expiry - agent_bridge.utc_now()).total_seconds()) + 1)
                    raise ToolInputError(f'请在原会话中继续。如果助手已退出，请在 {seconds} 秒后重新领取。')
                raise ToolInputError('已有助手在处理此任务，请在原会话中继续。')
            if not project:
                project = ProjectManager(projects).init_project(tid, task['params']['canvas'])
                agent_bridge.start_run(Path(project), task=tid, surface='web')
            elif status in ('failed', 'interrupted'):
                lease = agent_bridge.Paths(project).lease
                agent_bridge.start_run(project, task=tid, surface='web', resume=lease.is_file())
            server.write_json_atomic(server._assignments_dir(projects) / (tid + '.json'),
                                     dict(task_id=tid, agent_id=session, transport='mcp', phase='accepted'))
            return dict(project_dir=str(project), task_url=url,
                        **material_handoff(task, task_dir / server.UPLOADS_DIR_NAME, Path(project)))
        project = Path(project)
        if name == 'submit_outline':
            if outline['status'] == 'confirmed':
                raise ToolInputError('大纲已确认，请按已确认的大纲继续制作。')
            return dict(publish_outline(project, args['markdown']), task_url=url)
        if name == 'ask_user':
            if not args['question'].strip():
                raise ToolInputError('请填写需要用户回答的问题。')
            item = agent_bridge.open_request(project, kind='text', title=args['question'])
            return dict(request_id=item['id'], task_url=url)
        if not any(k in args for k in ('stage', 'done', 'message')):
            raise ToolInputError('请填写制作阶段、进度或说明。')
        if ('total' in args or 'unit' in args) and 'done' not in args:
            raise ToolInputError('填写总数或单位时，请同时填写完成数。')
        if 'done' in args and not 0 <= args['done'] <= args.get('total', args['done']):
            raise ToolInputError('完成数应在零和总数之间，请检查进度。')
        if 'stage' in args:
            agent_bridge.enter_stage(project, args['stage'])
        if 'done' in args:
            agent_bridge.set_progress(project, args['done'], args.get('total'), args.get('unit', 'page'))
        if 'message' in args:
            agent_bridge.say(project, args['message'])
        return server._runtime_summary(server._runtime_index(projects)[tid])

    @app.post('/mcp')
    def mcp():
        try:
            message = json.loads(request.get_data())
        except (UnicodeError, ValueError):
            return jsonify(error(-32700, '请求内容无法读取，请重新发送。')), 400
        session = request.headers.get('Mcp-Session-Id')
        initialize = isinstance(message, dict) and message.get('method') == 'initialize'
        if initialize:
            session = secrets.token_urlsafe(24)
        elif session and session not in sessions:
            return jsonify(error(-32000, '连接已过期，请重新连接 MCP。')), 404

        def invoke(name, args):
            if not session and (name == 'claim_task' or name in OWNER_TOOLS):
                raise ToolInputError('请重新连接 MCP 并使用返回的会话编号。')
            with lock:
                claim_id = hashlib.sha256(session.encode()).hexdigest() if session else None
                value = run(name, args, claim_id)
                if session in sessions:
                    connection.update(last_tool_at=time.time(), client_name=sessions[session])
                return value

        try:
            result = dispatch(message, invoke, app_version)
        except Exception:
            app.logger.exception('MCP dispatcher failed')
            ident = message.get('id') if isinstance(message, dict) else None
            return jsonify(error(-32603, '工作台暂时无法处理请求，请稍后重试。', ident)), 500
        if result is None:
            return '', 202
        response = jsonify(result)
        if initialize and 'result' in result:
            client = message.get('params', {}).get('clientInfo')
            name = client.get('name') if isinstance(client, dict) else None
            with lock:
                sessions[session] = name[:64] if isinstance(name, str) else None
                connection.update(last_initialize_at=time.time(), client_name=sessions[session])
            response.headers['Mcp-Session-Id'] = session
        return response
