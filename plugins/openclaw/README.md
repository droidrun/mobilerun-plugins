# Mobilerun for OpenClaw

Control real Android and iOS cloud phones from OpenClaw.

## What you get

- A hosted Mobilerun MCP connection at `https://cloud.mobilerun.ai/api/mcp/openclaw`, using streamable HTTP.
- Bundled skills. Start with `onboarding` to connect and set up your first device, or `mobile-tasks` to control apps and run tasks.

Tools, prompts, permissions, and task execution remain on the MCP server. Available tools depend on your connection and server profile.

## Install

Use the ClawHub install button, or install from a local checkout:

```bash
openclaw plugins install ./plugins/openclaw
openclaw plugins inspect mobilerun
```

Review the source before accepting an install trust prompt. Inspection should show `Format: bundle`, bundle format `claude`, and the Mobilerun MCP capability. Inspection alone does not confirm the connection works.

## Connect your account

Use your host's connection flow for [browser OAuth](https://docs.mobilerun.ai/mcp-server#oauth-authentication). Never paste API keys or credentials into the bundle or chat. If your OpenClaw version does not support OAuth, stop rather than disabling authentication.

## First check

After connecting, ask OpenClaw to list your Mobilerun devices. An empty list means you are connected. This check does not create a device or run a task.

## Privacy

The package contains no credentials, local runtime, hooks, dependencies, or telemetry. Tool arguments are sent to Mobilerun. Authorized responses may contain account or device metadata and other service data.

Read the [privacy policy](https://cloud.mobilerun.ai/legal/privacy-policy) and [terms of service](https://cloud.mobilerun.ai/legal/terms-of-service), or contact [support](https://docs.mobilerun.ai/support).

## Status and limitations

This is a Claude-format bundle read by OpenClaw, not a native OpenClaw plugin. OpenClaw OAuth and skill loading have not yet been verified end to end. Production routing has not been verified.
