import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { planConfig, platforms } from '../config.mjs';

const launch = {command:'C:\\Program Files\\node.exe', args:['C:\\Example\\Blume Catalog\\test.mjs','a "quote"','日本語']};
function fixture(t, id, content) {
  const home = mkdtempSync(join(tmpdir(),'blume-config-'));
  t.after(() => rmSync(home,{recursive:true,force:true}));
  const plan = () => planConfig(id,launch,home);
  const {path} = plan();
  assert(path.startsWith(home));
  assert.equal(existsSync(path),false);
  const write = data => {
    mkdirSync(dirname(path),{recursive:true});
    writeFileSync(path,data);
  };
  if (content !== undefined) write(content);
  return {home,path,plan,write};
}

for (const {id} of platforms) test(id + ' user-level config and repeat setup', t => {
  const {home,path,plan,write} = fixture(t,id);
  const {before,after} = plan();
  assert.equal(before,null);
  assert.equal(existsSync(path),false);
  if (id === 'codex') {
    assert.equal(path,join(home,'.codex','config.toml'));
    assert.equal(after,'[mcp_servers.blume]\ncommand = '+JSON.stringify(launch.command)+'\nargs = '+JSON.stringify(launch.args)+'\n');
  } else if (id === 'cursor') {
    assert.equal(path,join(home,'.cursor','mcp.json'));
    assert.deepEqual(JSON.parse(after),{mcpServers:{blume:launch}});
  } else {
    const base = process.platform === 'win32' ? 'AppData/Roaming'
      : process.platform === 'darwin' ? 'Library/Application Support' : '.config';
    assert.equal(path,join(home,base,'Code/User/mcp.json'));
    assert.deepEqual(JSON.parse(after),{servers:{blume:{type:'stdio',...launch}}});
  }
  write(after);
  assert.deepEqual(plan(),{path,before:after,after});
});

test('JSONC keeps comments, URLs, large numbers, inputs, BOM and line endings', t => {
  const original = '\uFEFF{\r\n  "inputs": [{"id":"A"}],\r\n  "servers": {\r\n    // keep\r\n    "other": {"url":"https://example.org/*abc*/", "n":9223372036854775807},\r\n  },\r\n}\r\n';
  const {path,plan,write} = fixture(t,'vscode',original);
  const {before,after} = plan();
  assert.equal(before,original);
  assert.equal(readFileSync(path,'utf8'),original);
  assert(after.startsWith(original.split('//')[0].trimEnd()));
  assert(after.endsWith(original.slice(original.indexOf('//'))));
  assert(!/(?<!\r)\n/.test(after));
  write(after);
  assert.equal(plan().after,after);
});

test('JSON refuses a conflicting entry', t => {
  const original = '{"mcpServers":{"other":{"command":"java"},"blume":{"command":"old","args":[]}},"inputs":[]}';
  const {plan} = fixture(t,'cursor',original);
  assert.throws(plan);
});

test('TOML preserves existing entries and rejects conflicts', t => {
  const top = 'model = "my model"\n[projects."/a/b"]\ntrust_level = "trusted"\n[mcp_servers.other]\nargs = [\n "one", # two\n "three",\n]\nenv = { KEY = "env" }\n';
  const tail = '[mcp_servers.more]\ncommand = "more"';
  const spec = '[mcp_servers."blume"] # preserve\ncommand = "old" # preserve too\n';
  const {plan,write} = fixture(t,'codex',top+spec+tail);
  const changed = top + spec.replace('"old"',JSON.stringify(launch.command)) + 'args = ' + JSON.stringify(launch.args) + '\n' + tail;
  assert.throws(plan);
  write(changed);
  assert.equal(plan().after,changed);
  write(top+tail);
  assert(plan().after.startsWith(top+tail+'\n[mcp_servers.blume]'));
});

for (const [id,invalid] of Object.entries({
  codex: ['[mcp_servers.blume.env]\nkey="value"','[mcp_servers.blume]\nurl="other"',
    '[mcp_servers.blume]\ncommand="node"\nenabled=false','mcp_servers = {}',
    'mcp_servers.blume.command="old"','[foo]\n[foo]', 'a = """\n[mcp_servers.blume]\n"""',
    'not toml','[broken', 'foo = [\n', '[mcp_servers.blume]\ncommand="a"\ncommand="b"'],
  cursor: ['{"mcpServers":[]}', '{"mcpServers":{"blume":{"url":"remote"}}}',
    '{"mcpServers":{"blume":{"command":"test","disabled":true}}}', '{"mcpServers":{}, "mcp\\u0053ervers":{}}',
    '{"mcpServers":{/* unfinished}', '{"servers":{}}', '[]','{} {}','{"bad":x}'],
  vscode: ['{"servers":null}', '{"servers":{"blume":true}}', '{"servers":{"blume":{"type":"http","url":"remote"}}}']
})) test(id + ' declines malformed or conflicting configurations', t => {
  const {path,plan,write} = fixture(t,id);
  for (const content of [...invalid, Buffer.from([0xff,0xfe])]) {
    write(content);
    assert.throws(plan);
    assert.deepEqual(readFileSync(path),Buffer.from(content));
  }
});

test('declines unsafe paths and launch values', t => {
  const {home,path,plan} = fixture(t,'cursor');
  for (const arg of ['a\n','\0','$'+'{workspaceFolder}',null]) {
    assert.throws(() => planConfig('cursor',{command:'node',args:[arg]},home));
  }
  assert.throws(() => planConfig('unknown',launch,home));
  if (process.platform !== 'win32') {
    mkdirSync(dirname(path));
    symlinkSync(join(home,'other'),path);
    assert.throws(plan);
  }
});
