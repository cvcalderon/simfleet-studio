"""Cross-channel identity regression, using immutable F06 evidence."""
import json
import tempfile
import unittest
from pathlib import Path
from fastapi import HTTPException
from simfleet_web.api import create_app
from tests.test_st03 import FIX, config_for, unpack

class ST07Tests(unittest.TestCase):
    def test_all_channels_reject_mismatched_status_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(Path(tmp))
            storage = app.state.storage
            run = storage.create_run(None, json.loads(config_for('EX5').read_text()))
            rid = run['id']; rd = storage.run_dir(rid)
            unpack(FIX/'EX5/RUN_01.zip', rd)
            storage.update_run(rid, status='completed')
            endpoints = [next(r.endpoint for r in app.routes if getattr(r, 'path', None) == '/api/runs/{run_id}/'+suffix) for suffix in ('results','download','download/zip')]
            self.assertEqual(endpoints[0](rid)['results']['state'], 'valid')
            self.assertEqual(endpoints[1](rid).status_code, 200)
            self.assertEqual(endpoints[2](rid).status_code, 200)
            p = rd/'status.json'; status = json.loads(p.read_text())
            for bad in ('other_run', None):
                broken = dict(status, id=bad)
                if bad is None: del broken['id']
                p.write_text(json.dumps(broken))
                for endpoint in endpoints:
                    with self.subTest(bad=bad, endpoint=endpoint.__name__):
                        with self.assertRaises(HTTPException) as exc: endpoint(rid)
                        self.assertEqual(exc.exception.status_code, 409)
            p.write_text(json.dumps(status))
            self.assertEqual(endpoints[0](rid)['results']['state'], 'valid')
