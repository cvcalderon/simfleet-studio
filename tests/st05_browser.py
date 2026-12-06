"""ST05 browser regression: real Studio DOM/CSS and HTTP API; no SPADE.
Requires Playwright and Chromium on the audit machine only. Leaflet is stubbed.
Pilot/fixture do not have the original config, so their real projected models are
injected only for display tests (not certified as live API runs).
"""
import argparse
import json
import math
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from playwright.sync_api import sync_playwright
from simfleet_web.storage import Storage
from simfleet_web.educational_results import load_results, FILES
from tests.test_st03 import FIX, config_for, unpack, digest

ROOT = Path(__file__).resolve().parents[1] / 'simfleet-studio'
STUB = '''const chain={setView(){return this},addTo(){return this},bindTooltip(){return this},bindPopup(){return this},clearLayers(){return this},fitBounds(){return this},invalidateSize(){return this},on(e,f){window.mapClick=f;return this}};window.L={map:()=>chain,tileLayer:()=>chain,layerGroup:()=>chain,circleMarker:()=>chain,rectangle:()=>chain};'''

def check_model(page, m):
    assert page.locator('#metrics-cards .metric-card').count() == 4
    expected_cards=page.evaluate('k=>[`${k.completed_customer_count} / ${k.configured_customer_count}`, ...[k.mean_estimated_pickup_time_min,k.total_workload_min,k.workload_range_min].map(v=>resultNumber(v)+" min")]', m['kpis'])
    assert page.locator('#metrics-cards strong').all_text_contents()==expected_cards, (page.locator('#metrics-cards strong').all_text_contents(),expected_cards)
    assert page.locator('#g01-plot svg').count() == 1
    assert page.locator('#g02-plot svg').count() == 1
    actual = page.locator('#g01-plot .workload-series').evaluate_all('els => Object.fromEntries(els.map(g=>[g.dataset.transport,[...g.querySelectorAll("circle")].map(p=>({i:+p.dataset.index, v:+p.dataset.value}))]))')
    expected = {t['transport_id']: [{'i':i,'v':p['workload_by_transport_min'][t['transport_id']]} for i,p in enumerate(m['workload_evolution']) if p['workload_by_transport_min'][t['transport_id']] is not None] for t in m['transports']}
    assert actual == expected, (actual, expected)
    actual = page.locator('#g02-plot .candidate-series').evaluate_all('els=>Object.fromEntries(els.map(g=>[g.dataset.transport,[+g.querySelector("circle").dataset.x,+g.querySelector("circle").dataset.y]]))')
    expected = {t['transport_id']:[t['estimated_pickup_time']['mean_min'],t['observed_workload']['mean_min']] for t in m['transport_statistics'] if t['estimated_pickup_time']['count'] > 0}
    assert actual == expected, (actual, expected)
    assert page.locator('#tolerance-results tbody tr').count() == 5
    for i,key in enumerate(['mean_min','median_min','min_min','max_min']):
        values=[m['tolerance_references'][dimension][key] for dimension in ['additional_time','workload_difference']]
        assert page.locator('#tolerance-results tbody tr').nth(i).locator('td').all_text_contents()[1:]==page.evaluate('v=>v.map(x=>resultNumber(x))',values)
    assert page.locator('#tolerance-results tbody tr:last-child td').all_text_contents() == ['N',str(m['tolerance_references']['additional_time']['count']),str(m['tolerance_references']['workload_difference']['count'])]


def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--screenshots', type=Path); args=parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        root=Path(temp); storage=Storage(root/'data'); runs={}; models={}; snapshots={}; overrides={}
        for path in sorted(FIX.glob('EX*/*.zip')):
            ex=path.parent.name; conf=json.loads(config_for(ex).read_text());run=storage.create_run(None,conf,project_name='Valencia Logistics',scenario_name=ex+' / '+path.stem);rd=storage.run_dir(run['id']);unpack(path,rd);storage.update_run(run['id'],status='completed');runs[(ex,path.stem)]=run['id']; models[run['id']]=load_results(rd,'completed',require_config=True)['model'];snapshots[run['id']]={f:digest(rd/f) for f in FILES.values()}
        # Negative states through real API.
        for kind, status in [('pending','running'),('unavailable','completed'),('invalid','completed'),('inconsistent','completed'),('incomplete','stopped')]:
            run=storage.create_run(None,json.loads(config_for('EX5').read_text()),project_name='Test',scenario_name=kind);rd=storage.run_dir(run['id']);storage.update_run(run['id'],status=status);runs[kind]=run['id']
            if kind not in ('pending','unavailable'): unpack(FIX/'EX5/RUN_01.zip',rd)
            if kind=='invalid': (rd/FILES['events']).write_text('{}')
            if kind=='inconsistent':
                p=rd/FILES['summary'];d=json.loads(p.read_text());d['quality']['statistics_consistent']=False;p.write_text(json.dumps(d))
        for kind in ['FIXTURE','PILOTO_A']:
            rd=root/kind;rd.mkdir();unpack(FIX/(kind+'.zip'),rd);outcome=load_results(rd,'completed');assert outcome['model'];runid=kind;overrides[f'/api/runs/{runid}']={'id':runid,'project_name':'Display regression','scenario_name':kind,'status':'completed'};overrides[f'/api/runs/{runid}/results']={'results':outcome,'files':[]}
        # Additional presentation-only edge case: remove all observations for one agent.
        edge=json.loads(json.dumps(load_results(storage.run_dir(runs['EX5','RUN_01']),'completed',require_config=True)));row=edge['model']['transport_statistics'][1]
        for key in ['estimated_pickup_time','observed_workload']:row[key]={'count':0,'mean_min':None,'median_min':None,'min_min':None,'max_min':None}
        edge['studio_run_id']='NO_OBS';overrides['/api/runs/NO_OBS']={'id':'NO_OBS','scenario_name':'Synthetic no observations','status':'completed'};overrides['/api/runs/NO_OBS/results']={'results':edge,'files':[]}
        # Synthetic presentation-only layout probe for the intended 4 x 16 class size.
        wide=json.loads(json.dumps(load_results(storage.run_dir(runs['EX5','RUN_01']),'completed',require_config=True)))
        wm=wide['model'];ids=[f'transport{i}@localhost' for i in range(1,5)]
        wm['transports']=[dict(wm['transports'][i%2],transport_id=tid,completed_services=4,workload_min=20+i*4) for i,tid in enumerate(ids)]
        wm['transport_statistics']=[dict(wm['transport_statistics'][i%2],transport_id=tid) for i,tid in enumerate(ids)]
        wm['workload_evolution']=[{'kind':'initial' if n==0 else 'service','completed_count':n,'label':str(n),'timestamp_sim_min':n*4,'workload_by_transport_min':{tid:(20+i*4)*min(4,max(0,(n+3-i)//4))/4 for i,tid in enumerate(ids)}} for n in range(17)]
        wm['kpis'].update(completed_customer_count=16,configured_customer_count=16,total_workload_min=104,workload_range_min=12)
        wide['studio_run_id']='LAYOUT_4X16';overrides['/api/runs/LAYOUT_4X16']={'id':'LAYOUT_4X16','scenario_name':'Synthetic 4 x 16 layout','status':'completed'};overrides['/api/runs/LAYOUT_4X16/results']={'results':wide,'files':[]}
        with socket.socket() as sock: sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        url=f'http://127.0.0.1:{port}'
        proc=subprocess.Popen([sys.executable,'-m','uvicorn','simfleet_web.api:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env={**os.environ,'SIMFLEET_WEB_DATA':str(root/'data')},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                try: urllib.request.urlopen(url+'/api/health',timeout=.3);break
                except OSError:time.sleep(.1)
            else: raise RuntimeError('API failed to start')
            def bridge(path, opts):
                if path in overrides:return {'status':200,'body':json.dumps(overrides[path])}
                try:
                    req=urllib.request.Request(url+path,data=opts.get('body','').encode() if opts.get('body') else None,headers={'Content-Type':'application/json'},method=opts.get('method','GET'))
                    with urllib.request.urlopen(req,timeout=5) as response:return {'status':response.status,'body':response.read().decode()}
                except urllib.error.HTTPError as exc:return {'status':exc.code,'body':exc.read().decode()}
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),args=['--no-sandbox'])
                page=browser.new_page(viewport={'width':1440,'height':1000},device_scale_factor=1)
                errors=[];page.on('pageerror',lambda exc:errors.append(str(exc)))
                page.expose_function('bridgeApi',bridge)
                html=re.sub(r'<script[^>]*>.*?</script>','',(ROOT/'web/index.html').read_text(),flags=re.S);html=re.sub(r'<link[^>]*>','',html)
                page.set_content(html);page.add_style_tag(content=(ROOT/'web/styles.css').read_text())
                page.add_script_tag(content=STUB+'''\nwindow.fetch=async(path,opts={})=>{if(window.delayPath===path)await new Promise(r=>setTimeout(r,250));const r=await bridgeApi(path,opts);return new Response(r.status===204?null:r.body,{status:r.status})};''')
                page.add_script_tag(content=(ROOT/'web/app.js').read_text());page.wait_for_function('document.querySelector("#fleet-strategy").options.length === 4');page.wait_for_timeout(300)
                page.locator('[data-tab="results"]').click();assert page.locator('#educational-results').is_hidden()
                page.locator('[data-tab="run"]').click()
                page.locator('[data-run-id="'+runs['EX5','RUN_01']+'"]').click()
                page.wait_for_function('document.querySelector("#tab-results").classList.contains("active") && !document.querySelector("#educational-results").hidden')
                assert runs['EX5','RUN_01'] in page.locator('#results-run-meta').inner_text()
                for k,runid in [(k,v) for k,v in runs.items() if isinstance(k,tuple)]:
                    page.evaluate('(id)=>loadResults(id)',runid);check_model(page,models[runid]);assert page.locator('#download-results').is_enabled()
                print('PASS all 15 real runs, exact G01 and G02 point values, KPI cards, reference counts')
                runid=runs['EX5','RUN_01'];page.evaluate('(id)=>loadResults(id)',runid)
                g01=page.locator('#g01-plot');g02=page.locator('#g02-plot')
                axis=g01.locator('.chart-tick').all_text_contents();checks=page.locator('#g01-controls input');checks.nth(0).uncheck();assert g01.locator('.workload-series').count()==1;assert axis==g01.locator('.chart-tick').all_text_contents();checks.nth(1).uncheck();assert 'Select at least' in g01.inner_text();checks.nth(0).check();checks.nth(1).check();assert g01.locator('.workload-series').count()==2
                print('PASS G01 individual checkboxes, stable axes, empty selection and restore')
                fields=page.locator('#g02-controls fieldset');x=fields.nth(0).locator('input');y=fields.nth(1).locator('input');axes=g02.locator('.chart-tick').all_text_contents();x.nth(3).check();y.nth(1).check();assert g02.locator('[data-axis="time"][data-stat="max"]').count()==2;assert g02.locator('[data-axis="workload"][data-stat="median"]').count()==2
                assert axes==g02.locator('.chart-tick').all_text_contents();x.nth(0).uncheck();y.nth(0).uncheck();assert g02.locator('circle[data-x-stat="max"][data-y-stat="median"]').count()==2;assert g02.locator('circle').count()==2
                for row in models[runid]['transport_statistics']:
                    data=g02.locator('g[data-transport="'+row['transport_id']+'"] circle');assert float(data.get_attribute('data-x'))==row['estimated_pickup_time']['max_min'];assert float(data.get_attribute('data-y'))==row['observed_workload']['median_min']
                x.nth(3).uncheck();assert 'Select at least' in g02.inner_text();x.nth(0).check();y.nth(0).check();y.nth(1).uncheck();assert g02.locator('circle').count()==2
                print('PASS G02 independent selection, marks, anchor, fixed axes, no Cartesian products, empty selection')
                # Verify explicit states and no stale chart content.
                for kind in ['pending','unavailable','invalid','inconsistent']:
                    page.evaluate('(id)=>loadResults(id)',runs[kind]);assert page.locator('#educational-results').is_hidden();assert page.locator('#download-results').is_disabled();assert page.locator('#tab-results svg').count()==0;assert kind in page.locator('#results-run-meta').inner_text();assert page.locator('#results-notice').is_visible()
                page.evaluate('(id)=>loadResults(id)',runs['incomplete']);assert page.locator('#educational-results').is_visible();assert page.locator('#download-results').is_enabled();assert 'Not ready' in page.locator('#results-notice').inner_text()
                print('PASS pending, unavailable, invalid, inconsistent and incomplete states')
                page.evaluate('()=>loadResults("FIXTURE")');assert g01.locator('circle[data-kind="final"]').count()==2;assert 'End' in g01.inner_text();assert 'separate final observation' in page.locator('#g01-note').inner_text()
                page.evaluate('()=>loadResults("PILOTO_A")');assert 'No contrastive observations' in page.locator('#tolerance-note').inner_text();assert page.locator('#tolerance-results tbody tr:first-child td').all_text_contents()==['Mean','N/A','N/A']
                page.evaluate('()=>loadResults("NO_OBS")');assert g02.locator('circle').count()==1;assert 'no observations' in page.locator('#g02-legend').inner_text()
                print('PASS display-only fixtures: End, absent tolerance references, transport without candidate observations')
                # Stale response when switching quickly, including A -> B -> A identity reuse.
                a,b=runs['EX5','RUN_01'],runs['EX1','RUN_01'];page.evaluate('''async ([a,b])=>{window.delayPath=`/api/runs/${a}/results`;const first=loadResults(a);await loadResults(b);await first;window.delayPath=null}''',[a,b]);assert page.locator('#metrics-cards .metric-card').nth(2).inner_text().endswith('30.21 min');assert b in page.locator('#results-run-meta').inner_text()
                page.evaluate('''async (a)=>{window.delayPath=`/api/runs/${a}/results`;const first=loadResults(a);clearSelectedRun();await first;window.delayPath=null}''',a);assert page.locator('#educational-results').is_hidden();assert page.locator('#download-results').is_disabled()
                print('PASS stale-response suppression and clear while loading')
                # Visual and layout audit at two desktop sizes; screenshot actual Results region.
                page.evaluate('(id)=>loadResults(id)',a)
                for width in [1440,1024]:
                    page.set_viewport_size({'width':width,'height':1000});page.wait_for_timeout(100)
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'),width
                    assert page.locator('.results-charts').evaluate('(el)=>el.scrollWidth <= el.clientWidth'),width
                    if args.screenshots:
                        args.screenshots.mkdir(parents=True,exist_ok=True);page.locator('#tab-results').screenshot(path=str(args.screenshots/f'ST05_EX5_{width}.png'))
                page.set_viewport_size({'width':1440,'height':1000})
                if args.screenshots:
                    for check in page.locator('#g02-controls input').all():check.check()
                    page.locator('#g02-plot').screenshot(path=str(args.screenshots/'ST05_EX5_G02_all_statistics.png'))
                    assert page.locator('#g02-plot .stat-mark').count()==12
                print('PASS no horizontal page overflow at 1440 and 1024 px')
                page.evaluate('()=>loadResults("LAYOUT_4X16")')
                assert g01.locator('.workload-series').count()==4 and g01.locator('circle').count()==68
                assert g02.locator('.candidate-series').count()==4
                assert len(set(g01.locator('.workload-series path').evaluate_all('els=>els.map(e=>e.getAttribute("stroke"))')))==4
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                print('PASS synthetic 4 x 16 display layout (not a simulation)')
                assert not errors,errors
                browser.close()
            for runid, snapshot in snapshots.items():assert snapshot=={f:digest(storage.run_dir(runid)/f) for f in FILES.values()}
            print('PASS no JavaScript errors, all real JSON SHA-256 unchanged')
        finally: proc.terminate();proc.wait(timeout=10)

if __name__=='__main__': main()
