// Read-only plans. Preserve comments, unrelated extensions and user tool permissions.
// https://goose-docs.ai/docs/guides/config-files/
// https://docs.mistral.ai/vibe/code/cli/mcp-servers
import {homedir} from 'node:os';
import {dirname, isAbsolute, join, resolve} from 'node:path';
import {lstatSync, readdirSync} from 'node:fs';
import {isDeepStrictEqual as same} from 'node:util';
import {parseDocument, isAlias, isMap, isScalar, visit} from 'yaml';
import {parse as toml} from 'smol-toml';
import {readConfig,previousLaunch} from './config.mjs';
import {assertProfileAllowed} from './policy.mjs';

const check = ok => { if (!ok) throw new Error('Unsupported configuration.'); };
const object = v => v !== null && typeof v === 'object' && !Array.isArray(v);
const newline = s => s.includes('\r\n') ? '\r\n' : '\n';
const append = (text,block) => text + (text && !text.endsWith('\n') ? newline(text) : '') + block;

function location(id, home, env, platform) {
  if (id==='vibe') return join(env.VIBE_HOME || join(home,'.vibe'), 'config.toml');
  check(id==='goose');
  if (env.GOOSE_PATH_ROOT) return join(env.GOOSE_PATH_ROOT,'config','config.yaml');
  if (platform==='win32') return join(env.APPDATA || join(home,'AppData','Roaming'),'Block','goose','config','config.yaml');
  return join(env.XDG_CONFIG_HOME || join(home,'.config'),'goose','config.yaml');
}

// Only substitute the original string literal in a previously generated entry.
// A later full-document comparison verifies that no other field changed.
function upgrade(text, old, desired, launch, home) {
  if (same(old,desired)) return text;
  const prior=previousLaunch(launch,home,old?.args?.[0]);
  check(prior && same(old,{...desired,args:prior.args}));
  const token=JSON.stringify(prior.args[0]);
  check(text.indexOf(token)>=0 && text.indexOf(token)===text.lastIndexOf(token));
  return text.replace(token,()=>JSON.stringify(launch.args[0]));
}

function parseGoose(text) {
  const doc=parseDocument(text,{strict:true,uniqueKeys:true,intAsBigInt:true,logLevel:'silent'});
  check(!doc.errors.length && !doc.warnings.length && (!doc.contents || isMap(doc.contents)));
  visit(doc,(_key,node)=>{
    check(!isAlias(node) && !node?.anchor);
    if(isMap(node)) for(const {key} of node.items)
      check(isScalar(key) && typeof key.value==='string' && !['<<','__proto__','constructor'].includes(key.value));
  });
  return {doc,settings:doc.toJS({maxAliasCount:0})??{}};
}

function goose(text, launch, home) {
  const {doc,settings}=parseGoose(text);
  const map=doc.get('extensions',true);
  if (Object.hasOwn(settings,'extensions')) check(isMap(map));
  const extensions=settings.extensions??{};
  const entry={type:'stdio',name:'blume',enabled:true,cmd:launch.command,args:launch.args,
    env_keys:[],envs:{},timeout:300n};
  for (const [key,value] of Object.entries(extensions)) {
    if (key.toLowerCase()==='blume' || String(value?.name).toLowerCase()==='blume')
      check(key==='blume' && value?.name==='blume');
  }
  const parent=map??doc.contents, nl=newline(text);
  let after;
  if(Object.hasOwn(extensions,'blume')) {
    after=upgrade(text,extensions.blume,entry,launch,home);
  } else {
    // JSON strings and arrays are valid YAML. Preserve the surrounding block
    // indentation, or insert one pair inside an existing flow-style map.
    const value={...entry,timeout:Number(entry.timeout)};
    const addition=map?{blume:value}:{extensions:{blume:value}};
    if(parent?.flow) {
      const at=parent.range[0]+1;
      after=text.slice(0,at)+JSON.stringify(addition).slice(1,-1)+(parent.items.length?', ':'')+text.slice(at);
    } else {
      const at=parent?.range[0]??text.length;
      const indent=parent?text.slice(text.lastIndexOf('\n',at-1)+1,at):'';
      check(/^ *$/.test(indent));
      const lines=map?['blume:']:['extensions:','  blume:'];
      for(const [key,val] of Object.entries(value)) lines.push((map?'  ':'    ')+key+': '+JSON.stringify(val));
      const block=lines.join(nl+indent)+nl+indent;
      after=parent?text.slice(0,at)+block+text.slice(at):append(text,block);
    }
  }
  check(same(parseGoose(after).settings,{...settings,extensions:{...extensions,blume:entry}}));
  return {settings,after};
}

const parseVibe = text => structuredClone(toml(text,{integersAsBigInt:'asNeeded',unsafeKeyBehaviour:'throw',maxDepth:80}));
// Vibe also reads user-level config.d fragments. Never write or shadow a
// fragment's Blume entry. Validate routes before adding any new server.
function checkFragments(path,home) {
  const dir=join(dirname(path),'config.d');
  const stat=lstatSync(dir,{throwIfNoEntry:false});
  if(!stat) return;
  check(stat.isDirectory());
  for(const name of readdirSync(dir)) {
    if(name.startsWith('.') || !name.endsWith('.toml')) continue;
    let cfg;
    try {
      cfg=parseVibe(readConfig(join(dir,name),home));
      check(cfg.enable_mcp!==false && !(cfg.mcp_servers??[]).some(s=>
        typeof s.name!=='string' || /^([^a-z0-9]*)blume([^a-z0-9]*)$/i.test(s.name)));
    } catch {
      throw new Error('Cannot safely register Blume. Review Vibe config.d fragments for invalid TOML or conflicting MCP settings.');
    }
    assertProfileAllowed(cfg);
  }
}

function vibe(text, launch, home) {
  const settings=parseVibe(text);
  check(settings.enable_mcp!==false);
  const servers=Object.hasOwn(settings,'mcp_servers') ? settings.mcp_servers : [];
  check(Array.isArray(servers));
  const entry={name:'blume',transport:'stdio',...launch};
  let index=-1;
  for(const [i,server] of servers.entries()) {
    check(object(server) && typeof server.name==='string');
    const alias=server.name.replace(/[^a-z0-9_-]/gi,'_').replace(/^[_-]+|[_-]+$/g,'');
    if(alias.toLowerCase()==='blume') {
      check(index===-1 && server.name==='blume');
      index=i;
    }
  }
  const expected=[...servers], nl=newline(text);
  let after;
  if(index!==-1) {
    after=upgrade(text,servers[index],entry,launch,home);
    expected[index]=entry;
  } else {
    const fields=Object.entries(entry).map(([k,v])=>k+' = '+JSON.stringify(v));
    // An inline array cannot also be extended with an array-of-tables header.
    const array=/^[ \t]*(?:mcp_servers|"mcp_servers"|'mcp_servers')[ \t]*=[ \t]*\[/m.exec(text);
    if(array && Object.hasOwn(settings,'mcp_servers')) {
      const at=array.index+array[0].length;
      after=text.slice(0,at)+'{ '+fields.join(', ')+' }'+(servers.length?', ':'')+text.slice(at);
      expected.unshift(entry);
    } else {
      after=append(text,['[[mcp_servers]]',...fields,''].join(nl));
      expected.push(entry);
    }
  }
  check(same(parseVibe(after),{...settings,mcp_servers:expected}));
  return {settings,after};
}

export function planModality(id, {command,args}, home=homedir(),
    env=resolve(home)===resolve(homedir())?process.env:{}, platform=process.platform) {
  check(isAbsolute(home) && Array.isArray(args));
  for (const s of [command,...args])
    check(typeof s==='string' && s.trim() && s.isWellFormed() && !/[\x00-\x1f\x7f]|\$[A-Za-z_{]/.test(s));
  const path=location(id,home,env,platform);
  const before=readConfig(path,home);
  if(id==='vibe') checkFragments(path,home);
  let plan;
  try {
    plan=(id==='goose'?goose:vibe)(before??'',{command,args},home);
  } catch {
    // YAML and TOML parse errors may contain adjacent secrets.
    throw new Error('Cannot safely register Blume in '+id+'. Check the file format, MCP restrictions and any existing Blume entry.');
  }
  assertProfileAllowed(plan.settings);
  if(id==='goose') assertProfileAllowed({
    active_provider:env.GOOSE_PROVIDER,active_model:env.GOOSE_MODEL,toolshim:env.GOOSE_TOOLSHIM_OLLAMA_MODEL
  });
  return {path,before,after:plan.after};
}
