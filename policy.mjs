// Only inspect declared client/model routes. Never send settings or include their values in errors.
const blocked = v => typeof v === 'string' &&
  /anthropic|claude/.test(v.normalize('NFKC').toLowerCase().replace(/[^a-z]/g,''));
const route = /(?:model|provider|fallback|router|routing|delegate|subagent|backend|endpoint|apibase|baseurl|selectedauth|selectedtype|authtype|inference|advisor|toolshim|agenttype)/;
const ignore = /(?:password|apikey|secret|token|credential|description|instruction|prompt|disabled|excluded|denylist|blocklist|disallowed|history)/;
function deny() {
  throw new Error('Blume excludes Anthropic, Claude and Claude Code. Choose a dedicated profile with no excluded models, fallbacks or delegated routes.');
}

export function assertProfileAllowed(profile) {
  const seen = new WeakSet();
  function inspect(item, routing = false, depth = 0) {
    if (typeof item === 'string') {
      if (routing && blocked(item)) deny();
      return;
    }
    if (!item || typeof item !== 'object' || seen.has(item)) return;
    if (depth > 128) throw new Error('Profile is too deeply nested to validate.');
    seen.add(item);
    for (const [key,val] of Object.entries(item)) {
      const name=key.toLowerCase().replace(/[^a-z]/g,'');
      if (ignore.test(name) || val === false || val === null || val?.enabled === false) continue;
      const check = routing || route.test(name);
      if (check && blocked(key)) deny();
      inspect(val,check,depth+1);
    }
  }
  inspect(profile);
}
