# Operating the local ledger

Use the [isolation checklist](privacy.md) before the first case detail. The following commands are operator instructions. A host must never request a passphrase. Use Python 3.10 or newer from the installed skill directory. Replace python3 with py -3 on Windows. The portable kit also includes a menu.

| Command | Result |
| --- | --- |
| `python3 -B scripts/blume.py doctor` | Local dependency and adapter checks without opening a vault |
| `python3 -B scripts/blume.py catalog` | Search resource descriptions without network access |
| `python3 -B scripts/blume.py new` | Create an encrypted private or sealed vault |
| `python3 -B scripts/blume.py bill` | Index an introduced US House bill with selectable text, page references, summary, timeline and further checks |
| `python3 -B scripts/blume.py open` | Resume a saved case |

Create the parent folder on an encrypted local disk. Supply a neutral vault path when prompted. A .blume extension is added. Use a unique passphrase of at least 16 characters. Access needs the cryptography package. PDF imports also need pypdf. Sealing is permanent within the tool. Save an encrypted backup with the case closed. Transfer only a closed vault on trusted offline media. Preserve its separately protected sources. Do not edit the same file from two devices.

## Work at the prompt

- Run `source` to capture PDF or UTF-8 text. Use `list` followed by `sources` to see IDs, then choose one or press Enter. The original file bytes remain separate. `find` searches normalized text locally. Use `claim` to add a finding with a short matching passage and locator. For physical pages write `p. 1` and so on. Preserve the original document for visual verification.
- Choose `batch` to import a manually transferred [public run](automation.md) in one revision. Verify the source families before treating records as independent.
- Use `social` to import public post records offline and `source` to import a copied-drive manifest. See [public discussion and file evidence](analysis.md) for formats, limits and checks.
- Run `packet` to verify an independently collected .blumeevidence file, capture provenance and import normalized text into the current encrypted vault; preserve original packet separately. See [public collection](collection.md).
- Run `forensics` for human-confirmed local image, PDF or video observations and optional OCR. See [OSINT tools](osint.md) for requirements and limits.
- Run `alternative`, `lead`, `summary`, `attempt` or `mode` to record progress. `overview` shows the current revision. `audit` lists gaps. `review` records an actual review of the preceding revision. A later change requires another review. Never mark a self-review independent.
- Run `money` for USD totals. Run `watch` to define a check owned by one host. Use `check` to import the next snapshot. The first is a baseline. A changed text hash flags a review. Repeated identical text stays quiet. `changes` shows prior checks. Verify the substantive difference manually. A failed retrieval belongs in `attempt`. Watch never schedules itself or contacts a site. A separate isolated host can remind the operator to collect public records. Never embed case data in hosted schedules.
- `replay` reads a preserved revision. `diff` lists changes from an earlier revision. `compare` requires explicit permission for two private files and returns matching text ID pairs only. `export` writes a new [plaintext draft](exports.md) with explicit approval. `quit` closes the terminal session.

Each accepted change writes a new snapshot automatically. The vault keeps full historical snapshots. A 96 MiB cap includes history. A current record set is limited to 32 MB and any source to eight million characters. A failed save preserves the last completed revision. If a crash leaves a .lock file, close all writers and verify a separate copy opens before manually removing only the stale lock. Never restore over the only good backup. Reopen and reconcile divergent revisions manually.

## Structured edits

An offline investigator or authorized offline local host may prepare a UTF-8 JSON object for `patch`. Use a protected, unsynced folder. The operator checks the file and confirms the change. The top level requires integer `revision` equal to the current revision. Optional fields are `action`, `summary`, `mode`, `next` (list of strings replacing current leads), plus the collections below. Each collection appends an array of objects. Every record needs a unique `id` starting with a letter and containing up to 64 ASCII letters, digits, underscores or hyphens. Use YYYY-MM-DD. Do not enter a date you cannot establish.

| Collection | Required keys besides id | Optional keys |
| --- | --- | --- |
| sources | title, publisher, url, date, origin, text | file_sha256, sha256, language, retrieved, kind, capture |
| claims | text, status, reason, evidence | replaces |
| entities | name, kind | |
| links | from, to, label, date, source | locator |
| events | date, text, source | locator |
| transactions | date, payer, payee, kind, cents, source | locator, replaces |
| alternatives | text, test | source |
| watches | label, owner, query | |
| checks | watch, source, checked | |
| attempts | text, outcome | date |

Use an empty string for a missing source URL or date. The importer calculates text SHA-256. Origin is the upstream family, even if several outlets quote it. An evidence item has exactly `source`, `quote` and `locator`. The quote must appear in the stored source. Cite both sides for disputed findings. See [labels and rules](evidence.md).

Use source IDs for source fields and entity IDs for link endpoints. For dossier inclusion payment participants need exact entity IDs. Transaction kinds are employee, pac, corporate and other. Cents are signed integers. Corrections use a fresh ID and `replaces` pointing to an active earlier claim or payment. Preserve other conflicting records and document corrections explicitly. Review attestations are available only through the operator menu. The bridge is read-only.
