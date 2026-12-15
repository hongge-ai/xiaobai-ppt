#!/usr/bin/env python3
"""Exercise the Generate visual gate at export and delivery."""

import hashlib
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

from svg_to_pptx.pptx_package import cli
from visual_review import validate_visual_review
from workbench import mcp_protocol as mcp


def write_reviewed_slide(root: Path):
    for folder in ('.preview', '.review', 'svg_output', 'validation'):
        (root / folder).mkdir(exist_ok=True)
    svg = root / 'svg_output' / '01.svg'
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 100">'
                        '<rect width="80" height="100" fill="#000000"/></svg>', encoding='utf-8')
    png = root / '.preview' / '01.png'
    image = Image.new('RGB', (160, 100), 'white')
    image.paste('black', (0, 0, 80, 100))
    image.save(png)
    report = root / '.review' / '01.json'
    row = dict(page='01.svg', status='ok', findings=[], needs_human_items=[], untouched_concerns=[],
                    svg_sha256=hashlib.sha256(svg.read_bytes()).hexdigest(),
                    png_sha256=hashlib.sha256(png.read_bytes()).hexdigest(),
                    design_intent_check=dict(render_delivers=True, note='Equal halves separate the comparison.'))
    report.write_text(json.dumps(row), encoding='utf-8')
    quality = {'schema': 'ppt-master.svg-quality-report.v1', 'stage': 'final',
               'source_fingerprint': cli._svg_source_fingerprint([svg]),
               'categories': {'blocking': {'count': 0}}}
    (root / 'validation' / 'svg_quality_report.json').write_text(json.dumps(quality), encoding='utf-8')
    return svg, png, report, row


class VisualReviewTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(directory.cleanup)
        self.root = root = Path(directory.name)
        (root / 'exports').mkdir()
        (root / 'design_spec.md').touch()
        (root / 'spec_lock.md').write_text(
            '# Execution Lock\n## canvas\n- viewBox: 0 0 160 100\n'
            '## colors\n- bg: #FFFFFF\n- text: #000000\n- primary: #123456\n'
            '## typography\n- font_family: Arial\n- title_family: Arial\n- body_family: Arial\n- title: 40\n- body: 24\n## pptx_structure\n- mode: flat\n',
            encoding='utf-8')
        self.svg, self.png, self.report, self.row = write_reviewed_slide(root)

    def test_each_page_and_both_hashes_required(self):
        validate_visual_review(self.root, [self.svg])
        second = self.svg.with_name('02.svg')
        second.write_bytes(self.svg.read_bytes())
        with self.assertRaisesRegex(ValueError, '02.svg'):
            validate_visual_review(self.root, [self.svg, second])
        for path in (self.svg, self.png):
            data = path.read_bytes()
            path.write_bytes(data + b' ')
            with self.assertRaisesRegex(ValueError, 'stale'):
                validate_visual_review(self.root, [self.svg])
            path.write_bytes(data)

    def test_unresolved_or_blank_evidence(self):
        for change in [dict(status='needs_human'), dict(findings=[{}]), dict(needs_human_items=[{}]),
                       dict(untouched_concerns=[{}]), dict(design_intent_check={'render_delivers': False})]:
            self.report.write_text(json.dumps(self.row | change), encoding='utf-8')
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_visual_review(self.root, [self.svg])
        Image.new('RGB', (160, 100)).save(self.png)
        self.row['png_sha256'] = hashlib.sha256(self.png.read_bytes()).hexdigest()
        self.report.write_text(json.dumps(self.row), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'blank'):
            validate_visual_review(self.root, [self.svg])

    def test_export_requires_review_after_quality_pass(self):
        self.report.unlink()
        (self.root / 'design_spec.md').unlink()
        for name in ('design_spec.md', 'example_reference.json', 'template_install.json'):
            with self.subTest(marker=name):
                marker = self.root / name
                marker.touch()
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as errors:
                    self.assertEqual(cli.main([str(self.root), '--no-notes']), 1)
                self.assertIn('visual review', errors.getvalue())
                self.assertFalse(list((self.root / 'exports').glob('*.pptx')))
                marker.unlink()

    def test_delivery_rechecks_cached_review(self):
        state = self.root / 'outline.json'
        state.write_text('{"outline_sha256":"abc"}', encoding='utf-8')
        (self.root / 'exports' / 'deck.pptx').touch()
        exports = [{'name': 'deck.pptx'}]
        outline = dict(status='confirmed', outline_sha256='abc', slide_count=1)
        with (patch.object(mcp, 'outline_paths', return_value=(state, state)),
              patch.object(mcp, 'read_outline_view', return_value=outline),
              patch.object(mcp, '_slide_count', return_value=1)):
            self.assertEqual(mcp.delivery_exports(self.root, exports), exports)
            self.report.unlink()
            self.assertFalse(mcp.delivery_exports(self.root, exports))
            with self.assertRaises(mcp.ToolInputError):
                mcp._check_delivery(self.root, exports)
