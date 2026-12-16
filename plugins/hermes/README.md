# Mobilerun for Hermes

Connect Hermes to Mobilerun's hosted MCP server to work with Android and iOS devices and run mobile tasks. The package includes onboarding and task skills.

After the catalog listing is available, install and enable it with `hermes plugins install mobilerun` and `hermes plugins enable mobilerun`. Sign in with `hermes mcp login mobilerun` using browser OAuth. Live installation and sign-in have not been verified. Do not put credentials in the package.

The connector sends tool calls to `https://cloud.mobilerun.ai/api/mcp/hermes`. Hosted endpoint activation pending; OAuth not yet verified. Calls can access or change devices and tasks, and can incur usage charges. Hermes requires approval for calls unless already approved. If approval is required and unavailable, the call is blocked. Hermes manages OAuth tokens. The package itself has no executable code, local telemetry, or background process. The remote tool inventory can change independently of this package.

The Hermes server profile maps to the OpenClaw policy, so the bundled skills select the `openclaw` profile from the pinned skills source. See [Mobilerun documentation](https://docs.mobilerun.ai/mcp-server) and the [privacy policy](https://cloud.mobilerun.ai/legal/privacy-policy).
