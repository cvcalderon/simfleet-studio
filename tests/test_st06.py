"""ST06 archive regression: real core outputs, no new simulation."""
import hashlib
import io
import json
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from fastapi import HTTPException
from simfleet_web.api import create_app
from simfleet_web.educational_results import FILES, load_results
from simfleet_web.results_archive import build_results_archive, ArchiveUnavailable
from tests.test_st03 import FIX, config_for, unpack, digest
from tests.test_st04 import ST04Tests
from openpyxl import load_workbook

# Import only the verification method, not the other TestCase into discovery.
verify_workbook = ST04Tests.verify
cell_equal = ST04Tests.cell_equal
del ST04Tests


class ST06Tests(unittest.TestCase):
    cell_equal = cell_equal
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup); self.root = Path(tmp.name)
    def prepare(self, ex='EX5', run='RUN_01', status='completed'):
        rd = self.root/(ex+'_'+run); rd.mkdir(exist_ok=True)
        unpack(FIX/ex/(run+'.zip'), rd); shutil.copyfile(config_for(ex), rd/'config.json')
        (rd/'status.json').write_text(json.dumps({'id':rd.name,'status':status,'scenario_name':ex,'project_name':'Test','error':'local diagnostic'}))
        return rd
    def change(self, path, fn):
        data=json.loads(path.read_text()); fn(data); path.write_text(json.dumps(data))
    def archive(self, rd):
        return zipfile.ZipFile(io.BytesIO(build_results_archive(rd)))
    def test_all_15_real_runs_and_excel(self):
        for source in sorted(FIX.glob('EX*/*.zip')):
            with self.subTest(source=source.name, ex=source.parent.name):
                rd=self.prepare(source.parent.name,source.stem)
                before={p.name:digest(p) for p in rd.iterdir()}
                with self.archive(rd) as z:
                    self.assertIsNone(z.testzip())
                    expected={'results.xlsx',*(f'research_data/{name}' for name in (*FILES.values(),'config.json','status.json','README.txt','SHA256SUMS.txt'))}
                    self.assertEqual([name for name in z.namelist() if '/' not in name], ['results.xlsx'])
                    self.assertEqual(set(z.namelist()),expected); self.assertEqual(len(z.namelist()),10)
                    for name in FILES.values(): self.assertEqual(z.read('research_data/'+name),(rd/name).read_bytes())
                    manifest=dict((n,h) for h,n in (line.split('  ',1) for line in z.read('research_data/SHA256SUMS.txt').decode().splitlines()))
                    self.assertEqual(set(manifest),expected-{'research_data/SHA256SUMS.txt'})
                    for name, h in manifest.items(): self.assertEqual(hashlib.sha256(z.read(name)).hexdigest(),h)
                    sanitized=json.loads(z.read('research_data/config.json')); original=json.loads((rd/'config.json').read_text())
                    def drop(v):
                        if isinstance(v,dict):return {k:drop(x) for k,x in v.items() if k not in {'password','fleetmanager_password'}}
                        if isinstance(v,list):return [drop(x) for x in v]
                        return v
                    self.assertEqual(sanitized,drop(original))
                    state=json.loads(z.read('research_data/status.json')); self.assertEqual(state['id'],rd.name); self.assertEqual(state['statistics_status'],'valid'); self.assertNotIn('error',state)
                    m=load_results(rd,'completed',require_config=True)['model']; self.assertEqual(state['core_run_id'],m['context']['core_run_id'])
                    verify_workbook(self,load_workbook(io.BytesIO(z.read('results.xlsx'))),m)
                self.assertEqual(before,{p.name:digest(p) for p in rd.iterdir()})
    def test_credentials_and_unlisted_files(self):
        rd=self.prepare();secret='ST06-private-value-984'
        self.change(rd/'config.json',lambda d:d.update(fleetmanager_password=secret,extra={'nested':[{'API_Key':secret,'ordinary':7}]},route_host='https://route-user:'+secret+'@example.org/?token='+secret+'&profile=car'))
        self.change(rd/'status.json',lambda d:d.update(error=secret,extra={'password':secret}))
        (rd/'process.log').write_text(secret);(rd/'private.txt').write_text(secret);(rd/'old_results.xlsx').write_text(secret)
        with self.archive(rd) as z:
            c=json.loads(z.read('research_data/config.json'));self.assertEqual(c['route_host'],'https://example.org/?profile=car');self.assertEqual(c['extra'],{'nested':[{'ordinary':7}]});self.assertNotIn('fleetmanager_password',c)
            self.assertNotIn('process.log',z.namelist());self.assertNotIn('private.txt',z.namelist());self.assertNotIn('old_results.xlsx',z.namelist())
            for name in z.namelist():
                self.assertNotIn(Path(name).name, {'process.log','private.txt','old_results.xlsx'})
                self.assertNotIn(secret.encode(),z.read(name))
            with zipfile.ZipFile(io.BytesIO(z.read('results.xlsx'))) as x:
                for name in x.namelist():self.assertNotIn(secret.encode(),x.read(name))
    def test_raw_credential_blocks_without_mutating(self):
        rd=self.prepare();p=rd/FILES['events'];self.change(p,lambda d:d.update(api_token='private-token-99'));h=digest(p)
        with self.assertRaises(ArchiveUnavailable):build_results_archive(rd)
        self.assertEqual(h,digest(p))
    def test_known_secret_in_status_blocks(self):
        rd=self.prepare();self.change(rd/'config.json',lambda d:d.update(fleetmanager_password='unique-password-98'));self.change(rd/'status.json',lambda d:d.update(project_name='unique-password-98'))
        with self.assertRaises(ArchiveUnavailable):build_results_archive(rd)
    def test_missing_invalid_mixed_inconsistent(self):
        rd=self.prepare();p=rd/FILES['events'];p.unlink()
        with self.assertRaises(ArchiveUnavailable):build_results_archive(rd)
        rd=self.prepare();p.write_text('{}')
        with self.assertRaises(ArchiveUnavailable):build_results_archive(rd)
        rd=self.prepare();other=self.prepare('EX1');shutil.copyfile(other/FILES['events'],p)
        with self.assertRaises(ArchiveUnavailable):build_results_archive(rd)
        rd=self.prepare();self.change(rd/FILES['summary'],lambda d:d['quality'].update(statistics_consistent=False))
        with self.assertRaises(ArchiveUnavailable):build_results_archive(rd)
    def test_nonterminal_and_identity(self):
        for state in ('running','starting','stopping','unknown'):
            with self.assertRaises(ArchiveUnavailable):build_results_archive(self.prepare(status=state))
        rd=self.prepare();self.change(rd/'status.json',lambda d:d.update(id='other'))
        with self.assertRaises(ArchiveUnavailable):build_results_archive(rd)
    def test_terminal_partial(self):
        for state in ('failed','stopped'):
            rd=self.prepare(status=state)
            with self.archive(rd) as z:
                status=json.loads(z.read('research_data/status.json'));self.assertEqual(status['statistics_status'],'incomplete');self.assertFalse(status['comparison_ready']);self.assertIn('Estado estadístico: incomplete',z.read('research_data/README.txt').decode())
                wb=load_workbook(io.BytesIO(z.read('results.xlsx')));self.assertEqual(wb['Summary']['H8'].value,'incomplete')
    def test_readme_units(self):
        with self.archive(self.prepare()) as z:
            txt=z.read('research_data/README.txt').decode()
            for s in ('1 minuto simulado = 4,3 segundos reales','segundos nominales','dividir entre 60','dividir entre 4,3','No aplicar el factor K dos veces','null','G01','G02','process.log','research_data/','raíz del ZIP'):
                self.assertIn(s,txt)
    def test_api(self):
        app=create_app(self.root/'data');storage=app.state.storage
        run=storage.create_run(None,json.loads(config_for('EX5').read_text()));rd=storage.run_dir(run['id']);unpack(FIX/'EX5/RUN_01.zip',rd);storage.update_run(run['id'],status='completed')
        endpoint=next(r.endpoint for r in app.routes if getattr(r,'path',None)=='/api/runs/{run_id}/download/zip')
        response=endpoint(run['id']);self.assertEqual(response.media_type,'application/zip');self.assertEqual(response.headers['cache-control'],'no-store');self.assertIn(run['id']+'.zip',response.headers['content-disposition'])
        with zipfile.ZipFile(io.BytesIO(response.body)) as z:self.assertIsNone(z.testzip())
        (rd/FILES['events']).unlink()
        with self.assertRaises(HTTPException) as exc:endpoint(run['id'])
        self.assertEqual(exc.exception.status_code,409)
        with self.assertRaises(HTTPException) as exc:endpoint('missing')
        self.assertEqual(exc.exception.status_code,404)
    def test_symlink_blocks(self):
        rd=self.prepare();p=rd/FILES['events'];external=self.root/'external.json';p.rename(external)
        try:p.symlink_to(external)
        except (OSError,NotImplementedError):self.skipTest('Symlinks unavailable on this machine')
        with self.assertRaises(ArchiveUnavailable):build_results_archive(rd)
