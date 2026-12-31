[Blume](../README.md) / [Features](features.md)

# Connect your AI app

Run [setup](../README.md#install) on the computer that runs your app. Pick its number, then follow the last column. If you use two apps, repeat setup for each.

| # | App | After setup |
| ---: | --- | --- |
| 1 | ChatGPT desktop or Codex | Restart and enter `/mcp` in a local chat. ChatGPT in a browser can’t use this setup. |
| 2 | Hermes | Run setup on the computer hosting Hermes. Press **Y** for all tools. Pair mobile with that same computer and profile. |
| 3 | OpenCode | Run `opencode mcp list`. |
| 4 | Cursor | Look for `blume` in MCP settings. |
| 5 | VS Code | Check MCP servers in the default profile. |
| 6 | Gemini CLI | Restart and enter `/mcp`. |
| 7 | Google Antigravity | Check MCP settings. |
| 8 | Pi | Enter `/reload`, then `/mcp`. Requires MCP extension support. |
| 9 | Qwen Code | Run `qwen mcp list`. |
| 10 | OpenClaw | Reload the gateway. Run `openclaw mcp probe blume`. |
| 11 | LM Studio | Enable **blume** in chat integrations. |
| 12 | Bionic desktop | Reopen Bionic. Check **Settings → Connected Apps**. |
| 13 | Jan or Jan Agent | Check **Settings → MCP Servers**. |
| 14 | goose | Start a new session. Look for the **blume** extension. |
| 15 | Mistral Vibe | Restart and enter `/mcp`. |
| 16 | Other local app | Copy the displayed settings into the app’s local MCP configuration. |
| 17 | Bionic headless | Restart `llmster`. Check Bionic’s MCP servers. |
| 18 | [Mobile Security Scan](mobile.md) | Follow the phone menu. No AI app needed. |
| 19 | [Blume Watch](watch.md) | Monitor public topics or map camera counts. No AI app needed. |

MCP is the connection between an AI app and tools like Blume. Use a profile without Anthropic or Claude, including backup models and other agents it calls.

## Which permission should I choose?

- **LOCAL** lets you use 128 tools without Blume contacting public sites. Start here if unsure.
- **ALLOW** lets Blume use 20 tools to search approved public sites. Blume remembers your choice for all chats using this installation. Sites may log your searches and IP address. Your app can still ask for approval.
- **Enter** cancels at the permission prompt.

**Watch has separate permissions.** Only `START` enables scheduled checks. Sharing with an AI app is off until you enable it under **19 → 11**. Choose **19 → 8** to stop monitoring and revoke Watch sharing. Changing app permissions alone does not stop Watch.

ChatGPT desktop and Codex share one choice. Each LM Studio and Bionic option has its own. Your app’s own internet access and chat history are separate.

<details>
<summary>Update Blume, change permissions or disconnect</summary>

Run the [setup command](../README.md#install) again to update Blume. To change permissions, add one option at the end of the command and choose your app.

| Add | What happens |
| --- | --- |
| `--configure` | Choose LOCAL or ALLOW again. |
| `--revoke` | Stop future lookups. Current requests can finish. Saved files stay on your computer. |
| `--dry-run` | Preview changes without installing. |

To disconnect, remove **blume** from your app’s MCP settings or remove Pi’s Blume extension. Restart the app.

</details>

<details>
<summary>Setup didn’t work</summary>

- If Windows can’t find `npx`, install Node.js and reopen Command Prompt. Python needs SQLite and SSL. Use Python 3.11 or later for complex TOML settings.
- Close Bionic before setup. If Hermes is already running, enter `/reload mcp` in chat and run `hermes mcp test blume` in your terminal.
- Run `npx -y blume-agents@latest doctor` to check Blume. If it passes but tools are missing, check your app’s tool limits and permissions.
- Setup backs up settings files before editing them. Hermes handles its own settings. Older manual installations may need option **16**. Check for duplicate entries before removing anything.

</details>

<details>
<summary>What gets saved or shared?</summary>

- Use public or fictional records only. Chats sharing one running copy of Blume can share its temporary records. A new set replaces the old one. Invalid input clears it. Limits are 48 KiB total and 100 records per list.
- Blume stores searches and evidence in `~/.blume-<profile>/runs` on your computer. Your AI app receives a receipt. Each profile allows three requests per call and 60 per day, resetting at midnight UTC.
- SEC company lookups stay off unless you add an authorized public contact name and email after `ALLOW`. Blume saves that contact unencrypted and sends it to `data.sec.gov`.
- Blume installs under `~/.blume/mcp`. Keep Node.js and Python installed. After an update, setup may ask you to choose permissions again.

</details>
