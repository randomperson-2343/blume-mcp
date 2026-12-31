# Automated collection

Run only on a separate, operator-controlled public staging machine. Keep private questions, case identifiers and vaults off that machine. A publisher may log a query. Only approve permitted, public, no-cost access. Do not connect the staging tools to a hosted model. Review [collection](collection.md) for routes, limits and setup.

## Start a run

Use the public collector MCP or run `python -B scripts/collection_jobs.py` in a local terminal. The terminal prompts for a public input and a destination. Leave the resource field blank to end the list. Select a previous run folder to recheck it. No background service or subscription is required.

For MCP, pass the same arguments to `blume_collection_preview` and then `blume_collect_batch`. Preview makes no requests. Here is a generic example.

```json
{
  "items": [
    {"resource":"R008","term":"water","pages":2},
    {"resource":"R071","term":"water"}
  ],
  "rounds": 2,
  "interval_minutes": 30
}
```

The operator selects a local folder and approves the exact URLs, bodies and round count in one dialog. The example requests three pages twice, separated by a 30-minute pause. Keep the host and process open and allow enough client timeout. Use a terminal for long waits. Stop with Ctrl+C in the terminal. No operating system tasks, remote notifications, headless approvals or credential prompts are created.

- Each entry accepts `resource`, `term`, optional `mode` (api or document), `page` (first page), and `pages` (number of pages, up to 5). Page numbers stop at 50. Single-record routes reject multi-page requests. Use document mode with authorized publisher file links. No cursor or external link is followed automatically.
- Blume removes identical requests. Limits are 24 inputs, 24 unique requests per round, 12 rounds at least 15 minutes apart and 60 record requests overall. A response can be at most 16 MB. Blume stops before another full response could exceed the 128 MB accepted payload budget. Publisher policy requests are additional. Use one collector at a time.
- Requests run sequentially with host pacing. Access and rate-limit failures halt further requests to that host during the run. No alternate accounts, paid queries, proxies or automatic retries. A missing individual record (404 or 410) does not block its siblings. Check local credential requirements in the one-request plan before starting.
- The MCP returns a compact receipt summary. Raw content, folder paths and API keys stay out of the tool response. The staging folder contains unencrypted public terms, URLs, publisher data and timestamps. Keep it private. A SHA-256 check verifies byte consistency, without authenticating the publisher.

## Choose a collection tool

All names below use the `blume_` prefix. The public server offers 22 tools. Use the general batch tool for any combination of the underlying routes.

| Tool | Scope |
|---|---|
| collection_list, public_collect | Browse resources or approve one API request or document |
| collection_preview, collect_batch, collection_recheck | Validate a plan, run it, or reapprove a previous plan against its last verified captures |
| collect_bill_editions | Congress bill record and text edition list |
| collect_official_publication | GovInfo package metadata and matching PDF |
| collect_rulemaking | Federal Register notices and Regulations.gov proposed or final documents |
| collect_issuer | SEC submissions and financial facts for one CIK |
| collect_public_contracts | Lobbying disclosures, legal entity candidates and federal contract awards |
| collect_election_spending | Employer aggregates and independent expenditures, kept separate |
| collect_literature | Crossref, arXiv and PubMed citation searches |
| collect_archive_indexes | Wayback availability and Common Crawl metadata for one public URL |
| collect_public_discussion | Hacker News stories and comments plus public Bluesky keyword search |
| collect_post_context | Public Bluesky post and first page of quotes |
| collect_hn_stories, collect_hn_comments | Dated Hacker News index search by content type |
| collect_hn_item, collect_hn_thread | One official item or one indexed discussion tree |
| collect_bluesky_search, collect_bluesky_post, collect_bluesky_quotes | Recent public matches, one exact post or a page of quotes |

Hacker News supports [official item lookups](https://github.com/HackerNews/API) and [Algolia index queries](https://hn.algolia.com/api). For [Bluesky](https://endpoints.bsky.app/), use a public AT URI for exact post and quote retrieval. Search availability can vary. Do not infer complete coverage. For public 4chan threads use R122 with a board and thread number. For Mastodon status history use R123. For Bluesky reply context use R124. Other platforms may require [authorized offline imports](analysis.md).

## Review the run

A new folder contains a public plan, numbered receipts, verified evidence packets and a summary. A repeated unchanged response can point to a previously verified file. A changed response gets a new file. The final summary shows the latest status per request. Inspect the individual receipts for intermediate changes. Recheck by selecting the last successful folder with `blume_collection_recheck`. Its plan is rebuilt from the allowed routes before approval. Failed checks do not replace successful packets.

- New, unchanged and changed compare the bytes of the same request. Dynamic counters or timestamps can change bytes. For supported JSON collections, `window_delta` counts stable record IDs entering or leaving a page and rows with changed fields. A record leaving a search page does not establish deletion.
- An empty recognized result list is a successful response with zero results in that window. Missing counts mean Blume did not identify a collection size. Failed and skipped requests leave gaps. A stopped job may have receipts without a summary.
- Transfer the selected receipts and their packets manually to a dedicated offline machine. Choose `batch` in the vault to verify and import one run in a single revision. The importer shows counts for gaps and repeats. If a selected packet fails verification, the whole change is declined. Use individual `packet` imports for oversized groups or to specify precise dates and original record families. Bulk imports conservatively share an unresolved origin and leave publication dates blank. Preserve all original packets.
