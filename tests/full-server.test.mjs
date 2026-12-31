// Integration tests against the actual stdio launcher. All evidence is synthetic.
// Test network operations only at the remote-session rejection boundary.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';

const server = fileURLToPath(new URL('../server.mjs', import.meta.url));
const scripts = fileURLToPath(new URL('../toolkit/scripts/', import.meta.url));
const options = {
  encoding:'utf8', timeout:30000, maxBuffer:4 * 1024 * 1024,
  env:{...process.env, PYTHON_MANAGER_AUTOMATIC_INSTALL:'false', CODEX_CLOUD:'1', DISPLAY:''}
};

// Read the original registries independently of the installed manifest. Reuse
// their own public synthetic examples and run the calls through the Node entry.
function fixtures() {
  const program = `
import sys, json
sys.path.insert(0, sys.argv[1])
import blume_mcp as m, collector_mcp as c, engine, analysis_tools
import selftest, analysis_selftest
def sample(case):
    data = {k:case[k] for k in engine.GROUPS if case[k]}
    for s in data['sources']:
        s.pop('sha256')
    return data
base = {}
examples = selftest.TestTools('test_all_tools')
examples.call = lambda name, args, case: base.update({name:args})
examples.test_all_tools()
analytics = {prefix+k:v for mod,prefix in analysis_tools.MODULES for k,v in mod.EXAMPLES.items()}
print(json.dumps(dict(
    names=[t['name'] for t in m.GENERAL + m.PRIVATE + c.TOOLS],
    cases=[[sample(selftest.fixture()),base],[sample(analysis_selftest.fixture()),analytics]]
)))
`;
  const commands = process.platform === 'win32'
    ? [['py', '-3'], ['python'], ['python3']] : [['python3'], ['python']];
  let reason;
  for (const [exe, ...prefix] of commands) {
    const p = spawnSync(exe, [...prefix,'-IBS','-c',program,scripts], options);
    if (p.status === 0) return JSON.parse(p.stdout);
    reason ||= p.stderr || p.error?.message;
  }
  assert.fail('Python fixture preparation failed. '+reason);
}
const original = fixtures();
const msg = (id,method,params={}) => ({jsonrpc:'2.0',id,method,params});
const start = [
  msg(1,'initialize',{protocolVersion:'2025-11-25',capabilities:{},clientInfo:{name:'blume-test',version:'1'}}),
  msg(undefined,'notifications/initialized')
];
const call = (id,name,args={}) => msg(id,'tools/call',{name:'blume_'+name,arguments:args});
function exchange(frames) {
  const input = frames.map(f=>typeof f === 'string' ? f : JSON.stringify(f)).join('\n')+'\n';
  const p = spawnSync(process.execPath,[server],{...options,input});
  assert.equal(p.status,0,p.stderr || p.error?.message);
  const replies = p.stdout.trim().split('\n').map(line=>JSON.parse(line));
  const ids = frames.flatMap(f=>typeof f==='string' ? [null] : f.id===undefined ? [] : [f.id]);
  assert.deepEqual(replies.map(r=>r.id),ids);
  assert.ok(replies.every(r=>r.jsonrpc==='2.0'));
  return replies;
}
function data(reply) {
  assert.ok(reply.result && !reply.result.isError,JSON.stringify(reply).slice(0,500));
  return JSON.parse(reply.result.content[0].text);
}
function rejected(reply) {
  assert.ok(reply.error || reply.result?.isError,JSON.stringify(reply).slice(0,500));
}

test('one MCP endpoint keeps all 142 original tools and adds four privacy tools and two Watch tools with input schemas',()=>{
  const [init,list] = exchange([...start,msg(2,'tools/list')]);
  assert.equal(init.result.protocolVersion,'2025-11-25');
  assert.equal(init.result.serverInfo.name,'blume');
  const tools = list.result.tools;
  assert.equal(tools.length,148);
  assert.equal(new Set(tools.map(t=>t.name)).size,148);
  assert.deepEqual(tools.map(t=>t.name).sort(),[...original.names,'blume_privacy_plan','blume_exposure_review','blume_device_review','blume_mobile_review','blume_watch_digest','blume_watch_parallels'].sort());
  for (const tool of tools) {
    assert.equal(tool.inputSchema.type,'object',tool.name);
    assert.equal(tool.inputSchema.additionalProperties,false,tool.name);
    assert.ok(tool.description,tool.name);
  }
  assert.equal(tools.find(t=>t.name==='blume_public_collect').annotations.openWorldHint,true);
});

test('fresh session is empty and public collection planning is local',()=>{
  const item = {resource:'R071',term:'public libraries'};
  const [,overview,money,records,registry,list,preview] = exchange([...start,
    call(2,'overview'),call(3,'money'),call(4,'records',{collection:'sources'}),
    call(5,'registry',{query:'Congress',limit:1}),call(6,'collection_list',{limit:1}),
    call(7,'collection_preview',{items:[item,item],rounds:2})
  ]);
  assert.equal(data(overview).counts.sources,0);
  assert.equal(data(money).net_cents,0);
  assert.equal(data(records).total,0);
  assert.equal(data(registry)[0].name,'Congress.gov');
  assert.equal(data(list).records[0].name,'Congress.gov');
  assert.equal(data(preview).max_requests,2);
  assert.equal(data(preview).requests[0].host,'api.crossref.org');
});

test('all 20 external operations reject remote calls before any collection',()=>{
  const [,listed] = exchange([...start,msg(2,'tools/list')]);
  const external = listed.result.tools.filter(t=>t.annotations.openWorldHint);
  assert.equal(external.length,20);
  const fields = {
    item_id:1, resource:'R071', items:[{resource:'R071',term:'sample'}]
  };
  const calls = external.map(({name,inputSchema})=>{
    const args = Object.fromEntries(inputSchema.required.map(k=>[k,fields[k] ?? 'sample']));
    return msg(name,'tools/call',{name,arguments:args});
  });
  for (const reply of exchange([...start,...calls]).slice(1)) {
    assert.equal(reply.result?.isError,true,reply.id);
    assert.match(reply.result.content[0].text,/local desktop/i,reply.id);
  }
});

test('all 120 catalog and analysis tools run against synthetic evidence over stdio',()=>{
  const exercised = new Set();
  for (const [public_data,examples] of original.cases) {
    const calls = Object.entries(examples).map(([name,args])=>call(name,name,args));
    const [,loaded,...results] = exchange([...start,call('load','overview',{public_data}),...calls]);
    assert.equal(data(loaded).counts.sources,public_data.sources.length);
    for (const result of results) {
      const value = data(result);
      if (result.id==='money') assert.equal(value.net_cents,1000);
      if (result.id==='social_inventory') assert.equal(value.captures_analyzed,4);
      if (result.id==='drive_snapshot_delta') assert.equal(value.records[0].status,'content_changed');
      exercised.add('blume_'+result.id);
    }
  }
  assert.equal(exercised.size,120);
  assert.deepEqual([...exercised].sort(),original.names.slice(0,120).sort());
});

test('session data survives calls, clears on reset and cannot cross a process boundary',()=>{
  const load = call(2,'overview',{public_data:{sources:[{id:'S1',text:'The meeting began at noon.'}]}});
  const [,loaded,source,reset,after] = exchange([...start,load,call(3,'source',{id:'S1'}),
    call(4,'overview',{reset:true}),call(5,'records',{collection:'sources'})]);
  assert.equal(data(loaded).counts.sources,1);
  assert.equal(data(source).text,'The meeting began at noon.');
  assert.equal(data(reset).counts.sources,0);
  assert.equal(data(after).total,0);
  data(exchange([...start,load])[1]);
  assert.equal(data(exchange([...start,call(2,'overview')])[1]).counts.sources,0);
  const [, ,failed,empty] = exchange([...start,load,
    call(3,'overview',{public_data:{sources:[{id:'S1'}]}}),call(4,'overview')]);
  rejected(failed);
  assert.equal(data(empty).counts.sources,0);
});

test('invalid or private inputs never become tool calls or leak into errors',()=>{
  const sentinel = 'synthetic-private-value';
  const [,malformed,...rest] = exchange([...start,'{bad json',
    call(2,'unknown'),call(3,'money',{path:sentinel}),
    call(4,'registry',{query:'Congress',limit:true}),
    call(5,'overview',{public_data:{privacy:'sealed',vault:sentinel}}),
    call(6,'overview',{public_data:{sources:[{id:'S1',path:sentinel}]}}),
    call(7,'collection_preview',{items:[{resource:'R071',term:'demo',headers:{key:sentinel}}]}),
    msg(8,'tools/list',{cursor:sentinel}),msg(9,'ping')
  ]);
  assert.equal(malformed.error.code,-32700);
  assert.ok(rest.pop().result);
  rest.forEach(rejected);
  assert.ok(!JSON.stringify(rest).includes(sentinel));
});

test('metadata discovery and requests use the same tool registry',()=>{
  const protocol='2026-07-28';
  const ns='io.modelcontextprotocol/';
  const _meta = {[ns+'protocolVersion']:protocol,[ns+'clientCapabilities']:{}};
  const [discovery,list,method,bad] = exchange([
    msg(1,'server/discover',{_meta}), msg(2,'tools/list',{_meta}),
    msg(3,'tools/call',{_meta,name:'blume_methods',arguments:{topic:'scope'}}),
    msg(4,'tools/list',{_meta:{..._meta,[ns+'protocolVersion']:'invalid'}})
  ]);
  assert.ok(discovery.result.supportedVersions.includes(protocol));
  assert.equal(discovery.result.cacheScope,'private');
  assert.equal(discovery.result.ttlMs,0);
  assert.equal(list.result.tools.length,148);
  assert.equal(list.result.resultType,'complete');
  assert.equal(list.result.cacheScope,'private');
  assert.equal(list.result.ttlMs,0);
  assert.ok(data(method).scope);
  rejected(bad);
});

test('identified excluded clients terminate the legacy and metadata sessions',()=>{
  for (const params of [
    {protocolVersion:'2025-11-25',clientInfo:{name:'Claude Code'}},
    {_meta:{'io.modelcontextprotocol/clientInfo':{name:'Anthropic agent'}}}
  ]) {
    const frames = [msg(1,'initialize',params),...start,msg(9,'tools/list')];
    const p=spawnSync(process.execPath,[server],{...options,input:frames.map(x=>JSON.stringify(x)).join('\n')+'\n'});
    assert.equal(p.status,1);
    assert.equal(JSON.parse(p.stdout).error.code,-32000);
  }
});
