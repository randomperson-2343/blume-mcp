"""Local desktop offline MCP test. No network, live keys or operator settings."""
import os,sys,json,io,builtins
from contextlib import redirect_stdout,ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]/"toolkit"/"scripts"
sys.path.insert(0,str(ROOT))
results=[]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from synthetic_http import Fake, collection_examples
def denied(name,args):
    before=len(fake.urls)
    out=rpc(name,args)
    assert before==len(fake.urls) and ('error' in out or out.get('result',{}).get('isError')),out
def rpc(name,args):
    req={'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':name,'arguments':args}}
    return b.m.reply(req,state)
def approve(contact=''):
    with patch.object(sys.stdin,'isatty',return_value=True), patch.object(sys.stdout,'isatty',return_value=True),patch.object(builtins,'input',side_effect=['ALLOW '+contact]):
        assert b.setup() in (0,None)
def run(name,args):
    before=len(fake.urls)
    out=rpc(name,args)
    assert 'error' not in out,(name,out)
    r=out['result']
    assert not r['isError'],(name,r)
    t=r['content'][0]['text']
    assert ('demo@example.org' not in t and str(home) not in t and 'payload_base64' not in t)
    data=json.loads(t)
    assert data['status']=='complete' and not data['counts'].get('failed') and len(fake.urls)-before==data['attempts'],(name,t)
    results.append((name,len(fake.urls)-before))
with TemporaryDirectory() as temp,ExitStack() as stack:
    home=Path(temp)
    stack.enter_context(patch.object(Path,'home',return_value=home))
    stack.enter_context(patch.dict(os.environ,{'HOME':temp,'USERPROFILE':temp,'PATH':os.defpath,'BLUME_DATA_GOV_KEY':'SHOULD_BE_DROPPED','CONTROL_PLANE_API_KEY':'SYNTHETIC'},clear=True))
    if not __debug__:raise RuntimeError('Run this check without Python optimization.')
    import desktop_mode as b
    import collector as c
    import evidence_packet as ep
    assert 'CONTROL_PLANE_API_KEY' not in os.environ and 'BLUME_DATA_GOV_KEY' not in os.environ
    fake=Fake()
    stack.enter_context(patch.object(c,'opener',return_value=fake))
    stack.enter_context(patch('socket.socket',side_effect=AssertionError('Network disabled')))
    stack.enter_context(patch('time.sleep'))
    stack.enter_context(patch.dict(sys.modules,{'tkinter':None}))
    stack.enter_context(patch.object(builtins,'input',side_effect=AssertionError('prompted unexpectedly')))
    with patch.object(b.m,'main') as start:
        b.serve()
        start.assert_called_once_with(approved_collection=b.collect,watch_profile=b.PROFILE)
    state={'initialized':True,'ready':True,'session':b.m.workspace.empty_case(),'approved_collection':b.collect}
    tools={t['name']:t for t in b.m.TOOLS if t['annotations'].get('openWorldHint')}
    assert len(tools)==20
    spec={'resource':'R071','term':'example'}
    arguments=collection_examples(tools)
    for name,args in arguments.items():denied(name,args)
    print('No approval -> all 20 blocked, no traffic')
    with redirect_stdout(io.StringIO()):approve()
    assert b.status()==0
    with patch.object(b,'PROFILE','hermes'):
        assert b.status()==12
        denied('blume_public_collect',spec)
        with redirect_stdout(io.StringIO()):approve()
        assert b.status()==0
        with redirect_stdout(io.StringIO()):b.revoke()
        assert b.status()==12
    assert b.status()==0
    print('Public grants and revocation are isolated between Hermes and Codex.')
    denied('blume_collect_issuer',{'cik':'1'})
    denied('blume_public_collect',{'resource':'R002','term':'https://www.govinfo.gov/test.pdf','mode':'document'})
    denied('blume_public_collect',dict(spec,term='example?token=secret'))
    denied('blume_public_collect',dict(spec,path='manual'))
    denied('blume_public_collect',{'resource':'R025','term':'test'})
    denied('blume_collect_batch',{'items':[spec],'rounds':2})
    denied('blume_collect_batch',{'items':[dict(spec,term='test'+str(i)) for i in range(4)]})
    with patch.dict(os.environ,{'SSH_CONNECTION':'remote'}):
        denied('blume_public_collect',spec)
    print('Without local SEC contact issuer blocked. Document, credential-like query, path, keyed source, multi-round, oversized and remote attempts all denied.')
    run('blume_public_collect',spec);run('blume_public_collect',spec)
    with redirect_stdout(io.StringIO()):b.revoke()
    denied('blume_public_collect',spec)
    print('Two consecutive bounded queries used the saved permission. Revoke denied a third immediately.')
    with redirect_stdout(io.StringIO()):approve('Demo demo@example.org')
    for name,args in arguments.items():run(name,args)
    assert {name for name,n in results}==set(tools)
    assert fake.contacts==['data.sec.gov','data.sec.gov'],fake.contacts
    assert all('SHOULD_BE_DROPPED' not in url for url in fake.urls)
    pkts=list(home.rglob('*.blumeevidence'))
    receipts=list(home.rglob('*.receipt'))
    assert len(pkts)==len(receipts)==len(fake.urls)
    for pkt in pkts:
        raw=pkt.read_bytes()
        assert b'demo@example.org' not in raw and b'SHOULD_BE_DROPPED' not in raw
        ep.load_bytes(raw)
    print('20/20 collection tools passed with synthetic inputs. Verified',len(pkts),'local packets and receipts against',len(fake.urls),'simulated HTTP requests.')
    with redirect_stdout(io.StringIO()):b.revoke()
    for name,args in arguments.items():denied(name,args)
    print('All 20 blocked after revocation')
    with redirect_stdout(io.StringIO()):approve()
    for i in range(b.DAILY-len(fake.urls)):run('blume_public_collect',spec)
    assert len(fake.urls)==60
    denied('blume_public_collect',spec)
    with redirect_stdout(io.StringIO()):
        with redirect_stdout(io.StringIO()):b.revoke()
        with redirect_stdout(io.StringIO()):approve()
    denied('blume_public_collect',spec)
    print('Verified 60-request daily limit and no reset on reapproval.')
    with redirect_stdout(io.StringIO()):b.revoke()
