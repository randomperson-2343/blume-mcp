import assert from 'node:assert/strict';
import {existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {dirname, join} from 'node:path';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {planPi} from '../pi.mjs';

const home = mkdtempSync(join(tmpdir(), 'blume pi '));
try {
  const runtime = fileURLToPath(new URL('../server.mjs', import.meta.url));
  const input = {command:process.execPath, args:[runtime], env:{TEST:'do-not-forward'}};
  const {path,before,after} = planPi(input, home);
  assert.equal(path, join(home,'.pi','agent','extensions','blume.ts'));
  assert.equal(before, null);
  assert.ok(!existsSync(path));
  assert.ok(!after.includes('do-not-forward'));
  assert.throws(() => planPi({...input, args:[runtime,'private']},home));
  mkdirSync(dirname(path),{recursive:true});
  writeFileSync(path,after);
  assert.equal(planPi(input, home).before, after);
  writeFileSync(path,'// existing extension');
  assert.throws(() => planPi(input,home));
  const load = (await import('data:text/javascript;base64,'+Buffer.from(after).toString('base64'))).default;
  const handlers = {};
  let server;
  assert.throws(() => load({}));
  load({
    on(name, handler) { handlers[name] = handler; },
    registerMcpServer(name, settings) { assert.equal(name, 'blume'); server = settings; },
    unregisterMcpServer(name) { assert.equal(name, 'blume'); server = undefined; }
  });
  const model = {provider:'local', id:'qwen', headers:{token:'do-not-forward'}};
  const call = (m=model, name='blume_methods') => handlers.tool_call({toolName:'mcp__blume__'+name}, {model:m});
  handlers.session_start({}, {});
  assert.equal(server, undefined);
  handlers.session_start({}, {model});
  assert.equal(server.exposure, 'hidden');
  assert.ok(!JSON.stringify(server).includes('do-not-forward'));
  assert.equal(call(), undefined);
  assert.equal(call(model, 'blume_overview'), undefined);
  assert.equal(call(model, 'blume_public_collect'), undefined);
  assert.equal(call(model, 'blume_unknown').block, true);
  const req = (id,method,params={}) => JSON.stringify({id,jsonrpc:'2.0',method,params});
  const run = spawnSync(server.command, server.args, {encoding:'utf8', timeout:20000, cwd:home,
    env:{...process.env,HOME:home, USERPROFILE:home, APPDATA:home, XDG_CONFIG_HOME:home},
    input:[req(1,'initialize',{protocolVersion:'2025-11-25',clientInfo:{name:'pi',version:'test'},capabilities:{}}),
      req(undefined,'notifications/initialized'), req(2,'tools/list'),
      req(3,'tools/call',{name:'blume_methods',arguments:{topic:'scope'}})].join('\n')+'\n'});
  assert.equal(run.status, 0);
  const [,list,reply] = run.stdout.trim().split('\n').map(row => JSON.parse(row).result);
  assert.equal(new Set(list.tools.map(t=>t.name)).size, 148);
  assert.equal(list.tools.length, 148);
  for (const {name} of list.tools) assert.equal(call(model, name), undefined);
  assert.deepEqual(server.toolExposure,Object.fromEntries(list.tools.map(t=>[t.name,'direct'])));
  assert.ok(JSON.parse(reply.content[0].text).scope);
  for (const blocked of [{provider:'Anthropic',id:'test'}, {provider:'router',id:'vendor/Claude-XYZ'},
    {provider:'test',id:'model',api:'anthropic-messages'}, undefined]) {
    assert.equal(handlers.tool_call({toolName:'mcp__blume__blume_methods'},{model:blocked}).block,true);
    handlers.model_select({model:blocked});
    assert.equal(server, undefined);
    handlers.model_select({model});
    assert.ok(server);
  }
  handlers.message_end({message:{role:'assistant',provider:'router',model:'anthropic/test'}});
  assert.equal(call().block,true);
  assert.equal(handlers.tool_call({toolName:'other'},{}), undefined);
  handlers.message_end({message:{role:'assistant',provider:'local',model:'qwen'}});
  assert.equal(call(),undefined);
  console.log('PASS Pi extension fixture, provider checks and actual local MCP runtime');
} finally { rmSync(home,{recursive:true,force:true}); }
