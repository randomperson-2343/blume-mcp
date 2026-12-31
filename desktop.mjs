// Local ChatGPT desktop and Codex use one user TOML file. Keep the generated
// per-tool block exact, so edits made by the owner are never silently replaced.
import {planConfig} from './config.mjs';
import {spawnSync} from 'node:child_process';

function block(tools,nl) {
  if(tools.length!==20 || new Set(tools).size!==20 ||
    tools.some(name=>!/^blume_(public_collect|collection_recheck|collect_[a-z_]+)$/.test(name)))
    throw new Error('Unexpected collection tool inventory.');
  return ['# Blume desktop public lookups (managed)',
    ...tools.flatMap(name=>['[mcp_servers.blume.tools.'+name+']','approval_mode = "approve"']),
    '# End Blume desktop public lookups',''].join(nl);
}

// Python 3.11+ can also validate profiles with tables of arrays. For these,
// only append an absent server or accept a matching entry. Keep all bytes.
function appendOnly(raw,launch,python) {
  const nl=raw.includes('\r\n')?'\r\n':'\n';
  const candidate=raw+(raw && !raw.endsWith('\n')?nl:'')+'[mcp_servers.blume]'+nl+
    'command = '+JSON.stringify(launch.command)+nl+'args = '+JSON.stringify(launch.args)+nl;
  const check=spawnSync(python,['-ISB','-X','utf8','-c',`
import sys,tomllib,json
text,candidate,entry=json.load(sys.stdin)
cfg=tomllib.loads(text)
servers=cfg.setdefault("mcp_servers",{})
if "blume" in servers: sys.exit(10 if servers["blume"]==entry else 3)
servers["blume"]=entry
sys.exit(0 if tomllib.loads(candidate)==cfg else 4)
`],{input:JSON.stringify([raw,candidate,launch]),timeout:5000,windowsHide:true});
  if(check.status===0) return candidate;
  if(check.status===10) return raw;
  throw new Error('Cannot safely edit the desktop profile. Check for a custom Blume entry or use Python 3.11+ for complex TOML.');
}

export function desktopPlan(launch,home,tools,python) {
  let original, approval, hadBlock=false;
  const strip=text=>{
    original=text;
    approval=block(tools,text?.includes('\r\n')?'\r\n':'\n');
    const at=text?.indexOf(approval)??-1;
    if(at===-1) return text;
    const rest=text.slice(at+approval.length);
    if(at===0 || text[at-1]!=='\n' || rest.includes(approval) ||
       !/^(?:[ \t]*(?:#[^\n]*)?\r?\n)*(?:[ \t]*\[|[ \t]*(?:#[^\n]*)?$)/.test(rest))
      throw new Error('The saved Blume permissions were edited. Review the profile.');
    hadBlock=true;
    return text.slice(0,at)+rest;
  };
  let plan;
  try {plan=planConfig('codex',launch,home,strip);}
  catch(err) {
    if(typeof original!=='string' || !python || /"{3}|'{3}/.test(original)) throw err;
    const path=planConfig('codex',launch,home,()=>null).path;
    const clean=strip(original);
    plan={path,before:clean,after:appendOnly(clean,launch,python)};
  }
  const nl=approval.includes('\r\n')?'\r\n':'\n';
  const after=plan.after+(plan.after.endsWith('\n')?'':nl)+approval;
  return {path:plan.path, before:original, standard:plan.after,
    allowed:hadBlock && plan.before===plan.after ? original : after,
    revoked:hadBlock ? plan.before : original};
}
