"""Workbook consumer regression tests. No SPADE or routing requests."""
import io
import json
import shutil
import tempfile
import unittest
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from openpyxl import load_workbook
from fastapi import HTTPException
from simfleet_web.api import create_app
from simfleet_web.educational_results import load_results, FILES
from simfleet_web.results import build_results_workbook, WorkbookUnavailable, _render_workbook
from tests.test_st03 import FIX, config_for, unpack, digest

class ST04Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
    def prepare(self, ex='EX5', run='RUN_01', status='completed'):
        rd=self.root/(ex+'_'+run);rd.mkdir(exist_ok=True)
        unpack(FIX/ex/(run+'.zip'),rd);shutil.copyfile(config_for(ex),rd/'config.json')
        (rd/'status.json').write_text(json.dumps({'status':status,'scenario_name':ex,'project_name':'Test','id':rd.name}))
        return rd
    def read(self, rd): return load_workbook(io.BytesIO(build_results_workbook(rd)))
    def cell_equal(self,a,b):
        if isinstance(b,(int,float)) and not isinstance(b,bool):
            self.assertIsInstance(a,(int,float)); self.assertAlmostEqual(a,b,places=9)
        else: self.assertEqual(a,b)
    def verify(self,wb,m):
        self.assertEqual(wb.sheetnames,['Summary','Transports','Transport Statistics','Customers'])
        s=wb['Summary'];k=m['kpis'];c=m['context'];ref=m['tolerance_references']
        for r,key in [(16,'completed_customer_count'),(17,'completion_rate_percent'),(18,'mean_estimated_pickup_time_min'),(19,'mean_waiting_time_equiv_min'),(20,'total_workload_min'),(21,'workload_range_min'),(22,'empty_distance_km')]: self.cell_equal(s.cell(r,2).value,k[key])
        for r,key in [(16,'mean_total_time_equiv_min'),(17,'total_distance_km')]:self.cell_equal(s.cell(r,8).value,k[key])
        for row,ki,offset in [(18,'K02',0),(19,'K03',0),(16,'K04',6)]:
            for col,key in [(4+offset,'valid_count'),(5+offset,'eligible_count')]: self.cell_equal(s.cell(row,col).value,m['coverage'][ki][key])
        for col,key in [(8,'additional_time'),(9,'workload_difference')]:
            for r,stat in enumerate(['mean_min','median_min','min_min','max_min','count'],21):self.cell_equal(s.cell(r,col).value,ref[key][stat])
        self.cell_equal(s['B8'].value,c['epsilon_time_min'] if c['policy']=='S3' and c['time_constraint_enabled'] else ('Disabled' if c['policy']=='S3' else 'Not applicable'))
        self.cell_equal(s['B9'].value,c['epsilon_workload_min'] if c['policy']=='S3' else 'Not applicable')
        t=wb['Transports'];self.assertEqual(t.tables['FinalTransports'].ref,f'A4:E{4+len(m["transports"])}')
        for i,r in enumerate(m['transports'],5):
            for j,key in enumerate(['transport_id','completed_services','workload_min','total_distance_km','empty_distance_km'],1):self.cell_equal(t.cell(i,j).value,r[key])
        ts=wb['Transport Statistics']; n=len(m['transport_statistics'])
        for col,key in [(1,'estimated_pickup_time'),(8,'observed_workload')]:
            for i,r in enumerate(m['transport_statistics'],5):
                self.cell_equal(ts.cell(i,col).value,r['transport_id'])
                for j,stat in enumerate(['mean_min','median_min','min_min','max_min','count'],col+1):self.cell_equal(ts.cell(i,j).value,r[key][stat])
        u=wb['Customers'];self.assertEqual(u.tables['CustomerResults'].ref,f'A4:F{4+len(m["customers"])}')
        for i,r in enumerate(m['customers'],5):
            for j,key in enumerate(['customer_id','transport_id','estimated_pickup_time_min','waiting_time_equiv_min','total_time_equiv_min','status'],1): self.cell_equal(u.cell(i,j).value,r[key])
        for sh in wb:
            self.assertFalse(sh.sheet_view.showGridLines)
            self.assertFalse(any(c.data_type=='f' for row in sh for c in row))
    def test_all_15_real_runs(self):
        for ex in ['EX1','EX2','EX3','EX4','EX5']:
            for run in ['RUN_01','RUN_02','RUN_03']:
                with self.subTest(ex=ex,run=run):
                    rd=self.prepare(ex,run); before={p.name:digest(p) for p in rd.iterdir()}; r=load_results(rd,'completed',require_config=True)
                    wb=self.read(rd);self.verify(wb,r['model']);self.assertEqual(wb['Summary']['H5'].value,rd.name); self.assertEqual(wb['Summary']['H6'].value,r['model']['context']['core_run_id']);self.assertEqual(before,{p.name:digest(p) for p in rd.iterdir()})
    def test_pilot_and_fixture_renderer_only(self):
        for key in ['PILOTO_A','FIXTURE']:
            rd=self.root/key;rd.mkdir();unpack(FIX/(key+'.zip'),rd)
            r=load_results(rd,'completed');wb=load_workbook(io.BytesIO(_render_workbook(r,{})));self.verify(wb,r['model'])
            if key=='FIXTURE':
                self.assertEqual('No',wb['Summary']['H9'].value); self.assertIsNone(wb['Customers']['D7'].value);self.assertEqual('not_started',wb['Customers']['F7'].value)
            else: self.assertIsNone(wb['Summary']['H21'].value); self.assertEqual(0,wb['Summary']['H25'].value)
    def test_partial_process_exports_with_warning(self):
        for status in ['failed','stopped']:
            wb=self.read(self.prepare(status=status));self.assertEqual('incomplete',wb['Summary']['H8'].value);self.assertEqual('No',wb['Summary']['H9'].value);self.assertIn('Process did not finish normally',wb['Summary']['A28'].value)
    def test_reject_invalid_and_missing(self):
        rd=self.prepare();(rd/FILES['events']).unlink()
        with self.assertRaises(WorkbookUnavailable):build_results_workbook(rd)
        rd=self.prepare();(rd/FILES['events']).write_text('{}')
        with self.assertRaises(WorkbookUnavailable):build_results_workbook(rd)
    def test_reject_active(self):
        for status in ['running','starting','stopping']:
            with self.assertRaises(WorkbookUnavailable):build_results_workbook(self.prepare(status=status))
    def test_reject_mixed_results(self):
        rd=self.prepare();other=self.prepare('EX2');shutil.copyfile(other/FILES['events'],rd/FILES['events'])
        with self.assertRaises(WorkbookUnavailable):build_results_workbook(rd)
    def test_reject_inconsistent(self):
        rd=self.prepare();p=rd/FILES['summary'];d=json.loads(p.read_text());d['quality']['statistics_consistent']=False;p.write_text(json.dumps(d))
        with self.assertRaises(WorkbookUnavailable):build_results_workbook(rd)
    def test_view_xml_and_horizontal_layout(self):
        for ex in ['EX1','EX2','EX3','EX4','EX5']:
            data=build_results_workbook(self.prepare(ex))
            wb=load_workbook(io.BytesIO(data))
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                self.assertIsNone(z.testzip())
                for i in range(1,5):
                    root=ET.fromstring(z.read(f'xl/worksheets/sheet{i}.xml'))
                    ns={'m':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
                    view=root.find('m:sheetViews/m:sheetView',ns)
                    pane=view.find('m:pane',ns); selections=view.findall('m:selection',ns)
                    self.assertEqual(len(selections),1)
                    sel=selections[0]
                    if pane is None:
                        self.assertIsNone(sel.get('pane'))
                        self.assertEqual(sel.get('activeCell'),'A1')
                    else:
                        self.assertIsNone(pane.get('xSplit'))
                        self.assertEqual(pane.get('activePane'),'bottomLeft')
                        self.assertEqual(sel.get('pane'),'bottomLeft')
                        self.assertEqual(sel.get('activeCell'),pane.get('topLeftCell'))
                        self.assertEqual(sel.get('sqref'),sel.get('activeCell'))
            summary=wb['Summary']; self.assertEqual(summary['A14'].value,'B. Main comparison KPIs'); self.assertEqual(summary['G14'].value,'C. Additional results'); self.assertTrue(summary['G19'].value.startswith('D.'))
            self.assertLessEqual(summary.max_row,28)
            t=wb['Transports']; self.assertEqual(t['G3'].value,'B. Fleet total')
            model=load_results(self.prepare(ex),'completed',require_config=True)['model']
            for r,key in [(5,'completed_customer_count'),(6,'total_workload_min'),(7,'total_distance_km'),(8,'empty_distance_km')]: self.cell_equal(t.cell(r,8).value,model['kpis'][key])
            ts=wb['Transport Statistics']; n=len(model['transport_statistics'])
            self.assertEqual(ts.tables['EstimatedPickupTime'].ref,f'A4:F{4+n}')
            self.assertEqual(ts.tables['ObservedWorkload'].ref,f'H4:M{4+n}')
            for sh,col,first,last in [(summary,6,5,26),(t,6,3,8),(ts,7,3,4+n)]:
                for r in range(first,last+1): self.assertIsNone(sh.cell(r,col).value)

    def test_literal_text(self):
        rd=self.prepare();p=rd/'status.json';d=json.loads(p.read_text());d['project_name']='=1+1';p.write_text(json.dumps(d));cell=self.read(rd)['Summary']['B5'];self.assertEqual(cell.value,'=1+1');self.assertEqual(cell.data_type,'s')
    def test_api(self):
        app=create_app(self.root/'data');storage=app.state.storage
        config=json.loads(config_for('EX5').read_text());run=storage.create_run(None,config);rd=storage.run_dir(run['id']);unpack(FIX/'EX5/RUN_01.zip',rd);storage.update_run(run['id'],status='completed')
        endpoint=next(r.endpoint for r in app.routes if getattr(r,'path',None)=='/api/runs/{run_id}/download')
        response=endpoint(run['id']);self.assertEqual(response.media_type,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');self.assertIn('.xlsx',response.headers['content-disposition']);self.assertEqual('no-store',response.headers['cache-control']);self.verify(load_workbook(io.BytesIO(response.body)),load_results(rd,'completed',require_config=True)['model'])
        (rd/FILES['events']).unlink()
        with self.assertRaises(HTTPException) as exc:endpoint(run['id'])
        self.assertEqual(exc.exception.status_code,409)
        with self.assertRaises(HTTPException) as exc:endpoint('missing')
        self.assertEqual(exc.exception.status_code,404)
