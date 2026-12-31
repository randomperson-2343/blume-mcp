import assert from 'node:assert/strict';
import {test} from 'node:test';
import {spawnSync} from 'node:child_process';
import {mkdtempSync,rmSync,readdirSync,readFileSync} from 'node:fs';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {planOpenCode} from '../opencode.mjs';
const cli = fileURLToPath(new URL('../blume.mjs', import.meta.url));
const fresh=t=>{
  const cwd=mkdtempSync(join(tmpdir(),'blume-setup-'));
  t.after(()=>rmSync(cwd,{recursive:true, force:true}));
  const env={...process.env,HOME:cwd,USERPROFILE:cwd,APPDATA:cwd,CODEX_HOME:cwd,XDG_CONFIG_HOME:cwd,PI_CODING_AGENT_DIR:cwd,GEMINI_CLI_HOME:cwd};
  return {cwd, run:(...args)=>spawnSync(process.execPath,[cli,...args],{cwd,env,encoding:'utf8',timeout:15000})};
};
test('Sixteen supported profiles and manual mode leave no files on preview',t=>{
  const {cwd,run}=fresh(t);
  for(const id of ['codex','chatgpt','hermes','opencode','cursor','vscode','gemini','antigravity','pi','qwen','openclaw','lmstudio','bionic','jan','goose','vibe','manual','llmster']){
    const r=run('setup','--client',id,'--dry-run');assert.equal(r.status,0,r.stderr);assert.match(r.stdout,/Preview only/);
  }
  for (const id of ['claude','anthropic','claude-code','unknown']) assert.notEqual(run('setup','--client',id,'--dry-run').status,0);
  assert.equal(readdirSync(cwd).length,0);
});
test('OpenCode v2 config and local runtime',t=>{
  const {cwd,run}=fresh(t);
  const x=planOpenCode({command:process.execPath,args:['catalog.mjs']},cwd);
  assert.equal(JSON.parse(x.after).mcp.servers.blume.type,'local');
  assert.match(run('doctor').stdout,/PASS.*148 tools/);
});
test('Python source archive matches checksum and is never overwritten',t=>{
  const {cwd,run}=fresh(t);
  const r=run('toolkit');assert.equal(r.status,0,r.stderr);
  const [file]=readdirSync(cwd);
  assert.equal(createHash('sha256').update(readFileSync(join(cwd,file))).digest('hex'),'72029890bc86060b9fd5ba59f6b27214dd6180dc02084afb92578c4eef3cd272');
  assert.notEqual(run('toolkit').status,0);
});

test('setup is the single installer and retains preview/revoke options',t=>{
  const {cwd,run}=fresh(t);
  const help=run('--help');
  assert.match(help.stdout,/blume setup/);
  assert.doesNotMatch(help.stdout,/blume desktop/);
  assert.notEqual(run('desktop','--dry-run').status,0);
  assert.notEqual(run('setup','--client','codex','--dry-run','--revoke').status,0);
  assert.match(run('setup','--client','hermes','--dry-run').stdout,/paired mobile/);
  assert.deepEqual(readdirSync(cwd),[]);
});
