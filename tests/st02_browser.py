"""Optional local browser smoke test. Requires Playwright and Chromium on the audit machine only.
Uses the real Studio API and DOM, stubbing Leaflet to avoid network/map dependencies.
"""
import json, os, pathlib, subprocess, sys, tempfile, time, urllib.request, urllib.error, socket, re
from playwright.sync_api import sync_playwright
ROOT = pathlib.Path(__file__).resolve().parents[1] / 'simfleet-studio'
FIX = pathlib.Path(__file__).resolve().parent / 'fixtures' / 'st02'
STUB='''const chain={setView(){return this},addTo(){return this},bindTooltip(){return this},bindPopup(){return this},clearLayers(){return this},fitBounds(){return this},invalidateSize(){return this},on(e,f){window.mapClick=f;return this}};window.L={map:()=>chain,tileLayer:()=>chain,layerGroup:()=>chain,circleMarker:()=>chain,rectangle:()=>chain};'''
with tempfile.TemporaryDirectory() as data:
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
    url=f'http://127.0.0.1:{port}'
    proc=subprocess.Popen([sys.executable,'-m','uvicorn','simfleet_web.api:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env={**os.environ,'SIMFLEET_WEB_DATA':data},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try: urllib.request.urlopen(url+'/api/health',timeout=.3);break
            except OSError:time.sleep(.1)
        else: raise RuntimeError('API failed to start')
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),args=['--no-sandbox'])
            page=browser.new_page(accept_downloads=True)
            errors=[];page.on('pageerror',lambda exc:errors.append(str(exc)))
            # Browser may prohibit localhost navigation. Bridge fetch to the actual local HTTP API.
            def bridge(path, opts):
                try:
                    req=urllib.request.Request(url+path, data=opts.get('body', '').encode() if opts.get('body') else None, headers={'Content-Type':'application/json'}, method=opts.get('method','GET'))
                    with urllib.request.urlopen(req,timeout=5) as response:
                        return {'status':response.status,'body':response.read().decode()}
                except urllib.error.HTTPError as exc:
                    return {'status':exc.code,'body':exc.read().decode()}
            page.expose_function('bridgeApi',bridge)
            html=(ROOT/'web'/'index.html').read_text()
            html=re.sub(r'<script[^>]*>.*?</script>', '',html,flags=re.S)
            html=re.sub(r'<link[^>]*>', '',html)
            page.set_content(html)
            page.add_script_tag(content=STUB+"\nwindow.fetch=async (path, opts={})=>{const r=await bridgeApi(path,opts);if(path==='/api/validate')window.lastValidation=JSON.parse(r.body);return new Response(r.status===204?null:r.body,{status:r.status})};URL.createObjectURL=(blob)=>{window.lastExport=blob.text();return 'blob:test'};URL.revokeObjectURL=()=>{};HTMLAnchorElement.prototype.click=function(){};")
            page.add_script_tag(content=(ROOT/'web'/'app.js').read_text())
            page.wait_for_function('document.querySelector("#fleet-strategy").options.length === 4')
            page.wait_for_timeout(300)
            def exported():
                page.locator('#export-project').click()
                return json.loads(page.evaluate('window.lastExport'))
            # New preset must use the catalogue default and remain editable.
            page.on('dialog', lambda dialog: dialog.accept())
            predefined_id = page.evaluate("state.projects.find(p => p.kind === 'predefined').id")
            page.locator('#project-select').select_option(predefined_id)
            page.wait_for_function('document.querySelector("#transport-count").textContent === "2"')
            assert page.locator('#save-project').is_disabled()
            assert page.locator('#delete-project').is_disabled()
            preset = exported()
            assert [t['speed'] for t in preset['transports']] == [698, 698]
            assert page.locator('#transport-speed').input_value() == '698'
            assert page.locator('#transport-list').inner_text().count('speed 50 km/h') == 2
            page.locator('#new-project').click()
            page.locator('#new-scenario-name').fill('Editable preset')
            page.locator('input[name="scenario-template"][value="predefined"]').check()
            page.locator('#new-scenario-form button[type="submit"]').click()
            page.wait_for_function('document.querySelector("#project-name").value === "Editable preset"')
            assert page.locator('#save-project').is_enabled()
            print('PASS adapted predefined scenario: nominal 50 km/h, technical 698')
            for file in sorted(FIX.glob('*.json')):
                original=json.loads(file.read_text())
                page.locator('#import-file').set_input_files(str(file))
                page.wait_for_function('(strategy) => document.querySelector("#fleet-strategy").value===strategy',arg=original['fleetmanager_strategy'])
                # On same S3 policy imports, wait for exact checkbox and work display.
                page.wait_for_timeout(100)
                assert exported()==original,file.name
                assert page.locator('#transport-speed option').all_text_contents()==['40 km/h','50 km/h','80 km/h','120 km/h']
                assert page.locator('#transport-speed').input_value()=='698'
                page.evaluate('window.lastValidation=null')
                page.locator('#validate-config').evaluate('(el)=>el.click()')
                page.wait_for_function('window.lastValidation !== null')
                assert page.evaluate('window.lastValidation.valid'),file.name
                assert exported()==original,file.name
                print('PASS import / validation / export:',file.name)
            file=FIX/'config_EX5_S3_80s.json';original=json.loads(file.read_text())
            page.locator('#import-file').set_input_files(str(file));page.wait_for_timeout(100)
            page.locator('#epsilon-workload').fill('5.25')
            result=exported();expected=json.loads(file.read_text());expected['fleets'][0]['optional']['epsilon_workload_s']=315
            assert result==expected
            page.locator('#epsilon-time-enabled').uncheck();result=exported();assert result['fleets'][0]['optional']=={'epsilon_time_s':None,'epsilon_workload_s':315}
            page.locator('#max-time').fill('120.5');result=exported();assert result['max_time']==518
            page.locator('#fleet-strategy').select_option(original['fleetmanager_strategy'].replace('EpsilonConstraint','MinimumEstimatedTime'));result=exported();assert 'optional' not in result['fleets'][0]
            print('PASS independent epsilon edit / disabled time / fractional maximum / switch S1')
            # Import restores map areas; generation must use nominal display and execution-unit payload.
            page.locator('#import-file').set_input_files(str(file));page.wait_for_timeout(100)
            page.locator('#transport-quantity').fill('1');page.locator('#transport-speed').select_option(label='40 km/h');page.locator('#add-transports').click()
            page.locator('#customer-quantity').fill('1');page.locator('#customer-delay').fill('5');page.locator('#add-customers').click()
            result=exported();assert len(result['transports'])==3 and len(result['customers'])==7
            assert result['transports'][-1]['speed']==558
            assert result['transports'][-1]['optional']['educational_workload'] is True
            assert result['customers'][-1]['delay']==22
            assert result['transports'][:2]==original['transports'] and result['customers'][:6]==original['customers']
            print('PASS generate agents with educational speed, delay and flag; preserve existing agents')
            # Save/load through real API; different per-agent credentials must not be overwritten.
            edited=json.loads(file.read_text());edited['transports'][0]['password']='test-only-distinct-password'
            page.locator('#edit-json').evaluate('(el)=>el.click()');page.locator('#json-editor').fill(json.dumps(edited));page.locator('#apply-json').click()
            assert exported()==edited
            page.locator('#save-project').click();page.wait_for_function('document.querySelector("#save-state").textContent === "Saved"')
            project_id=page.locator('#project-select').input_value();assert project_id
            page.locator('#project-select').select_option('');page.locator('#project-select').select_option(project_id);page.wait_for_function('document.querySelector("#save-state").textContent === "Saved"')
            assert exported()==edited
            print('PASS JSON editor / save / load with distinct per-agent credentials')
            assert not errors,errors
            browser.close()
    finally:
        proc.terminate();proc.wait(timeout=10)
