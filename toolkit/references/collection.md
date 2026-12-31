# Public collection (0.4.1)

Start with the [automated public queue](automation.md) to approve a batch, recheck it and import the verified packets offline. For individual records, use the commands below.

## Separate the two environments

- **Public staging:** a clean, networked computer/profile under the operator's control, with no case/vault, memory, model routing, or private leads. Only generic methodology, authorized public search terms and identifiers, no account/session extraction. A publisher and any explicitly enabled proxy may log the query. Read the provider's current access, reuse and no-cost terms before each request; never bypass an access denial. Avoid personal contact information and private locations. The public collector performs no login, spending, crawling, scanning, archive submission, unlimited background monitoring or publication.
- **Protected analysis:** independently isolated offline host, protected vault, local model only if verified. Never install the public collection MCP in this profile. Transfer public evidence packets manually via trusted media. Keep the original packets with the original record archive, separately protected; an encrypted source only stores the normalized text, original-byte SHA-256 and capture metadata. Sealed cases remain human-only.
- **Hosted/unknown:** generic methods, public catalog and installation guidance only. Never submit queries that disclose a case's focus or send case data to tools. A local MCP itself cannot prove model isolation. No Anthropic route.

## Resource coverage

The static [collection status](../assets/collection-status.csv) covers all 131 directory entries. These comprise 47 API or conditional API resources (54 templates including record variants), 46 exact-file downloads, 28 manual resources and 10 methods or tools. 28 catalog IDs passed a generic API check, counting aliases. R121 also passed a direct CIA publication download. See its separate Reading Room limitation below. There are no guaranteed provider availability or complete-coverage claims. A document route is not native database search. A manual route may require accounts, fees, browser JavaScript or have access restrictions; never pay or sign in automatically.

Read the CSV or use `blume_collection_catalog` in the public catalog MCP. For the actual collector, run a human-operated terminal on the separate **public staging machine**:

```sh
python3 -B scripts/collector.py list
python3 -B scripts/collector.py plan R008
python3 -B scripts/collector.py collect R008
python3 -B scripts/collector.py collect R002-pdf
python3 -B scripts/collector.py collect R004 --direct
python3 -B scripts/collector.py collect R121
```

The following limits describe the single-record CLI. On Windows use the installed Python command. The public term is requested interactively rather than on the command line. The collector shows exact public request, method and parameters and requires typing COLLECT. A direct route takes an exact permit-authorized HTTPS PDF, JSON, CSV, XML or TXT URL on the selected publisher's approved host, with no query strings, redirects, credentials or HTML scraping. It checks robots.txt; unknown/denied policies fail. API routes are fixed read-only templates (USAspending award search uses POST only because its documented query API requires it). No cookies, no system proxy by default, no redirects or pagination automation, 16 MB response cap, 25-second network timeout. The CLI lets the human explicitly enable a trusted system proxy on the staging machine; do not use this on a private host. API page numbering varies by provider and is adapted in the fixed templates; one page per request. Check response coverage and pagination in the original packet.

### Examples by source

| Route | Public input format |
|---|---|
| R001 / R001-text | Congress:bill type:number (e.g. 119:hr:1) |
| R002 / R002-pdf | GovInfo package ID (choose edition explicitly) |
| R008 | Federal Register public term |
| R009 | - (eCFR title metadata inventory) |
| R011 | FEC federal candidate name |
| R012 | committee ID:cycle, aggregate employer receipts |
| R013 | federal candidate ID |
| R014 | LDA public client name |
| R020 / R119 | public recipient:start date:end date, contract award search |
| R021 / R021-facts | SEC issuer CIK, not personal identifiers |
| R024 / R103 | legal organization name |
| R024-id | 20-character LEI |
| R025 / R026 / R102 / R029 | public organization name |
| R030 | procurement title:start date:end date |
| R041 | country:World Bank indicator |
| R046 | Eurostat dataset:geography |
| R047 / R048 | FRED/BLS series ID |
| R050 | Census year:state FIPS |
| R055 | UK Parliament bill name |
| R063 | ReliefWeb public report term |
| R069 | NOAA public station ID:start:end, up to 32 calendar days |
| R071 / R072 / R073 / R074 / R075 | public research bibliographic term |
| R073-record / R074-id | PMID / NCT trial ID |
| R079 | RFC number |
| R080 | public GitHub owner/repository metadata |
| R081 / R085 | library/heritage term |
| R083 / R105 | existing public HTTPS URL, no new archive |
| R101 | public court opinion search |
| R106 | Common Crawl index name, space, exact public URL |
| R117 | CVE identifier, public advisory only |
| R118 | - (CISA published KEV dataset mirror) |
| R120 | public rulemaking document term |
| R121 | CIA public PDF URL or a CIA-RDP file ID, one record at a time |
| R122 | One public 4chan thread using board:number |
| R123 | One public status history using the numeric ID on mastodon.social |
| R124 | One public Bluesky thread using an AT URI with a did:plc repository |
| R130 / R130-comments | Hacker News story or comment search term |
| R130-thread / R130-item | Numeric discussion or item ID |
| R131 / R131-post / R131-quotes | Public Bluesky search term for R131, exact AT post URI for variants |

See [discussion analysis](analysis.md) for scope and attribution. New public discussion routes have synthetic coverage. The single-record command requests one JSON response per approval. It never follows media links. For 4chan use one process and allow 11 seconds between requests including restarts. Respect publisher terms, attribution, retention and removal policies. Route failures and hidden replies are collection gaps.

For credentialed providers, configure only an already authorized **no-incremental-cost** local account on the staging machine, where the operator alone controls environment values. Never enter credentials into model prompts, tool arguments, captured URLs or project files. DEMO_KEY has strict quotas for api.data.gov endpoints (Congress, GovInfo, FEC, Regulations.gov); an existing data.gov key can replace it locally. Contact configuration for SEC is passed as User-Agent, not a case identifier. Other optional environment names are listed by collector plan. Never purchase credits, create accounts, or automatically fall back to another provider.

## CIA public documents (R121)

1. Find a publication manually in the [FOIA Electronic Reading Room](https://www.cia.gov/readingroom/) or the [Center for the Study of Intelligence](https://www.cia.gov/resources/csi/). The [publisher's rules](https://www.cia.gov/robots.txt) restrict automated search and request forms. Do not submit FOIA requests or use automated search. Use a single collector process and allow at least ten seconds between requests.
2. On public staging, select R121 in the CLI or use `blume_public_collect` with `resource` set to `R121`, `mode` set to `document` and the direct PDF URL as `term`. A working example at review was [From COI to CIG](https://www.cia.gov/resources/csi/static/COI-to-CIG.pdf). Blume accepts PDF filenames under `www.cia.gov/readingroom/docs/` or `www.cia.gov/resources/csi/static/` over HTTPS. A viewer suffix like `#page=3` is removed. The packet always contains the whole file.
3. A CIA-RDP identifier only constructs a conventional Reading Room filename. Check the proposed URL before approval. Both Reading Room links tested returned HTTP 302 and were rejected. If a link redirects, record the gap and check the publisher manually. No evidence packet is created for a redirect.
4. Keep the document number, original author, page locators, original date and release date separate from the capture time. A CIA archive may include third-party material. Check redactions and OCR against the original. Where appropriate, consult the National Archives (R082) separately.

## Independent collector MCP

The standalone `scripts/collector_mcp.py` offers [22 tools](automation.md) including route discovery, single requests, batches and repeat checks. It is deliberately separate from `scripts/blume_mcp.py` (which is offline and read-only). Register only on a separately verified, local public staging profile; not in a connected/hosted model or case profile. Do not forward through HTTP or remote hosts. For a single capture, the client sends a public resource ID, term, optional page and mode. The operator reviews the public request and chooses a fresh file. For a batch the operator reviews all public requests together and approves the exact run locally. The MCP returns a receipt only; raw records, paths, secrets and private ledgers are not returned to the model. No GUI or denied approval means no collection. Use a long enough request timeout to allow manual confirmation. Example host commands:

```sh
codex mcp add blume-public-collector -- python3 -B /absolute/staging/blume/scripts/collector_mcp.py
hermes mcp add blume-public-collector --command python3 --args /absolute/staging/blume/scripts/collector_mcp.py
```

The operator should verify these entries are not enabled in their offline profile. Use absolute paths; do not reuse a hosted default profile. The launcher cannot prove the client is entirely local; user verification is required. Do not approve unexpected dialogs.

## Evidence packets and offline import

Single capture saves one fresh `.blumeevidence` file, containing the exact response bytes base64, SHA-256, byte length, provider, requested URL without secret parameters, method, public query body (for read-only POST), selected HTTP headers, UTC retrieval time and status. No signature or assertion that the source's claims are true. A 403, 429, blocked redirect, error payload, oversized/invalid result or missing credentials is a failed attempt, not evidence of absence. No automatic retries or switches.

On a disconnected operator machine, open the vault normally, choose `packet`, select the manually transferred file, give title, original record family and publication date if known, and confirm. The parser checks exact size, SHA-256, metadata and credential-less HTTPS URL before extracting text. PDF physical page locators are preserved; pages without selectable text are marked. On PDFs up to 40 pages, with PyMuPDF and Tesseract available, the operator can opt in to offline English OCR of those pages. Blume records the processed page numbers under `local_ocr` in the imported metadata. Original packet bytes stay unchanged. Public discussion packets become structured observations with source-specific key prefixes. Keep the exact packet separately. Other JSON is formatted, XML/CSV/raw text remain text; do not mistake formatting for byte-identical source. The original packet remains separate and must be retained for raw comparison. Import only authorized content. The optional encrypted source 'capture' field holds provenance JSON without raw bytes. Old vault schema and encryption remain compatible; no case is accessed by the collector.

## Dependency wheelhouses

The matching x64 CPython 3.12 offline dependency wheelhouse includes unmodified upstream wheels: Pillow, pypdf, cryptography, PyMuPDF, tesserocr, PyAV, cffi and pycparser, plus English tessdata. These provide in-process Tesseract OCR and FFmpeg decoding via PyAV, so separate Tesseract/FFmpeg executables are not necessary when the bundled backend is present. Existing trusted system binaries are fallback options for installations without wheels. Python 3.12 and Tk remain platform prerequisites. Linux requires glibc 2.28 or newer. Use the bundle installer to verify hashes and install with --no-index in a dedicated venv, then use its Python executable to run Blume. No automatic download from a case session. The Windows wheelhouse was resolved for Windows x64 but not executed on a Windows machine. Preserve upstream licenses and sources separately from original Blume code.

## Reliability checks

Run `python -B -m unittest discover -s scripts -p '*selftest.py'` with synthetic inputs only. The protected bridge remains guard-checked before each release. These tests do not access cases or public sources. Actual smoke checks are recorded per resource in the CSV. Neither these tests nor packet hashes establish truth, complete provenance, or whole-machine isolation.
