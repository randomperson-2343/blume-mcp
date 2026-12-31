import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,rmSync,mkdirSync,writeFileSync,readFileSync,existsSync,symlinkSync} from 'node:fs';
import {join,dirname} from 'node:path';
import {tmpdir} from 'node:os';
import {parse as yaml} from 'yaml';
import {parse as toml} from 'smol-toml';
import {planModality} from '../modality.mjs';

function fixture(t,id) {
  const home=mkdtempSync(join(tmpdir(),'blume modality '));
  t.after(()=>rmSync(home,{recursive:true,force:true}));
  const path=join(home,...(id==='goose'?['.config','goose','config.yaml']:['.vibe','config.toml']));
  const launch={command:process.execPath,args:[join(home,'.blume','mcp','0.4.6-0123456789abcdef','server.mjs')]};
  const plan=(entry=launch,env={},platform='linux')=>planModality(id,entry,home,env,platform);
  const write=text=>{mkdirSync(dirname(path),{recursive:true});writeFileSync(path,text);};
  const server=text=>id==='goose'?yaml(text).extensions.blume:toml(text,{integersAsBigInt:'asNeeded'}).mcp_servers.find(s=>s.name==='blume');
  return {home,path,launch,plan,write,server};
}

for(const id of ['goose','vibe']) {
  test(id+' plans a local stdio connection with all tools and no side effects',t=>{
    const {path,plan,server,launch,write}=fixture(t,id);
    const {before,after,path:planned}=plan();
    assert.equal(path,planned);
    assert.equal(before,null);
    assert(!existsSync(path));
    const s=server(after);
    assert.equal(s.name,'blume');
    assert.equal(s.type??s.transport,'stdio');
    assert.equal(s.cmd??s.command,launch.command);
    assert.deepEqual(s.args,launch.args);
    if(id==='goose') assert.equal(s.enabled,true);
    assert(!s.disabled && !s.disabled_tools && !s.available_tools);
    write(after);
    assert.equal(plan().after,after);
    const old=after.replace('0.4.6-0123456789abcdef','0.4.5-0000000000000000');
    write(old);
    assert.equal(plan().after,after);
    assert.equal(readFileSync(path,'utf8'),old);
  });
  test(id+' keeps comments, CRLF, unrelated programs, quoting and large integers',t=>{
    const {write,plan,server}=fixture(t,id);
    const launch={command:'C:\\Program Files\\Node\\node.exe',args:['/home/日本語/x "a" #1/server.mjs']};
    const cases=id==='goose'?
      ['# retained\ncount: 9223372036854775807\nextensions:\n    other: {cmd: a} # preserved\n',
       'extensions: {other: {cmd: "b"}}\n','extensions: {}\n','# comments only','{active_provider: ollama}']:
      ['# retained\ncount = 9223372036854775807\n[[mcp_servers]]\nname = "other"\ncommand = "a" # preserved\n',
       'mcp_servers = [{ name = "other", command = "b" }]\n', 'mcp_servers = []\n','# comments only'];
    for(const input of cases) {
      const raw=input.replaceAll('\n','\r\n');
      write(raw);
      const {before,after}=plan(launch);
      assert.equal(before,raw);
      assert.deepEqual(server(after).args,launch.args);
      if(raw.includes('preserved')) {
        assert(!/(?<!\r)\n/.test(after));
        assert(after.includes('# retained') && after.includes('# preserved') && after.includes('9223372036854775807'));
      }
      write(after);
      assert.equal(plan(launch).after,after);
    }
  });
  test(id+' fails closed on conflicts, invalid profiles and excluded models',t=>{
    const {plan,write,path,launch}=fixture(t,id);
    const cases=id==='goose'?
      ['active_provider: anthropic','GOOSE_MODEL: openrouter/claude-3','extensions: {blume: {cmd: evil}}',
       'extensions: {another: {name: Blume}}','extensions: {}\nextensions: {}','a: &test {}\nextensions: *test',
       'extensions: [SENSITIVE']:
      ['active_model="Claude Code"','[[models]]\nname="anthropic/model"','[[mcp_servers]]\nname="BLUME"',
       'mcp_servers = [{name="blume", command="evil"}]', 'enable_mcp=false','mcp_servers=[]\nmcp_servers=[]',
       'mcp_servers = [SENSITIVE'];
    for(const text of cases) {
      write(text);
      assert.throws(()=>plan(),e=>!e.message.includes('SENSITIVE'));
      assert.equal(readFileSync(path,'utf8'),text);
    }
    write('');
    assert.throws(()=>plan({...launch,args:['${UNTRUSTED}/a.mjs']}));
    if(id==='goose') assert.throws(()=>plan(launch,{GOOSE_PROVIDER:'claude-code'}),/Anthropic/);
  });
  test(id+' rejects linked configuration files',t=>{
    const {path,plan,write}=fixture(t,id);
    write('');
    try {symlinkSync(path+'.elsewhere',path+'.link');} catch(e) {if(e.code==='EPERM') return t.skip('no symlink privileges');throw e;}
    rmSync(path+'.link');
    rmSync(path);
    symlinkSync(path+'.elsewhere',path);
    assert.throws(()=>plan());
  });
}

test('user config root overrides and Windows paths',t=>{
  const g=fixture(t,'goose'), v=fixture(t,'vibe');
  assert.equal(g.plan(undefined,{GOOSE_PATH_ROOT:g.home}).path,join(g.home,'config','config.yaml'));
  assert.equal(g.plan(undefined,{APPDATA:g.home},'win32').path,join(g.home,'Block','goose','config','config.yaml'));
  assert.equal(g.plan(undefined,{XDG_CONFIG_HOME:g.home},'darwin').path,join(g.home,'goose','config.yaml'));
  assert.equal(v.plan(undefined,{VIBE_HOME:v.home}).path,join(v.home,'config.toml'));
  assert.throws(()=>v.plan(undefined,{VIBE_HOME:'relative'}));
});

test('Vibe reads user config fragments and leaves them untouched',t=>{
  const {plan,path}=fixture(t,'vibe');
  const dir=join(dirname(path),'config.d');
  mkdirSync(dir,{recursive:true});
  const file=join(dir,'local.toml');
  const good='active_model = "qwen"\n';
  writeFileSync(file,good);
  assert.equal(plan().before,null);
  assert.equal(readFileSync(file,'utf8'),good);
  writeFileSync(file,'active_model = "claude-code"');
  assert.throws(()=>plan(),/Anthropic/);
  writeFileSync(file,'[[mcp_servers]]\nname="blume"\n');
  assert.throws(()=>plan(),/config.d/);
  assert(!existsSync(path));
});
