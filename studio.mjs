// Read-only installation plans. Classic LM Studio and Bionic use different files
// and schemas. Bionic 1.2.9 (build 2) uses a UUID-keyed list in ng-mcp.json.
// Jan Agent and Jan Desktop share mcp_config.json. Jan's path selection follows
// src-tauri/src/core/app/commands.rs and paths.rs in github.com/janhq/jan.
import {randomUUID} from 'node:crypto';
import {homedir} from 'node:os';
import {isAbsolute, join, resolve} from 'node:path';
import {isDeepStrictEqual} from 'node:util';
import {editJson, previousLaunch, readConfig} from './config.mjs';
import {parseJsonSettings} from './opencode.mjs';
import {parse as toml} from 'smol-toml';
import {assertProfileAllowed} from './policy.mjs';

const object = v => v && typeof v === 'object' && !Array.isArray(v);
function check(ok) {
  if (!ok) throw new Error('Unexpected MCP configuration.');
}

// Reject duplicate keys (even escaped aliases) before parsing ordinary
// objects for comparison. Never serialize the rest of a user's profile.
function parse(text) {
  parseJsonSettings(text,false);
  const value = JSON.parse(text);
  check(object(value));
  return value;
}

function janFolder(home,env,platform) {
  if (env.JAN_DATA_FOLDER) return env.JAN_DATA_FOLDER;
  const base = env.JAN_DATA_ROOT || (platform === 'win32' ? env.APPDATA || join(home,'AppData','Roaming')
    : platform === 'darwin' ? join(home,'Library','Application Support')
    : env.XDG_DATA_HOME || join(home,'.local','share'));
  check(isAbsolute(base));
  const files = [join(base,'Jan','settings.json'),join(base,'jan.ai.app','settings.json')];
  if (platform === 'linux') files.push(join(env.XDG_CONFIG_HOME || join(home,'.config'),'Jan','settings.json'));
  for (const path of files) {
    const text = readConfig(path,home);
    if (text === null) continue;
    const settings = parse(text);
    assertProfileAllowed(settings);
    return settings.data_folder;
  }
  return join(base,'Jan','data');
}

function location(id,home,env,platform) {
  if (id === 'lmstudio' || ['bionic','llmster'].includes(id)) {
    const pointer = readConfig(join(home,'.lmstudio-home-pointer'),home);
    const base = pointer === null ? join(home,'.lmstudio') : pointer.trim();
    check(isAbsolute(base) && !/[\x00-\x1f\x7f]/.test(base));
    if (id === 'llmster') return join(base,'.internal','ng-mcp.json');
    return id === 'lmstudio' ? join(base,'mcp.json') : join(base,'apps','bionic','.internal','ng-mcp.json');
  }
  check(id === 'jan');
  const profile = readConfig(join(home,'.jan','config.toml'),home);
  if (profile !== null) assertProfileAllowed(toml(profile));
  const folder = janFolder(home,env,platform);
  check(typeof folder === 'string' && isAbsolute(folder) && !/[\x00-\x1f\x7f]/.test(folder));
  return join(folder,'mcp_config.json');
}

// Only migrate an earlier generated launch. Fail closed if the same path
// appears elsewhere, or the user disabled/edited this server.
function upgrade(text,old,target,home,launch,bionic = false) {
  if (isDeepStrictEqual(old,target)) return text;
  const before = bionic ? old.connection : old;
  const script = before?.args?.[0];
  const prior = previousLaunch(launch,home,script);
  check(prior);
  const expected = bionic ? {...target,connection:{...target.connection,...prior}} : {...target,...prior};
  check(isDeepStrictEqual(old,expected));
  const literal = JSON.stringify(script);
  const start = text.indexOf(literal);
  check(start >= 0 && start === text.lastIndexOf(literal));
  return text.slice(0,start) + JSON.stringify(launch.args[0]) + text.slice(start + literal.length);
}

function bionicPlan(text,cfg,launch,home,nl) {
  check(Object.keys(cfg).length === 1 && Array.isArray(cfg.servers));
  const ids = new Set();
  let old;
  for (const item of cfg.servers) {
    check(object(item) && typeof item.name === 'string' && typeof item.enabled === 'boolean' &&
      object(item.connection) && /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i.test(item.id) && !ids.has(item.id));
    ids.add(item.id);
    if (item.name.trim().toLowerCase() === 'blume') {
      check(!old && item.name === 'blume');
      old = item;
    }
  }
  const server = {
    id:old?.id ?? randomUUID(), name:'blume', description:'Blume public research and evidence tools',
    enabled:true, hideFromAgentUnlessMentioned:false, connection:{type:'stdio',...launch,env:{}}
  };
  if (old) return upgrade(text,old,server,home,launch,true);
  // Only the root "servers" array is editable. Leave every existing element,
  // including OAuth settings and large numeric values, byte for byte intact.
  const start = /^\s*\{\s*"servers"\s*:\s*\[/.exec(text)?.[0].length;
  check(start);
  const item = JSON.stringify(server,null,2).replaceAll('\n',nl+'    ');
  return text.slice(0,start) + nl + '    ' + item + (cfg.servers.length ? ',' : nl+'  ') + text.slice(start);
}

function mapPlan(text,cfg,launch,home,nl,jan) {
  check(!('servers' in cfg) && (!('mcpServers' in cfg) || object(cfg.mcpServers)));
  if (jan && 'mcpSettings' in cfg) check(object(cfg.mcpSettings));
  const servers = cfg.mcpServers ?? {};
  check(!Object.keys(servers).some(k => k !== 'blume' && k.trim().toLowerCase() === 'blume'));
  const entry = jan ? {...launch,env:{},active:true} : launch;
  if (Object.hasOwn(servers,'blume')) return upgrade(text,servers.blume,entry,home,launch);
  return editJson(text,'mcpServers',entry,nl);
}

export function planStudio(id,{command,args},home=homedir(),env=process.env,platform=process.platform) {
  check(['lmstudio','bionic','llmster','jan'].includes(id) && typeof home === 'string' && isAbsolute(home));
  check(typeof command === 'string' && command.trim() && Array.isArray(args) && args.length === 1);
  for (const part of [command,...args]) {
    check(typeof part === 'string' && part && part.isWellFormed() && !/[\x00-\x1f\x7f]|\$[A-Za-z_{]|%[^%]+%/.test(part));
  }
  if (env === process.env && resolve(home) !== resolve(homedir())) env = {};
  try {
    const path = location(id,home,env,platform);
    const before = readConfig(path,home);
    const nl = before?.includes('\r\n') ? '\r\n' : '\n';
    const fresh = ['bionic','llmster'].includes(id) ? {servers:[]} : id === 'jan' ? {mcpServers:{},mcpSettings:{}} : {};
    const update = text => {
      const cfg = parse(text);
      assertProfileAllowed(cfg);
      const edit = ['bionic','llmster'].includes(id) ? bionicPlan : mapPlan;
      return edit(text,cfg,{command,args},home,nl,id === 'jan');
    };
    const after = update(before ?? JSON.stringify(fresh,null,2).replaceAll('\n',nl)+nl);
    check(update(after) === after);
    return {path,before,after};
  } catch (e) {
    if (e.message?.startsWith('Blume excludes ')) throw e;
    throw new Error('Cannot safely configure '+id+'. Review the profile path, JSON and existing Blume entry.');
  }
}
