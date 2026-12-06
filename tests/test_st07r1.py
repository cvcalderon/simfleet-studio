"""Audit the supplied staggered preset and the final presentation changes."""
import copy, json, tempfile, unittest, zipfile, statistics, math
from pathlib import Path
from simfleet_web.configuration import predefined_config, validate_config, S1, S2, S3, TRANSPORT_TYPES
from simfleet_web.educational_results import load_results, FILES
from simfleet_web.api import create_app
from simfleet_web.results import build_results_workbook
from openpyxl import load_workbook
from io import BytesIO

FIX=Path(__file__).parent/'fixtures'/'st07r1'

def read_proposal(i):
    with zipfile.ZipFile(FIX/f'config_predefined_propose_{i}.zip') as z:
        c=json.loads(z.read(next(n for n in z.namelist() if n.startswith('config'))))
        return c, {n:z.read(n) for n in FILES.values()}

class ST07R1Tests(unittest.TestCase):
    def test_presets_and_real_evidence(self):
        configs=[]
        for i in (1,2):
            c,data=read_proposal(i); configs.append(c)
            self.assertEqual([],validate_config(c))
            with tempfile.TemporaryDirectory() as tmp:
                rd=Path(tmp); (rd/'config.json').write_text(json.dumps(c))
                for n,b in data.items(): (rd/n).write_bytes(b)
                (rd/'status.json').write_text(json.dumps({'id':rd.name,'status':'completed'}))
                r=load_results(rd,'completed',require_config=True)
                self.assertEqual('valid',r['state'],r['warnings']); self.assertTrue(r['comparison_ready'])
                self.assertEqual(6,r['model']['kpis']['completed_customer_count'])
                fm=json.loads(data[FILES['fleetmanager']]); samples=fm['tradeoff_samples']
                self.assertEqual(3,len(samples)); self.assertEqual(6,fm['decision_metrics']['multiple_candidate_count'])
                for key,col in [('additional_time_s','additional_time'),('workload_difference_s','workload_difference')]:
                    self.assertAlmostEqual(statistics.mean(x[key] for x in samples)/60,r['model']['tolerance_references'][col]['mean_min'])
                wb=load_workbook(BytesIO(build_results_workbook(rd))); self.assertEqual('0.00',wb['Summary']['B20'].number_format)
                self.assertAlmostEqual(wb['Summary']['B20'].value,r['model']['kpis']['total_workload_min'])
                self.assertEqual(data,{n:(rd/n).read_bytes() for n in data})
        self.assertEqual(S1,configs[0]['fleetmanager_strategy']); self.assertEqual(S2,configs[1]['fleetmanager_strategy'])
        self.assertEqual(dict(configs[0],fleetmanager_strategy=S2),configs[1])
    def test_adapted_preset_uses_original_truck_catalogue(self):
        historical, _ = read_proposal(1)
        expected = copy.deepcopy(historical)
        for transport in expected['transports']:
            self.assertEqual(830, transport['speed'])
            transport['speed'] = 698
        actual = predefined_config()
        self.assertEqual(expected, actual)
        self.assertEqual([], validate_config(actual))
        self.assertEqual(698, TRANSPORT_TYPES['truck']['default_speed'])
        self.assertTrue(all(type(t['speed']) is int for t in actual['transports']))

    def test_historical_results_cannot_certify_new_speed(self):
        _, data = read_proposal(1)
        with tempfile.TemporaryDirectory() as tmp:
            rd = Path(tmp)
            (rd/'config.json').write_text(json.dumps(predefined_config()))
            for n, b in data.items():
                (rd/n).write_bytes(b)
            (rd/'status.json').write_text(json.dumps({'id':rd.name,'status':'completed'}))
            result = load_results(rd,'completed',require_config=True)
            self.assertEqual('invalid',result['state'])
            self.assertTrue(any('speed mismatch' in w for w in result['warnings']),result['warnings'])

    def test_generator_catalog(self):
        for key,values,default in [('truck',[558,698,1116,1674],698),('taxi',[558,698,1116,1674],698),('bike',[140,209,279],209),('delivery',[70,140],70)]:
            self.assertEqual(values,list(TRANSPORT_TYPES[key]['speeds'].values())); self.assertEqual(default,TRANSPORT_TYPES[key]['default_speed'])
            self.assertTrue(all(type(v) is int for v in values))
    def test_template_does_not_overwrite_existing_projects(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=create_app(Path(tmp)); storage=app.state.storage
            old=predefined_config();old['simulation_name']='saved work'; old['max_time']=999
            p=storage.create_project('Predefined Valencia scenario',old)
            run=storage.create_run(p['id'],old); rid=run['id']
            original=storage.get_project(p['id']); original_run=storage.get_run(rid)
            bootstrap=next(r.endpoint for r in app.routes if getattr(r,'path',None)=='/api/bootstrap')
            template=next(r.endpoint for r in app.routes if getattr(r,'path',None)=='/api/projects/predefined')
            self.assertEqual(predefined_config(),bootstrap()['predefined_config'])
            a=template(); b=template();self.assertEqual(a['id'],b['id']);self.assertEqual(a['name'],b['name'])
            self.assertEqual(predefined_config(),a['config']); self.assertEqual(original,storage.get_project(p['id'])); self.assertEqual(original_run,storage.get_run(rid))
            self.assertEqual('predefined', b['kind'])

    def test_predefined_endpoint_does_not_reset_saved_scenario(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(Path(tmp)); storage = app.state.storage
            template = next(r.endpoint for r in app.routes if getattr(r, 'path', None) == '/api/projects/predefined')
            first = template()
            old = predefined_config(); old['fleetmanager_strategy'] = 'old.policy'
            storage.update_project(first['id'], first['name'], old)
            run = storage.create_run(first['id'], old)
            before = storage.get_run(run['id'])
            updated = template()
            self.assertEqual(first['id'], updated['id'])
            self.assertEqual(old, updated['config'])
            self.assertEqual(before, storage.get_run(run['id']))
            self.assertEqual(old, storage._read_json(storage.run_dir(run['id']) / 'config.json'))
