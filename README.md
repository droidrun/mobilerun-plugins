# Mobilerun plugins

Mobilerun integration packages organized by agent provider. The provider packages connect to the public MCP. Development connections are isolated from production packages.

## Available now

| Project | Provider | Package |
| --- | --- | --- |
| Mobilerun | Claude chat | [Bundle and installation instructions](plugins/claude/README.md) |
| Mobilerun | OpenAI / ChatGPT and Codex | [Bundle, local marketplace, and submission instructions](plugins/openai/README.md) |
| Mobilerun | Cursor | [Cursor-native package and local installation](plugins/cursor/README.md) |
| Mobilerun | OpenClaw | [Compatible MCP bundle and publication preflight](plugins/openclaw/README.md) |
| Mobilerun | Hermes | [Portable plugin and installation instructions](plugins/hermes/README.md); Cloud profile activation pending |

Providers bundle skills selected for their MCP profile. Start with `onboarding` for host connection and first-device setup, or `mobile-tasks` for device/app control and bounded agent tasks. Their MCP server tools perform the operations.

Packaged MCP endpoints (not live host verification):

- Claude: `https://cloud.mobilerun.ai/api/mcp/claude`
- OpenAI: `https://cloud.mobilerun.ai/api/mcp/openai`
- Cursor: `https://cloud.mobilerun.ai/api/mcp/cursor`
- OpenClaw: `https://cloud.mobilerun.ai/api/mcp` (`full` skills, matching the server's default policy)
- Hermes: `https://cloud.mobilerun.ai/api/mcp/hermes` (`openclaw` skills; Cloud profile activation pending)

Mobilerun documents [browser OAuth](https://docs.mobilerun.ai/mcp-server#oauth-authentication). Credentials are not bundled.

## Test package

The **standard cross-host MCP test setup** lives in [`testing/mcp/`](testing/mcp/README.md): a credential bridge, explicit opt-in temporary HTTPS tunnel, transport checks, and separate remote ChatGPT and Claude test ZIP builders. Its regression tests run in the normal suite with fake credentials and loopback servers. They never start Docker or a public tunnel. Runtime URLs and credentials are not committed.

Use `python3 testing/mcp/setup.py --help` for the test lifecycle and `python3 testing/mcp/package_plugins.py --help` for remote ZIP generation. ChatGPT Work was reported working with this setup; regular-chat tool attachment and native Claude use remain separate host checks. Public exposure is never automatic.

The optional local-only fallback remains separate:

[Test Plugin](plugins/test-plugin/README.md) version 0.3.0 connects through a local Node.js stdio bridge to `http://localhost:8080/mcp/openai`. It requires a compatible desktop-local execution environment, Node.js 20.3 or later, the local MCP server, and an API key stored outside the plugin. Use a maintained Node.js release. Its ZIP is generated under the Git-ignored `zip/` directory. This is not the cloud OAuth connector and does not enable localhost access from regular cloud-backed ChatGPT chats; authenticated host execution and live streaming must be verified separately.

The device-streaming experiment is isolated in a separate worktree on branch `mcp-device-streaming`; it is not included in this branch's plugin packages or ZIP exports.

## Repository convention

```text
plugins/<provider>/            # self-contained installable package
.agents/plugins/marketplace.json # OpenAI repo-local testing catalog
docs/providers.md              # provider targets, routes, and evidence
tests/                         # local package validation
testing/mcp/                   # standard bridge/tunnel test setup and remote ZIP builders
```

Add providers directly under `plugins/`; no `projects/mobilerun` nesting. Each provider folder owns its required manifest/configuration, README, license, and optional skills. Choose the native provider format rather than copying a Claude manifest into another provider. Avoid symlinks or references outside the installable folder. Add shared tooling only after actual packages need it. See [package boundaries and account guidance](plugins/README.md).

See the [provider overview](docs/providers.md) for package formats and verification boundaries. A source package is not a verified live installation or approved listing.

## Check locally

### Sync the bundled skills

Edit `mcp/shared/<skill>/` or `mcp/<profile>/<skill>/` in [droidrun/skills](https://github.com/droidrun/skills), not the generated copies. Each plugin's `skills.json` selects a profile and lists any shared skill folder names to exclude. Shared skill `agents/<name>.<ext>` files are copied only when the name matches the plugin profile; profile-specific skills keep their agent files unchanged. A profile skill replaces the entire shared folder of the same name, even if the shared one is excluded. Unknown profiles or shared exclusions fail validation. Update any plugin manifest references when removing a skill. Profile README files and dotfiles are not bundled. From the repository root:

```bash
python3 scripts/sync_skills.py          # Initialize the submodule if needed and copy the pinned skills
python3 scripts/sync_skills.py --check  # Check pin and all bundles without fetching or writing
```

To move the pin, push the canonical changes in the skills repository, then run `python3 scripts/sync_skills.py --ref <full-sha-or-branch>`. Review the reported commit, then stage the new gitlink and generated copies together before running `--check`. The script never stages changes.

After changing `exclude`, run sync before committing the config and generated copies together. With or without `--ref`, sync removes retired files only if they match the previous selection from the starting pin and the config at `HEAD`. If validation rejects a candidate, sync restores the prior pinned commit before changing any bundle. If Git blocks the restore, preserve local changes and follow the printed recovery command. ZIP builders use the same inventory and never invoke Git. Test ZIPs omit `agents/openai.yaml` declarations so the test connector is not replaced by a production dependency.

### Build and validate the packages

The production provider packages need no dependency installation or compilation. ZIPs are generated locally and are not committed. Build the production archives independently of Test Plugin:

```bash
python3 scripts/package_plugins.py
```

The local adapter and credential setup helper belong only to Test Plugin, not production. Build its separate archive explicitly when needed:

```bash
python3 scripts/package_test_plugin.py
```

Use `--package <path>` to build from a different directory inside this checkout. The directory cannot be reached through a symlink inside the repo or a `..` path. The builder still resolves skills using `plugins/test-plugin/skills.json`; the alternate directory must match that selection byte for byte.

The unit suite builds and checks archives with offline fixtures. To check the suite and validate the live checkout's Claude package format locally:

```bash
python3 -B -m unittest discover -s tests -v
claude plugin validate plugins/claude
```

Both builders write their default archives to Git-ignored `zip/`. Explicit file lists exclude development dependencies and secrets. Only the separately built Test Plugin includes the local bridge and setup helper; its credential file remains outside the package.

The Claude command requires its CLI. Static checks validate the bundle's shape, not live OAuth, agent decisions, or marketplace acceptance. Follow each package README for upload packaging and manual scenarios. Hosted provider folders ship directly; experimental source/build packages use an explicit runtime-file allowlist. Never put credentials or development scratch files in an upload.

## Distribution

Review the [public-content checklist](docs/publication.md) before sharing repository source, ZIPs, recordings, or reviewer materials. Keep private working notes and account-specific evidence outside the public repository.

For Claude chat, upload a ZIP of the provider folder to test privately. A public directory listing requires separate plugin-bundle and MCP connector submissions, which can be paired under the same organization and endpoint. No publishing is performed by this repository's tests.

For OpenAI, the repo-local marketplace includes the hosted `plugins/openai` and the separate local-development `plugins/test-plugin`. Test Plugin requires a desktop-local mode capable of launching its bridge; merely using the ChatGPT desktop app does not make a cloud-backed chat local. Connect the hosted MCP separately for regular ChatGPT chats. The hosted package remains remote even when installed locally. Account/device APIs and streams remain remote services. Public ZIP submission, identity/domain verification, authentication/tool scans, reviewer access, and recorded test evidence are separate steps.

## License

[MIT](LICENSE), except the recovered Cursor package, which retains its upstream Apache-2.0 license. Each independently distributed package includes its own license notice.
