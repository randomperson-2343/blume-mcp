[Blume](../README.md) / [Features](features.md)

# Check your phone

On a trusted computer, run [setup](../README.md#install). Choose **18. Mobile Security Scan**. You don’t need an AI app.

**Start here** if you have no files or cable. Choose **7** for iPhone or **8** for Android. Pick a concern, such as location sharing, camera access or an unknown tracker. Blume walks you through what to check on your phone.

These checks cannot rule out spyware. If someone might retaliate, use a safer device to [plan your next steps](https://consumer.ftc.gov/articles/stalkerware-what-know) before changing anything.

<details>
<summary>Check a phone report, backup or Android USB connection</summary>

Keep backups, passwords and reports out of chat. Enter a full file path when asked. It stays hidden as you type. Type `CHECK` to continue.

| Choose | What to use | What Blume checks |
| --- | --- | --- |
| **1. iPhone or iPad activity** | Turn on [App Privacy Report](https://support.apple.com/en-us/102188), let it record activity, then share the report privately to your computer. | Camera, microphone and location use, plus websites apps contacted. |
| **2. iPhone or iPad backup** | [Local backup folder](https://support.apple.com/en-us/108809) or its `Info.plist`. Keep encryption on. | App inventory only. Messages and photos stay closed. |
| **3. Android USB** | One phone already authorized on your own computer. See USB requirements below. | Accessibility, notification access, VPN, startup security and update age. |
| **4. Android apps** | Your [AndroidQF](https://docs.mvt.re/en/latest/android/methodology/) `packages.json` file. | App records, missing installer details and available file fingerprints. |
| **5. iPhone or 6. Android** | Existing [Mobile Verification Toolkit](https://docs.mvt.re/en/latest/introduction/) results. | Alerts by severity and known threat matches. Blume reads results you already have. |

**For options 1, 2 and 4**, press Enter to skip the optional threat list for a summary only. Matching known spyware indicators requires a trusted list.

</details>

<details>
<summary>Read or save your results</summary>

A match deserves review. Check the original record before drawing conclusions. Even if nothing matches, spyware can still be present.

Press Enter to finish without saving. `SAVE` keeps the date, check type and counts unencrypted in `~/.blume-mobile`. The next check compares counts. Use the same phone, time span and threat list. Each save replaces the previous summary for that check.

</details>

<details>
<summary>Android USB requirements</summary>

Use an existing local [ADB server](https://developer.android.com/tools/adb) and the full path to Google’s [Platform Tools](https://developer.android.com/tools/releases/platform-tools) `adb` or `adb.exe`. USB debugging gives the computer broad access. If unfamiliar, choose **8** instead. Disconnect when finished and disable debugging if safe.

</details>

<details>
<summary>Threat lists, file types and failed checks</summary>

- Use a current STIX2 file from a trusted publisher in the [MVT catalog](https://github.com/mvt-project/mvt-indicators/blob/main/indicators.yaml). The catalog itself is a directory. Blume compares exact domains, app IDs or SHA-256 fingerprints when available. It skips unsupported or inactive entries.
- Apple activity reports use UTF-8, one JSON record per line. Phone exports can be up to 32 MiB and threat lists up to 16 MiB.
- MVT accepts a results folder, `alerts.json` or one `*_detected.json` file, up to 8 MiB total. Blume supports the 2026.12.28 alert format. Combined reports take priority.
- If the check stops, confirm the file type, full path and permissions. Reopen setup and try again. Use a local, non-administrator terminal outside WSL.

</details>
