[Blume](../README.md) / [Features](features.md)

# Get your information taken down

Found your home address online? Start with the site that published it. Removing a search result can leave the original page online.

**If someone may retaliate**, use a safer device and [make a safety plan](https://consumer.ftc.gov/articles/stalkerware-what-know) before making changes.

Open Command Prompt or Terminal on your own computer. You’ll need [Node.js and Python](../README.md#install). No AI app required.

```sh
npx -y blume-agents@latest privacy
```

1. Choose **1. Privacy and removal plan**.
2. Pick the problem below. Choose **general** if you’re unsure which company to select.
3. Review the steps and any draft Blume gives you. Fill in your details only on the official site and submit the request yourself.
4. Check the original page and search results again. Listings can come back.

| Choose | I want to… |
| --- | --- |
| **1. audit** | Find out what others can see about me. |
| **2. source** | Ask a website to remove or hide my details. |
| **3. search** | Remove or refresh a Google or Bing result. |
| **4. broker** | Opt out of people-search sites or data sales. |
| **5. ai** | Review ChatGPT or Gemini data settings and correction options. |
| **6. account** | Check which devices can access my accounts. |
| **7. monitoring** | Get safety guidance if someone may be watching me. |

<details>
<summary>Save a follow-up reminder</summary>

Choose **2. Local reminders** → **NEW**. Record the date and status. Type `SAVE` to keep it or press Enter to skip. Reopen the menu to check due dates or delete a reminder. Blume stores reminders unencrypted in `~/.blume-privacy`. It never checks sites in the background.

</details>

<details>
<summary>Check your computer, files or phone</summary>

- **3. Review this computer** checks security settings and browser extension permissions. Type `CHECK` to proceed.
- **4. Check one local export** counts mentions of your email or alias and links to five broker sites. A link alone doesn’t prove the site has your data.
- **Scan one file or folder** uses ClamAV if you already have it on Linux.
- **Umber Finch** checks a desktop app file for a [reported filename](https://objective-see.org/blog/blog_0x8B.html). A match cannot show whether anything ran.
- **[Mobile Security Scan](mobile.md)** opens the phone menu.

</details>

<details>
<summary>Supported files and limits</summary>

- **Computer** checks Windows Defender or Linux settings where available, plus permissions in Chrome, Edge, Brave and Firefox.
- **Export** accepts a UTF-8 TXT, CSV, JSON or JSONL file up to 8 MiB. It recognizes Intelius, TruthFinder, Instant Checkmate, US Search and LexisNexis.
- **ClamAV** checks up to 128 files, 64 MiB each and 256 MiB total, for up to two minutes. It deletes nothing.
- **Umber Finch** searches an `app.asar` archive for `umber-finch.bin` or checks the name of a loose file. Maximum size is 512 MiB.

</details>
