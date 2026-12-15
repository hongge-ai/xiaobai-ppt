#!/usr/bin/env python3
"""PPT Master - Verify local v1 release evidence before tagging or publishing.

Usage: python release_acceptance.py [projects_root]
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

from PIL import Image
from pptx import Presentation

from console_encoding import configure_utf8_stdio
from workbench import mcp_protocol, server

SCENARIOS = ('report', 'proposal', 'digest', 'lesson', 'brand')
LIMITS = {'content': 20, 'story': 15, 'layout': 20, 'imagery': 15,
          'visualization': 10, 'consistency': 10, 'typography': 10}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _check_signoff(record, count):
    _require(isinstance(record, dict), 'missing sign-off')
    for field in ('reviewer', 'rationale', 'production_trace'):
        value = record.get(field)
        _require(isinstance(value, str) and value.strip(), f'missing {field}')
    _require(record.get('human_approved') is True, 'human approval required')
    scores = record.get('scores')
    _require(isinstance(scores, dict) and scores.keys() == LIMITS.keys(), 'seven scores required')
    for key, limit in LIMITS.items():
        _require(type(scores[key]) is int and 0 <= scores[key] <= limit, f'invalid {key} score')
    total = sum(scores.values())
    _require(total >= 85, f'{total}/100 below 85')
    pages = record.get('pages')
    _require(isinstance(pages, list) and len(pages) == count, 'incomplete PowerPoint review')
    for index, page in enumerate(pages, 1):
        _require(isinstance(page, dict) and page.get('editable') is True and page.get('visual') == 'pass'
                 and isinstance(page.get('observation'), str) and page['observation'].strip(),
                 f'page {index}: unresolved visual or editability review')
    return total


def _check_case(root, runtime, case, tid):
    _require(isinstance(tid, str) and server.TASK_ID_RE.fullmatch(tid), 'missing task ID')
    entry = runtime.get(tid)
    _require(entry and server._assignment_for(root, tid), 'missing MCP run')
    task = server._read_json_object(server._task_file_path(root, tid))
    _require(task.get('task_id') == tid and server._derived_state(task, entry) == 'done', 'task not delivered')
    project = Path(entry['project_dir'])
    for name in ('design_spec.md', 'spec_lock.md', 'validation/workflow.log'):
        _require((project / name).read_bytes().strip(), f'empty {name}')
    _require(any(p.stat().st_size for p in (project / 'sources').glob('*.md') if p.is_file()), 'missing source')
    folder = project / 'validation' / 'release'
    record = json.loads((folder / 'signoff.json').read_text(encoding='utf-8-sig'))
    _require(isinstance(record, dict) and record.get('scenario') == case and record.get('task_id') == tid,
             'sign-off not bound to scenario and task')
    exports = server._file_listing(project / 'exports', server._EXPORT_NAME_RE)
    valid = mcp_protocol.delivery_exports(project, exports)
    paths = [project / 'exports' / item['name'] for item in valid if item['name'] == record.get('file')]
    _require(len(paths) == 1 and _digest(paths[0]) == record.get('sha256'), 'missing or changed delivery')
    deck = Presentation(str(paths[0]))
    count = len(deck.slides)
    _require(case != 'digest' or 10 <= count <= 15, 'digest requires 10–15 pages')
    score = _check_signoff(record, count)
    for index, page in enumerate(record['pages'], 1):
        png = folder / f'{index:02}.png'
        _require(_digest(png) == page.get('png_sha256'), f'page {index}: changed PowerPoint render')
        with Image.open(png) as image:
            _require(image.format == 'PNG' and image.convert('RGB').getcolors(1) is None,
                     f'page {index}: invalid or blank PowerPoint render')
    return record['sha256'], score


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('projects_root', nargs='?', type=Path, default=Path(__file__).resolve().parents[3] / 'projects')
    root = parser.parse_args(argv).projects_root.resolve()
    manifest = root / '.workbench' / 'release-v1.json'
    try:
        tasks = json.loads(manifest.read_text(encoding='utf-8-sig'))
        _require(isinstance(tasks, dict) and tasks.keys() == set(SCENARIOS), 'five scenario IDs required')
        _require(all(isinstance(t, str) for t in tasks.values()) and len(set(tasks.values())) == 5,
                 'five distinct tasks required')
        runtime = server._runtime_index(root)
    except (ValueError, OSError) as exc:
        print(f'M3 BLOCKED: {exc}', file=sys.stderr)
        return 1
    hashes = set()
    for case in SCENARIOS:
        try:
            digest, score = _check_case(root, runtime, case, tasks[case])
            _require(digest not in hashes, 'duplicate deck')
            hashes.add(digest)
            print(f'{case}: {score}/100')
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(f'{case} BLOCKED: {exc}', file=sys.stderr)
    if len(hashes) != len(SCENARIOS):
        return 1
    print('M3: five reviewed deliveries verified')
    return 0


if __name__ == '__main__':
    configure_utf8_stdio()
    raise SystemExit(main())
