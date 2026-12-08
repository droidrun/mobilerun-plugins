# Mobilerun provider packages

Mobilerun gives agents access to Android and iOS devices and automation through its existing MCP. This directory contains client packaging, not a fork of the MCP server.

- Packaged MCP endpoints: Claude uses `https://cloud.mobilerun.ai/api/mcp/claude`; OpenAI uses `https://cloud.mobilerun.ai/api/mcp/openai`; Cursor uses `https://cloud.mobilerun.ai/api/mcp/cursor`; OpenClaw uses `https://cloud.mobilerun.ai/api/mcp`. Follow the [documented browser OAuth flow](https://docs.mobilerun.ai/mcp-server#oauth-authentication) through the host. Actual host login remains unverified; never put credentials in chat or a distributed bundle.
- Test Plugin uses a Node.js stdio bridge to `http://localhost:8080/mcp/openai` in a compatible desktop-local execution environment. It does not connect regular cloud-backed ChatGPT chats to localhost. Its local server requires an API key configured outside the package; live host authentication is unverified.
- The local bridge and credential setup helper are test-only. `python3 scripts/package_plugins.py` builds production provider archives without Test Plugin; `python3 scripts/package_test_plugin.py` builds the local test archive explicitly. Neither production packages nor their exporter depend on the local adapter.
- Source packages: [Claude chat](claude/README.md), [OpenAI / ChatGPT](openai/README.md), [Cursor](cursor/README.md), and [OpenClaw compatible bundle](openclaw/README.md). Local packaging is not live compatibility or publication approval.
- Other targets and publishing boundaries: [provider overview](../docs/providers.md).
- Server source: [droidrun/mobilerun-mcp](https://github.com/droidrun/mobilerun-mcp).

The server provides tools, resources, permissions, and task execution. Use `onboarding` for connection and first-device setup and `mobile-tasks` for device/app control and bounded agent tasks. Tasks and devices can consume credits or minutes. OpenClaw skill loading is not tested here.

Each `skills.json` selects a profile from the pinned [droidrun/skills](https://github.com/droidrun/skills) submodule. `exclude` lists shared folder names to omit; folders in `mcp/<profile>/` replace same-named folders in `mcp/shared/` in full. This build config is not included in exported ZIPs. Don't edit generated copies. From the repository root, use `python3 scripts/sync_skills.py --ref <full-sha-or-branch>` to advance the pin, then stage the gitlink and copies together and run `python3 scripts/sync_skills.py --check`.

OpenClaw uses the `full` skill profile because its base `/api/mcp` route uses the server's default policy. For an exclusion change without a pin bump, run `python3 scripts/sync_skills.py` before committing the new configuration and generated copies together.

`--check` requires the canonical files to match the pinned commit. A local preview overlay does not count: land the upstream skill changes and move the pin before running the release check.
