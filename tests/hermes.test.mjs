import assert from 'node:assert/strict';
import {test} from 'node:test';
import {readFileSync} from 'node:fs';
import {registerHermes} from '../hermes.mjs';
const names=JSON.parse(readFileSync(new URL('../tool-names.json',import.meta.url)));
const launch={command:'/node folder/node',args:['/my home/blume/server.mjs']};
const saved={name:'blume',transport:'stdio',enabled:true,...launch,tools:null};
function simulate({before,after=saved,items=names,status=0}={}) {
  const calls=[];
  const run=(bin,args,opts)=>{
    assert.equal(bin,'hermes');
    assert.equal(opts.shell,false);
    const [group,cmd,server]=args;
    assert.equal(group,'mcp');
    assert.equal(server,'blume');
    const probe=args.includes('--probe');
    calls.push(probe?'probe':cmd);
    if(cmd==='add') {
      assert.deepEqual(args.slice(3),['--command',launch.command,'--args',launch.args[0]]);
      assert.equal(opts.stdio,'inherit');
      return {status:0};
    }
    assert.equal(cmd,'get');
    assert.equal(args.at(-1),'--json');
    const cfg=calls.length===1?before:after;
    if(probe) return {status,stdout:JSON.stringify({...cfg,probe:{ok:!status,tools:items.map(name=>({name}))}})};
    return cfg?{status:0,stdout:JSON.stringify(cfg)}:{status:1};
  };
  return {check:()=>registerHermes(launch,names,run),calls};
}

test('Hermes verifies saved launch and exact discovered catalog before success',()=>{
  const s=simulate();
  assert.ok(s.check());
  assert.deepEqual(s.calls,['get','add','get','probe']);
  const again=simulate({before:saved});
  assert.ok(again.check());
  assert.deepEqual(again.calls,['get','probe']);
});
test('Hermes rejects cancelled adds, disabled profiles, different commands and filters before testing',()=>{
  for(const after of [null,{...saved,enabled:false},{...saved,args:['old']},{...saved,command:'other'},
    {...saved,tools:{include:[]}},{...saved,tools:{include:names.slice(0,4)}},{...saved,tools:{exclude:[names[0]]}}]) {
    const s=simulate({after});
    assert.throws(s.check,/Hermes did not enable/);
    assert.ok(!s.calls.includes('probe'));
  }
});
test('Hermes rejects test failures, missing, duplicate and substituted tools',()=>{
  for (const data of [{status:1},{items:names.slice(1)},{items:[...names.slice(1),names[1]]},
    {items:[...names.slice(1),'blume_unknown']}]) assert.throws(simulate(data).check,/could not verify/);
});
