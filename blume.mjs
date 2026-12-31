#!/usr/bin/env node
// Copyright (c) 2026 Blume contributors. See LICENSE.
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import {fileURLToPath} from 'node:url';
import {createHash,randomUUID} from 'node:crypto';
import {spawnSync} from 'node:child_process';
import {createInterface} from 'node:readline/promises';
import {planConfig, platforms} from './config.mjs';
import {googlePlatforms,planGoogle} from './google.mjs';
import {desktopPlan} from './desktop.mjs';
import {planStudio} from './studio.mjs';
import {planLocalAgent} from './localagents.mjs';
import {planModality} from './modality.mjs';
import {registerHermes} from './hermes.mjs';
import {planPi} from './pi.mjs';
import {planOpenCode} from './opencode.mjs';

import {findPython,startServer} from './server.mjs';
const home=os.homedir();
const directory=path.dirname(fileURLToPath(import.meta.url));
const runtime=path.join(directory,'server.mjs');
const version='0.7.1';
const names=JSON.parse(fs.readFileSync(path.join(directory,'tool-names.json'),'utf8'));
if (names.length!==148 || new Set(names).size!==148) throw new Error('Unexpected Blume tool manifest.');
function prepare(profile=null, probe=findPython()) {
  const {python}=probe;
  const files=new Map();
  const pkg=JSON.parse(fs.readFileSync(path.join(directory,'package.json'),'utf8'));
  const entries=pkg.files.filter(f=>!pkg.offlineOnly.includes(f));
  const hash=createHash('sha256');
  for(const file of entries.filter(f=>['LICENSE','server.mjs','tool-names.json','docs/camera-example.csv'].includes(f)||f.startsWith('toolkit/'))) {
    if(!/^[A-Za-z0-9_./-]+$/.test(file)||file.startsWith('/')||file.split('/').some(part=>part==='..')) throw new Error('Unexpected runtime file.');
    let bytes=fs.readFileSync(path.join(directory,file));
    if(file==='server.mjs') {
      if(profile) bytes=Buffer.from(bytes.toString('utf8').replace('const profile = null;',()=> 'const profile = '+JSON.stringify(profile)+';'));
      bytes=Buffer.from(bytes.toString('utf8').replace('const pinned = null;',()=> 'const pinned = '+JSON.stringify(python)+';'));
    }
    hash.update(file).update('\0').update(String(bytes.length)).update('\0').update(bytes);
    files.set(file,bytes);
  }
  const root=path.join(home,'.blume','mcp',version+'-'+hash.digest('hex').slice(0,16));
  const target=path.join(root,'server.mjs');
  return {root,target,files,launch:{command:process.execPath,args:[target]},python};
}
const extra=[
  {id:'qwen',label:'Qwen Code',plan:planLocalAgent,hint:'Restart Qwen Code and check qwen mcp list.'},
  {id:'openclaw',label:'OpenClaw',plan:planLocalAgent,hint:'Reload the OpenClaw gateway and check MCP servers.'},
  {id:'lmstudio',label:'LM Studio',plan:planStudio,hint:'Restart LM Studio and enable blume in the chat integrations.'},
  {id:'bionic',label:'LM Studio Bionic',plan:planStudio,hint:'Reopen Bionic and check blume under Settings > Connected Apps.'},
  {id:'jan',label:'Jan',plan:planStudio,hint:'Restart Jan and check Settings > MCP Servers.'},
  {id:'goose',label:'goose',plan:planModality,hint:'Open a new goose session and check the blume extension.'},
  {id:'vibe',label:'Mistral Vibe',plan:planModality,hint:'Restart Vibe and check /mcp.'}
];
const options=[
  {id:'codex',label:'ChatGPT desktop / Codex (local)'},
  {id:'hermes',label:'Hermes Agent (desktop and paired mobile)'},
  {id:'opencode',label:'OpenCode'},
  ...platforms.filter(p=>p.id!=='codex'),...googlePlatforms,
  {id:'pi',label:'Pi coding agent'},
  ...extra,
  {id:'manual',label:'Other local MCP client (show configuration)'},
  {id:'llmster',label:'Bionic headless (llmster)',plan:planStudio,hint:'Restart llmster and check the Bionic agent MCP tool list.'}
];
const profileFor=id=>id==='codex'?'desktop':id;
const say=console.log;
const usage='Blume '+version+'  •  148 research, Watch and privacy tools\n\n  blume setup [--client '+options.map(p=>p.id).join('|')+'] [--dry-run | --configure | --revoke]\n  blume privacy (open the local privacy menu)\n  blume toolkit (save the optional legacy offline archive)\n  blume doctor\n  blume mcp\n\nUse only with a non-Anthropic agent and model. Keep case data offline.';
function requireSafePath(file) {
  if (!path.isAbsolute(file)) throw new Error('Setup needs an absolute path.');
  let item=path.resolve(file);
  for (;;) {
    const info=fs.lstatSync(item,{throwIfNoEntry:false});
    if (info?.isSymbolicLink() || (info && (item===file ? (!info.isFile() || info.nlink!==1) : !info.isDirectory()))) {
      throw new Error('Setup stopped at a linked or unusual path. Use a regular file in a dedicated profile.');
    }
    const parent=path.dirname(item);
    if (parent===item) break;
    item=parent;
  }
}
function verify(file) {
  const q=(id,method,params={})=>JSON.stringify({jsonrpc:'2.0',id,method,params});
  const call=(id,name,args={})=>q(id,'tools/call',{name:'blume_'+name,arguments:args});
  const requests=[q(1,'initialize',{protocolVersion:'2025-11-25',capabilities:{},clientInfo:{name:'blume-check',version}}),
    q(undefined,'notifications/initialized'),q(2,'tools/list'),
    call(3,'registry',{query:'Congress',limit:1}),
    call(4,'overview',{public_data:{sources:[{id:'S1',text:'Blume check'}]}}),
    call(5,'source',{id:'S1'}),call(6,'collection_list',{limit:1})];
  const r=spawnSync(process.execPath,[file],{input:requests.join('\n')+'\n',encoding:'utf8',timeout:20000,maxBuffer:2097152,windowsHide:true});
  if(r.status!==0) throw new Error('Local MCP check failed. Verify Python 3.10+ with SQLite and SSL, then run setup again.');
  const data=r.stdout.trim().split('\n').map(s=>JSON.parse(s).result);
  const value=i=>JSON.parse(data[i].content[0].text);
  const found=new Set(data[1].tools.map(t=>t.name));
  if(data.length!==6||data[0].serverInfo.name!=='blume'||data[0].serverInfo.version!==version||
      data[1].tools.length!==names.length||!names.every(n=>found.has(n))||data.some(x=>x.isError)||
      value(2)[0].name!=='Congress.gov'||value(3).counts.sources!==1||
      value(4).text!=='Blume check'||!value(5).records.length) throw new Error('Unexpected local server response.');
  return data[1].tools.filter(t=>t.annotations?.openWorldHint).map(t=>t.name).sort();
}
function readExisting(file) {
  requireSafePath(file);
  return fs.existsSync(file)?fs.readFileSync(file,'utf8'):null;
}
function writeOnce(file, bytes) {
  requireSafePath(file);
  fs.mkdirSync(path.dirname(file),{recursive:true,mode:0o700});
  requireSafePath(file);
  if (fs.existsSync(file)) {
    if(!fs.readFileSync(file).equals(bytes)) throw new Error('Existing local runtime differs. No overwrite attempted.');
    return;
  }
  fs.writeFileSync(file,bytes,{flag:'wx',mode:0o600});
}
function saveConfig({path:file,before,after}) {
  if (readExisting(file)!==before) throw new Error('Configuration changed. Run setup again.');
  if (after===before) return say('Already configured. No changes needed.');
  const folder=path.dirname(file);
  fs.mkdirSync(folder,{recursive:true,mode:0o700});
  requireSafePath(file);
  const temporary=path.join(folder,'.blume-'+randomUUID()+'.tmp');
  const backup=file+'.blume-'+Date.now()+'.bak';
  if (before!==null) {
    fs.writeFileSync(backup,before,{flag:'wx',mode:0o600});
    say('Backup saved at '+backup);
  }
  fs.writeFileSync(temporary,after,{flag:'wx',mode:0o600});
  try {
    if (readExisting(file)!==before) throw new Error('Configuration changed. Run setup again.');
    if (before===null) fs.linkSync(temporary,file);
    else fs.renameSync(temporary,file);
  } finally {fs.rmSync(temporary,{force:true});}
  say('Blume registered in '+file);
}
async function setup(args) {
  let selected,mode;
  for(let i=0;i<args.length;i++){
    if(args[i]==='--client' && args[i+1] && !selected) selected=args[++i].toLowerCase();
    else if(['--dry-run','--configure','--revoke'].includes(args[i]) && !mode) mode=args[i];
    else throw new Error(usage);
  }
  say('\nBlume '+version+'  |  148 tools  |  128 local and 20 external');
  say('Use a dedicated non-Anthropic profile. Keep private cases offline.\n');
  if(!selected) {
    options.forEach((opt,i)=>say('  '+(i+1)+'. '+opt.label));
    if(!mode) {
      say('  18. Mobile Security Scan (local only, no agent required)');
      say('  19. Blume Watch (local monitoring, camera maps and historical parallels)');
    }
    if(!process.stdin.isTTY || !process.stdout.isTTY) throw new Error('Run setup in an interactive terminal.');
    const prompt=createInterface({input:process.stdin,output:process.stdout});
    try {
      const answer=(await prompt.question('\nChoose your agent by number or name (Enter cancels)  ')).trim().toLowerCase();
      if(!answer) return say('Cancelled. No changes.');
      selected=options[Number(answer)-1]?.id??options.find(p=>p.label.toLowerCase()===answer)?.id??answer;
    } finally {prompt.close();}
    if (!mode && ['19','watch','blume watch'].includes(selected)) return launchWatch();
    if (!mode && ['18','mobile','mobile security scan'].includes(selected)) {
      return localReview('mobile_cli.py');
    }
  }
  const aliases = new Map([['chatgpt','codex'],['chatgpt desktop','codex'],['qwen-code','qwen'],['qwen code','qwen'],
    ['lm studio','lmstudio'],['lm-studio','lmstudio'],['lmstudio-bionic','bionic'],['lm studio bionic','bionic'],
    ['mistral-vibe','vibe'],['mistral vibe','vibe']]);
  selected=aliases.get(selected)??selected;
  const platform=options.find(p=>p.id===selected);
  if(!platform) throw new Error('Unsupported client. No changes.\n'+usage);
  const profile=profileFor(selected);
  const {root,target,launch,files,python}=prepare(profile);
  const tools=names.filter(n=>/^blume_(public_collect$|collection_recheck$|collect_)/.test(n)).sort();
  const action=(cmd,installed=true)=>{
    const file=path.join(installed?root:directory,'toolkit','scripts','desktop_mode.py');
    const r=spawnSync(python,['-I','-S','-B','-X','utf8',file,cmd,profile],{stdio:'inherit',windowsHide:false});
    const codes=cmd==='status'?[0,10,12]:cmd==='setup'?[0,10,11]:[0];
    if(r.error||r.signal||!codes.includes(r.status)) throw new Error('Local permission check failed.');
    return r.status;
  };
  const codex=selected==='codex', hermes=selected==='hermes', manual=selected==='manual';
  say('Agent    '+platform.label);
  if(mode==='--revoke') {
    action('revoke',false);
    if(codex) {
      const {path:file,before,revoked}=desktopPlan(launch,home,tools,python);
      if(before!==revoked) saveConfig({path:file,before,after:revoked});
    }
    return say('Public collection is off for this client. Restart the agent to reload settings.');
  }
  if(selected==='opencode') {
    for (const name of ['opencode.json','opencode.jsonc']) {
      const cfg=path.join(home,'.config','opencode',name);
      requireSafePath(cfg);
      if ((fs.statSync(cfg,{throwIfNoEntry:false})?.size??0)>4194304) throw new Error('Configuration too large. Use manual setup.');
    }
  }
  let plan;
  if(platform.plan) plan=platform.plan(selected,launch,home);
  else if(codex) plan=desktopPlan(launch,home,tools,python);
  else if(selected==='pi') plan=planPi(launch,home);
  else if(selected==='opencode') plan=planOpenCode(launch,home);
  else if(googlePlatforms.some(p=>p.id===selected)) plan=planGoogle(selected,launch,home);
  else if(!hermes&&!manual) plan=planConfig(selected,launch,home);
  if(plan) {
    if (readExisting(plan.path)!==plan.before) throw new Error('Configuration changed or unreadable.');
    say('Profile  '+plan.path);
    if(plan.before!==null) say('Setup backs up the profile before changing the Blume entry.');
  }
  if(selected==='bionic') say('Close Bionic before confirming. Restart it after installation.');
  if(hermes) say('Use the same Hermes machine and profile on mobile. Choose Y when Hermes offers all 148 tools.');
  if(codex) say('This installs local tools for ChatGPT desktop and Codex. The web app cannot read this profile.');
  if(manual) say(JSON.stringify({mcpServers:{blume:launch}},null,2));
  if(mode==='--dry-run') return say('Runtime  '+target+'\nPreview only. No files changed.');
  for(const [relative,bytes] of files) writeOnce(path.join(root,relative),bytes);
  if(JSON.stringify(verify(target))!==JSON.stringify(tools)) throw new Error('Unexpected external tools.');
  action('check');
  const prior=action('status');
  let choice=prior;
  if(mode==='--configure'||prior===12||(codex && plan.before!==(prior===0?plan.allowed:plan.standard))) {
    choice=action('setup');
    if(choice===11) return say('Cancelled. No profile changes.');
  }
  try {
    if(plan) saveConfig(codex?{...plan,after:choice===0?plan.allowed:plan.standard}:plan);
    if(hermes) registerHermes(launch,names);
  } catch(err) {
    if(choice===0&&prior!==0) action('revoke');
    throw err;
  }
  say('Local check passed. Verified all 148 tools. Blume public collection '+(choice===0?'enabled for approved routes.':'off.'));
  if(hermes) say('Hermes verified all 148 tools. Use /reload mcp in an existing session if needed.');
  else if(codex) say('Restart ChatGPT desktop or Codex and check /mcp in a local chat.');
  else if(selected==='pi') say('Run /reload in Pi, then check /mcp. Keep a non-Anthropic model selected.');
  else if(platform.hint) say(platform.hint);
  else if(manual) say('Server installed. Add the settings shown above in your client.');
  else say('Restart the agent and ask Blume to find Congress.gov.');
}
function launchWatch() {
  if(!process.stdin.isTTY || !process.stdout.isTTY) throw new Error('Open Watch in your own terminal.');
  // Keep the worker independent of temporary npx caches and client installations.
  const {root,files,python}=prepare();
  for(const [file,bytes] of files) writeOnce(path.join(root,file),bytes);
  const script=path.join(root,'toolkit','scripts','watch_cli.py');
  const result=spawnSync(python,['-I','-S','-B','-X','utf8',script],{stdio:'inherit'});
  if(result.status!==0) throw new Error('Could not open Watch. Check local terminal and folder permissions.');
}
function localReview(filename) {
  if(!process.stdin.isTTY || !process.stdout.isTTY) throw new Error('Run privacy from your own interactive terminal.');
  const script=path.join(directory,'toolkit','scripts',filename);
  const result=spawnSync(findPython().python,['-I','-S','-B','-X','utf8',script],{stdio:'inherit'});
  if(result.status!==0) throw new Error('Local privacy review stopped.');
}
async function main() {
  const [cmd='setup',...args]=process.argv.slice(2);
  if (Number(process.versions.node.split('.')[0])<22) throw new Error('Please use Node.js 22 or newer.');
  if(cmd==='mcp'&&!args.length) return startServer();
  if(cmd==='setup') return setup(args);
  if(cmd==='privacy' && !args.length) return localReview('privacy_cli.py');
  if(cmd==='toolkit'&&!args.length) {
    const file='Blume-0.4.1-Local-Tools.zip';
    const kit=JSON.parse(fs.readFileSync(path.join(directory,'package.json'),'utf8')).offlineKit;
    const archive=spawnSync(findPython().python,['-I','-B','-S','-X','utf8','-c',`import io, json, sys
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_STORED
root=Path(sys.argv[1])
out=io.BytesIO()
with ZipFile(out,'w',compression=ZIP_STORED) as z:
    for name in json.loads(sys.stdin.buffer.read()):
        path=root/name
        if path.resolve()!=root.resolve()/name or not path.is_file():
            raise ValueError('Invalid toolkit file')
        info=ZipInfo('Blume-0.4.1/'+name)
        info.create_system=3
        info.external_attr=0o100644<<16
        z.writestr(info,path.read_bytes())
sys.stdout.buffer.write(out.getvalue())`,path.join(directory,'toolkit')],{
      input:JSON.stringify(kit),maxBuffer:4*1024*1024,timeout:15000,windowsHide:true
    });
    if(archive.status!==0) throw new Error('Could not assemble the offline toolkit.');
    const bytes=archive.stdout;
    if(createHash('sha256').update(bytes).digest('hex')!=='72029890bc86060b9fd5ba59f6b27214dd6180dc02084afb92578c4eef3cd272') throw new Error('Toolkit verification failed.');
    const dest=path.resolve(file);
    fs.writeFileSync(dest,bytes,{mode:0o600,flag:'wx'});
    say('Saved '+dest+'\nRead README.md and references/privacy.md before use. This legacy offline archive is optional. Setup already registers all 148 tools.');
    return;
  }
  if(cmd==='doctor'&&!args.length) {
    const probe=findPython();
    verify(runtime);
    say('PASS · Blume '+version+' · 148 tools · catalog lookup, session analysis and collection listing passed');
    let count=0;
    for(const client of options) {
      const {root,target,files}=prepare(profileFor(client.id),probe);
      requireSafePath(target);
      if(!fs.existsSync(target)) continue;
      for(const [relative,bytes] of files) {
        const dest=path.join(root,relative); requireSafePath(dest);
        if(!fs.existsSync(dest)||!fs.readFileSync(dest).equals(bytes)) throw new Error('Installed runtime differs from this package.');
      }
      verify(target); count++;
      say('Matching installed runtime passed. '+client.label);
    }
    if(!count) say('This version has not been installed in this home directory.');
    return;
  }
  if (cmd==='--version') return say(version);
  if (cmd==='--help'||cmd==='help') return say(usage);
  throw new Error(usage);
}
main().catch(error=>{console.error('Blume: '+error.message); process.exitCode=1;});
