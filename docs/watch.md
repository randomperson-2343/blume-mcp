# Blume Watch

Run `npx -y blume-agents@latest setup`. Choose **19 Blume Watch → 1 Add a watch**. Pick a category, enter one public topic and choose a schedule. Type `START` when prompted.

| Category | Examples |
| --- | --- |
| Insiders | `house 2026 CA` for House filings or a numeric company CIK for SEC ownership filings |
| Cyber | `hospitals` for incident headlines or `kev Microsoft` for CISA advisories |
| World | `peace talks` or `trade tariffs` |
| Local | A town name for news or a two-letter US state code for weather alerts |
| CIA | `featured` for the Reading Room or `Cuba` for Internet Archive titles |
| Archives | `Cuba` for the National Security Archive or `uk Iraq` for UK Defence disclosures |
| History | `export controls` for US Federal Register entries or `bills trade` for UK Parliament |
| Public webcams | A city and optional country code, or a supported traffic feed |

## Public webcams

Choose **19 → 12** and enter a city, for example `Tokyo, JP`. Type `START` when prompted. Use **3** to view links. [Camera guide and official feeds](cameras.md).

Upgrading from 0.7.0? If prompted, type `UPDATE` to stop the old worker. Saved records remain. Use **7** to restart and **11** to choose what to share again.

## Read results

**3** shows saved records. **2** shows changes since the first successful check. A **stale watch** means a check failed. Old records can remain after a notice expires. Check the last successful update.

Enter a record number in **4** to compare wording with up to three earlier dated records from the latest 1,200 saved results. Check the sources. Similar words cannot establish cause. A filing alone proves no wrongdoing.

## Controls

- **5** checks now. **6** pauses, resumes or deletes a watch and its records.
- **7** starts background checks. You can close the terminal. Checks pause while your computer sleeps. After restarting your computer, choose **19 → 7** again.
- **8** stops checks and clears sharing and your SEC contact. Records remain.
- **9** opens the [camera map](cameras.md). **10** toggles desktop notifications where available. Windows uses a sound.
- **11** shares one watch with one profile. Type `SHARE` or revoke with `PRIVATE`. All chats using that profile can read results through `blume_watch_digest` and `blume_watch_parallels(number)`. The app may send results to its provider.

## Privacy and limits

News headlines come from Google News. CISA lists known exploitation, which alone cannot confirm a breach. Sharing starts off. Sources may log topics and IP addresses. Avoid private details. SEC checks require an authorized public name and email. Use House filings for personal research only.

Blume stores settings, SEC contact and up to 500 records per watch unencrypted in `~/.blume-watch`. Up to 24 watches share 480 daily requests. Each check uses up to three requests and reads a limited sample. Checks run hourly by default. Choose 15 minutes to 24 hours.
