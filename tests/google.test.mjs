import test from 'node:test';
import assert from 'node:assert/strict';
import {existsSync, linkSync, mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {dirname,join} from 'node:path';
import {googlePlatforms,planGoogle} from '../google.mjs';

const launch = {command:'C:\\Program Files\\node.exe', args:['C:\\Example\\Blume Catalog\\史料.mjs']};
function fixture(t, id) {
  const home = mkdtempSync(join(tmpdir(),'blume-google-'));
  t.after(() => rmSync(home,{recursive:true,force:true}));
  const path = join(home,'.gemini',id === 'gemini' ? 'settings.json' : 'config/mcp_config.json');
  const plan = (entry = launch) => planGoogle(id,entry,home);
  const write = value => {
    mkdirSync(dirname(path),{recursive:true});
    writeFileSync(path,value);
  };
  return {home,path,plan,write};
}

for (const {id} of googlePlatforms) {
  test(id + ' creates a plan without writing and recognizes a repeated installation', t => {
    const {home,path,plan,write} = fixture(t,id);
    const result = plan();
    assert.equal(result.path,path);
    assert.equal(result.before,null);
    assert.equal(existsSync(join(home,'.gemini')),false);
    assert.deepEqual(JSON.parse(result.after),{mcpServers:{blume:launch}});
    write(result.after);
    assert.deepEqual(plan(),{path,before:result.after,after:result.after});
  });
  test(id + ' leaves other settings and exact numbers untouched', t => {
    const {path,plan,write} = fixture(t,id);
    const before = '{\r\n  "ui":{"n":9223372036854775807},\r\n  "mcpServers":{"old":{"command":"other"}}\r\n}\r\n';
    write(before);
    const result = plan();
    assert.equal(result.before,before);
    assert.equal(readFileSync(path,'utf8'),before);
    assert(result.after.includes('"ui":{"n":9223372036854775807}'));
    assert(result.after.includes('"old":{"command":"other"}'));
    assert(!/(?<!\r)\n/.test(result.after));
    assert.deepEqual(JSON.parse(result.after).mcpServers.blume,launch);
  });
  test(id + ' rejects conflicts, duplicate keys and invalid files without exposing content', t => {
    const {path,plan,write} = fixture(t,id);
    for (const input of ['null','[]','{"secret":"do-not-log", bad}', '{"mcpServers":[]}',
      '{"mcpServers":{},"mcp\\u0053ervers":{}}','{"mcpServers":{"blume":{"command":"custom"}}}',
      '{"mcpServers":{"Blume":{"command":"custom"}}}', '{"mcpServers":{"blume":{"serverUrl":"remote"}}}',
      JSON.stringify({mcpServers:{blume:{...launch,disabled:true}}}),Buffer.from([255])]) {
      write(input);
      assert.throws(plan,err => !err.message.includes('do-not-log'));
      assert.deepEqual(readFileSync(path),Buffer.from(input));
    }
    assert.throws(()=>plan({command:'node',args:['$WORKSPACE/other']}));
  });
  test(id + ' declines a linked settings file', t => {
    const {home,path,plan} = fixture(t,id);
    const other = join(home,'other');
    writeFileSync(other,'{}');
    mkdirSync(dirname(path),{recursive:true});
    linkSync(other,path);
    assert.throws(plan);
    if (process.platform !== 'win32') {
      rmSync(path);
      symlinkSync(other,path);
      assert.throws(plan);
    }
    assert.equal(readFileSync(other,'utf8'),'{}');
  });
}

test('Gemini CLI discovery rules are respected', t => {
  const {plan,write} = fixture(t,'gemini');
  for (const mcp of [{allowed:[]},{allowed:['other']},{excluded:['blume']}]) {
    write(JSON.stringify({mcp}));
    assert.throws(plan);
  }
  const mcp = {allowed:['blume'],excluded:['other']};
  write(JSON.stringify({mcp}));
  assert.deepEqual(JSON.parse(plan().after).mcp,mcp);
});
