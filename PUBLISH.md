# Owner-only npm releases

Only the npm owner should publish `blume-agents`. Keep two-factor authentication required for publishing and changes, disallow token bypass and keep trusted publishers empty. This repository has no npm publishing workflow. README edits reach npm with the next owner-approved release.

Check `npm whoami`, `npm owner ls blume-agents`, `npm access list collaborators blume-agents` and `npm trust list blume-agents` before publishing. Stop if the owner, permissions or trusted publishers differ from expectations. Keep credentials out of the repository. Check the version with `npm view blume-agents version`.

## Privacy review

Use synthetic examples in tests. Keep personal places, contact details, account names and private file paths out of examples. Review all changed files, including the CLI hints, package contents and locally exported toolkit. Run `python3 -IBS tests/release_privacy.py` in a clean checkout. Enter private terms only at the hidden local prompt. The check never prints or saves them.

## Checks

Use a clean checkout. Confirm the package name, version, MITNC license, allowed files and absence of sensitive records. Never publish local configurations, keys, evidence, caches or vaults. Test local toolkit export and review its contents before publishing. Never include a prebuilt ZIP.

```sh
npm ci --ignore-scripts
npm test
for t in tests/*_test.py; do python3 -IBS "$t" || exit 1; done
python3 -IBS tests/profile_matrix.py
node blume.mjs setup --client hermes --dry-run
node blume.mjs doctor
npm pack --ignore-scripts
npx -y --ignore-scripts file:blume-agents-0.7.1.tgz doctor
npm publish ./blume-agents-0.7.1.tgz --access public --ignore-scripts --dry-run
```

Run the profile matrix on Linux. It uses isolated homes and a pseudo-terminal for the real setup prompts. The suite reads each generated configuration, runs the 128 local tools with synthetic records, verifies the 20 external operations with simulated HTTP, then checks denial after revocation and rejection of excluded clients. It covers Qwen Code, OpenClaw, LM Studio, Bionic desktop and headless, Jan, goose and Mistral Vibe. To test a packed build, extract the package, install its two pinned dependencies with install scripts disabled and pass the absolute path of its `blume.mjs` to the same script.

The matrix checks Blume’s side of each connection. Verify client discovery and host approval behavior separately. Keep Bionic closed during registration and check its internal settings format against the app version before release.

On Windows, use `py -3` in place of `python3` if needed. Test the packed installer in a fresh profile and on a prior default installation. Confirm 148 unique names, successful public session analysis and approval checks. The tool tests use synthetic records and simulated publisher responses. Dependency installation and registry checks need network access.

Only the package owner should release a new version. Sign in to [npm](https://www.npmjs.com/login) using `npm login`, confirm the account with `npm whoami`, then check package owners and existing versions. Publish the reviewed archive only once using `npm publish ./blume-agents-0.7.1.tgz --access public --ignore-scripts` and complete the browser prompt. If that version exists, skip publication.

After processing, compare `npm view blume-agents@0.7.1 dist.integrity` with the packed SHA-512 value. Download the public archive into an empty directory using `npm pack blume-agents@0.7.1 --ignore-scripts` and compare the bytes. Test `npx blume-agents@0.7.1 doctor` with a fresh npm cache before announcing the version. After a timeout or registry delay, check availability before any further action.
