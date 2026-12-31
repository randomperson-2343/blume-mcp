// User-level local MCP settings. Keep unrelated settings byte-for-byte intact.
// https://qwenlm.github.io/qwen-code-docs/en/developers/tools/mcp-server/
// https://docs.openclaw.ai/cli/mcp/transports
// https://docs.openclaw.ai/help/environment
import {homedir} from 'node:os';
import {isAbsolute, join, resolve} from 'node:path';
import {readConfig, previousLaunch} from './config.mjs';
import {parseJsonSettings} from './opencode.mjs';
import {assertProfileAllowed} from './policy.mjs';

const map = v => v !== null && typeof v === 'object' && !Array.isArray(v);
function requireSafe(ok) {
  if (!ok) throw new Error('Cannot safely register Blume. Check the profile path, MCP restrictions and existing entries.');
}

function location(id,home,env) {
  function path(value,base) {
    requireSafe(typeof value === 'string' && value.trim() && !/[\x00-\x1f]/.test(value));
    const expanded = /^~(?:[\\/]|$)/.test(value) ? join(base,value.slice(1)) : value;
    requireSafe(isAbsolute(expanded));
    return resolve(expanded);
  }
  if (id === 'qwen') return join(env.QWEN_HOME ? path(env.QWEN_HOME,home) : join(home,'.qwen'),'settings.json');
  requireSafe(id === 'openclaw');
  if (env.OPENCLAW_CONFIG_READONLY === '1' || env.OPENCLAW_NIX_MODE === '1') {
    throw new Error('The OpenClaw profile is read-only. Use a writable profile.');
  }
  const root = env.OPENCLAW_HOME ? path(env.OPENCLAW_HOME.trim(),home) : home;
  if (env.OPENCLAW_CONFIG_PATH) return path(env.OPENCLAW_CONFIG_PATH.trim(),root);
  if (env.OPENCLAW_STATE_DIR) return join(path(env.OPENCLAW_STATE_DIR.trim(),root),'openclaw.json');
  const profile = env.OPENCLAW_PROFILE?.trim() || 'default';
  requireSafe(/^[a-z\d][a-z\d_-]{0,63}$/i.test(profile));
  return join(root,profile.toLowerCase() === 'default' ? '.openclaw' : '.openclaw-'+profile,'openclaw.json');
}

// Many hand-written OpenClaw profiles use bare keys and single-quoted strings.
// Normalize those tokens only for parsing. Map spans back to the original text
// before applying a single edit. Reject other JSON5 extensions without guessing.
function parse(text,openclaw) {
  try {
    let source = text;
    const spans = [];
    if (openclaw) {
      requireSafe(!/[\u2028\u2029]/.test(text));
      const tokens = /\/\/[^\r\n]*|\/\*[\s\S]*?\*\/|"(?:[^"\\\r\n]|\\.)*"|'(?:[^'\\\r\n]|\\.)*'|[A-Za-z_$][\w$]*|["'\/]/g;
      let delta = 0;
      source = text.replace(tokens,(token,at) => {
        requireSafe(token !== '"' && token !== "'" && token !== '/');
        if (token.startsWith('"') || token.startsWith('/')) return token;
        if (!token.startsWith("'") && !/^[ \t\r\n]*:/.test(text.slice(at+token.length))) return token;
        const quoted = token.startsWith("'")
          ? '"' + token.slice(1,-1).replace(/\\.|"/g,m=>m === "\\'" ? "'" : m === '"' ? '\\"' : m) + '"'
          : JSON.stringify(token);
        delta += quoted.length - token.length;
        spans.push([at+token.length+delta,delta]);
        return quoted;
      });
    }
    const {root,offsets} = parseJsonSettings(source,true);
    const original = pos => pos - (spans.findLast(pair=>pair[0] <= pos)?.[1] ?? 0);
    return {root,offsets,original};
  } catch {
    throw new Error('Check settings for duplicate keys or unsupported JSON syntax. Use JSON with optional comments and trailing commas.');
  }
}

// Match the two wildcard operators Qwen accepts, without evaluating regexes
// from a profile. The target name is always the five-character string blume.
function matches(name) {
  requireSafe(typeof name === 'string');
  const target='blume';
  let states=new Set([0]);
  for (const ch of name) {
    const next = new Set();
    for (const pos of states) {
      if (ch === '*') for (let i=pos;i<=target.length;i++) next.add(i);
      else if (pos < target.length && (ch === '?' || target[pos] === ch)) next.add(pos+1);
    }
    if (!next.size) return false;
    states=next;
  }
  return states.has(target.length);
}

function edit(text,id,entry,home) {
  const openclaw=id==='openclaw';
  const {root,offsets,original}=parse(text,openclaw);
  requireSafe(map(root));
  assertProfileAllowed(root);
  if (openclaw) {
    // An include can redefine the MCP registration or a model route elsewhere.
    const includes = v => v && typeof v === 'object' &&
      (Object.hasOwn(v,'$include') || Object.values(v).some(includes));
    if (includes(root)) throw new Error('OpenClaw settings use $include. Configure a standalone profile before registering Blume.');
    requireSafe(!('mcpServers' in root));
  }
  requireSafe(!('mcp' in root) || map(root.mcp));
  if (!openclaw && root.mcp) {
    const p=root.mcp;
    requireSafe(!('allowed' in p) || (Array.isArray(p.allowed) && p.allowed.some(matches)));
    requireSafe(!('excluded' in p) || (Array.isArray(p.excluded) && !p.excluded.some(matches)));
    requireSafe(!p.serverCommand);
  }
  const route = openclaw ? ['mcp','servers'] : ['mcpServers'];
  let parent=root, remaining=route;
  while (remaining.length && Object.hasOwn(parent,remaining[0])) {
    parent=parent[remaining[0]];
    requireSafe(map(parent));
    remaining=remaining.slice(1);
  }
  if (!remaining.length) {
    requireSafe(!Object.keys(parent).some(k=>k!=='blume' && k.trim().toLowerCase()==='blume'));
    if (Object.hasOwn(parent,'blume')) {
      const old=parent.blume;
      requireSafe(map(old) && Object.keys(old).length === 2 && old.command === entry.command &&
        Array.isArray(old.args) && old.args.length === 1 && typeof old.args[0] === 'string');
      if (old.args[0] === entry.args[0]) return text;
      requireSafe(previousLaunch(entry,home,old.args[0]));
      const arg=offsets.get(old.args)[0];
      requireSafe(arg);
      return text.slice(0,original(arg.start))+JSON.stringify(entry.args[0])+text.slice(original(arg.end));
    }
  }
  const at=original(offsets.get(parent));
  const nl=text.includes('\r\n') ? '\r\n' : '\n';
  const indent=text.slice(0,at).split('\n').at(-1).match(/^[ \t]*/)[0];
  const addition=remaining.reduceRight((obj,key)=>({[key]:obj}),{blume:entry});
  const lines=JSON.stringify(addition,null,2).slice(1,-2).replaceAll('\n',nl+indent);
  const comma=Object.keys(parent).length ? ',' : nl+indent;
  return text.slice(0,at)+lines+comma+text.slice(at);
}

export function planLocalAgent(id,{command,args},home=homedir(),env=process.env) {
  requireSafe(typeof home === 'string' && isAbsolute(home));
  requireSafe(typeof command === 'string' && Array.isArray(args) && args.length === 1);
  for (const item of [command,...args]) {
    requireSafe(typeof item === 'string' && item.isWellFormed() && item.trim() &&
      !/[\x00-\x1f\x7f]|\$[A-Za-z_{]|%\w+%/.test(item));
  }
  // A caller passing an isolated home must not inherit the operator's profile.
  const path=location(id,home,env===process.env && resolve(home)!==resolve(homedir()) ? {} : env);
  const before=readConfig(path,home);
  const entry={command,args};
  const after=edit(before ?? '{}\n',id,entry,home);
  requireSafe(edit(after,id,entry,home)===after);
  return {path,before,after};
}
