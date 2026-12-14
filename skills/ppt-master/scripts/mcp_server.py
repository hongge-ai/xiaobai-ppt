#!/usr/bin/env python3
"""Xiaobai PPT - MCP stdio transport for the repository Workbench.

Usage: uv run python scripts/mcp_server.py
"""

import argparse
import json
import logging
import sys
import urllib.error
import urllib.request
from pathlib import Path

from workbench import server
from workbench.mcp_protocol import error


def endpoint(projects):
    lock = server._read_lock(server._workbench_dir(projects) / server.LOCK_FILE_NAME)
    if lock and server._process_alive(server._lock_pid(lock)):
        try:
            base = server._server_url(server._validate_port(lock.get('port')))
            with urllib.request.urlopen(base + '/api/health', timeout=3) as response:
                info = json.load(response)
            if (isinstance(info, dict) and info.get('projects_root') == str(projects)
                    and info.get('pid') == server._lock_pid(lock)):
                return base + '/mcp'
        except (OSError, ValueError):
            pass
    _, port, _ = server._launch_background_server(
        projects, preferred_port=server.DEFAULT_PORT, exact_port=False, idle_timeout=0, open_browser=False)
    return server._server_url(port, '/mcp')


def post(url, line, headers):
    req = urllib.request.Request(url, data=line, headers=headers)
    try:
        return urllib.request.urlopen(req, timeout=60)
    except urllib.error.HTTPError as exc:
        return exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--projects-root', type=Path, default=server.DEFAULT_PROJECTS_ROOT)
    args = parser.parse_args()
    logging.basicConfig(stream=sys.stderr, level=logging.INFO)
    projects = args.projects_root.resolve()
    url = endpoint(projects)
    session = None
    initialize = None
    for line in sys.stdin.buffer:
        if not line.strip():
            continue
        ident = None
        try:
            message = json.loads(line)
            if isinstance(message, dict):
                ident = message.get('id')
            headers = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream'}
            if session:
                headers['Mcp-Session-Id'] = session
            method = message.get('method') if isinstance(message, dict) else None
            try:
                response = post(url, line, headers)
            except OSError:
                url = endpoint(projects)
                params = message.get('params') if isinstance(message, dict) else None
                safe_read = (method == 'tools/call' and isinstance(params, dict)
                             and params.get('name') in ('list_tasks', 'list_examples', 'get_task',
                                                        'get_exports', 'get_outline_status', 'workbench_status'))
                if method not in ('initialize', 'ping', 'tools/list') and not safe_read:
                    # The daemon may have applied a write before the connection broke.
                    raise
                response = post(url, line, headers)
            if response.status == 404 and session and initialize:
                # Only the dispatcher's explicit pre-dispatch rejection permits replaying a write.
                with response:
                    rejected = json.load(response)
                if isinstance(rejected, dict) and rejected.get('error', {}).get('code') == -32000:
                    headers.pop('Mcp-Session-Id')
                    with post(url, initialize, headers) as handshake:
                        session = handshake.headers.get('Mcp-Session-Id')
                        if not session:
                            raise OSError('Workbench did not renew the MCP session')
                    headers['Mcp-Session-Id'] = session
                    response = post(url, line, headers)
                else:
                    print(json.dumps(rejected), flush=True)
                    continue
            with response:
                if response.status == 202:
                    continue
                result = json.load(response)
                if method == 'initialize' and response.headers.get('Mcp-Session-Id'):
                    session = response.headers['Mcp-Session-Id']
                    initialize = line
                if isinstance(result, dict) and 'error' in result:
                    result['id'] = ident
        except (UnicodeError, ValueError):
            result = error(-32700, 'Parse error')
        except OSError as exc:
            logging.error('Workbench connection failed: %s', exc)
            result = error(-32603, 'Workbench unavailable', ident)
        print(json.dumps(result, allow_nan=False), flush=True)


if __name__ == '__main__':
    main()
