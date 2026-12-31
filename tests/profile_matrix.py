"""Test each generated Blume launch configuration in a fresh Linux profile.
Uses synthetic records, no host accounts, and no public network requests.
Run with python3 -IBS tests/profile_matrix.py [path/to/packed/blume.mjs].
"""
import json
import os
import select
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
sys.path.insert(0, str(TESTS))
from synthetic_http import Fake, collection_examples

# Use the installed Python modules without changing their bytes. Replace only
# the HTTP adapter, prevent sockets, and keep the real receipt and budget code.
def simulated_service(target, profile):
    sys.path.insert(0, str(Path(target).parent/'toolkit'/'scripts'))
    import desktop_mode as bridge
    import collector
    bridge.PROFILE = profile
    fake = Fake()
    with patch.object(collector, 'opener', return_value=fake), patch('time.sleep'), \
            patch('socket.socket', side_effect=AssertionError('Unexpected network call')):
        assert bridge.status() == 0
        assert bridge.serve() in (None, 0)
    assert fake.urls and all(h == 'data.sec.gov' for h in fake.contacts)
    packets = list(Path.home().rglob('*.blumeevidence'))
    assert len(packets) == len(fake.urls) == len(list(Path.home().rglob('*.receipt')))
    import evidence_packet
    for p in packets:
        evidence_packet.load_bytes(p.read_bytes())


def samples():
    sys.path.insert(0, str(ROOT/'toolkit'/'scripts'))
    import selftest, analysis_selftest, analysis_tools, engine, collector_mcp
    records = {}
    test = selftest.TestTools('test_all_tools')
    test.call = lambda name,args,case: records.update({name:args})
    test.test_all_tools()
    extra = {prefix+k:v for module,prefix in analysis_tools.MODULES for k,v in module.EXAMPLES.items()}
    local = []
    for case, examples in [(selftest.fixture(),records),(analysis_selftest.fixture(),extra)]:
        public = {k:case[k] for k in engine.GROUPS if case[k]}
        for source in public['sources']:
            source.pop('sha256')
        local.append(('blume_overview', {'public_data':public}))
        local.extend(('blume_'+name, args) for name,args in examples.items())
    local.extend([('blume_collection_list', {'limit':1}),
                  ('blume_collection_preview', {'items':[{'resource':'R071','term':'public libraries'}]})])
    external = {t['name']:t for t in collector_mcp.TOOLS if t['annotations']['openWorldHint']}
    import privacy_tools
    local.extend(privacy_tools.EXAMPLES.items())
    local.extend([("blume_watch_digest",{}),("blume_watch_parallels",{"number":1})])
    return local, list(collection_examples(external).items())


def install(cli, env, profile, choice=None):
    # A pseudo-terminal exercises the same prompts as an interactive install.
    master, slave = os.openpty()
    out = b''
    with subprocess.Popen(['node', str(cli), 'setup'], env=env, cwd=env['HOME'],
                          stdin=slave, stdout=slave, stderr=slave) as proc:
        os.close(slave)
        deadline = time.monotonic()+40
        try:
            steps = [(b'Choose your agent by number or name', profile)]
            if choice:
                steps.append((b'Enter to cancel >', choice))
            while time.monotonic() < deadline:
                if select.select([master],[],[],.25)[0]:
                    try:
                        chunk = os.read(master, 8192)
                    except OSError:
                        break
                    if not chunk:
                        break
                    out += chunk
                    if steps and steps[0][0] in out:
                        os.write(master,(steps.pop(0)[1]+'\n').encode())
                elif proc.poll() is not None:
                    break
            assert proc.wait(timeout=3)==0 and not steps and b'Verified all 148' in out, out[-650:]
        finally:
            os.close(master)
            if proc.poll() is None:
                proc.kill()
    return Path(out.decode().split('Profile  ',1)[1].splitlines()[0])


def read_launch(profile, path, env):
    code = """
    import fs from 'node:fs';
    import {parse as yaml} from 'yaml';
    import {parse as toml} from 'smol-toml';
    const [id,path]=process.argv.slice(1);
    const raw=fs.readFileSync(path,'utf8');
    const cfg=id==='goose'?yaml(raw):id==='vibe'?toml(raw):JSON.parse(raw);
    const server=id==='goose'?cfg.extensions.blume:
      id==='vibe'?cfg.mcp_servers.find(s=>s.name==='blume'):
      id==='openclaw'?cfg.mcp.servers.blume:
      ['bionic','llmster'].includes(id)?cfg.servers.find(s=>s.name==='blume').connection:
      cfg.mcpServers.blume;
    console.log(JSON.stringify([server.command??server.cmd,...server.args]));
    """
    return json.loads(subprocess.check_output(['node','--input-type=module','-e',code,profile,str(path)],
                                              cwd=ROOT, env=env, timeout=8))


def exchange(cmd, env, profile, calls, deny=False, client=None):
    requests = [('initialize', {'protocolVersion':'2025-11-25','capabilities':{},
                                'clientInfo':{'name':client or profile,'version':'1'}}),
                ('notifications/initialized',{}),('tools/list',{})]
    requests += [('tools/call', {'name':name,'arguments':args}) for name,args in calls]
    payload = ''.join(json.dumps(dict(jsonrpc='2.0', method=m, params=p, **({} if i==1 else {'id':i})))+'\n'
                      for i,(m,p) in enumerate(requests))
    proc = subprocess.run(cmd, env=env, cwd=env['HOME'], capture_output=True, text=True,
                          input=payload, timeout=35)
    output = [json.loads(line) for line in proc.stdout.splitlines()]
    if client:
        assert proc.returncode and len(output)==1 and output[0]['error']['code']==-32000
        return
    assert proc.returncode==0, proc.stderr[:700]
    assert [r['id'] for r in output]==[0,*range(2,len(requests))]
    tools=output[1]['result']['tools']
    assert len(tools)==148 and {t['name'] for t in tools}==set(json.loads((ROOT/'tool-names.json').read_text()))
    assert sum(bool(t['annotations']['openWorldHint']) for t in tools)==20
    for (name,args),reply in zip(calls, output[2:]):
        assert 'error' not in reply,(profile,name,reply)
        result=reply['result']
        value=result['content'][0]['text']
        if deny:
            assert result['isError'] and 'permission is off' in value,(profile,name,value[:100])
            continue
        assert not result['isError'],(profile,name,value[:125])
        row=json.loads(value)
        if name=='blume_registry':
            assert row[0]['name']=='Congress.gov'
        elif name=='blume_money':
            assert row['net_cents']==1000
        elif name=='blume_collection_preview':
            assert row['requests'][0]['host']=='api.crossref.org'
        elif name=='blume_public_collect' or name.startswith('blume_collect_') or name=='blume_collection_recheck':
            assert row['status']=='complete' and not row['counts'].get('failed'), (name,row)


def run_profile(cli, profile, local, external):
    with TemporaryDirectory(prefix='blume QA ') as tmp:
        env={'PATH':os.environ['PATH'],'HOME':tmp,'USERPROFILE':tmp,'LANG':'C.UTF-8'}
        number = '17' if profile=='llmster' else str(9 + profiles.index(profile))
        path=install(cli, env, number, 'ALLOW Demo demo@example.org')
        assert path.is_relative_to(tmp) and path.is_file()
        before=path.read_bytes()
        assert install(cli,env,profile)==path and path.read_bytes()==before
        launch=read_launch(profile,path,env)
        assert len(launch)==2 and Path(launch[1]).is_relative_to(Path(tmp)/'.blume'/'mcp')
        assert ('const profile = '+json.dumps(profile)+';') in Path(launch[1]).read_text()
        exchange(launch,env,profile,local)
        for identity in ['Anthropic','Claude','Claude Code']:
            exchange(launch,env,profile,[],client=identity)
        sim=[sys.executable,'-IBS',str(Path(__file__).resolve()),'--simulate',launch[1],profile]
        exchange(sim,env,profile,external)
        subprocess.run(['node',str(cli),'setup','--client',profile,'--revoke'],env=env,
                       cwd=tmp,capture_output=True,timeout=12,check=True)
        exchange(launch,env,profile,external,deny=True)
        print(f'{profile}: 148/148 (128 local + 20 simulated HTTP), 20 blocked after revoke, 3 excluded identities blocked',flush=True)


if __name__=='__main__':
    if not __debug__:
        raise SystemExit('Enable assertions for tests.')
    if sys.argv[1:2]==['--simulate']:
        simulated_service(*sys.argv[2:])
    else:
        from concurrent.futures import ThreadPoolExecutor
        cli=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else ROOT/'blume.mjs'
        local,external=samples()
        assert len(set(n for n,a in local))==128 and len(external)==20
        assert set(n for n,a in local+external)==set(json.loads((ROOT/'tool-names.json').read_text()))
        profiles=['qwen','openclaw','lmstudio','bionic','jan','goose','vibe','llmster']
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(lambda profile:run_profile(cli,profile,local,external),profiles))
