#!/usr/bin/env python3
"""Regression checks for fail-closed release acceptance."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import release_acceptance as gate


class ReleaseAcceptanceTests(unittest.TestCase):
    def test_score_boundary_and_page_veto(self):
        record = dict(reviewer='Reviewer', rationale='Readability checked', production_trace='Session transcript',
                      human_approved=True, scores=dict(gate.LIMITS, content=5),
                      pages=[dict(visual='pass', editable=True, observation='Title readable')])
        self.assertEqual(gate._check_signoff(record, 1), 85)
        for change in [dict(scores=dict(gate.LIMITS, content=4)), dict(scores=dict(gate.LIMITS, story=16)),
                       dict(scores=dict(gate.LIMITS, story=True)), dict(human_approved=False), dict(pages=[]),
                       dict(pages=[dict(record['pages'][0], visual='fail')]),
                       dict(pages=[dict(record['pages'][0], editable=False)])]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                gate._check_signoff({**record, **change}, 1)

    @patch('builtins.print')
    def test_manifest_requires_distinct_tasks_and_decks(self, output):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / '.workbench' / 'release-v1.json'
            manifest.parent.mkdir()
            self.assertEqual(gate.main([tmp]), 1)
            manifest.write_text(json.dumps(dict.fromkeys(gate.SCENARIOS, 'same')), encoding='utf-8')
            self.assertEqual(gate.main([tmp]), 1)
            manifest.write_text(json.dumps({k: str(i) for i, k in enumerate(gate.SCENARIOS)}), encoding='utf-8')
            with patch.object(gate, '_check_case', return_value=('same', 90)):
                self.assertEqual(gate.main([tmp]), 1)
            with patch.object(gate, '_check_case', side_effect=[(k, 85) for k in gate.SCENARIOS]):
                self.assertEqual(gate.main([tmp]), 0)
