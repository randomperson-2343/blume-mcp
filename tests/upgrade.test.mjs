import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdirSync,mkdtempSync,readFileSync,rmSync,writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {dirname,join} from 'node:path';
import {planConfig} from '../config.mjs';
import {planGoogle} from '../google.mjs';
import {planOpenCode} from '../opencode.mjs';
import {planPi} from '../pi.mjs';

const fromTag='0.4.1-f5349dbe8e1c68ec';
const toTag='0.7.1-f12edcafedecaf12';

function fixture(t,id) {
  const home=mkdtempSync(join(tmpdir(),'blume migration '));
  t.after(()=>rmSync(home,{recursive:true,force:true}));
  const launch=tag=>({command:process.execPath,args:[join(home,'.blume','mcp',tag,'server.mjs')]});
  const old=launch(fromTag), target=launch(toTag);
  const plan=(entry=target)=>({
    pi:planPi, opencode:planOpenCode,
    gemini:planGoogle.bind(null,id),antigravity:planGoogle.bind(null,id)
  }[id] ?? planConfig.bind(null,id))(entry,home);
  const path=plan().path;
  mkdirSync(dirname(path),{recursive:true});
  const write=text=>writeFileSync(path,text);
  return {plan,path,write,old,target,launch};
}

for (const id of ['codex','cursor','vscode','gemini','antigravity','opencode','pi']) {
  test(id+' upgrades 0.4.3 through 0.7.0 and switches between 0.7.1 default installs only',t=>{
    const {plan,path,write,launch}=fixture(t,id);
    const expected=plan().after;
    for (const tag of ['0.4.3-c2f3167fe068d3ab','0.4.4-0000000000000000','0.4.5-0123456789abcdef','0.4.6-0000000000000001','0.5.0-0000000000000001','0.6.0-0000000000000001','0.6.1-0000000000000001','0.7.0-0000000000000001','0.7.1-0000000000000001']) {
      const prior=launch(tag);
      const text=expected.replace(toTag,tag);
      write(text);
      assert.deepEqual(plan(),{path,before:text,after:expected});
      assert.equal(readFileSync(path,'utf8'),text);
      const runtime=JSON.stringify(prior.args[0]);
      for (const bad of [
        text.replace(tag,tag.slice(1)),
        text.replace(tag,tag+'f'),
        text.replace(tag,'0.4.7-1234567890abcdef'),
        text.replace(tag,'0.6.2-1234567890abcdef'),
        text.replace(runtime,JSON.stringify(prior.args[0].replace('.blume','.other'))),
        text.replace(runtime,runtime+', "--custom"'),
        text.replace(JSON.stringify(prior.command),'"custom-node"'),
        ...(id==='pi'?[text.replace('blockedTurn = false','blockedTurn = true'),text.replace('blume_methods','blume_custom')]:[])
      ]) {
        assert.notEqual(bad,text);
        write(bad);
        assert.throws(()=>plan());
        assert.equal(readFileSync(path,'utf8'),bad);
      }
      write(expected);
      assert.deepEqual(plan(),{path,before:expected,after:expected});
    }
  });
  test(id+' refuses to downgrade a newer generated install',t=>{
    const {plan,path,write,launch}=fixture(t,id);
    const current=plan().after;
    write(current);
    assert.throws(()=>plan(launch('0.6.0-0123456789abcdef')));
    assert.equal(readFileSync(path,'utf8'),current);
    for(const [source,target] of [[6,5],[6,4],[5,4],[5,3],[4,3]]) {
      const original=current.replace(toTag,'0.4.'+source+'-0000000000000000');
      write(original);
      assert.throws(()=>plan(launch('0.4.'+target+'-0123456789abcdef')));
      assert.equal(readFileSync(path,'utf8'),original);
    }
  });
}

for (const id of ['codex','cursor','vscode','gemini','antigravity','opencode']) {
  test(id+' migrates only the original Blume path and leaves unrelated bytes untouched',t=>{
    const {plan,path,write,old,target}=fixture(t,id);
    const generated=plan(old).after;
    const needle=JSON.stringify(old.args[0]);
    const text=id==='codex'
      ? '# Keep '+needle+'\r\n'+generated.replace(needle, '\r\n  # Keep\r\n  '+needle+',\r\n')
      : generated.replace('{','{\r\n  "number":9223372036854775807,\r\n  "example":'+needle+',');
    write(text);
    const {before,after}=plan();
    assert.equal(before,text);
    const at=text.lastIndexOf(needle);
    assert.equal(after,text.slice(0,at)+JSON.stringify(target.args[0])+text.slice(at+needle.length));
    assert.equal(readFileSync(path,'utf8'),text);
    write(after);
    assert.deepEqual(plan(),{path,before:after,after});
  });
  test(id+' declines modified Blume commands and argument lists',t=>{
    const {plan,path,write,old}=fixture(t,id);
    const before=plan(old).after;
    for (const bad of [
      before.replace(fromTag,'0.4.1-ffffffffffffffff'),
      before.replace(JSON.stringify(old.command),'"other-node"'),
      before.replace(JSON.stringify(old.args[0]),JSON.stringify(old.args[0])+', "extra"'),
      id==='codex'?before+'enabled = false\n':before.replace('"blume": {','"blume": {"disabled": true,')
    ]) {
      assert.notEqual(bad,before);
      write(bad);
      assert.throws(()=>plan());
      assert.equal(readFileSync(path,'utf8'),bad);
    }
  });
}

test('OpenCode preserves JSONC comments inside the old command array',t=>{
  const {plan,path,write,old}=fixture(t,'opencode');
  const original=plan(old).after.replace(JSON.stringify(old.args[0]),'/* retained */ '+JSON.stringify(old.args[0])+',');
  writeFileSync(path+'c',original);
  assert.equal(plan().after,original.replace(fromTag,toTag));
});

test('Pi migrates an exact 0.4.2 extension and rejects changed code',t=>{
  const {plan,path,write,old}=fixture(t,'pi');
  const expected=plan().after;
  const original=pi042+JSON.stringify(old)+');\n}\n';
  write(original);
  assert.deepEqual(plan(),{path,before:original,after:expected});
  for (const edited of [original.replace('blockedTurn = false','blockedTurn = true'),original+'// edited\n',
    original.replace(fromTag,'unrelated'),original.replace(JSON.stringify(old.command),'"other-node"')]) {
    write(edited);
    assert.throws(()=>plan());
    assert.equal(readFileSync(path,'utf8'),edited);
  }
});

// Frozen generated prefix from the published 0.4.2 package. Never executed in tests.
const pi042=`// Blume public catalog. Generated by blume setup --client pi.
function install(pi, launch) {
  if (typeof pi.registerMcpServer !== 'function' || typeof pi.unregisterMcpServer !== 'function') {
    throw new Error('Blume needs Pi with built-in MCP extension support.');
  }
  const names = ['blume_methods','blume_registry','blume_find_sources','blume_collection_catalog'];
  const prefix = 'mcp__blume__';
  const permitted = model => {
    const id = model?.id ?? model?.model;
    return typeof model?.provider === 'string' && model.provider.trim().length > 0 &&
      typeof id === 'string' && id.trim().length > 0 &&
      ![model.provider, id, model.name, model.api, model.baseUrl]
        .some(s => typeof s === 'string' && /anthropic|claude/i.test(s));
  };
  let active = false;
  let blockedTurn = false;
  function select(model) {
    const enable = permitted(model);
    if (enable === active) return;
    if (enable) {
      pi.registerMcpServer('blume', {
        ...launch, exposure:'hidden',
        toolExposure:Object.fromEntries(names.map(name => [name, 'direct'])),
        description:'Blume public research directory. General subjects only. Keep case data offline.'
      });
    } else pi.unregisterMcpServer('blume');
    active = enable;
  }
  pi.on('session_start', (_event, ctx) => {
    blockedTurn = false;
    select(ctx.model);
  });
  pi.on('model_select', event => select(event.model));
  // A router can select a different physical model for each assistant turn.
  pi.on('message_end', ({message}) => {
    if (message.role === 'assistant') blockedTurn = !permitted(message);
  });
  pi.on('tool_call', ({toolName}, ctx) => {
    if (!toolName.startsWith(prefix)) return;
    if (!active || blockedTurn || !permitted(ctx.model) || !names.includes(toolName.slice(prefix.length))) {
      return {block:true, reason:'Blume is unavailable for this tool or model.'};
    }
  });
}

export default function blume(pi) {
  install(pi, `;

test('Pi safely expands the original 142-tool allowlist on upgrade',t=>{
  const {plan,write}=fixture(t,'pi');
  const after=plan().after;
  const names=JSON.parse(readFileSync(new URL('../tool-names.json',import.meta.url)));
  const old=after.replace(toTag,'0.4.6-0000000000000001')
    .replace(JSON.stringify(names),JSON.stringify(names.slice(0,142)));
  assert.notEqual(old,after);
  write(old);
  assert.equal(plan().after,after);
  write(old.replace('blume_methods','blume_untrusted'));
  assert.throws(()=>plan());
});

test('Pi expands an unchanged 0.5.0 install to include the mobile review',t=>{
  const {plan,write}=fixture(t,'pi');
  const {after}=plan();
  const names=JSON.parse(readFileSync(new URL('../tool-names.json',import.meta.url),'utf8'));
  assert.equal(names[145],'blume_mobile_review');
  const old=after.replace(toTag,'0.5.0-0000000000000001')
    .replace(JSON.stringify(names),JSON.stringify(names.slice(0,145)));
  write(old);
  assert.equal(plan().after,after);
  write(old.replace('blume_device_review','blume_untrusted'));
  assert.throws(()=>plan());
});

test('Pi upgrades a previous 146-tool configuration with Watch',t=>{
  const {plan,write}=fixture(t,'pi');
  const {after}=plan();
  const names=JSON.parse(readFileSync(new URL('../tool-names.json',import.meta.url),'utf8'));
  const old=after.replace(toTag,'0.6.1-0000000000000001')
    .replace(JSON.stringify(names),JSON.stringify(names.slice(0,146)));
  write(old);
  assert.equal(plan().after,after);
  write(old.replace('blume_mobile_review','blume_untrusted'));
  assert.throws(()=>plan());
});
