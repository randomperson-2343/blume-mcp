import {test} from 'node:test';
import assert from 'node:assert/strict';
import {assertProfileAllowed} from '../policy.mjs';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';

test('reject identified excluded providers and fallback routes before setup',()=>{
  for(const profile of [
    {model:{name:'claude'}},{security:{auth:{selectedType:'Anthropic'}}},
    {agents:{defaults:{model:{primary:'local',fallbacks:['router/anthropic/claude-code']}}}},
    {providers:{anthropic:{enabled:true}}},{subagents:[{model:'ClAuDe'}]},
    {GOOSE_PROVIDER:'anthropic'}, {active_model:'claude-code'},
    {models:[{provider:'AnThRoPiC'}]}, {modelProviders:{openai:[{baseUrl:'https://api.anthropic.com'}]}}
  ]) assert.throws(()=>assertProfileAllowed(profile), /excludes Anthropic/);
  assert.doesNotThrow(()=>assertProfileAllowed({model:'qwen',description:'no Claude',
    providers:{anthropic:{enabled:false}},disabledModels:['claude'],keys:{anthropic:'disabled'}}));
});

test('stop excluded host identities without inspecting public research content',()=>{
  const script=fileURLToPath(new URL('../server.mjs',import.meta.url));
  const run=(params,env={})=>spawnSync(process.execPath,[script],{encoding:'utf8',
    env:{...process.env,...env},input:JSON.stringify({jsonrpc:'2.0',id:1,method:'initialize',
      params:{protocolVersion:'2025-11-25',...params}})+'\n'});
  for(const params of [
    {clientInfo:{name:'Claude Code'}},{clientInfo:{name:'desktop',title:'Claude'}},
    {_meta:{'io.modelcontextprotocol/clientInfo':{name:'Anthropic'}}},
    {_meta:{model:'router/anthropic/claude'}},{clientInfo:{name:'agent',provider:'anthropic'}}
  ]) assert.equal(JSON.parse(run(params).stdout).error.code,-32000);
  for (const env of [{CLAUDECODE:'1'},{CLAUDE_CODE_ENTRYPOINT:'cli'},{GOOSE_MODEL:'claude'}])
    assert.equal(JSON.parse(run({},env).stdout).error.code,-32000);
  assert.equal(run({clientInfo:{name:'qwen-code'}}).status,0);
});
