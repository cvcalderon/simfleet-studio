"""Real API bytes and browser Blob downloads through a test HTTP bridge. No SPADE."""
import base64
import re
import urllib.error
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from playwright.sync_api import sync_playwright
from simfleet_web.storage import Storage
from simfleet_web.educational_results import FILES
from tests.test_st03 import FIX, config_for, unpack
from tests.st05_browser import STUB

ROOT = Path(__file__).resolve().parents[1] / 'simfleet-studio'


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp); store=Storage(root/'data'); runs={}
        for label,ex,status in [('EX5','EX5','completed'),('EX1','EX1','completed'),('pending','EX5','running'),('incomplete','EX5','stopped'),('unavailable','EX5','completed'),('invalid','EX5','completed')]:
            run=store.create_run(None,json.loads(config_for(ex).read_text()),project_name='ST06 Browser',scenario_name=label)
            rd=store.run_dir(run['id']); runs[label]=run['id']
            if label not in ('pending','unavailable'):unpack(FIX/ex/'RUN_01.zip',rd)
            if label=='invalid':(rd/FILES['events']).write_text('{}')
            store.update_run(run['id'],status=status)
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        url=f'http://127.0.0.1:{port}'
        proc=subprocess.Popen([sys.executable,'-m','uvicorn','simfleet_web.api:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env={**os.environ,'SIMFLEET_WEB_DATA':str(root/'data')},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                try:urllib.request.urlopen(url+'/api/health',timeout=.3);break
                except OSError:time.sleep(.1)
            else:raise RuntimeError('API failed to start')
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),args=['--no-sandbox'])
                page=browser.new_page(accept_downloads=True,viewport={'width':1440,'height':1000});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                def bridge(path, opts):
                    req=urllib.request.Request(url+path,data=opts.get('body','').encode() if opts.get('body') else None,headers={'Content-Type':'application/json'},method=opts.get('method','GET'))
                    try:
                        with urllib.request.urlopen(req,timeout=10) as response:return {'status':response.status,'body':base64.b64encode(response.read()).decode(),'contentType':response.headers.get('Content-Type','')}
                    except urllib.error.HTTPError as exc:return {'status':exc.code,'body':base64.b64encode(exc.read()).decode(),'contentType':exc.headers.get('Content-Type','')}
                page.expose_function('bridgeApi',bridge)
                html=re.sub(r'<script[^>]*>.*?</script>','',(ROOT/'web/index.html').read_text(),flags=re.S);html=re.sub(r'<link[^>]*>','',html)
                page.set_content(html);page.add_style_tag(content=(ROOT/'web/styles.css').read_text())
                page.add_script_tag(content=STUB+"\nwindow.fetch=async(path,opts={})=>{const r=await bridgeApi(path,opts);const bytes=Uint8Array.from(atob(r.body),c=>c.charCodeAt(0));return new Response(r.status===204?null:bytes,{status:r.status,headers:{'Content-Type':r.contentType}})};")
                page.add_script_tag(content=(ROOT/'web/app.js').read_text());page.wait_for_selector('[data-run-id="'+runs['EX5']+'"]',state='attached')
                page.locator('[data-tab="run"]').click()
                for label in ('EX5','EX1','incomplete'):
                    page.locator('[data-run-id="'+runs[label]+'"]').click();page.wait_for_function('!document.querySelector("#download-archive").disabled')
                    assert page.locator('#download-results').is_enabled()
                    with page.expect_download(timeout=15000) as dl:page.locator('#download-archive').click()
                    download=dl.value;assert download.suggested_filename=='simfleet_results_'+runs[label]+'.zip';assert download.failure() is None
                    with zipfile.ZipFile(download.path()) as z:
                        assert z.testzip() is None;assert [n for n in z.namelist() if '/' not in n]==['results.xlsx'];assert json.loads(z.read('research_data/status.json'))['id']==runs[label]
                        for name in FILES.values():assert z.read('research_data/'+name)==(store.run_dir(runs[label])/name).read_bytes()
                    page.locator('[data-tab="run"]').click()
                print('PASS actual ZIP browser downloads for EX5, EX1 and stopped/incomplete; filenames, IDs and original JSON bytes')
                for label in ('pending','unavailable','invalid'):
                    page.locator('[data-run-id="'+runs[label]+'"]').click();page.wait_for_function('document.querySelector("#results-run-meta").textContent.includes("Statistics:")');assert page.locator('#download-archive').is_disabled();assert page.locator('#download-results').is_disabled();page.locator('[data-tab="run"]').click()
                print('PASS disabled downloads in pending, unavailable and invalid states')
                assert not errors,errors
                browser.close()
        finally:
            proc.terminate();proc.wait(timeout=10)

if __name__=='__main__':main()
