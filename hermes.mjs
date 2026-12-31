// Hermes owns its profile and prompts. A declined add can exit zero, and
// "mcp test" lists the server's whole catalog even for a restricted profile.
import {spawnSync} from 'node:child_process';

export function registerHermes(launch,names,run=spawnSync) {
  const expected=new Set(names);
  if(names.length!==148 || expected.size!==148 || launch.args.length!==1)
    throw new Error('Unexpected Blume launch or tool inventory.');
  const all=items=>Array.isArray(items) && items.length===148 &&
    new Set(items).size===148 && items.every(name=>expected.has(name));
  const inspect=(...args)=>{
    const result=run('hermes',['mcp',...args],{
      shell:false, encoding:'utf8', windowsHide:true, timeout:90000,
      env:{...process.env,NO_COLOR:'1',PYTHONUTF8:'1'}
    });
    if(result.error?.code==='ENOENT') throw new Error('Install the Hermes CLI and make sure hermes is on PATH.');
    if(result.error || result.signal) throw new Error('Hermes did not complete the connection check.');
    return result;
  };
  function profile(probe=false) {
    const result=inspect('get','blume',...(probe?['--probe']:[]),'--json');
    if(result.status!==0) return null;
    try {return JSON.parse(result.stdout);}
    catch {throw new Error('Hermes returned an unreadable profile. Check hermes mcp get blume --json.');}
  }
  function matches(cfg) {
    const t=cfg?.tools;
    return cfg?.name==='blume' && cfg.enabled===true && cfg.transport==='stdio' &&
      cfg.command===launch.command && Array.isArray(cfg.args) && cfg.args.length===1 &&
      cfg.args[0]===launch.args[0] &&
      (t==null || (typeof t==='object' && !Array.isArray(t) &&
        (t.include===undefined || all(t.include)) &&
        (t.exclude===undefined || (Array.isArray(t.exclude) && !t.exclude.length))));
  }
  if(!matches(profile())) {
    const added=run('hermes',['mcp','add','blume','--command',launch.command,'--args',launch.args[0]],
      {stdio:'inherit',shell:false});
    if(added.status!==0 || !matches(profile()))
      throw new Error('Hermes did not enable this Blume installation with all 148 tools. Check hermes mcp get blume.');
  }
  const live=profile(true);
  if(!matches(live) || live.probe?.ok!==true || !Array.isArray(live.probe.tools) ||
     !all(live.probe.tools.map(tool=>tool?.name)))
    throw new Error('Hermes could not verify all 148 Blume tools. Run hermes mcp test blume.');
  return true;
}
