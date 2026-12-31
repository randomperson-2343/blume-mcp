import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync, mkdirSync, writeFileSync, readFileSync, rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {desktopPlan} from '../desktop.mjs';
import {findPython} from '../server.mjs';
import {spawnSync} from 'node:child_process';

const tools=JSON.parse(readFileSync(new URL('../tool-names.json',import.meta.url),'utf8'))
  .filter(n=>/^blume_(public_collect$|collection_recheck$|collect_)/.test(n)).sort();
function fixture(t) {
  const home=mkdtempSync(join(tmpdir(),'blume test '));
  t.after(()=>rmSync(home,{recursive:true,force:true}));
  const launch={command:process.execPath,args:[join(home,'.blume','mcp','0.4.4-0123456789abcdef','server.mjs')]};
  mkdirSync(join(home,'.codex'));
  const path=join(home,'.codex','config.toml');
  return {write:text=>writeFileSync(path,text),plan:python=>desktopPlan(launch,home,tools,python)};
}
test('one choice scopes approvals to 20 external operations, and removes only that block',t=>{
  const {write,plan}=fixture(t);
  const raw='# keep\r\n[mcp_servers.other]\r\ncommand = "path"\r\n';
  write(raw);
  const p=plan();
  assert.ok(p.allowed.startsWith(raw));
  assert.equal(p.allowed.match(/approval_mode/g).length,20);
  assert.ok(!p.allowed.includes('default_tools_approval_mode'));
  assert.ok(!p.allowed.includes('blume_overview'));
  const tail='[profiles.other]\r\nmodel = "example"\r\n';
  write(p.allowed+tail);
  assert.equal(plan().allowed,p.allowed+tail);
  assert.equal(plan().revoked,p.standard+tail);
  write(p.allowed.replace('"approve"','"prompt"'));
  assert.throws(()=>plan());
});
test('desktop profile with arrays of tables is append-only and preserves custom settings',t=>{
  const {write,plan}=fixture(t);
  const {python}=findPython();
  if(spawnSync(python,['-ISB','-c','import tomllib']).status!==0) return t.skip('requires tomllib');
  const raw='[[skills.config]]\npath = "path"\nenabled = true\n';
  write(raw);
  const p=plan(python);
  assert.ok(p.allowed.startsWith(raw));
  write(p.allowed);
  assert.equal(plan(python).allowed,p.allowed);
  assert.equal(plan(python).revoked,p.standard);
  write(raw+'[mcp_servers.blume]\ncommand="something else"\n');
  assert.throws(()=>plan(python));
  write(raw+'[[unfinished');
  assert.throws(()=>plan(python));
});
