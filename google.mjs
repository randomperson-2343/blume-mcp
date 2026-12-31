// Read-only user settings plans. Antigravity App, IDE and CLI share one file.
// https://antigravity.google/docs/mcp/
// https://geminicli.com/docs/reference/configuration/
// https://geminicli.com/docs/tools/mcp-server/
import {homedir} from 'node:os';
import {isAbsolute, join, resolve} from 'node:path';
import {isDeepStrictEqual} from 'node:util';
import {readConfig, editJson, previousLaunch} from './config.mjs';

export const googlePlatforms = [
  {id:'gemini', label:'Google Gemini CLI'},
  {id:'antigravity', label:'Google Antigravity (App, IDE and CLI)'}
];

function check(ok) {
  if (!ok) throw new Error('Unsupported Google MCP configuration.');
}

function validateSettings(text, id, entry, previous = null) {
  // Do not rewrite the parsed object. Keep all unrelated bytes in the source.
  const settings = JSON.parse(text.replace(/^\uFEFF/, ''));
  const map = value => value && typeof value === 'object' && !Array.isArray(value);
  check(map(settings));
  if ('mcpServers' in settings) {
    check(map(settings.mcpServers));
    for (const [name,server] of Object.entries(settings.mcpServers)) {
      if (name.toLowerCase() === 'blume') check(name === 'blume' &&
        (isDeepStrictEqual(server,entry) || (map(server) && previous &&
          isDeepStrictEqual(server,previous(server.args?.[0])))));
    }
  }
  if (id === 'gemini' && 'mcp' in settings) {
    const policy = settings.mcp;
    check(map(policy));
    // Leave existing discovery restrictions intact, including an empty allowlist.
    if ('allowed' in policy) check(Array.isArray(policy.allowed) && policy.allowed.includes('blume'));
    if ('excluded' in policy) check(Array.isArray(policy.excluded) && !policy.excluded.includes('blume'));
  }
}

export function planGoogle(id, {command,args}, homeDir = homedir()) {
  check(googlePlatforms.some(p => p.id === id) && typeof homeDir === 'string' && isAbsolute(homeDir));
  check(typeof command === 'string' && command.trim() && Array.isArray(args));
  // Reject substitutions that could redirect the launch at client startup.
  for (const s of [command,...args]) {
    check(typeof s === 'string' && s.isWellFormed() && !/[\x00-\x1f\x7f]|\$[A-Za-z_{]/.test(s));
  }
  const override = id === 'gemini' && resolve(homeDir) === resolve(homedir()) && process.env.GEMINI_CLI_HOME;
  const root = override || homeDir;
  check(isAbsolute(root));
  const path = id === 'gemini' ? join(root,'.gemini','settings.json')
    : join(root,'.gemini','config','mcp_config.json');
  const before = readConfig(path,homeDir);
  const nl = before?.includes('\r\n') ? '\r\n' : '\n';
  const entry = {command,args};
  try {
    const text = before ?? '{}' + nl;
    const previous = script => previousLaunch(entry,homeDir,script);
    validateSettings(text,id,entry,previous);
    // Shared parser rejects duplicate keys and edits only the insertion point.
    const after = editJson(text,'mcpServers',entry,nl,previous);
    validateSettings(after,id,entry);
    check(editJson(after,'mcpServers',entry,nl) === after);
    return {path,before,after};
  } catch {
    // Never expose excerpts from settings in parser diagnostics.
    throw new Error('Cannot safely register Blume in '+id+'. Check JSON, existing Blume entries and MCP restrictions.');
  }
}
