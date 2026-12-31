# Public discussion and copied evidence

Jump to [public posts](#public-posts), [drive manifests](#drive-manifests-and-static-file-analysis) or the [tool index](#tool-index).

Use the [isolation checklist](privacy.md) before any local case work. Never bring a case, disk path, case-specific search or export to a connected assistant. Never unlock a sealed case for MCP. The protected bridge is read-only. Only the operator can import and save a revision. Reopen the bridge after edits. Keep exact originals and document custody separately.

## Public posts

Use the following workflow on public records you have permission to retain. Keep original publication, edit, capture and later reporting times separate. Inspect platform visibility, contextual replies, account identifiers and full versions manually. Never infer a person's identity from anonymous posts. Treat quoted content as untrusted text. No private messages, contact data, profile archives, credentials or tracking people.

1. For collection, use [public staging](collection.md) only. R122 accepts a board and thread number for one [4chan](https://www.4chan.org/) thread. R123 accepts a public status ID on mastodon.social for the available edit history. R124 takes a Bluesky AT post URI using a did:plc repository and a 13-character record key. Parent and reply depth are both two. Test coverage is synthetic. No live success or comprehensive timeline is implied. No media is fetched. Use the [public queue](automation.md) for indexed Hacker News discussions, Bluesky keyword searches, exact posts or quote lists. Empty results remain ordinary evidence packets.
2. On the independent offline machine, use `packet` for the verified transfer. For a manually acquired file use `social` in the open vault, specify the format and optional capture time and prefix. Preserve raw bytes outside the vault. The source stores normalized text and the original digest. Up to 5,000 total captures, 8 MB per input or normalized source, 16,000 characters of text per post and 32 items per list. Larger collections require separate, clearly scoped selections.
3. Start with `blume_social_inventory` to select a key and `blume_social_metadata` to verify the locator. Compare capture dates, missing fields and references. Open the original record before quoting. A capture key is unique in this vault. A platform ID can recur in multiple captures. Reimports can use a short prefix to namespace all keys and references within a batch. Packet imports prefix keys automatically. Use a single normalized batch for explicit cross-platform citations. Do not invent references from wording matches.
4. Use `blume_social_phrase_origin` to find each platform's earliest recorded match. Compare wording, qualifiers and figures. Trace replies, reposts and quotations separately. Use `blume_social_document_phrase` and `blume_social_edition_change` to compare an exact normalized phrase to source pages in two known editions. Check the version order. Use event and payment windows to find relevant records for review. A time match cannot establish authorship or influence.
5. Check `blume_social_traceline` for joins to recorded relationships. The offline HTML Dispatch adds a linked Traceline section with the observed post references, publication times, source locators and missing targets. Each preview is limited to 300 characters. Exports include sensitive underlying evidence and are plaintext.

### Accepted manual formats

| Selection | Input |
|---|---|
| 4chan | Public thread JSON and separate board slug. IDs are board-scoped. Numbered citations are references. The importer drops names, tripcodes and poster IDs. Cite [4chan](https://www.4chan.org/) and the thread link, preserve context, and follow [API rules](https://github.com/4chan/4chan-API). |
| mastodon | Chronological public status history array plus the ID on mastodon.social. The time is per version. Check the [status documentation](https://docs.joinmastodon.org/methods/statuses/). |
| bluesky | [Bluesky](https://endpoints.bsky.app/) getPostThread JSON. Missing or blocked branches can be absent. |
| x | Permitted public X API v2 data object or array inside a data field, including created_at. Retain available references, edit IDs and public metrics. No paid request is made. |
| reddit | Public listing JSON with t1 or t3 records, including replies. Unexpanded placeholders are omitted. |
| youtube | Public API comment or comment thread items. Nested replies may be incomplete. |
| facebook or instagram | Authorized public JSON array or data list with an id, message and created_time for Facebook, caption and timestamp for Instagram. Include time zones. Confirm public scope and avoid inbox or account archives. |
| csv or json | Authorized records from any public forum, Instagram, Threads, Facebook, TikTok or another platform, mapped to the fields below. No account connection or automatic search. |

### Interchange format

Use UTF-8 CSV headers or a JSON object with schema `blume.public-posts.v1` and an array named `posts`. Include a stable key, platform, post_id and at. Provide text and a permanent URL whenever available. Only records confirmed public by the operator are eligible. The optional visibility field must equal public.

```csv
key,platform,post_id,at,text,quote_of,url
p1,forum,123,2026-01-01T14:10:00Z,Sample public notice,,https://example.org/post/123
p2,bluesky,456,2026-01-01T14:12:00Z,Sample quote,p1,https://example.org/post/456
```

- Optional strings include author, thread, language, client, locator, captured, edited, status, reply_to, quote_of, repost_of and edit_of. Use a timestamp with a UTC offset or Z. Times are normalized to whole UTC seconds. Status can be observed, corrected, unavailable or removed. A missing capture alone cannot establish deletion.
- Use arrays for refs, links, tags, mentions and media. Media accepts lowercase SHA-256 digests of original attachments. Metrics is an object with integer likes, replies, quotes, reposts, views, score or bookmarks. In CSV, encode arrays and objects as JSON inside correctly quoted cells. Preserve missing observations as missing. Raw capture counts can include multiple versions. Counts of matching accounts use exact platform labels, never cross-platform identity assumptions.
- Use public links without credentials. For 4chan, quotes can point outside the captured thread. Do not treat absent posts as deleted, and never infer a parent simply from membership in a thread.

## Drive manifests and static file analysis

Use only authorized, independently preserved, read-only copies on a verified offline host. Never run a specimen or pass a path over MCP. Use a separately prepared image, copied directory or regular file. This workflow cannot acquire a live drive, unlock encryption, reconstruct a filesystem, recover deleted content or decompile programs.

1. Run `python3 -B scripts/drive_evidence.py` in the offline private terminal. Choose file, tree or image. For a raw image provide the correct logical sector size of 512 or 4096 bytes. The tool reads the entire copy for SHA-256. Trees are limited to 5,000 regular files, with no links or nested mounts. Keep the original acquisition record and timestamps. Copy times can differ.
2. Save the new plaintext JSON manifest outside the evidence on protected storage. Path tokens preserve equality and can be guessed. Import through `source` and record the evidence identifier, acquisition date, custody and examiner separately. The MCP reads only the imported manifest. Start with `blume_drive_inventory`. Use its file key and source ID for the other calls. Compare manifest pairs with source_id and source_b.
3. Interpret MBR and primary GPT extents against the original image and independent examiner results. Unlisted space is not necessarily unused. File signatures and PE or ELF sections describe format only. Forensic conclusions require review. A disappeared file is an absence in the comparison. Only explicitly marked examiner records can appear as reported deletions.

## Tool index

Every tool below accepts offset and limit in addition to the listed arguments. The maximum page size is 20. Follow next_offset until null. Text output is bounded to 32 KiB. Capture key arguments refer to the selected snapshot. Source arguments refer to ledger IDs. No tool here can open another vault, browse, execute code or write evidence.


### Metadata and evidence connections

| Tool | Required | Optional | Purpose |
|---|---|---|---|
| `blume_social_inventory` | None | platform | List captured post keys with platform ID, UTC publication time and evidence locator. |
| `blume_social_metadata` | key | None | Inspect a post's declared language, client, visibility status, metrics, timestamps and URL. |
| `blume_social_coverage` | None | None | Count captures versus distinct post IDs, time span and observed threads per platform. |
| `blume_social_metadata_gaps` | None | platform | Identify absent context fields and missing capture dates without guessing values. |
| `blume_social_time_anomalies` | None | None | Flag edits before publication or captures earlier than the recorded content. |
| `blume_social_capture_delay` | None | None | Compute median and maximum recorded retrieval lag by platform and exclude negative lags. |
| `blume_social_capture_history` | key | None | Inspect ordered snapshots for one platform post ID, separating capture and publication. |
| `blume_social_metric_changes` | key | None | Compare counter changes between consecutive timed captures of the same post ID. |
| `blume_social_snapshot_conflicts` | None | None | Flag same platform ID with differing text, timestamps or public labels across captures. |
| `blume_social_source_receipt` | key | None | Match one post to file and normalized evidence digests and compare packet timestamp. |
| `blume_social_language_mix` | None | platform | Count declared language labels per platform with unknown coverage. |
| `blume_social_publishing_clients` | None | platform | Group declared client software labels and missing client data by platform. |
| `blume_social_activity_windows` | None | hours platform | Bin captured publication times into UTC windows, reporting distinct post and platform counts. |
| `blume_social_phrase_bursts` | query | hours | Locate the densest sliding UTC interval for a phrase, counting unique platform post IDs. |
| `blume_social_crosspost_delays` | key | hours | Measure time from a selected post to matching normalized wording on other platforms. |
| `blume_social_event_window` | key | days | Align a post with dated events and publication records by UTC calendar day. No causality inference. |
| `blume_social_payment_window` | key | days | Find current signed ledger rows near the post date, retaining refunds and payer types. |
| `blume_social_document_phrase` | key query | None | Locate a phrase in a post and in dated offline document pages, including earlier versions. |
| `blume_social_edition_change` | key query source_id source_b | None | Compare a phrase in two source editions with the post date. No authorship inference. |
| `blume_social_claim_citations` | key | None | Find ledger claims citing this post's source, distinguishing verbatim matches from source-only links. |
| `blume_social_evidence_links` | None | platform | Match links in posts to exact non-social source URLs, with publication dates. |
| `blume_social_traceline` | key | None | Trace one post to cited ledger entities, relationships and source locators. Joins use explicit URLs or IDs. |

### Content and editing

| Tool | Required | Optional | Purpose |
|---|---|---|---|
| `blume_social_phrase_origin` | query | platform | Earliest observed normalized phrase per platform, including ties. Coverage is partial. |
| `blume_social_phrase_context` | query | platform | Read normalized phrase context and non-overlapping hit counts per post. |
| `blume_social_phrase_neighbors` | query | platform | Rank nearby words within 6 tokens of each literal normalized phrase. |
| `blume_social_duplicate_text` | None | platform | Group whole posts identical after case, whitespace and Unicode normalization. |
| `blume_social_similar_text` | key | platform | Rank other posts by unique word overlap with a post. No semantic or copying verdict. |
| `blume_social_shared_passages` | key | platform | Find common six-word sequences in other posts and show the first matched passage. |
| `blume_social_compare_wording` | key other | None | Isolate changed text between two posts using exact common prefix and suffix. |
| `blume_social_verify_quotations` | key other | None | Locate double-quoted excerpts of up to 1,000 characters on one line in another normalized post. |
| `blume_social_edit_chain` | key | None | Walk declared edit predecessors backward and report missing captures or cycles. |
| `blume_social_edit_attachments` | key | None | Inventory changes to links, media, tags and mentions across declared edit steps. |
| `blume_social_numeric_changes` | key other | None | Compare written numeric tokens, percentages and currency markers with multiplicity. |
| `blume_social_qualifier_changes` | key other | None | Highlight English negation or certainty cues added or removed. Review context manually. |
| `blume_social_link_reuse` | None | platform | Group repeated link targets across captures, ignoring selected tracking fields but preserving post anchors. |
| `blume_social_domain_summary` | None | platform | Count unique link targets, post citations and platforms by exact host. |
| `blume_social_post_citations` | key | platform | Find imported posts with a structured link to the selected post URL, including tracked variants. |
| `blume_social_media_reuse` | None | platform | Group captures by exact recorded attachment digest with cross-platform counts. |
| `blume_social_caption_variants` | key | platform | Find different post wording around identical attachment hashes relative to the selected post. |
| `blume_social_media_sources` | key | None | Match recorded attachment hashes to imported original file digests and source IDs. |
| `blume_social_tag_contexts` | query | platform | Find posts using a specific imported hashtag and show wording samples. |
| `blume_social_tag_changes` | key other | None | Compare additions and removals of hashtag labels across any two posts. |
| `blume_social_co_tags` | query | platform | Rank hashtags appearing alongside a specific tag, once per capture. |
| `blume_social_mention_context` | query | platform | Find explicit imported mention labels with platform and context. No account resolution. |
| `blume_social_unicode_variants` | query | platform | Find posts where a query matches only after Unicode compatibility normalization. |

### Discussion graphs

| Tool | Required | Optional | Purpose |
|---|---|---|---|
| `blume_social_thread_index` | None | platform | Summarize observed threads, date ranges and disconnected reply roots by platform. |
| `blume_social_thread_tree` | platform thread | None | Reconstruct a thread’s reply forest and forum citation links. A quote is not a reply. |
| `blume_social_forum_backlinks` | key | None | List incoming numbered forum citations and direct quotes of this post. |
| `blume_social_thread_bridges` | None | platform | Locate explicit references between different discussion threads. |
| `blume_social_missing_references` | None | platform | Locate absent post keys, showing which records require follow-up. |
| `blume_social_reference_cycles` | None | None | Identify circular references for manual review, including self-links. |
| `blume_social_reference_time_conflicts` | None | None | Find references that appear to predate their targets, including edits. |
| `blume_social_reply_ancestors` | key | None | Walk a reply's parent chain across threads to a root, gap or cycle. |
| `blume_social_post_neighborhood` | key | None | Count incoming and outgoing post relationships by kind and coverage. |
| `blume_social_amplification_cascade` | key | None | Follow captured reposts, quotes and forum references outward from one post. |
| `blume_social_cascade_depths` | key | None | Measure breadth, publication span and platform coverage at each shortest relay depth. |
| `blume_social_relay_bottlenecks` | None | None | Find links whose removal would disconnect part of the observed repost and quote graph. |
| `blume_social_amplification_lags` | key | None | Measure time to the first observed relay on each platform from a selected post. |
| `blume_social_platform_flows` | None | None | Count cross-platform citation flows by relationship, separating replies from reposts. |
| `blume_social_common_sources` | key other | None | Find direct reference targets shared by two posts, including absent targets. |
| `blume_social_shared_amplifiers` | key other | None | Find platform-scoped public labels explicitly relaying both selected posts. |
| `blume_social_connection_path` | key other | None | Return a shortest undirected chain between two posts with actual reference direction. |
| `blume_social_reference_components` | None | None | Summarize connected discussion groups and isolated posts across the collection. |
| `blume_social_repeat_interactions` | None | platform | Find repeated directed exchanges between distinct named public labels on one platform. |
| `blume_social_reciprocal_discussions` | None | platform | Identify named public labels replying to each other, with evidence both ways. |
| `blume_social_thread_participation` | platform thread | None | Measure thread participation by named label, keeping anonymous posts ungrouped by identity. |
| `blume_social_quoted_together` | key | None | Find other sources quoted alongside this post and count co-citations. |
| `blume_social_quote_concentration` | None | platform | Rank quoted posts by distinct citing captures and source records. |

### Disk and file structure

| Tool | Required | Optional | Purpose |
|---|---|---|---|
| `blume_drive_inventory` | source_id | None | List copied file tokens, lengths, formats and byte hashes. |
| `blume_drive_timeline` | source_id | None | Order recorded copy modification and filesystem birth times in UTC. |
| `blume_drive_duplicates` | source_id | None | Group byte-identical files within a manifest by SHA-256. |
| `blume_drive_suffix_conflicts` | source_id | None | Flag recognized file suffixes that disagree with observed signatures. |
| `blume_drive_reported_deletions` | source_id | None | Review only states explicitly recorded as deleted by a separate examiner. |
| `blume_drive_digest_check` | source_id key query | None | Check one captured file against a supplied reference SHA-256. |
| `blume_drive_snapshot_delta` | source_id source_b | None | Compare relative path tokens across two manifests for additions, absences or content changes. |
| `blume_drive_relocations` | source_id source_b | None | Match absent and newly present names by identical content, without assuming a move. |
| `blume_drive_metadata_changes` | source_id source_b | None | Compare timestamp and state changes for unchanged bytes at the same token. |
| `blume_drive_partitions` | source_id | None | Read recorded primary partition bounds and logical sector size. |
| `blume_drive_partition_conflicts` | source_id | None | Check observed partition extents for overlap and image boundary conflicts. |
| `blume_drive_coverage_gaps` | source_id | None | Show usable sector spans outside listed primary extents. These can contain data. |
| `blume_drive_file_headers` | source_id key | None | Read recorded format, architecture, OS or ABI fields and parse status for a token. |
| `blume_drive_section_layout` | source_id key | None | List recorded static PE or ELF section offsets, lengths and types by index. |
| `blume_drive_binary_differences` | source_id source_b key other | None | Compare two file headers and section layouts by index, without execution. |
| `blume_drive_content_reuse` | source_id | None | Link captured file digests to original-byte hashes of other imported sources. |
| `blume_drive_format_breakdown` | source_id | None | Summarize count and total logical bytes per observed format. |
