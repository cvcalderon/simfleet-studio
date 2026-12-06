import copy
import json
from pathlib import Path
import tempfile
import unittest
from simfleet_web.configuration import (S1, S2, S3, OPTIONS, normalize_config,
    validate_config, predefined_config, speed_to_config_value)
from simfleet_web.storage import Storage

FIXTURES = Path(__file__).parent / 'fixtures' / 'st02'
class EducationalConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.ex5 = json.loads((FIXTURES / 'config_EX5_S3_80s.json').read_text())

    def test_frozen_scenarios_validate_and_preserve_config(self):
        files = sorted(FIXTURES.glob('*.json'))
        self.assertEqual(len(files), 5)
        for file in files:
            with self.subTest(file=file.name), tempfile.TemporaryDirectory() as directory:
                original = json.loads(file.read_text())
                self.assertEqual([], validate_config(original))
                self.assertEqual(original, normalize_config(original))
                storage = Storage(Path(directory))
                p = storage.create_project('Test', original)
                self.assertEqual(original, storage.get_project(p['id'])['config'])
                run = storage.create_run(p['id'], original)
                self.assertEqual(original, json.loads((storage.run_dir(run['id'])/'config.json').read_text()))

    def test_catalog_and_predefined(self):
        self.assertEqual([S1, S2, S3], list(OPTIONS['fleetmanager_strategies'].values()))
        self.assertEqual([], validate_config(predefined_config()))

    def test_s3_valid_parameters(self):
        for time, work in ((0,0),(None,0),(None,3.5),(3.5,0),(1,9)):
            c=copy.deepcopy(self.ex5)
            c['fleets'][0]['optional']={'epsilon_time_s':time,'epsilon_workload_s':work}
            with self.subTest(time=time,work=work): self.assertEqual([],validate_config(c))

    def test_s3_invalid_parameters(self):
        for key in ('epsilon_time_s','epsilon_workload_s'):
            for value in (-1, True, '1', float('nan'), float('inf'), 10**500, []):
                c=copy.deepcopy(self.ex5); c['fleets'][0]['optional'][key]=value
                with self.subTest(key=key,value=value):
                    self.assertTrue(any(x['path'].endswith(key) for x in validate_config(c)))
            c=copy.deepcopy(self.ex5); del c['fleets'][0]['optional'][key]
            self.assertTrue(any(x['path'].endswith(key) for x in validate_config(c)))
        c=copy.deepcopy(self.ex5); c['fleets'][0]['optional']['epsilon_workload_s']=None
        self.assertTrue(validate_config(c))

    def test_s1_s2_reject_numeric_tolerances(self):
        for strategy in (S1,S2):
            c=copy.deepcopy(self.ex5); c['fleetmanager_strategy']=strategy
            self.assertTrue(validate_config(c))
            c['fleets'][0]['optional']={'epsilon_time_s':None,'epsilon_workload_s':None}
            self.assertEqual([],validate_config(c))
            del c['fleets'][0]['optional']; self.assertEqual([],validate_config(c))

    def test_invalid_fleet_settings(self):
        for change in (lambda c: c['fleets'].append(copy.deepcopy(c['fleets'][0])),
                       lambda c: c['fleets'][0].update(strategy=S1),
                       lambda c: c['fleets'][0].update(optional=[]),
                       lambda c: c['transports'][0]['optional'].update(educational_workload=False),
                       lambda c: c['transports'][0]['optional'].update(educational_workload=1),
                       lambda c: c['transports'][0]['optional'].update(fleet='other@localhost'),
                       lambda c: c.update(fleetmanager_strategy='legacy'),
                       lambda c: c['customers'][0].update(name=c['transports'][0]['name']),
                       lambda c: c['transports'][0].update(strategy='legacy'),
                       lambda c: c.update(mobility_metrics='legacy')):
            c=copy.deepcopy(self.ex5);change(c); self.assertTrue(validate_config(c))

    def test_fractional_times_and_speed(self):
        c=copy.deepcopy(self.ex5);c['max_time']=120.5*4.3;c['customers'][0]['delay']=21.5
        c['transports'][0]['speed']=speed_to_config_value(40)
        self.assertEqual([],validate_config(c)); self.assertEqual(c,normalize_config(c))
        self.assertEqual(558, c['transports'][0]['speed'])

    def test_numeric_rejections(self):
        for value in (True,'5',float('nan'),float('inf'),-1,10**500):
            for field in ('max_time','speed','delay'):
                c=copy.deepcopy(self.ex5)
                if field=='max_time':c[field]=value
                elif field=='speed':c['transports'][0][field]=value
                else:c['customers'][0][field]=value
                self.assertTrue(any(x['path'].endswith(field) for x in validate_config(c)))
        c=copy.deepcopy(self.ex5);c['max_time']=0;self.assertTrue(validate_config(c))
        c=copy.deepcopy(self.ex5);c['transports'][0]['speed']=0;self.assertTrue(validate_config(c))
        c=copy.deepcopy(self.ex5);c['customers'][0]['delay']=0;self.assertEqual([],validate_config(c))
