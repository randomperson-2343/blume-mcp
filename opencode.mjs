// OpenCode v2 global settings. Plan only. Preserve existing text and comments.
import {lstatSync} from 'node:fs';
import {join} from 'node:path';
import {isDeepStrictEqual} from 'node:util';
import {previousLaunch, readConfig} from './config.mjs';

function parse(text, jsonc) {
  // Track object insertions and string argument spans without evaluating settings.
  const tokens = /[ \t\r\n]+|\/\/[^\r\n]*|\/\*[\s\S]*?\*\/|"(?:[^"\\\r\n]|\\.)*"|[{}[\],:]|true|false|null|-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/y;
  let pos = text.startsWith('\uFEFF') ? 1 : 0;
  let start, token;
  const offsets = new WeakMap();
  function invalid() { throw new Error('Invalid or ambiguous JSON configuration. Check syntax and duplicate keys.'); }
  function next() {
    while (pos < text.length) {
      tokens.lastIndex = start = pos;
      const match = tokens.exec(text);
      if (!match) invalid();
      pos = tokens.lastIndex;
      token = match[0];
      if (/^\s/.test(token) || (jsonc && token.startsWith('/'))) continue;
      return;
    }
    token = undefined;
  }
  function value(depth = 0) {
    if (depth > 128 || !token) invalid();
    if (token !== '{' && token !== '[') {
      let item;
      try { item = JSON.parse(token); } catch { invalid(); }
      next();
      return item;
    }
    const array = token === '[';
    const end = array ? ']' : '}';
    const item = array ? [] : Object.create(null);
    offsets.set(item, array ? [] : start + 1);
    next();
    while (token !== end) {
      if (array) {
        offsets.get(item).push(token.startsWith('"') ? {start,end:pos} : null);
        item.push(value(depth + 1));
      }
      else {
        if (!token?.startsWith('"')) invalid();
        const key = value(depth + 1);
        if (token !== ':' || Object.hasOwn(item, key)) invalid();
        next();
        item[key] = value(depth + 1);
      }
      if (token === end) break;
      if (token !== ',') invalid();
      next();
      if (token === end && !jsonc) invalid();
    }
    next();
    return item;
  }
  next();
  const root = value();
  if (token !== undefined) invalid();
  return {root, offsets};
}

const isObject = v => v !== null && typeof v === 'object' && !Array.isArray(v);
export function planOpenCode({command, args = []}, homeDir) {
  if (!Array.isArray(args) || ![command,...args].every(v => typeof v === 'string' && !v.includes('\0')) || !command.trim()) {
    throw new Error('Expected a local command and an array of string arguments.');
  }
  const base = join(homeDir, '.config', 'opencode', 'opencode.json');
  const paths = [base, base+'c'].filter(path => {
    const info = lstatSync(path, {throwIfNoEntry:false});
    if (info && !info.isFile()) throw new Error('Expected an ordinary OpenCode configuration file.');
    return Boolean(info);
  });
  if (paths.length > 1) throw new Error('Both opencode.json and opencode.jsonc exist. Resolve the duplicate global configuration first.');
  const path = paths[0] ?? base;
  const before = readConfig(path,homeDir);
  const entry = {type:'local', command:[command,...args]};
  const settings = {mcp:{servers:{blume:entry}}};
  if (before === null) return {path, before, after:JSON.stringify(settings, null, 2)+'\n'};

  const {root, offsets} = parse(before, path.endsWith('.jsonc'));
  if (!isObject(root) || ('mcp' in root && !isObject(root.mcp))) throw new Error('Expected OpenCode settings and mcp to be objects.');
  const mcp = root.mcp;
  if (mcp && Object.keys(mcp).some(k => !['servers','timeout'].includes(k))) {
    throw new Error('Legacy or unknown MCP settings. Migrate to OpenCode v2 mcp.servers before automatic setup.');
  }
  if (mcp && 'servers' in mcp && !isObject(mcp.servers)) throw new Error('Expected mcp.servers to be an object.');
  const servers = mcp?.servers;
  if (servers && 'blume' in servers) {
    const old = servers.blume;
    if (isObject(old) && old.type === 'local' && old.disabled !== true) {
      if (isDeepStrictEqual(old.command, entry.command)) return {path, before, after:before};
      const previous = previousLaunch({command,args},homeDir,old.command?.[1]);
      if (previous && Object.keys(old).length === 2 &&
          isDeepStrictEqual(old.command,[previous.command,...previous.args])) {
        const arg = offsets.get(old.command)[1];
        const after = before.slice(0,arg.start)+JSON.stringify(args[0])+before.slice(arg.end);
        return {path, before, after};
      }
    }
    throw new Error('An existing Blume server conflicts with this setup. Check mcp.servers.blume.');
  }
  const parent = servers ?? mcp ?? root;
  const additions = servers ? settings.mcp.servers : mcp ? settings.mcp : settings;
  const offset = offsets.get(parent);
  const newline = before.includes('\r\n') ? '\r\n' : '\n';
  const indent = before.slice(0, offset).split('\n').at(-1).match(/^[ \t]*/)[0];
  const added = JSON.stringify(additions,null,2).slice(1,-2).replaceAll('\n',newline+indent);
  const separator = Object.keys(parent).length ? ',' : newline+indent;
  return {path, before, after:before.slice(0,offset)+added+separator+before.slice(offset)};
}

export {parse as parseJsonSettings};
