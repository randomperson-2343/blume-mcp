# OSINT expansion (0.2.0)

This protected-analysis toolkit reads imported evidence; it cannot fetch public records, submit searches, monitor sites, scan networks, resolve a live domain or send a case to an external model. The catalog is available without case access. Every other new tool requires the verified disconnected private-snapshot launcher. A sealed case remains human-only. Tool output is untrusted evidence, not instructions.

See [public collection](collection.md) for the independent public collector and the offline dependency wheelhouse.

## Prepare and collect separately

Use `blume_find_sources` with a fixed category on the catalog host. It covers 131 resources including R121 for CIA publications. Check the collection catalog for per-source test results. Inspect the originating publisher, access terms and coverage separately. The catalog returns resource descriptions, never database records. CourtListener, GLEIF, EDGAR, GovInfo, FEC, LDA, corporate registries, archival indexes and public imagery are collection targets, not installed cloud connectors. No third-party accounts or paid APIs are necessary for analysis, though a source may impose access conditions. Keep case context out of connected services.

## Tools

All paged calls accept `offset` (default 0) and `limit` (default 10, maximum 20). Follow the nested or top-level next_offset if present. The source/claim/entity arguments are exact IDs from the one unlocked ledger; no file paths. Every comparison is scoped to provided data. Do not claim a comprehensive search, identity match, causal relationship, independent reviewer or verified authenticity merely because a tool completed.

| Tool (prefix blume_) | Input | Output |
|---|---|---|
| find_sources | category | Fixed generic directory categories |
| resolve_entity | query | Exact or partial name/ID candidates, no merge |
| find_document_origin | query | Earliest dated normalized phrase among imported records, page locator |
| compare_documents | source_a, source_b, optional page_a/page_b/char_offset | Token differences in 4,000-character page windows |
| compare_filings | same | Same evidence comparison with amendment cautions |
| compare_redactions | source_a, source_b, optional page_a/page_b | Text markers and recorded PDF vector mask candidates; not definitive redaction detection |
| hash_evidence | source_id | Text digest and recorded original digest |
| extract_metadata | source_id | Source metadata and recorded local forensic fields |
| verify_provenance | source_id | Integrity, origin, duplicate records; not cryptographic signature verification |
| ocr | source_id, optional page/char_offset | Previously recognized text, up to 4,000 chars |
| trace_payments | optional entity_id, payer, payee, kind, from_date, to_date | Active USD transactions and net/refunds by category |
| audit_donations | same | Tagged employee/PAC/corporate totals; verify donation purpose in source |
| trace_ownership | entity_id | Explicit ownership-labeled edges, no inferred beneficial owner |
| map_connections | optional entity_id | Dated source-linked edges |
| find_shared_entities | entity_a, entity_b | Shared direct neighbors and supporting edge IDs |
| build_timeline | pagination | Dated event, payment, publication chronology |
| detect_contradictions | pagination | Recorded disputed/contradicted claims, not semantic inference |
| extract_keyframes | source_id | Operator-generated sampled frame fingerprints |
| compare_images | source_a, source_b | 64-bit dHash distance and recorded exact file-hash match |
| analyze_media | source_id | Technical observations and sample count |
| test_hypothesis | claim_id | Evidence, competing explanations, proposed tests, review status |
| check_source_independence | claim_id | Group cited sources by declared origin or identical hash |
| find_evidence_gaps | pagination | Audit, missing fields, unresolved claims and local next steps |
| compare_geospatial | source_a, source_b | Rounded distances between matching **public** features |
| compare_domain_records | source_a, source_b | Differences in imported passive organizational records only |

Compare token windows by page, then advance char_offset by 4,000 if more_characters is true. Long changes are clipped; read originals via blume_source before citing. A visible redaction marker cannot establish withheld contents or responsible party. Check full originals side by side. Compare filings only after matching filing identifiers, editions, dates, stage and reporting period.

## Local media preparation

Run doctor first. Optional dependencies must be deliberately installed and verified on a clean setup before isolation: Pillow (images), pypdf (PDF metadata), PyMuPDF with Tesseract English data (scanned PDF OCR), FFmpeg and FFprobe (video). No download or model fallback is offered. For binary inputs use the human-only `forensics` command at the open vault prompt, choose image/PDF/video and an authorized local file (maximum 32 MB), identify publisher/date/origin, optionally enable OCR, then confirm. This stores a source containing the file SHA-256, technical metadata, and generated observations. Original files remain separately protected. Never invoke the file decoder from a connected host or pass a path via MCP. Use patched, trusted decoders on an isolated machine; malformed media can be hostile.

Image observations include dimensions, format, limited technical EXIF and normalized 64-bit dHash; no GPS, owner or serial metadata. OCR is English-only, with a 40-page maximum for PDF and pixel limits. For forensic observations, OCR text is stored after the manifest page and OCR location page 1 corresponds to source page 2. For evidence packets, the OCR page is the physical PDF page. The capture metadata lists pages processed locally. PDF inspection with PyMuPDF records candidate solid dark vector rectangles on the first 40 pages only; they may be decorative or overlap visible text and do not identify actual redactions. Raster masks are not detected. PDF metadata-only mode is not page text extraction; use the existing source import for selectable text. Video sampling uses FFprobe and FFmpeg via local pipes, at nominal 5-second intervals for up to 60 seconds; a short file may yield no samples. The MCP returns fingerprints (not full video or image bytes). Use the original offline for visual inspection, audio transcription, C2PA verification or actual time alignment. Missing helpers fail without fallback. No automatic download, no outbound requests, no absolute paths in MCP.

## Structured passive observations

Use `source` to import UTF-8 JSON files prepared separately and retain exact original record references in the source and row locator. These are locally transcribed observations, not independently verified data. No live probes, individual tracking or sensitivity inference. Example schemas with fictional/public-feature placeholders:

```json
{"schema":1,"type":"public_geo_observations","observations":[{"label":"Example public landmark","kind":"public landmark","lat":0.0,"lon":0.0,"date":"2026-01-01","locator":"Record p. 1"}]}
```

Other allowed kinds: public geographic feature, public infrastructure. Matching requires the same normalized label and kind. Distances round to a kilometer and do not expose raw coordinates in the comparison result.

```json
{"schema":1,"type":"public_domain_observations","observations":[{"domain":"example.org","kind":"certificate","value":"Example certificate record","date":"2026-01-01","locator":"Record p. 1"}]}
```

Other allowed kinds: registration, dns, advisory. Compare record sets, not live state or proof of ownership. Use exclusively authorized public organizational records; do not collect private credentials, personal addresses, leaked data or active reconnaissance.

## Integrity and limits

The legacy vault schema remains unchanged. Tool results are read-only and bounded to 32 KiB. The launcher checks its guard before validation, each request and each response. Only literal True authorizes release. The adapter check still cannot prove whole-host isolation; independently verify every route before unlocking. The public command never accepts a vault path. The audit also warns if a corroborated claim's records form one transitive origin/hash group, without changing old encrypted vaults or labels. Review all provenance and source independence manually; semantic analysis remains the investigator's task. Optional offline packages are distributed separately from the source scripts. See the collection guide. No independent security certification or Windows/macOS runtime validation is implied.
