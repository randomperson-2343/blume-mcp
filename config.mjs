// Read-only planning. The caller owns review, backups and committing the plan.
import { lstatSync, readFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { basename, dirname, isAbsolute, join, resolve } from 'node:path';

export const platforms = [
  {id:'codex', label:'Codex'},
  {id:'cursor', label:'Cursor'},
  {id:'vscode', label:'VS Code (default editor profile)'}
];

function check(ok) {
  if (!ok) throw new Error('Unsupported or ambiguous MCP configuration. Review the file manually.');
}

// A migration can only change the script path of the previous default setup.
// Never adopt a custom executable, another user's runtime, or extra arguments.
export function previousLaunch({command,args}, home, script) {
  if (command !== process.execPath || args?.length !== 1 || !isAbsolute(home) || typeof script !== 'string') return null;
  const tag = basename(dirname(args[0]));
  const base = join(home,'.blume','mcp');
  const generated = /^0\.(4\.[3456]|5\.0|6\.[01]|7\.[01])-[a-f0-9]{16}$/;
  const target = generated.exec(tag);
  if (!target || args[0] !== join(base,tag,'server.mjs')) return null;
  const old = basename(dirname(script));
  // 0.4.2 installed this single 0.4.1 runtime. Later versions pin Python
  // in the server, so their generated directory hash varies by installation.
  if (old !== '0.4.1-f5349dbe8e1c68ec') {
    const source = generated.exec(old);
    if (!source || Number(source[1]) > Number(target[1])) return null;
  }
  if (script !== join(base,old,'server.mjs')) return null;
  return {command, args:[script]};
}

function location(id, home) {
  check(typeof home === 'string' && isAbsolute(home));
  // Never redirect a supplied isolated home into another user's configuration.
  const env = resolve(home) === resolve(homedir()) ? process.env : {};
  if (id === 'codex') return join(env.CODEX_HOME || join(home,'.codex'), 'config.toml');
  if (id === 'cursor') return join(home, '.cursor', 'mcp.json');
  check(id === 'vscode');
  const base = process.platform === 'win32' ? env.APPDATA || join(home,'AppData','Roaming')
    : process.platform === 'darwin' ? join(home,'Library','Application Support')
    : env.XDG_CONFIG_HOME || join(home,'.config');
  return join(base, 'Code', 'User', 'mcp.json');
}

function readConfig(path, home) {
  check(isAbsolute(path));
  for (let dir = dirname(path); dir !== dirname(dir); dir = dirname(dir)) {
    const info = lstatSync(dir, {throwIfNoEntry:false});
    check(!info || info.isDirectory());
    if (dir === resolve(home)) break;
  }
  const stat = lstatSync(path, {throwIfNoEntry:false});
  if (!stat) return null;
  check(stat.isFile() && stat.nlink === 1 && stat.size <= 4 * 1024 * 1024);
  const bytes = readFileSync(path);
  const text = bytes.toString('utf8');
  check(bytes.equals(Buffer.from(text)) && !text.includes('\0'));
  return text;
}

// Preserve original bytes outside the edited spans, including JSONC comments,
// trailing commas and integer literals too large to round-trip through JS.
function editJson(text, key, entry, nl, previous = null) {
  const tokens = /[ \t\r\n]+|\/\/[^\r\n]*|\/\*[\s\S]*?\*\/|"(?:[^"\\\r\n]|\\.)*"|[{}\[\]:,]|true|false|null|-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[Ee][+-]?\d+)?/y;
  let pos = text.startsWith('\uFEFF') ? 1 : 0, token, start;
  function next() {
    do {
      start = pos;
      if (pos === text.length) { token = ''; return; }
      tokens.lastIndex = pos;
      const match = tokens.exec(text);
      check(match);
      pos = tokens.lastIndex;
      token = match[0];
    } while (/^[\s/]/.test(token));
  }
  function parse(depth = 0) {
    check(depth < 80);
    const node = {start, end:pos};
    if (token !== '{' && token !== '[') {
      node.value = JSON.parse(token);
      next();
      return node;
    }
    const object = token === '{', close = object ? '}' : ']';
    if (object) node.props = new Map();
    else node.items = [];
    next();
    while (token !== close) {
      if (object) {
        check(token.startsWith('"'));
        const name = JSON.parse(token);
        check(!node.props.has(name));
        next();
        check(token === ':');
        next();
        node.props.set(name, parse(depth + 1));
      } else node.items.push(parse(depth + 1));
      if (token === close) break;
      check(token === ',');
      next();
    }
    node.end = pos;
    next();
    return node;
  }
  next();
  const root = parse();
  check(!token && root.props && !root.props.has(key === 'servers' ? 'mcpServers' : 'servers'));
  const group = root.props.get(key);
  check(!group || group.props);
  const old = group?.props.get('blume');
  if (old) {
    const fields = old.props;
    check(fields && [...fields.keys()].every(k => ['command','args','type'].includes(k)));
    check(typeof fields.get('command')?.value === 'string');
    check(!fields.has('type') || fields.get('type').value === 'stdio');
    check(!fields.has('args') || fields.get('args').items?.every(a => typeof a.value === 'string'));
    const target = fields.has('type') ? {type:'stdio', ...entry} : entry;
    const matches = value => fields.size === Object.keys(value).length &&
      Object.entries(value).every(([k,v]) => k === 'args'
        ? JSON.stringify(fields.get(k)?.items?.map(i => i.value)) === JSON.stringify(v)
        : fields.get(k)?.value === v);
    if (matches(target)) return text;
    const prior = previous?.(fields.get('args')?.items?.[0]?.value);
    check(prior && matches({...entry, ...prior}));
    const arg = fields.get('args').items[0];
    return text.slice(0,arg.start) + JSON.stringify(entry.args[0]) + text.slice(arg.end);
  }
  const parent = group || root;
  const at = parent.start + 1;
  const indent = group ? '    ' : '  ';
  const value = group ? entry : {blume:entry};
  const pair = JSON.stringify(group ? 'blume' : key) + ': ' + JSON.stringify(value,null,2).replaceAll('\n',nl+indent);
  return text.slice(0,at) + nl + indent + pair + (parent.props.size ? ',' : '') +
    (text[at] === '\r' || text[at] === '\n' ? '' : nl + indent.slice(2)) + text.slice(at);
}

// Recognize the normal Codex TOML subset only. Reject ambiguous tables,
// multiline strings and unusual values rather than guessing section boundaries.
function editToml(text, entry, nl, previous) {
  const quoted = /"(?:[^"\\\r\n]|\\.)*"|'[^'\r\n]*'/y;
  const bare = /[a-zA-Z0-9_-]+/y;
  let i = text.startsWith('\uFEFF') ? 1 : 0;
  const take = rx => {
    rx.lastIndex = i;
    const match = rx.exec(text);
    check(match);
    i = rx.lastIndex;
    return match[0];
  };
  const space = () => take(/[ \t]*/y);
  const rest = () => take(/[ \t]*(?:#[^\r\n]*)?(?:\r?\n|$)/y);
  const expect = c => { check(text[i++] === c); };
  function str() {
    const s = take(quoted);
    check(!/[\x00-\x08\x0b-\x1f\x7f]/.test(s));
    if (s[0] === "'") return s.slice(1,-1);
    check(!s.includes('\\/'));
    return JSON.parse(s);
  }
  function key() {
    const keys = [];
    do {
      if (keys.length) i++;
      space();
      keys.push(/['"]/.test(text[i]) ? str() : take(bare));
      space();
    } while (text[i] === '.');
    return keys;
  }
  function value(depth = 0, spans) {
    check(depth < 64);
    space();
    if (/['"]/.test(text[i])) {
      const start = i, data = str();
      spans?.push({start,end:i});
      return data;
    }
    if (text[i] === '[') {
      const items = [];
      i++;
      const gap = () => take(/(?:[ \t\r\n]|#[^\r\n]*(?:\r?\n|$))*/y);
      gap();
      while (text[i] !== ']') {
        items.push(value(depth + 1, spans));
        gap();
        if (text[i] === ']') break;
        expect(',');
        gap();
      }
      i++;
      return items;
    }
    if (text[i] === '{') {
      const names = new Set();
      i++;
      space();
      while (text[i] !== '}') {
        const name = key();
        check(name.length === 1 && !names.has(name[0]));
        names.add(name[0]);
        expect('=');
        value(depth + 1);
        space();
        if (text[i] === '}') break;
        expect(',');
        space();
        check(text[i] !== '}');
      }
      i++;
      return null;
    }
    take(/true|false|[+-]?(?:0|[1-9](?:_?\d)*)(?:\.\d+)?(?:[eE][+-]?\d+)?/y);
    return null;
  }
  const known = new Map(), fields = new Map();
  let table = [], blume = false, found = false;
  while (i < text.length) {
    space();
    if (i === text.length || /[#\r\n]/.test(text[i])) { rest(); continue; }
    const header = text[i] === '[';
    if (header) i++;
    const keys = key(), full = header ? keys : table.concat(keys);
    const path = JSON.stringify(full);
    check(!known.has(path) || (header && known.get(path) === 'implicit'));
    for (let j=1; j<full.length; j++) {
      const parent = JSON.stringify(full.slice(0,j));
      check(known.get(parent) !== 'value');
      if (!known.has(parent)) known.set(parent,header ? 'implicit' : 'dotted');
    }
    known.set(path,header ? 'table' : 'value');
    const isMcp = full[0] === 'mcp_servers';
    const ours = isMcp && full[1] === 'blume';
    if (header) {
      check(!ours || full.length === 2);
      table = full;
      blume = ours;
      found ||= ours;
      expect(']');
      rest();
      continue;
    }
    check(!isMcp || full.length >= 2);
    check(!ours || (blume && keys.length === 1 && ['command','args'].includes(keys[0])));
    expect('=');
    space();
    const spans = ours ? [] : undefined, data = value(0, spans);
    rest();
    if (ours) fields.set(keys[0], {spans,data});
  }
  if (!found) return text + (text && !text.endsWith('\n') ? nl : '') +
    '[mcp_servers.blume]' + nl + 'command = ' + JSON.stringify(entry.command) + nl +
    'args = ' + JSON.stringify(entry.args) + nl;
  const cmd = fields.get('command'), args = fields.get('args');
  check(typeof cmd?.data === 'string' && (!args || (Array.isArray(args.data) && args.data.every(s => typeof s === 'string'))));
  check(cmd.data === entry.command);
  if (JSON.stringify(args?.data) === JSON.stringify(entry.args)) return text;
  const prior = previous(args?.data?.[0]);
  check(prior && JSON.stringify(args?.data) === JSON.stringify(prior.args));
  const arg = args.spans[0];
  return text.slice(0,arg.start) + JSON.stringify(entry.args[0]) + text.slice(arg.end);
}

export function planConfig(id, {command,args}, homeDir = homedir(), filter = text => text) {
  check(typeof command === 'string' && command.trim() && Array.isArray(args));
  for (const s of [command,...args]) check(typeof s === 'string' && s.isWellFormed() && !/[\x00-\x1f\x7f]|\$\{/.test(s));
  const path = location(id,homeDir);
  const before = filter(readConfig(path,homeDir));
  const nl = before?.includes('\r\n') ? '\r\n' : '\n';
  const entry = id === 'vscode' ? {type:'stdio', command,args} : {command,args};
  const key = id === 'vscode' ? 'servers' : 'mcpServers';
  const previous = script => previousLaunch(entry,homeDir,script);
  const update = text => id === 'codex' ? editToml(text,entry,nl,previous) : editJson(text,key,entry,nl,previous);
  try {
    const after = update(before ?? (id === 'codex' ? '' : '{}' + nl));
    check(update(after) === after);
    return {path,before,after};
  } catch {
    // JSON parser errors can contain parts of neighboring credentials.
    throw new Error('Cannot safely edit this ' + id + ' configuration. Check for a conflicting Blume entry or configure manually.');
  }
}

export {readConfig, editJson};
