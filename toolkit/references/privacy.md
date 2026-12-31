# Public sessions and private cases

The 0.4.3 public-data MCP accepts inline public or synthetic records without loading any vault. A host may send arguments and results to its provider. Keep all private evidence and case-related queries out of connected agents. External collection requires an approved public plan. The following checklist concerns the separate protected workflows.

# Local isolation checklist

Check this before a first prompt. A skill can run after the host has already submitted a prompt. It cannot change an account's training settings, revoke submitted data, control an external model, prevent independent collection of public sources or attest that the whole machine is safe.

## Choose the boundary

| Environment | Allowed here |
| --- | --- |
| Connected ChatGPT, hosted Codex, remote Hermes, paid endpoints and unknown hosts | Generic research techniques, installation help and the public directory. Keep all case data out. |
| Clean, disconnected Windows or Linux operator machine | Encrypted private or sealed cases in the local terminal. |
| Isolated offline model, host and all helpers, verified by the operator | Explicitly unlocked private snapshots via the read-only local bridge. |
| Sealed case | Human operator in the offline terminal only. No agent, export, remote lookup or cross-case comparison. |

Case data includes the fact a person is being investigated, even if every underlying record is public. Protect the question, names, relationships, identifiers, screenshots, audio, paths, source choices, leads, tool output, embeddings, errors, draft summaries and redactions. Never send them for translation, OCR, indexing, evaluation, model improvement, training or feedback. Do not upload a vault to a hosted service.

## Operator steps

1. On a clean setup with no case data, prepare dependencies and any local model. Use a dedicated account and an encrypted disk with a protected local folder outside cloud storage, repositories, chats, monitored folders and search indexing. Protect swap, backups, temporary files and terminal history. Do not put case files inside this skill.
2. Before opening any case, remove remote access, disconnect networking and disable active adapters including VPNs, virtual switches and tethering. Use an independently isolated device or offline VM with no shared folders, clipboard or host relays. Keep it isolated. Run the local doctor. A blocked or unknown result stays closed.
3. Verify each component separately. In Hermes, review the primary model, auxiliary models, gateways, context compression, tool routing, long-term memory, background tasks, OpenCode and other delegates. Disable cloud fallback including on errors. In Codex use only a local CLI profile with a previously installed local model. For example, the CLI supports `codex --oss --local-provider ollama`. Disable hosted search, other MCP servers, app connections, remote features and telemetry. An OpenAI-compatible URL or a loopback endpoint could still relay to the cloud. Test the host offline without data first. A model switch alone never authorizes case access.
4. No Claude or Anthropic route is allowed. No automatic spending, background collection, model downloads, cloud speech or training integrations. If a host needs a network login, cannot suppress logging or can queue uploads for later, keep it away from the case and use the operator tools alone.
5. Work on one case at a time. Confirm an unlock only for a client you started and trust. Close the case and every model process when finished. Keep the entire profile offline after use, including browser data, logs and caches. Do not reconnect an environment containing plaintext, temporary copies or queued telemetry. Keep encrypted backups on offline media.

## Threat model

The CLI uses a Linux interface check or the Windows adapter API, rejects several remote environments and denies unknown results. These are extra checks. They cannot detect every tunnel, proxy, device compromise, malicious local program, newly connected adapter between checks or later upload. The read-only bridge checks before dispatch and before releasing each result. The operator is responsible for physical or OS-level isolation and local model provenance.

Vault version 1 uses the Python cryptography library. Each save uses a fresh 16-byte salt, scrypt with N 131072, r 8 and p 1, a 32-byte key and AES-256-GCM with a random 12-byte nonce and authenticated header. The filename, file size, timestamps and lock file remain visible. The disk needs about 128 MiB of free working memory for key derivation plus room for snapshots. Use a unique long passphrase. There is no recovery service. Keep the original records under separate protection. File integrity does not prove truth or prevent restoring an older valid copy.

A saved HTML, CSV, text, Markdown or JSON draft is plaintext. A browser may cache information even with no network. Never use a synchronized profile, online preview, network printer or cloud editor. The skill cannot guarantee deletion from a host. Independent security review is still needed before sensitive work.
