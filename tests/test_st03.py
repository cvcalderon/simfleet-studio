"""Regression tests using the actual frozen evidence, not new SPADE runs."""
import hashlib
import json
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from fastapi import HTTPException
from simfleet_web.api import create_app
from simfleet_web.educational_results import FILES, load_results

FIX = Path(__file__).parent / 'fixtures' / 'st03'
CONFIG = Path(__file__).parent / 'fixtures' / 'st02'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def config_for(ex):
    return next(p for p in CONFIG.glob('*.json') if ex in p.name)


def unpack(path, dest):
    with zipfile.ZipFile(path) as archive:
        for name in FILES.values():
            (dest / name).write_bytes(archive.read(name))


class ST03Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.run = Path(self.tmp.name)
        unpack(FIX/'EX5/RUN_01.zip', self.run)
        shutil.copyfile(config_for('EX5'), self.run/'config.json')

    def read(self, name):
        return json.loads((self.run/FILES[name]).read_text(encoding='utf-8'))

    def mutate(self, name, transform):
        p = self.run/FILES[name]
        v = self.read(name)
        transform(v)
        p.write_text(json.dumps(v), encoding='utf-8')

    def result(self, status='completed', config=True):
        return load_results(self.run, status, require_config=config)

    def test_15_real_runs_and_exact_conversions(self):
        for archive in sorted(FIX.glob('EX*/*.zip')):
            with self.subTest(archive=archive):
                unpack(archive, self.run)
                shutil.copyfile(config_for(archive.parent.name), self.run/'config.json')
                before = {f: digest(self.run/f) for f in [*FILES.values(), 'config.json']}
                r = self.result()
                self.assertEqual('valid', r['state'], r['warnings'])
                self.assertTrue(r['comparison_ready'])
                m = r['model']; s = self.read('summary'); k = s['kpis']; mk = m['kpis']
                self.assertEqual(6, mk['completed_customer_count'])
                self.assertEqual(100, mk['completion_rate_percent'])
                for old, new, div in [('mean_estimated_pickup_time_s','mean_estimated_pickup_time_min',60),
                    ('mean_waiting_time_observed_s','mean_waiting_time_equiv_min',4.3),
                    ('mean_total_time_observed_s','mean_total_time_equiv_min',4.3),
                    ('total_workload_s','total_workload_min',60), ('workload_range_s','workload_range_min',60),
                    ('total_distance_m','total_distance_km',1000), ('empty_distance_m','empty_distance_km',1000)]:
                    self.assertAlmostEqual(k[old]/div, mk[new], places=12)
                for key in ('epsilon_time_s','epsilon_workload_s'):
                    self.assertEqual(s['run_context'][key], m['context'][key])
                for old, new in zip(s['workload_evolution'], m['workload_evolution']):
                    self.assertEqual(old['kind'],new['kind'])
                    self.assertEqual(old['completed_count'],new['completed_count'])
                    self.assertAlmostEqual(old['timestamp_s']/4.3, new['timestamp_sim_min'])
                    for tid,w in old['workload_by_transport_s'].items():
                        self.assertAlmostEqual(w/60,new['workload_by_transport_min'][tid])
                raw_t=self.read('transports')['TaxiAgent']
                for row in m['transport_statistics']:
                    for dimension in ('estimated_pickup_time','observed_workload'):
                        old=raw_t[row['transport_id']][dimension]; new=row[dimension]
                        self.assertEqual(old['count'],new['count'])
                        for stat in ('mean','median','min','max'):
                            self.assertAlmostEqual(old[stat+'_s']/60,new[stat+'_min'])
                for dimension in ('additional_time','workload_difference'):
                    old=s['tolerance_references'][dimension]; new=m['tolerance_references'][dimension]
                    self.assertEqual(old['count'],new['count'])
                    for stat in ('mean','median','min','max'):
                        if old[stat+'_s'] is None: self.assertIsNone(new[stat+'_min'])
                        else: self.assertAlmostEqual(old[stat+'_s']/60,new[stat+'_min'])
                self.assertEqual(before,{f: digest(self.run/f) for f in before})

    def test_pilot_without_tradeoffs(self):
        (self.run/'config.json').unlink();unpack(FIX/'PILOTO_A.zip',self.run)
        r=self.result(config=False);self.assertEqual('valid',r['state'],r['warnings'])
        ref=r['model']['tolerance_references'];self.assertEqual(0,ref['strict_tradeoff_count'])
        self.assertIsNone(ref['additional_time']['mean_min']);self.assertIsNone(ref['workload_difference']['min_min'])

    def test_fixture_incomplete_final_point(self):
        (self.run/'config.json').unlink();unpack(FIX/'FIXTURE.zip',self.run)
        r=self.result(config=False);self.assertEqual('incomplete',r['state'],r['warnings']);self.assertFalse(r['comparison_ready'])
        m=r['model']; self.assertEqual(2,m['kpis']['completed_customer_count']);self.assertEqual(3,m['kpis']['configured_customer_count'])
        self.assertAlmostEqual(18,m['kpis']['total_workload_min'])
        self.assertEqual([0,1,2,2],[p['completed_count'] for p in m['workload_evolution']]);self.assertEqual('End',m['workload_evolution'][-1]['label'])
        c=next(c for c in m['customers'] if c['customer_id']=='C3');self.assertIsNone(c['waiting_time_equiv_min']);self.assertEqual('not_started',c['status'])

    def test_missing_each_file(self):
        for name in FILES.values():
            with self.subTest(name=name):
                p=self.run/name;data=p.read_bytes();p.unlink()
                r=self.result();self.assertEqual('unavailable',r['state']);self.assertEqual([name],r['missing_files']);self.assertIsNone(r['model']);p.write_bytes(data)

    def test_running_is_pending_even_with_files(self):
        for status in ('starting','running','stopping'):
            r=self.result(status);self.assertEqual('pending',r['state']);self.assertIsNone(r['model'])

    def test_failed_stopped_have_uncertified_results(self):
        for status in ('failed','stopped'):
            r=self.result(status);self.assertEqual('incomplete',r['state']);self.assertFalse(r['comparison_ready']);self.assertIsNotNone(r['model'])

    def test_bad_version(self):
        self.mutate('events',lambda d:d.update(schema_version='2.0'));self.assertEqual('invalid',self.result()['state'])

    def test_mixed_run(self):
        with zipfile.ZipFile(FIX/'EX5/RUN_02.zip') as z: (self.run/FILES['events']).write_bytes(z.read(FILES['events']))
        self.assertEqual('invalid',self.result()['state'])

    def test_bad_unit(self):
        self.mutate('summary',lambda d:d['units'].update(observed_time='nominal_seconds'));self.assertEqual('invalid',self.result()['state'])

    def test_bad_time_scale(self):
        for key in FILES:self.mutate(key,lambda d:d['run_context'].update(time_scale=1))
        self.assertEqual('invalid',self.result()['state'])

    def test_nonfinite_and_duplicate(self):
        p=self.run/FILES['events'];original=p.read_bytes()
        for invalid in ('{"x":NaN}', '{"x":1e999}', '{"x":1,"x":2}', '{', '[]'):
            p.write_text(invalid); self.assertEqual('invalid',self.result()['state'])
        p.write_bytes(original)

    def test_invalid_numeric_kpi(self):
        for v in (True,-1,'120'):
            self.mutate('summary',lambda d:d['kpis'].update(total_workload_s=v));self.assertEqual('invalid',self.result()['state'])

    def test_inconsistent_core(self):
        self.mutate('summary',lambda d:d['quality'].update(statistics_consistent=False));r=self.result();self.assertEqual('inconsistent',r['state']);self.assertIsNone(r['model'])

    def test_incomplete_core_preserves_data(self):
        self.mutate('summary',lambda d:d['quality'].update(data_complete=False));r=self.result();self.assertEqual('incomplete',r['state']);self.assertIsNotNone(r['model'])

    def test_missing_transport_count_is_not_zero(self):
        self.mutate('transports',lambda d:next(iter(d['TaxiAgent'].values())).update(completed_services=None))
        self.mutate('summary',lambda d:d['quality'].update(data_complete=False))
        r=self.result();self.assertEqual('incomplete',r['state'],r['warnings']);self.assertIsNone(r['model']['transports'][0]['completed_services'])

    def test_invalid_coverage(self):
        self.mutate('summary',lambda d:d['coverage']['K02'].update(valid_count=7));self.assertEqual('invalid',self.result()['state'])

    def test_mismatching_config(self):
        p=self.run/'config.json'; d=json.loads(p.read_text());d['fleets'][0]['optional']['epsilon_time_s']+=.001;p.write_text(json.dumps(d));self.assertEqual('invalid',self.result()['state'])

    def test_mismatching_config_position(self):
        p=self.run/'config.json'; d=json.loads(p.read_text());d['transports'][0]['position'][0]+=.01;p.write_text(json.dumps(d));self.assertEqual('invalid',self.result()['state'])

    def test_wrong_g01(self):
        self.mutate('summary',lambda d:d['workload_evolution'][-1]['workload_by_transport_s'].update({'transport1@localhost':1}));self.assertEqual('invalid',self.result()['state'])

    def test_wrong_g02_population(self):
        self.mutate('transports',lambda d:next(iter(d['TaxiAgent'].values()))['observed_workload'].update(count=1));self.assertEqual('invalid',self.result()['state'])

    def test_inactive_transport_still_candidate(self):
        unpack(FIX/'EX1/RUN_01.zip',self.run);shutil.copyfile(config_for('EX1'),self.run/'config.json');r=self.result();m=r['model']
        self.assertEqual(0,m['transports'][1]['workload_min']);self.assertEqual(6,m['transport_statistics'][1]['estimated_pickup_time']['count'])

    def test_api_contract_and_export(self):
        app=create_app(self.run/'studio-data');storage=app.state.storage
        config=json.loads((self.run/'config.json').read_text());run=storage.create_run(None,config);rd=storage.run_dir(run['id'])
        unpack(FIX/'EX5/RUN_01.zip',rd);storage.update_run(run['id'],status='completed')
        endpoint=lambda path:next(r.endpoint for r in app.routes if getattr(r,'path',None)==path)
        response=endpoint('/api/runs/{run_id}/results')(run['id']);self.assertEqual('valid',response['results']['state'])
        self.assertEqual(run['id'],response['results']['studio_run_id']);self.assertNotEqual(run['id'],response['results']['model']['context']['core_run_id'])
        self.assertNotIn('events',response['results']['model'])
        download=endpoint('/api/runs/{run_id}/download')(run['id'])
        self.assertEqual(200,download.status_code)
        self.assertTrue(download.body.startswith(b'PK'))
        with self.assertRaises(HTTPException) as exc: endpoint('/api/runs/{run_id}/results')('missing')
        self.assertEqual(404,exc.exception.status_code)

if __name__=='__main__': unittest.main()
