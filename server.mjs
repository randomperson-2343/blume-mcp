// Local stdio only. Setup pins the absolute interpreter in the installed copy.
import {spawn, spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {realpathSync} from 'node:fs';
import path from 'node:path';

const pinned = null;
const profile = null;
const flags = ['-I','-S','-B','-X','utf8'];
const bridge = fileURLToPath(new URL(profile ? './toolkit/scripts/desktop_mode.py' : './toolkit/scripts/public_mcp.py',import.meta.url));
const probe = [
  'import sys, json, ssl, sqlite3, importlib.util, os',
  'assert sys.version_info >= (3,10)',
  'print(json.dumps([os.path.abspath(sys.executable),importlib.util.find_spec("tkinter") is not None]))'
].join('; ');
export function findPython() {
  const candidates = process.platform==='win32' ? [['py','-3'], ['python'], ['python3']] : [['python3'],['python']];
  for (const [cmd,...prefix] of candidates) {
    const result=spawnSync(cmd,[...prefix,...flags,'-c',probe],{
      encoding:'utf8',timeout:7500,windowsHide:true,
      env:{...process.env,PYTHON_MANAGER_AUTOMATIC_INSTALL:'false'}
    });
    if(result.status!==0) continue;
    try {
      const [python,tk]=JSON.parse(result.stdout);
      if(path.isAbsolute(python)) return {python,tk};
    } catch { /* Try another supported Python installation. */ }
  }
  throw new Error('Install Python 3.10+ with SQLite and SSL from https://www.python.org/downloads/ or your OS package manager, then rerun setup. Setup does not need Tk.');
}

export function startServer() {
  const python=pinned??findPython().python;
  const child=spawn(python,[...flags,bridge,...(profile ? ['serve',profile] : [])],{stdio:'inherit',windowsHide:true});
  const stop=()=>{if(child.exitCode===null) child.kill();};
  process.once('SIGINT',stop);
  process.once('SIGTERM',stop);
  child.once('error',()=>{
    console.error('Blume could not launch Python. Reinstall Python and rerun setup.');
    process.exitCode=1;
  });
  child.once('close',code=>{if(code!==0) process.exitCode=1;});
}
if(process.argv[1] && realpathSync(process.argv[1])===realpathSync(fileURLToPath(import.meta.url))) {
  try {
    if(process.argv.length!==2) throw new Error('The local server accepts no arguments.');
    startServer();
  } catch(e) {console.error(e.message);process.exitCode=1;}
}
