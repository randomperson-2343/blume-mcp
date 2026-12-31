import test from 'node:test';
import assert from 'node:assert/strict';
import {existsSync, linkSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {dirname, join} from 'node:path';
import {planStudio} from '../studio.mjs';

function setup(t,id) {
  const home = mkdtempSync(join(tmpdir(),'blume studio '));
  t.after(() => rmSync(home,{recursive:true,force:true}));
  const runtime = tag => ({command:process.execPath,args:[join(home,'.blume','mcp',tag,'server.mjs')]});
  const launch = runtime('0.4.6-0123456789abcdef');
  const plan = (env={},platform='linux',entry=launch) => planStudio(id,entry,home,env,platform);
  const path = id === 'llmster' ? join(home,'.lmstudio','.internal','ng-mcp.json')
    : id === 'bionic' ? join(home,'.lmstudio','apps','bionic','.internal','ng-mcp.json')
    : id === 'lmstudio' ? join(home,'.lmstudio','mcp.json') : join(home,'.local','share','Jan','data','mcp_config.json');
  const write = (data,file=path) => {
    mkdirSync(dirname(file),{recursive:true});
    writeFileSync(file,typeof data === 'string' ? data : JSON.stringify(data));
  };
  return {home,launch,plan,runtime,path,write};
}

for (const id of ['lmstudio','bionic','llmster','jan']) {
  test(id+' plans a native, enabled stdio entry and repeats cleanly',t=>{
    const {plan,launch,path,write} = setup(t,id);
    const doc = plan();
    assert.equal(doc.path,path);
    assert.equal(doc.before,null);
    assert.ok(!existsSync(path));
    const cfg = JSON.parse(doc.after);
    if (['bionic','llmster'].includes(id)) {
      assert.equal(cfg.servers.length,1);
      const item = cfg.servers[0];
      assert.equal(item.name,'blume');
      assert.match(item.id,/^[a-f0-9-]{36}$/);
      assert.equal(item.enabled,true);
      assert.equal(item.hideFromAgentUnlessMentioned,false);
      assert.deepEqual(item.connection,{type:'stdio',...launch,env:{}});
    } else {
      assert.deepEqual(cfg.mcpServers.blume,id === 'jan' ? {...launch,active:true,env:{}} : launch);
      if (id === 'jan') assert.deepEqual(cfg.mcpSettings,{});
    }
    write(doc.after);
    assert.equal(plan().after,doc.after);
  });

  test(id+' leaves other entries intact, migrates only the script and preserves line endings',t=>{
    const {plan,write,runtime,launch} = setup(t,id);
    const other = '{"name":"other","id":"3ea0741e-872f-41b6-8069-e53a000051bf","enabled":false,"connection":{"type":"stdio","command":"other","args":[],"env":{"NUMBER":123456789012345678901}}}';
    const text = (['bionic','llmster'].includes(id) ? '{"servers":['+other+']}' : '{"mcpServers":{"other":'+other+'}}')+'\r\n';
    write(text);
    const prev = runtime('0.4.5-0000000000000000');
    const initial = plan({},'linux',prev).after;
    assert.ok(initial.includes(other));
    assert.ok(!/(?<!\r)\n/.test(initial));
    write(initial);
    assert.equal(plan().after,initial.replace(JSON.stringify(prev.args[0]),JSON.stringify(launch.args[0])));
  });

  test(id+' rejects duplicates, conflicting settings, disabled servers, hardlinks and unsafe parameters',t=>{
    const {plan,path,launch,write} = setup(t,id);
    const cfg = JSON.parse(plan().after);
    if (['bionic','llmster'].includes(id)) cfg.servers[0].enabled=false;
    else if (id === 'jan') cfg.mcpServers.blume.active=false;
    else cfg.mcpServers.blume.command='custom';
    for (const text of [JSON.stringify(cfg), '{"servers":[],"servers":[]}', '{"mcpServers":{},"mcpS\\u0065rvers":{}}',
      '{"mcpServers":{"BLUME":{}}}', '{"mcpServers":{"blume":{"command":"secret-test-value"}}}', 'null', '[]', '["secret-test-value",}']) {
      write(text);
      assert.throws(plan,err=>!err.message.includes('secret-test-value'));
      assert.equal(readFileSync(path,'utf8'),text);
    }
    write(['bionic','llmster'].includes(id) ? {servers:[]} : {});
    assert.throws(()=>plan({},'linux',{...launch,args:['${HOME}/script']}));
    linkSync(path,path+'.other');
    assert.throws(plan);
  });
}

test('Jan follows OS defaults, data overrides and custom data folders without editing settings',t=>{
  const {home,plan,write} = setup(t,'jan');
  const mac = join(home,'Library','Application Support','Jan');
  assert.equal(plan({},'darwin').path,join(mac,'data','mcp_config.json'));
  assert.equal(plan({},'win32').path,join(home,'AppData','Roaming','Jan','data','mcp_config.json'));
  const base = join(home,'roaming');
  for (const [env,os] of [[{APPDATA:base},'win32'],[{XDG_DATA_HOME:base},'linux'],[{JAN_DATA_ROOT:base},'darwin']]) {
    assert.equal(plan(env,os).path,join(base,'Jan','data','mcp_config.json'));
  }
  const custom = join(home,'Jan Documents');
  write({data_folder:custom},join(mac,'settings.json'));
  assert.equal(plan({},'darwin').path,join(custom,'mcp_config.json'));
  assert.equal(plan({JAN_DATA_FOLDER:base},'darwin').path,join(base,'mcp_config.json'));
  assert.throws(()=>plan({JAN_DATA_FOLDER:'relative'}));
});

test('Jan rejects excluded router models and global CLI providers',t=>{
  const {home,plan,write} = setup(t,'jan');
  write({mcpSettings:{routerModelProvider:'anthropic'}});
  assert.throws(plan,/excludes/);
  write({});
  write('[providers.cloud]\nmodel = "claude-code"\n',join(home,'.jan','config.toml'));
  assert.throws(plan,/excludes/);
});

test('LM Studio and Bionic honor the home pointer and stay separate',t=>{
  const {home,plan,launch,write} = setup(t,'lmstudio');
  const base = join(home,'custom models');
  const pointer = join(home,'.lmstudio-home-pointer');
  write(base+'\n',pointer);
  assert.equal(plan().path,join(base,'mcp.json'));
  assert.equal(planStudio('bionic',launch,home).path,join(base,'apps','bionic','.internal','ng-mcp.json'));
  write('../relative',pointer);
  assert.throws(plan);
});

test('Bionic rejects duplicate IDs, duplicate names and incompatible storage layouts',t=>{
  const {plan,write} = setup(t,'bionic');
  const entry = JSON.parse(plan().after).servers[0];
  for (const item of [{...entry,name:'other'}, {...entry,id:'33a0741e-872f-41b6-8069-e53a000051bf'},{}]) {
    write({servers:[entry,item]});
    assert.throws(plan);
  }
  write({servers:[],mcpServers:{}});
  assert.throws(plan);
});
