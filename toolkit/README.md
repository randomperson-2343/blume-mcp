# Blume Python toolkit

**Using the agent installer?** Run `npx -y blume-agents@latest setup` with version 0.7.1 for all 148 tools. Four privacy tools interpret categories, dates and anonymous counts. Device checks and private reminders stay outside MCP. See the [main guide](../README.md). The public bridge analyzes inline public or synthetic records in memory. Installed profiles can also read public results explicitly shared through [Watch](../docs/watch.md). It cannot load private or sealed cases. External retrievals require operator approval.

## Original standalone workflows

The following instructions describe the earlier standalone Python commands. Their separation remains necessary when working with actual private evidence. The optional offline archive is built locally from the reviewed source files.

# Blume 0.4.1 · Python source kit

This archive is for operators who want the complete tool definitions. Read references/privacy.md first. No private data or model is included. Run the Python catalog script directly for the four catalog tools.

## Pick one environment

- **Connected agent**. Use only the four read-only directory and methodology tools. The command is python3 -B scripts/blume_mcp.py using an absolute path to the extracted script. See references/mcp.md. The example paths in the original references are illustrative.
- **Separate public collection computer**. The operator approves bounded requests to public sources. Keep any private evidence, questions and credentials out of that environment. See references/automation.md and references/collection.md for the 22 staging tools and their review steps. Keep the staging server separate from the private server.
- **Isolated offline analysis computer**. Review references/privacy.md before importing anything. The protected bridge has 120 definitions including the four directory tools. It requires an independently isolated device, a verified local host and operator approval. Keep sealed cases outside MCP. Never expose this bridge to the internet.

In all, there are 142 distinct definitions. They are intentionally separated. The original protected workflows remain separate from the public workspace.

## Requirements

Python 3.10 or newer. Tk is needed for interactive approvals. The vault uses the Python cryptography package. Optional document and media tools have additional dependencies. Install and verify dependencies on a clean staging system before preparing an offline system. No dependency bundle, agent app, operating system installer or commercial service is included. Some older references mention optional standalone bundles.

See LICENSE for MITNC 1.0. No Claude or Anthropic integration is permitted. Use only authorized material.
