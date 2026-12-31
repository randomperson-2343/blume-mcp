# Dispatch and dossier exports

A draft can expose the investigation. Keep it on the authorized offline system. Never export a sealed case. Do not paste case contents into a connected host, online editor, print service or synced folder. No draft is cleared for publication.

The trusted local workflow calls `exports.render(case, format)`. It validates the ledger, runs the audit and returns text in memory. The renderer creates no files and performs no uploads. Treat every returned string as plaintext, including JSON. A saved draft is outside the encrypted vault.

| Format | Choose it for | What to check |
| --- | --- | --- |
| `md` | A readable report with claim IDs, exact source locators, counteranalysis and a timeline | Quoted whitespace is normalized. Check original pages before quoting externally. |
| `txt` | A simple offline reader | The same findings and source register as Markdown. |
| `csv` | Filtering citations, relationships and payments | Import as UTF-8 with comma delimiters, quoted fields and text columns. Disable formula evaluation and automatic links. |
| `json` | Inspecting the complete data | The `blume-draft/1` envelope contains the full case, including stored source text, private notes, checks and revision history. |
| `html` | Exploring the graph, timeline and sources offline | The report embeds source text. Use a trusted offline browser profile without extensions or sync. |

## Reading the ledger

In CSV, filter by `group`. Each claim has one row. Match its ID to all `citation` rows and match each citation's `source` to a `source` row. For net amounts, sum only current transaction rows, in integer USD cents, separately by kind. Refunds are negative. Include neither replaced transactions nor citation rows in payment totals.

Every CSV field is quoted, internal double quotes are doubled and whitespace is normalized. A visible `Text ·` prefix protects formula-like text, including full-width operators. Keep that prefix intact. Spreadsheet programs may reinterpret files after saving. Use the JSON case for exact text and independently verify all calculations.

The JSON envelope stores the unchanged ledger under `case`. The adjacent `audit`, `replaced_by`, `money` and `watch_log` fields are derived views. Revalidate the ledger before using it. A digest of captured text identifies that capture. It cannot prove authenticity, independence or legal effect.

## Focused dossier

Use `exports.dossier(case, entity_id)` for a Markdown view limited to direct links, dates, associated records and sources. Payment inclusion requires an exact entity ID in the payer or payee field. Name matches alone are excluded. Case-wide audit issues still appear. Missing links can reflect incomplete research, and a documented connection alone does not establish intent or misconduct.
