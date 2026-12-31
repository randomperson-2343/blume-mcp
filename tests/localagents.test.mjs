import {test} from 'node:test';
import assert from 'node:assert/strict';
import {existsSync,linkSync,mkdirSync,mkdtempSync,readFileSync,rmSync,writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {dirname,join} from 'node:path';
import {planLocalAgent} from '../localagents.mjs';

const launch={command:process.execPath,args:['C:\\A path with spaces\\資料\\server.mjs']};
function fixture(t,id) {
  const home=mkdtempSync(join(tmpdir(),'blume-local-agents-'));
  t.after(()=>rmSync(home,{recursive:true,force:true}));
  const path=id==='qwen' ? join(home,'.qwen','settings.json') : join(home,'.openclaw','openclaw.json');
  const write=text=>{mkdirSync(dirname(path),{recursive:true});writeFileSync(path,text);};
  const plan=(entry=launch,env={})=>planLocalAgent(id,entry,home,env);
  const wrap=servers=>id==='qwen'?{mcpServers:servers}:{mcp:{servers}};
  return {home,path,write,plan,wrap};
}

for (const id of ['qwen','openclaw']) {
  test(id+' creates native stdio settings without writing and is idempotent',t=>{
    const {home,path,write,plan,wrap}=fixture(t,id);
    const result=plan();
    assert.equal(result.path,path);
    assert.equal(result.before,null);
    assert(!existsSync(dirname(path)));
    assert.deepEqual(JSON.parse(result.after),wrap({blume:launch}));
    write(result.after);
    assert.deepEqual(plan(),{path,before:result.after,after:result.after});
    assert.throws(()=>plan({...launch,args:['${malicious}']}));
    assert.throws(()=>planLocalAgent('claude-code',launch,home));
  });
  test(id+' preserves unrelated fields, comments, CRLF and exact integers',t=>{
    const {write,plan,path,wrap}=fixture(t,id);
    const body=JSON.stringify(wrap({other:{command:'original',args:['one']}}));
    const before='{\r\n  // Original settings\r\n  "id":9223372036854775807,\r\n'+body.slice(1,-1)+',\r\n}\r\n';
    write(before);
    const {after}=plan();
    assert(after.includes('"id":9223372036854775807'));
    assert(after.includes('// Original settings'));
    assert(after.includes('"other":{"command":"original","args":["one"]}'));
    assert(!/(?<!\r)\n/.test(after));
    assert.equal(readFileSync(path,'utf8'),before);
    write(after);
    assert.equal(plan().after,after);
  });
  test(id+' refuses invalid settings and leaves custom servers intact',t=>{
    const {path,plan,wrap,write}=fixture(t,id);
    for (const src of ['[]','null','{"secret":"do-not-print",bad}', '{"mcp":false}', '{"a":1,"\\u0061":2}',
      JSON.stringify(wrap([])),JSON.stringify(wrap({Blume:launch})),JSON.stringify(wrap({blume:42})),
      JSON.stringify(wrap({blume:{...launch,disabled:true}})),JSON.stringify(wrap({blume:{command:'other',args:[]}})),
      JSON.stringify(wrap({blume:{...launch,args:['custom.mjs']}})),Buffer.from([255])]) {
      write(src);
      assert.throws(()=>plan(),e=>!e.message.includes('do-not-print'));
      assert.deepEqual(readFileSync(path),Buffer.from(src));
    }
  });
  test(id+' rejects linked files',t=>{
    const {home,path,write,plan}=fixture(t,id);
    write('{}');
    linkSync(path,join(home,'elsewhere'));
    assert.throws(()=>plan());
  });
  test(id+' migrates only a previous Blume-owned server path',t=>{
    const {home,write,plan,wrap}=fixture(t,id);
    const entry=n=>({command:process.execPath,args:[join(home,'.blume','mcp','0.4.'+n+'-abcd012345670000','server.mjs')]});
    const original=JSON.stringify(wrap({blume:entry(5)}));
    write(original);
    assert.equal(plan(entry(6)).after,original.replace('0.4.5-','0.4.6-'));
  });
  test(id+' blocks excluded model, authentication, fallback and delegate routes',t=>{
    const {write,plan}=fixture(t,id);
    for (const cfg of [{model:{name:'Claude'}},{security:{auth:{selectedType:'anthropic'}}},
      {agents:{defaults:{model:{primary:'local',fallbacks:['thirdparty/claude-4']}}}},
      {agents:{list:[{model:'claude-code'}]}}]) {
      write(JSON.stringify(cfg));
      assert.throws(()=>plan(),/excludes/i);
    }
  });
}

test('Qwen Code honors QWEN_HOME and MCP restrictions including wildcards',t=>{
  const {home,write,plan}=fixture(t,'qwen');
  assert.equal(plan(launch,{QWEN_HOME:join(home,'profile')}).path,join(home,'profile','settings.json'));
  for (const mcp of [{allowed:[]},{allowed:['other']},{excluded:['b*u?e']},{excluded:['*']},{serverCommand:'remote'}]) {
    write(JSON.stringify({mcp}));
    assert.throws(()=>plan());
  }
  const mcp={allowed:['blume'],excluded:['x*','other']};
  write(JSON.stringify({mcp}));
  assert.deepEqual(JSON.parse(plan().after).mcp,mcp);
});

test('OpenClaw honors home, profile, state directory and config path precedence',t=>{
  const {home,plan}=fixture(t,'openclaw');
  const env={OPENCLAW_HOME:join(home,'isolated'),OPENCLAW_PROFILE:'work'};
  assert.equal(plan(launch,env).path,join(env.OPENCLAW_HOME,'.openclaw-work','openclaw.json'));
  env.OPENCLAW_STATE_DIR='~/state';
  assert.equal(plan(launch,env).path,join(env.OPENCLAW_HOME,'state','openclaw.json'));
  env.OPENCLAW_CONFIG_PATH=join(home,'custom.json');
  assert.equal(plan(launch,env).path,env.OPENCLAW_CONFIG_PATH);
  assert.throws(()=>plan(launch,{OPENCLAW_CONFIG_READONLY:'1'}));
  assert.throws(()=>plan(launch,{OPENCLAW_PROFILE:'../outside'}));
  assert.throws(()=>plan(launch,{OPENCLAW_CONFIG_PATH:'relative'}));
});

test('OpenClaw preserves nested JSON5 comments, bare keys and quoted strings',t=>{
  const {write,plan}=fixture(t,'openclaw');
  const raw="{ agents:{defaults:{model:{primary:'ollama/qwen'}}}, /* note */ mcp:{servers:{other:{command:'with \"quotes\"',args:['test'],},},},}";
  write(raw);
  const result=plan();
  assert(result.after.startsWith(raw.slice(0,raw.indexOf('other:'))));
  assert(result.after.endsWith(raw.slice(raw.indexOf('other:'))));
  assert(result.after.includes('"blume"'));
  write(result.after);
  assert.equal(plan().after,result.after);
  for (const src of ["{mcp:{servers:{}},'mcp':{}}","{mcp:{servers:{blume:{url:'remote'}}}}",
    "{agents:{$include:'agents.json5'}}","{mcpServers:{}}","{mcp:{servers:{},broken:undefined}}"]) {
    write(src);
    assert.throws(()=>plan());
  }
});
